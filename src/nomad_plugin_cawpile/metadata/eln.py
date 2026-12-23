"""Durable ELN command bridge; provider requests belong to the registered action."""

import copy
import json
import os
import time
import uuid
from collections import Counter
from pathlib import Path
from stat import S_IMODE
from tempfile import TemporaryDirectory

from nomad_plugin_cawpile.actions import ACTION_ID
from nomad_plugin_cawpile.actions.models import BookLookupRequest
from nomad_plugin_cawpile.metadata.classification import apply_classification
from nomad_plugin_cawpile.metadata.enrichment import (
    ReviewError,
    retain_work_evidence,
)
from nomad_plugin_cawpile.metadata.models import LookupQuery, fingerprint
from nomad_plugin_cawpile.metadata.replacement import (
    apply_replacement,
    replacement_plan,
)

COMMANDS = (
    'open_options',
    'choose_candidate',
    'find_candidates',
    'find_broad_candidates',
    'load_edition_page',
    'next_editions',
    'previous_editions',
    'show_editions',
    'review_candidate',
    'load_results',
    'refresh_preview',
    'apply_changes',
    'confirm_replacement',
    'cancel_replacement',
    'apply_classification',
)
QUERY_FIELDS = (
    'title',
    'author',
    'isbn',
    'language',
    'publisher',
    'publication_year',
    'medium',
)
AUTO_LOAD_SECONDS = 25


def _legacy_options(state):
    return {
        key: value
        for key, value in state.items()
        if (key.startswith('query_') and key not in ('query_title', 'query_author'))
        or key in ('result_limit', 'edition_page')
    }


def entry_query(document):
    data = document.get('data', {})
    state = data.get('metadata_lookup', {})
    options = state.get('more_options', state)
    values = {
        name: (state if name in ('title', 'author') else options).get(f'query_{name}')
        for name in QUERY_FIELDS
    }
    values['title'] = values['title'] or data.get('book', {}).get('title')
    return LookupQuery(**values)


def candidate_rows(report):
    rows = []
    result_fingerprint = fingerprint({k: v for k, v in report.items() if k != 'm_def'})
    for index, candidate in enumerate(report.get('candidates', []), 1):
        metadata = candidate['metadata']
        titles = list(
            dict.fromkeys([*metadata.get('alternate_titles', []), metadata['title']])
        )
        authors = '; '.join(metadata.get('authors', [])) or 'Author not listed'
        publisher = '; '.join(metadata.get('publishers', []))
        translators = '; '.join(metadata.get('translators', []))
        if candidate['scope'] == 'work':
            year = metadata.get('first_publication_year')
            name = f'{authors} — {year or "Year not listed"}'
            subtype = 'BookWorkCandidate'
        else:
            year = metadata.get('edition_publication_year')
            name = (
                f'{publisher or "Publisher not listed"} — {year or "Year not listed"}'
            )
            if translators:
                name += f' — {translators}'
            name += f' — {", ".join(metadata.get("edition_languages", [])) or "Language not listed"}'
            pages = metadata.get('catalog_page_count')
            name += f' — {pages} pages' if pages else ' — Pages not listed'
            subtype = 'BookEditionCandidate'
        rows.append(
            {
                'm_def': f'nomad_plugin_cawpile.schema_packages.schema_package.{subtype}',
                'name': name,
                'position': index,
                'label': name,
                'result_fingerprint': result_fingerprint,
                'title': titles[0],
                'work_title': metadata.get('work_title'),
                'english_title': metadata.get('english_title'),
                'matching_edition_titles': '; '.join(
                    metadata.get('alternate_titles', [])
                ),
                'authors': authors,
                'translators': translators,
                'kind': candidate['scope'],
                'record_id': candidate['record_id'],
                'source_url': candidate['url'],
                'publication_year': metadata.get('edition_publication_year'),
                'first_publication_year': metadata.get('first_publication_year'),
                'publication_date': metadata.get('edition_publication_date'),
                'publisher': publisher,
                'isbn': '; '.join(metadata.get('isbns', [])),
                'catalog_page_count': metadata.get('catalog_page_count'),
                'language': ', '.join(metadata.get('edition_languages', [])),
                'format': metadata.get('physical_format'),
                'original_language': ', '.join(metadata.get('original_languages', [])),
                'warnings': '; '.join(
                    'Catalogue credits may mix authors and translators; verify names before applying'
                    if warning == 'author_roles_unverified'
                    else warning.replace('_', ' ')
                    for warning in candidate.get('warnings', [])
                ),
            }
        )
    counts = Counter(row['name'] for row in rows)
    for row in rows:
        if counts[row['name']] > 1:
            detail = ', '.join(
                filter(
                    None,
                    (
                        row['language'],
                        row['format'],
                        row['record_id'].rsplit('/', 1)[-1],
                    ),
                )
            )
            row['name'] += f' ({detail})'
            row['label'] = row['name']
    return rows


