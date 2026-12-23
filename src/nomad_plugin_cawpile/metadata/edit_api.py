"""Serialize CAWPILE's native entry edits and preserve field ownership."""

import fcntl
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from nomad.app.v1.routers.auth import get_current_user
from nomad.app.v1.routers.entries import (
    ArchiveChange,
    ArchiveChangeAction,
    EntryEdit,
    EntryEditResponse,
    post_entry_edit,
)
from nomad.app.v1.routers.uploads.utils import _get_upload_with_write_access
from nomad.auth.scopes import Scope
from nomad.config import config
from nomad.datamodel import User
from nomad.datamodel.context import ServerContext
from nomad.processing import Entry

from nomad_plugin_cawpile.metadata.models import fingerprint
from nomad_plugin_cawpile.reading import (
    calendar_date,
    calendar_month,
    catalogue_pages_owned,
    reading_date_errors,
)

BOOK_SCHEMA = 'nomad_plugin_cawpile.schema_packages.schema_package.BookReading'
BOOK_PATH = ['data', 'book']
READING_PATH = 'data/reading'
app = FastAPI(title='CAWPILE entry edits', docs_url=None, redoc_url=None)


class CawpileEntryEdit(EntryEdit):
    client_reading_month: str | None = None


@contextmanager
def edit_lock(entry_id):
    # Use a fixed set of locks on the staging volume shared by NOMAD processes.
    lock_dir = Path(config.fs.staging).parent / '.cawpile-edit-locks'
    lock_dir.mkdir(exist_ok=True)
    with (lock_dir / fingerprint(entry_id)[:2]).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def disown_edited_book_fields(document, changes):
    data = document.get('data') or {}
    if not isinstance(data, dict) or data.get('m_def') != BOOK_SCHEMA:
        return changes
    lookup = data.get('metadata_lookup') or {}
    owned = lookup.get('catalogue_fields') or {}
    if not owned:
        return changes
    paths = [change.path.strip('/').split('/') for change in changes]
    if any(
        path == ['data'] and change.action == ArchiveChangeAction.remove
        for path, change in zip(paths, changes, strict=True)
    ):
        return changes
    if any(path in (['data'], BOOK_PATH) for path in paths):
        edited = set(owned)
    else:
        edited = {
            path[len(BOOK_PATH)]
            for path in paths
            if len(path) > len(BOOK_PATH) and path[: len(BOOK_PATH)] == BOOK_PATH
        }
    if not edited.intersection(owned):
        return changes
    return [
        *changes,
        ArchiveChange(
            path='data/metadata_lookup/catalogue_fields',
            new_value={
                field: value for field, value in owned.items() if field not in edited
            },
        ),
    ]


def _reading_draft(original, changes):
    reading = dict(original) if original is not None else None
    touched = set()
    for edit in changes:
        if edit.path in ('data', READING_PATH):
            section = (
                edit.new_value if edit.action == ArchiveChangeAction.upsert else None
            )
            if edit.path == 'data':
                if not isinstance(section, dict) or section.get('m_def') != BOOK_SCHEMA:
                    return None, touched
                section = section.get('reading')
            touched.update(reading or {})
            reading = dict(section) if isinstance(section, dict) else None
            touched.update(reading or {})
        elif edit.path.startswith(f'{READING_PATH}/'):
            field = edit.path.removeprefix(f'{READING_PATH}/')
            touched.add(field)
            if edit.action == ArchiveChangeAction.remove:
                if reading is not None:
                    reading.pop(field, None)
            else:
                if reading is None:
                    reading = {}
                reading[field] = edit.new_value
    return reading, touched


def prepare_reading_edits(document, changes, client_month):
    original_data = document.get('data')
    if not isinstance(original_data, dict) or original_data.get('m_def') != BOOK_SCHEMA:
        return changes
    original = original_data.get('reading')
    reading, touched = _reading_draft(original, changes)
    if reading is None:
        return changes
    original = original or {}

    errors = reading_date_errors(reading)
    if 'reported_month' in touched and not reading.get('reported_month'):
        errors['reported_month'] = 'Choose a reading month.'
    date_fields = {'started_on', 'ended_on'}
    if touched & date_fields:
        touched.update(date_fields)
    if messages := [issue for field, issue in errors.items() if field in touched]:
        raise HTTPException(422, detail=' '.join(messages))

    additions = []
    # Freeze an existing legacy month before a change to its finish date. For
    # entries without either value, the GUI supplies the reader's local month.
    if (
        not original.get('reported_month')
        and 'reported_month' not in touched
        and any(not edit.path.startswith('data/metadata_lookup/') for edit in changes)
    ):
        month = calendar_date(original.get('ended_on')) or calendar_month(client_month)
        if month:
            additions.append(
                ArchiveChange(
                    path=f'{READING_PATH}/reported_month',
                    new_value=month.isoformat()[:7],
                )
            )

    if 'pages_read' in touched:
        pages = reading.get('pages_read')
        if pages is not None and (type(pages) is not int or pages < 0):
            raise HTTPException(
                422, detail='Pages read must be a nonnegative whole number.'
            )
        additions.extend(
            (
                ArchiveChange(
                    path=f'{READING_PATH}/page_count_origin', new_value={'manual': True}
                ),
                ArchiveChange(
                    path=f'{READING_PATH}/catalogue_pages_cleared', new_value=False
                ),
            )
        )
    elif (
        'status' in touched
        and reading.get('status') != 'Finished'
        and catalogue_pages_owned(reading)
    ):
        additions.extend(
            (
                ArchiveChange(
                    path=f'{READING_PATH}/pages_read', action=ArchiveChangeAction.remove
                ),
                ArchiveChange(
                    path=f'{READING_PATH}/page_count_origin',
                    action=ArchiveChangeAction.remove,
                ),
                ArchiveChange(
                    path=f'{READING_PATH}/catalogue_pages_cleared', new_value=True
                ),
            )
        )
    return [*changes, *additions]


@app.post(
    '/entries/{entry_id}/edit',
    response_model=EntryEditResponse,
    response_model_exclude_unset=True,
    response_model_exclude_none=True,
)
def edit_entry(
    data: CawpileEntryEdit,
    entry_id: str,
    user: Annotated[User, Depends(get_current_user([Scope.ENTRIES_WRITE]))],
):
    try:
        entry = Entry.get(entry_id)
    except KeyError:
        return post_entry_edit(data, entry_id, user)
    if not entry.mainfile.endswith('.archive.json'):
        return post_entry_edit(data, entry_id, user)
    with edit_lock(entry_id):
        # Use NOMAD's write authorization before reading the raw entry. Its edit
        # handler then applies the edits and performs normal processing/indexing.
        upload = _get_upload_with_write_access(entry.upload_id, user)
        context = ServerContext(upload)
        with context.update_entry(entry.mainfile) as document:
            changes = disown_edited_book_fields(document, data.changes)
            changes = prepare_reading_edits(
                document, changes, getattr(data, 'client_reading_month', None)
            )
        response = post_entry_edit(EntryEdit(changes=changes), entry_id, user)
        return {**response, 'changes': data.changes}
