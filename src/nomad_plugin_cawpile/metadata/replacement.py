"""Stage and apply catalogue changes to fields still managed by lookup."""

import copy
from datetime import UTC, datetime

from nomad_plugin_cawpile.metadata.enrichment import (
    FIELD_LABELS,
    ReviewError,
    book_fingerprint,
    build_preview,
)
from nomad_plugin_cawpile.metadata.models import fingerprint

EDITION_FIELDS = frozenset(
    {
        'publisher',
        'isbn',
        'edition_publication_year',
        'edition_language',
        'translator',
        'catalog_page_count',
    }
)


def catalogue_fields(book, recorded):
    """Only values explicitly filled by this workflow can be cleared or replaced."""
    return {
        field: digest
        for field, digest in (recorded or {}).items()
        if field in FIELD_LABELS
        and field in book
        and fingerprint(book[field]) == digest
    }


def _work_identity(candidate):
    work_ids = candidate['metadata'].get('work_ids', [])
    if len(work_ids) == 1:
        return {'provider': candidate['provider'], 'record_id': work_ids[0]}
    return None


def replacement_plan(document, entry_id):
    data = document['data']
    state, book = data['metadata_lookup'], data.get('book', {})
    report = state['result']
    preview = build_preview({}, report)
    candidate = report['candidates'][0]
    owned = catalogue_fields(book, state.get('catalogue_fields'))
    work = _work_identity(candidate)
    same_work = work is not None and work == state.get('catalogue_work')
    proposed = {change['field']: change for change in preview['changes']}
    values, retained, clears, replaces = {}, [], [], []
    for field in FIELD_LABELS:
        current = book.get(field)
        suggestion = proposed.get(field)
        if suggestion and current == suggestion['proposed_value']:
            continue
        if current not in (None, '', []) and field not in owned:
            if suggestion or (not same_work or field in EDITION_FIELDS):
                retained.append(
                    {
                        'label': FIELD_LABELS[field],
                        'catalogue_value': suggestion['proposed_display']
                        if suggestion
                        else None,
                    }
                )
            continue
        if suggestion:
            values[field] = suggestion['proposed_value']
            if field in owned:
                replaces.append(FIELD_LABELS[field])
        elif field in owned and (field in EDITION_FIELDS or not same_work):
            values[field] = None
            clears.append(FIELD_LABELS[field])
    return {
        'token': fingerprint(
            {
                'entry': entry_id,
                'receipt': state.get('fill_receipt') or state['workflow_id'],
                'workflow': state['workflow_id'],
                'request': state.get('request_fingerprint'),
                'book': book_fingerprint(book),
                'result': preview['report_fingerprint'],
                'ownership': owned,
                'work': state.get('catalogue_work'),
            }
        ),
        'title': next(
            (
                change['proposed_display']
                for change in preview['changes']
                if change['field'] == 'title'
            ),
            candidate['metadata']['title'],
        ),
        'scope': candidate['scope'],
        'edition': ', '.join(
            filter(
                None,
                (
                    preview_text(proposed, 'publisher'),
                    preview_text(proposed, 'edition_publication_year'),
                    preview_text(proposed, 'isbn'),
                ),
            )
        ),
        'clears': clears,
        'replaces': replaces,
        'retained': retained,
        'values': values,
        'work': work,
    }


def preview_text(proposed, field):
    return proposed.get(field, {}).get('proposed_display')


def apply_replacement(document, plan):
    data = document['data']
    state, book = data['metadata_lookup'], data.get('book', {})
    report = state['result']
    preview = build_preview({}, report)
    if not isinstance(state.get('history', []), list):
        raise ReviewError('The saved catalogue history is invalid.')
    candidate = report['candidates'][0]
    sources = copy.deepcopy(state.get('accepted_sources') or {})
    for source in report['sources']:
        sources.setdefault(source['sha256'], copy.deepcopy(source))
    source_fields = {change['field']: change['source'] for change in preview['changes']}
    clearing_source = {
        'provider': candidate['provider'],
        'record_id': candidate['record_id'],
        'scope': candidate['scope'],
        'records': [
            {key: source[key] for key in ('sha256', 'url', 'retrieved_at')}
            for source in report['sources']
        ],
    }
    owned = catalogue_fields(book, state.get('catalogue_fields'))
    updated = copy.deepcopy(book)
    timestamp = datetime.now(UTC).isoformat()
    history = list(state.get('history', []))
    for field, value in plan['values'].items():
        if value is None:
            updated.pop(field, None)
            owned.pop(field, None)
        else:
            updated[field] = copy.deepcopy(value)
            owned[field] = fingerprint(value)
        history.append(
            {
                'field': field,
                'label': FIELD_LABELS[field],
                'accepted_at': timestamp,
                'previous_value': copy.deepcopy(book.get(field)),
                'accepted_value': copy.deepcopy(value),
                'source': source_fields.get(field, clearing_source),
                'report_fingerprint': preview['report_fingerprint'],
            }
        )
    data['book'] = updated
    state.update(
        history=history,
        accepted_sources=sources,
        catalogue_fields=owned,
        catalogue_work=plan['work'],
        replacement=None,
        retained_metadata=plan['retained'],
        filled_receipt=state.get('fill_receipt') or state['workflow_id'],
        filled_workflow_id=state['workflow_id'],
        message='Book metadata loaded. You can edit the fields in Book.',
    )