def selected_record(state):
    candidates = (state.get('result') or {}).get('candidates', [])
    if not candidates:
        raise ReviewError(
            'No candidates are loaded. Use Load lookup results to collect the lookup, or find candidates again.'
        )
    position = state.get('selected_candidate', 1)
    if type(position) is not int or not 1 <= position <= len(candidates):
        raise ReviewError('Choose a candidate number from the current results.')
    return candidates[position - 1]


def _stage_replacement(document, gateway):
    state = document['data']['metadata_lookup']
    receipt = state.get('fill_receipt') or state['workflow_id']
    if state.get('filled_receipt') == receipt:
        state['message'] = 'This selection is already loaded in Book.'
        return
    if state.get('cancelled_receipt') == receipt:
        state['message'] = (
            'Replacement cancelled. Choose a candidate again to start a new selection.'
        )
        return
    plan = replacement_plan(document, gateway.entry_id)
    if plan['clears'] or plan['replaces']:
        state['replacement'] = {
            key: plan[key]
            for key in (
                'token',
                'title',
                'scope',
                'edition',
                'clears',
                'replaces',
                'retained',
            )
        }
        state['message'] = 'Confirm replacement of the previous catalogue metadata.'
    else:
        apply_replacement(document, plan)


def _finish_replacement(document, command, gateway):
    state = document['data']['metadata_lookup']
    staged = state.get('replacement') or {}
    token = state.pop('replacement_token', None)
    if not token or token != staged.get('token'):
        raise ReviewError(
            'This replacement is no longer current. Load the results again.'
        )
    if command == 'cancel_replacement':
        state.update(
            replacement=None,
            cancelled_receipt=state.get('fill_receipt') or state['workflow_id'],
            message='Replacement cancelled.',
        )
        return
    _current_results(document, state.get('result'))
    plan = replacement_plan(document, gateway.entry_id)
    if plan['token'] != token:
        state.update(
            replacement=None,
            message='Book or Reading details changed. Load lookup results to review the replacement again.',
        )
        return
    apply_replacement(document, plan)


def _current_results(document, report=None):
    state = document['data']['metadata_lookup']
    expected = (report or {}).get('query_fingerprint') or state.get(
        'lookup_query_fingerprint'
    )
    if expected != entry_query(document).fingerprint:
        raise ReviewError(
            'Search inputs changed. Find candidates again before using these results.'
        )


def _start(document, command, gateway, *, supersede=False):
    state = document['data']['metadata_lookup']
    if (
        not supersede
        and state.get('workflow_id')
        and state.get('workflow_status') in ('PENDING', 'RUNNING')
    ):
        status, _ = gateway.poll(state['workflow_id'])
        if status in ('PENDING', 'RUNNING'):
            raise ReviewError(
                'A lookup is still running. Load its results before starting another.'
            )
    query = entry_query(document)
    operation, record_id, title_edition_id = 'search', None, None
    if command == 'load_edition_page':
        record_id, operation = state.get('edition_work_id'), 'editions'
        if not record_id:
            raise ReviewError('Choose a book before browsing its editions.')
        _current_results(document, state.get('edition_result'))
    elif command not in ('find_candidates', 'find_broad_candidates'):
        _current_results(document)
        if not state.get('result') and state.get('workflow_id'):
            position = state.get('selected_candidate', 1)
            _load(document, gateway)
            state['selected_candidate'] = position
        candidate = selected_record(state)
        record_id = candidate['record_id']
        operation = 'editions' if command == 'show_editions' else 'resolve'
        if operation == 'resolve' and candidate['scope'] == 'work':
            title_edition_id = candidate['metadata'].get('english_title_edition_id')
        if operation == 'editions' and candidate['scope'] != 'work':
            record_id = state.get('edition_work_id')
            if not record_id or record_id not in candidate['metadata'].get(
                'work_ids', []
            ):
                raise ReviewError(
                    'Select a work to list its editions, or review the selected edition.'
                )
    options = state.get('more_options', state)
    page = options.get('edition_page') or 1
    if type(page) is not int or page < 1:
        raise ReviewError('Edition page must be a positive whole number.')
    request = BookLookupRequest(
        user_id=gateway.user_id,
        upload_id=gateway.upload_id,
        entry_id=gateway.entry_id,
        operation=operation,
        search_mode='broad' if command == 'find_broad_candidates' else 'exact',
        record_id=record_id,
        title_edition_id=title_edition_id,
        **{name: getattr(query, name) for name in QUERY_FIELDS},
        limit=options.get('result_limit') or 10,
        offset=(page - 1) * (options.get('result_limit') or 10)
        if operation == 'editions'
        else 0,
    )
    state.update(
        query_title=query.title,
        request=request.model_dump(),
        request_fingerprint=request.fingerprint,
        lookup_query_fingerprint=query.fingerprint,
        workflow_id=gateway.start(request),
        workflow_status='PENDING',
        fill_receipt=state.get('command_receipt'),
        replacement=None,
        replacement_token=None,
        message='Lookup started. Waiting for results automatically.',
        preview=None,
        changes=[],
        result=None,
        candidates=[],
        edition_work_id=record_id
        if operation == 'editions'
        else state.get('edition_work_id')
        if operation == 'resolve'
        else None,
    )


