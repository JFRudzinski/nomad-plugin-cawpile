"""Serialize CAWPILE's native entry edits and preserve field ownership."""

import fcntl
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI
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

BOOK_SCHEMA = 'nomad_plugin_cawpile.schema_packages.schema_package.BookReading'
BOOK_PATH = ['data', 'book']
app = FastAPI(title='CAWPILE entry edits', docs_url=None, redoc_url=None)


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


@app.post(
    '/entries/{entry_id}/edit',
    response_model=EntryEditResponse,
    response_model_exclude_unset=True,
    response_model_exclude_none=True,
)
def edit_entry(
    data: EntryEdit,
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
        response = post_entry_edit(EntryEdit(changes=changes), entry_id, user)
        return {**response, 'changes': data.changes}
