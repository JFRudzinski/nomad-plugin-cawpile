"""Pure review/apply operations shared by ELNs and future submission dashboards."""

import copy
import json
from datetime import UTC, datetime

from nomad_plugin_cawpile.metadata.models import fingerprint

FIELD_LABELS = {
    'title': 'Title',
    'work_title': 'Catalogue work title',
    'english_title': 'English title',
    'authors': 'Authors',
    'publisher': 'Publisher',
    'isbn': 'ISBN',
    'publication_year': 'Original publication year',
    'edition_publication_year': 'Publication year of selected edition',
    'first_publication_year': 'First publication year of work',
    'edition_language': 'Edition language (ISO code)',
    'catalog_page_count': 'Catalog page count',
    'translator': 'Translator',
    'original_language': 'Original language (ISO code)',
}
DERIVED_FIELDS = {
    'author_display',
    'publication_year_term',
    'catalogue_notice',
    'classification_notice',
    'genre_suggestions',
    'subgenre_suggestions',
    'series_suggestions',
}


class ReviewError(ValueError):
    pass


def book_fingerprint(book: dict) -> str:
    return fingerprint(
        {
            k: v
            for k, v in book.items()
            if k not in DERIVED_FIELDS and not k.startswith('m_')
        }
    )


def display(value):
    if value in (None, '', []):
        return '(empty)'
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(
        isinstance(v, dict) and 'name' in v for v in value
    ):
        return '; '.join(v['name'] for v in value)
    return json.dumps(value, ensure_ascii=False)


def _validate_report(report):
    if not isinstance(report, dict):
        raise ReviewError('Resolve one selected candidate before reviewing changes.')
    if report.get('operation') != 'resolve' or len(report.get('candidates', [])) != 1:
        raise ReviewError('Resolve one selected candidate before reviewing changes.')
    if report.get('status') != 'candidates':
        raise ReviewError('The selected book did not return usable metadata.')
    for source in report.get('sources', []):
        if source.get('sha256') != fingerprint(source.get('data')):
            raise ReviewError(
                'The saved source snapshot changed. Resolve the candidate again.'
            )
    if not report.get('sources'):
        raise ReviewError('The selected candidate has no saved source snapshot.')
    return report['candidates'][0]


def _origins(field, candidate, sources):
    record_id = candidate['record_id']
    metadata = candidate['metadata']
    if field == 'authors':
        credit_id = metadata.get('author_credit_record_id')
        keys = {credit_id} if credit_id else set(metadata.get('author_ids', []))
        selected = [s for s in sources if s['data'].get('key') in keys]
        pointer = '/contributors' if credit_id else '/name'
    elif field in ('first_publication_year', 'publication_year', 'work_title'):
        keys = set(metadata.get('work_ids', []))
        selected = [s for s in sources if s['data'].get('key') in keys]
        if field != 'work_title' and metadata.get(
            'first_publication_year_source_sha256'
        ):
            selected = []
        pointer = '/title' if field == 'work_title' else '/first_publish_date'
        if not selected and field != 'work_title':
            for source in sources:
                for index, doc in enumerate(source['data'].get('docs', [])):
                    if doc.get('key') in keys and doc.get(
                        'first_publish_year'
                    ) == metadata.get('first_publication_year'):
                        selected = [source]
                        pointer = f'/docs/{index}/first_publish_year'
                        break
                if selected:
                    break
    elif field == 'original_language':
        selected = [
            s
            for s in sources
            if s['data'].get('key') in metadata.get('work_ids', [])
            and s['data'].get('original_languages')
        ]
        pointer = '/original_languages'
        if not selected:
            selected = [
                s
                for s in sources
                if s['data'].get('key') == record_id
                and s['data'].get('translated_from')
            ]
            pointer = '/translated_from'
    else:
        source_id = (
            metadata.get('english_title_edition_id')
            if (
                field == 'english_title'
                or (
                    field == 'title'
                    and candidate['scope'] == 'work'
                    and metadata.get('english_title')
                )
            )
            else record_id
        )
        selected = [s for s in sources if s['data'].get('key') == source_id]
        pointer = {
            'title': '/title',
            'english_title': '/title',
            'publisher': '/publishers',
            'isbn': '/isbn_13 or /isbn_10',
            'edition_publication_year': '/publish_date',
            'catalog_page_count': '/number_of_pages',
            'edition_language': '/languages',
            'translator': '/contributors',
        }[field]
    if not selected:
        raise ReviewError(f'The proposed {field} has no matching source record.')
    return {
        'provider': candidate['provider'],
        'record_id': record_id,
        'scope': candidate['scope'],
        'records': [
            {
                'url': s['url'],
                'sha256': s['sha256'],
                'retrieved_at': s['retrieved_at'],
                'pointer': pointer,
            }
            for s in selected
        ],
    }