def _load(document, gateway):
    state = document['data']['metadata_lookup']
    if not state.get('workflow_id'):
        raise ReviewError('Start a lookup first.')
    status, report = gateway.poll(state['workflow_id'])
    state['workflow_status'] = status
    if status != 'COMPLETED':
        state['message'] = (
            f'Lookup is {status.lower()}. Load results again when it has finished.'
        )
        return
    if not isinstance(report, dict) or report.get('request_fingerprint') != state.get(
        'request_fingerprint'
    ):
        raise ReviewError('The lookup result does not belong to this request.')
    _current_results(document)
    if report.get('status') == 'error':
        state['message'] = (
            f'Lookup unavailable: {report.get("message", "Try again later.")}'
        )
        return
    state.update(
        result=retain_work_evidence(report, state.get('book_result')),
        candidates=[],
        selected_candidate=1,
        preview=None,
        changes=[],
    )
    operation = report.get('operation')
    if operation == 'search':
        state.update(
            book_result=report,
            book_candidates=[r for r in candidate_rows(report) if r['kind'] == 'work'],
            edition_result=None,
            edition_candidates=[],
            edition_summary=None,
        )
        if any(c['scope'] == 'edition' for c in report.get('candidates', [])):
            state.update(
                edition_result=report, edition_candidates=candidate_rows(report)
            )
    elif operation == 'editions':
        options = state.get('more_options', state)
        page = options.get('edition_page') or 1
        total = report.get('total')
        state.update(
            edition_result=report,
            edition_candidates=candidate_rows(report),
            edition_summary=f'Edition page {page}: {len(report.get("candidates", []))} displayed, {total if total is not None else "unknown"} in the catalogue. Use Next edition page for more.',
        )
    if report.get('operation') == 'resolve' and report.get('candidates'):
        _stage_replacement(document, gateway)
    else:
        total, count = report.get('total'), len(report.get('candidates', []))
        exact = 'exact_title_only' in report.get('warnings', [])
        description = 'exact title matches' if exact else 'candidates'
        state['message'] = f'{count} {description} displayed' + (
            f' of {total}.' if total is not None else '.'
        )
        if 'broader_title_search' in report.get('warnings', []):
            state['message'] += (
                ' Broader title search: closest matches are ranked first; check the title and author.'
            )
        if 'title_search_window_limited' in report.get('warnings', []):
            state['message'] += (
                ' More catalogue records exist; additional exact title matches may be outside the search window.'
            )
        state['message'] += (
            ' Open a candidate and choose that book or edition.'
            if count
            else ' Check the full title or use an ISBN.'
        )


def _choose_candidate(document, gateway):
    state = document['data']['metadata_lookup']
    selection = state.get('selection') or {}
    slot = 'book_result' if selection.get('scope') == 'work' else 'edition_result'
    result = state.get(slot) or state.get('result') or {}
    _current_results(document, result)
    if selection.get('result_fingerprint') != fingerprint(
        {k: v for k, v in result.items() if k != 'm_def'}
    ):
        raise ReviewError(
            'These candidates changed. Reopen the current candidate before choosing it.'
        )
    matches = [
        (index, candidate)
        for index, candidate in enumerate(result.get('candidates', []), 1)
        if candidate['record_id'] == selection.get('record_id')
        and candidate['scope'] == selection.get('scope')
    ]
    if len(matches) != 1:
        raise ReviewError(
            'This candidate is no longer available. Find candidates again.'
        )
    position, candidate = matches[0]
    state['result'] = result
    state['selected_candidate'] = position
    operation = selection.get('operation')
    if operation not in ('editions', 'resolve') or (
        operation == 'editions' and candidate['scope'] != 'work'
    ):
        raise ReviewError(
            'Choose a book to see its editions, or choose an edition to review it.'
        )
    if operation == 'editions':
        state.setdefault('more_options', _legacy_options(state))['edition_page'] = 1
    _start(
        document,
        'show_editions' if operation == 'editions' else 'review_candidate',
        gateway,
        supersede=True,
    )


def _edition_page(document, command, gateway):
    state = document['data']['metadata_lookup']
    options = state.setdefault('more_options', _legacy_options(state))
    page = options.get('edition_page') or 1
    if type(page) is not int or page < 1:
        raise ReviewError('Edition page must be a positive whole number.')
    if command == 'next_editions':
        total = (state.get('edition_result') or {}).get('total')
        if total is not None and page * (options.get('result_limit') or 10) >= total:
            raise ReviewError('You are on the last edition page.')
        page += 1
    elif command == 'previous_editions':
        page = max(1, page - 1)
    options['edition_page'] = page
    _start(document, 'load_edition_page', gateway)


def _perform(document, command, gateway):
    state = document['data']['metadata_lookup']
    if command == 'open_options':
        state.setdefault('more_options', _legacy_options(state))
        state['message'] = 'Additional search options are ready.'
    elif command == 'choose_candidate':
        _choose_candidate(document, gateway)
    elif command in ('next_editions', 'previous_editions', 'load_edition_page'):
        _edition_page(document, command, gateway)
    elif command in (
        'find_candidates',
        'find_broad_candidates',
        'show_editions',
        'review_candidate',
    ):
        _start(document, command, gateway)
    elif command == 'load_results':
        _load(document, gateway)
    elif command in ('confirm_replacement', 'cancel_replacement'):
        _finish_replacement(document, command, gateway)
    elif command == 'apply_classification':
        apply_classification(document)
    else:
        state.update(
            preview=None,
            changes=[],
            message='Choose a candidate again to replace catalogue metadata.',
        )


def _reset_candidate_buttons(state):
    for collection in ('candidates', 'book_candidates', 'edition_candidates'):
        for candidate in state.get(collection) or []:
            for name in ('choose_book', 'choose_edition', 'review_work'):
                candidate.pop(name, None)


def run_command(
    store, gateway, *, wait_seconds=0, clock=time.monotonic, sleep=time.sleep
):
    """Consume and save the trigger BEFORE launching any action or polling it.

    A crash after launch may leave an orphaned action visible in NOMAD Actions;
    reprocessing the raw entry cannot launch another catalogue lookup.
    """
    original = store.load()
    document = copy.deepcopy(original)
    state = document.setdefault('data', {}).setdefault('metadata_lookup', {})
    commands = [name for name in COMMANDS if state.get(name) is True]
    if not commands:
        return document
    for name in COMMANDS:
        state[name] = False
    _reset_candidate_buttons(state)
    state.update(
        command_receipt=str(uuid.uuid4()),
        message='Processing the requested metadata operation.',
    )
    store.save(original, document)
    claimed = copy.deepcopy(document)
    performed = False
    try:
        if len(commands) != 1:
            raise ReviewError('Use one metadata action at a time.')
        updated = copy.deepcopy(document)
        _perform(updated, commands[0], gateway)
        document = updated
        performed = True
    except Exception as error:
        state['message'] = f'Metadata operation failed: {error}'
        if commands == ['apply_classification']:
            state['classification_message'] = str(error)
    store.save(claimed, document)
    if commands[0] in (
        'choose_candidate',
        'find_candidates',
        'find_broad_candidates',
        'next_editions',
        'previous_editions',
        'load_edition_page',
        'show_editions',
        'review_candidate',
    ) and (
        document['data']['metadata_lookup'].get('workflow_status') == 'PENDING'
        and wait_seconds > 0
        and performed
    ):
        # Persist the action identity before waiting: a timeout or interrupted
        # request can always be recovered with Load lookup results.
        pending = copy.deepcopy(document)
        state = document['data']['metadata_lookup']
        deadline = clock() + wait_seconds
        try:
            while True:
                _load(document, gateway)
                remaining = deadline - clock()
                if state['workflow_status'] not in ('PENDING', 'RUNNING'):
                    break
                if remaining <= 0:
                    state['message'] = (
                        f'Lookup is still {state["workflow_status"].lower()} after {wait_seconds:g} seconds. '
                        'Use Load lookup results to collect it later; do not start a duplicate search.'
                    )
                    break
                sleep(min(1, remaining))
        except Exception as error:
            state['message'] = (
                f'Automatic result loading failed: {error}. Use Load lookup results to retry.'
            )
        store.save(pending, document)
    return document