def retain_work_evidence(report, book_report):
    """Use a saved, matching work search for its first year if the work JSON lacks it."""
    report = copy.deepcopy(report)
    report['sources'] = list(report.get('sources', []))
    if report.get('operation') != 'resolve' or not book_report:
        return report
    for candidate in report.get('candidates', []):
        metadata = candidate['metadata']
        if metadata.get('first_publication_year') is not None:
            continue
        keys = set(metadata.get('work_ids', []))
        matches = [
            (s, doc)
            for s in book_report.get('sources', [])
            if s.get('sha256') == fingerprint(s.get('data'))
            for doc in s['data'].get('docs', [])
            if doc.get('key') in keys
            and type(doc.get('first_publish_year')) is int
            and doc['first_publish_year'] > 0
        ]
        years = {doc['first_publish_year'] for _, doc in matches}
        if len(years) == 1:
            metadata['first_publication_year'] = years.pop()
            metadata['first_publication_year_source_sha256'] = matches[0][0]['sha256']
            known = {s['sha256'] for s in report.get('sources', [])}
            for source, _ in matches:
                if source['sha256'] not in known:
                    report.setdefault('sources', []).append(copy.deepcopy(source))
                    known.add(source['sha256'])
    return report


def build_preview(book: dict, report: dict) -> dict:
    candidate = _validate_report(report)
    metadata = candidate['metadata']
    values = {
        'title': (
            metadata.get('english_title') if candidate['scope'] == 'work' else None
        )
        or metadata.get('title'),
        'work_title': metadata.get('work_title'),
        'english_title': metadata.get('english_title'),
    }
    warnings = candidate.get('warnings', [])
    if metadata.get('authors') and not any(
        w in warnings
        for w in (
            'author_fetch_limit_reached',
            'author_not_resolved',
            'linked_author_not_found',
            'author_name_missing',
        )
    ):
        values['authors'] = [{'name': name} for name in metadata['authors']]
    if metadata.get('first_publication_year') is not None:
        values['publication_year'] = metadata['first_publication_year']
    if len(metadata.get('original_languages', [])) == 1:
        values['original_language'] = metadata['original_languages'][0]
    if candidate['scope'] == 'edition':
        if metadata.get('publishers'):
            values['publisher'] = '; '.join(metadata['publishers'])
        if len(metadata.get('isbns', [])) == 1:
            values['isbn'] = metadata['isbns'][0]
        if len(metadata.get('edition_languages', [])) == 1:
            values['edition_language'] = metadata['edition_languages'][0]
        if metadata.get('translators'):
            values['translator'] = '; '.join(metadata['translators'])
        for field, key in (
            ('edition_publication_year', 'edition_publication_year'),
            ('catalog_page_count', 'catalog_page_count'),
        ):
            if metadata.get(key) is not None:
                values[field] = metadata[key]
    changes = []
    for field, proposed in values.items():
        current = copy.deepcopy(book.get(field))
        if proposed is None or current == proposed:
            continue
        changes.append(
            {
                'field': field,
                'label': FIELD_LABELS[field],
                'current_value': current,
                'proposed_value': copy.deepcopy(proposed),
                'current_display': display(current),
                'proposed_display': display(proposed),
                'accept': current in (None, '', [])
                and not (field == 'authors' and 'author_roles_unverified' in warnings),
                'source': _origins(field, candidate, report['sources']),
            }
        )
    return {
        'book_fingerprint': book_fingerprint(book),
        # NOMAD's GUI annotates scalar JSON quantities with a root m_def on save.
        # Keep provider snapshots, including any nested m_def, in the checksum.
        'report_fingerprint': fingerprint(
            {key: value for key, value in report.items() if key != 'm_def'}
        ),
        'changes': changes,
    }


def apply_preview(
    book: dict, report: dict, preview: dict, *, now=None
) -> tuple[dict, list[dict]]:
    if preview.get('book_fingerprint') != book_fingerprint(book):
        raise ReviewError(
            'Book metadata changed since this preview. Refresh the preview before applying.'
        )
    expected = build_preview(book, report)
    if preview.get('report_fingerprint') != expected['report_fingerprint']:
        raise ReviewError(
            'The selected source changed. Refresh the preview before applying.'
        )
    supplied = preview.get('changes', [])
    if len({c.get('field') for c in supplied}) != len(supplied):
        raise ReviewError('Duplicate fields in the preview.')
    expected_by_field = {c['field']: c for c in expected['changes']}
    updated, history = copy.deepcopy(book), []
    accepted_at = (now or datetime.now(UTC)).isoformat()
    for change in supplied:
        original = expected_by_field.get(change.get('field'))
        if original is None or {k: v for k, v in change.items() if k != 'accept'} != {
            k: v for k, v in original.items() if k != 'accept'
        }:
            raise ReviewError(
                'A proposed value changed. Refresh the preview before applying.'
            )
        if change.get('accept') is not True:
            continue
        field = change['field']
        updated[field] = copy.deepcopy(change['proposed_value'])
        history.append(
            {
                'field': field,
                'label': FIELD_LABELS[field],
                'accepted_at': accepted_at,
                'previous_value': copy.deepcopy(change['current_value']),
                'accepted_value': copy.deepcopy(change['proposed_value']),
                'source': copy.deepcopy(change['source']),
                'report_fingerprint': preview['report_fingerprint'],
            }
        )
    return updated, history