class RawEntryStore:
    """NOMAD's own context reads/writes; no direct database mutations."""

    def __init__(self, context, mainfile):
        if not mainfile.endswith('.archive.json'):
            raise ReviewError(
                'Metadata actions currently require a JSON archive entry.'
            )
        self.context, self.mainfile = context, mainfile

    def load(self):
        with self.context.update_entry(self.mainfile) as document:
            return copy.deepcopy(document)

    def save(self, expected, updated):
        path = Path(self.context.upload_files.raw_file_object(self.mainfile).os_path)
        # Stage a complete file on the same filesystem so a failed write cannot
        # leave the original archive truncated or partly replaced.
        with TemporaryDirectory(prefix='.cawpile-', dir=path.parent) as directory:
            staged = Path(directory) / 'entry.json'
            with staged.open(mode='w', encoding='utf-8') as stream:
                json.dump(updated, stream, ensure_ascii=False, allow_nan=False)
                stream.flush()
                os.fchmod(stream.fileno(), S_IMODE(path.stat().st_mode))
                os.fsync(stream.fileno())
            if fingerprint(self.load()) != fingerprint(expected):
                raise ReviewError(
                    'The raw entry changed during this operation. Reload before trying again.'
                )
            staged.replace(path)


class NomadActionGateway:
    def __init__(self, archive):
        self.user_id = archive.m_context.upload.main_author
        self.upload_id, self.entry_id = (
            archive.metadata.upload_id,
            archive.metadata.entry_id,
        )

    def start(self, request):
        from nomad.actions.manager import start_action

        return start_action(action_id=ACTION_ID, data=request)

    def poll(self, workflow_id):
        from nomad.actions.manager import (
            action_service,
            get_action_result,
            get_action_status,
        )

        record = action_service.repository.require_for_user(workflow_id, self.user_id)
        if (
            record.action_id != ACTION_ID
            or record.upload_id != self.upload_id
            or record.input_data.get('entry_id') != self.entry_id
        ):
            raise ReviewError('This action does not belong to this reading entry.')
        status = get_action_status(workflow_id, self.user_id).name
        report = (
            get_action_result(workflow_id, self.user_id)
            if status == 'COMPLETED'
            else None
        )
        return status, report


def normalize_lookup(section, archive, logger):
    if not any(getattr(section, name, False) for name in COMMANDS):
        return
    from nomad.datamodel.context import ServerContext

    try:
        if not isinstance(archive.m_context, ServerContext):
            raise ReviewError('Save this entry in NOMAD to run a metadata action.')
        document = run_command(
            RawEntryStore(archive.m_context, archive.metadata.mainfile),
            NomadActionGateway(archive),
            wait_seconds=AUTO_LOAD_SECONDS,
        )
        replace_lookup_state(section, document['data']['metadata_lookup'])
        if 'book' in document['data']:
            from nomad_plugin_cawpile.schema_packages.schema_package import BookDetails

            archive.data.book = BookDetails.m_from_dict(document['data']['book'])
            archive.data.book.normalize(archive, logger)
        reading = document['data'].get('reading')
        if reading is not None and any(
            reading.get(field) != getattr(archive.data.reading, field, None)
            for field in (
                'pages_read',
                'page_count_origin',
                'selected_edition_pages',
                'catalogue_pages_cleared',
                'series_or_standalone',
            )
        ):
            from nomad_plugin_cawpile.schema_packages.schema_package import (
                ReadingDetails,
            )

            # The Reading subsection was parsed before the selection transaction
            # wrote new pages. Index the same values the raw entry now holds.
            archive.data.reading = ReadingDetails.m_from_dict(reading)
            archive.data.reading.normalize(archive, logger)
    except Exception as error:
        section.message = f'Metadata operation failed: {error}'
        logger.warning('Book metadata action failed.', error=str(error))
    finally:
        for name in COMMANDS:
            setattr(section, name, False)


def replace_lookup_state(section, state):
    # NOMAD's update method appends repeated subsections even for an empty list.
    for name in ('candidates', 'book_candidates', 'edition_candidates', 'changes'):
        definition = section.m_def.all_sub_sections[name]
        for index in reversed(range(len(getattr(section, name)))):
            section.m_remove_sub_section(definition, index)
    section.m_update_from_dict(state, force_none=True)
