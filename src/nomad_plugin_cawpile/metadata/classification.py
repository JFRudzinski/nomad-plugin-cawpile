"""Suggest classifications from the saved evidence for an Open Library selection."""

import re
from datetime import UTC, datetime

from nomad_plugin_cawpile.metadata.enrichment import ReviewError
from nomad_plugin_cawpile.metadata.models import fingerprint, normalized_title

MAX_SERIES = 4
SERIES_ID = re.compile(r'/series/OL[0-9]+L')

# Match specific labels from the existing CAWPILE vocabulary. Generic fiction,
# geographic tags, audiences and standalone topics are not genre evidence.
GENRES = {
    'Literary fiction': ('fiction literary',),
    'Historical fiction': (
        'fiction historical',
        'ficción histórica',
        'roman historique',
    ),
    'Fantasy': ('fantasy fiction', 'fiction fantasy general', 'fiction fantasy'),
    'Science fiction': ('fiction science fiction', 'ciencia ficción'),
    'Horror': ('horror fiction', 'fiction horror', 'fiction horror general'),
    'Dystopia': ('dystopian fiction', 'fiction dystopian', 'dystopian'),
    'Thriller': (
        'thrillers',
        'thriller fiction',
        'fiction thrillers',
        'fiction thrillers general',
    ),
    'Mystery': (
        'mystery fiction',
        'detective and mystery stories',
        'fiction mystery detective general',
    ),
    'Romance': ('romance fiction', 'romance novels', 'fiction romance general'),
    'Magical realism': ('magic realism', 'fiction magical realism', 'realismo mágico'),
    'Dark Academia': ('dark academia fiction',),
    'Short story': ('short stories', 'fiction short stories single author'),
    'Memoir': (
        'memoirs',
        'personal memoirs',
        'biography autobiography personal memoirs',
    ),
    'Biography': ('biographies',),
    'Contemporary': ('contemporary fiction',),
    'Classic': ('classic fiction', 'fiction classics'),
    'Non-fiction': ('nonfiction',),
}
SUBGENRES = {
    'Psychological fiction': ('fiction psychological',),
    'Psychological thriller': ('fiction thrillers psychological',),
    'Family saga': ('family sagas', 'fiction family life sagas'),
    'Coming-of-age': (
        'coming of age fiction',
        'bildungsromans',
        'fiction coming of age',
    ),
    'Gothic horror': ('fiction gothic horror',),
    'Social satire': ('fiction satire social',),
    'Post-apocalyptic': (
        'post-apocalyptic fiction',
        'fiction science fiction apocalyptic post apocalyptic',
    ),
    'Climate fiction': ('fiction climate fiction',),
}
AMBIGUOUS_SUBJECT_LABELS = {'contemporary', 'mystery'}
CLASSIFICATION_LABELS = {
    'main_genre': 'Main genre',
    'subgenre': 'Notable subgenre',
    'series_name': 'Series name',
    'series_position': 'Position in series',
    'series_or_standalone': 'Series or standalone',
}


def series_links(work):
    links = work.get('series')
    if not isinstance(links, list):
        return []
    result = []
    for index, link in enumerate(links):
        ref = link.get('series') if isinstance(link, dict) else None
        key = ref.get('key') if isinstance(ref, dict) else None
        if not isinstance(key, str) or not SERIES_ID.fullmatch(key):
            continue
        position = link.get('position')
        position = str(position).strip() if type(position) in (str, int, float) else ''
        result.append((key, position or None, f'/series/{index}'))
    return result


def series_name(record, key):
    links = record.get('links')
    name = record.get('name')
    if isinstance(links, dict) and links.get('self') == key and isinstance(name, str):
        return name.strip() or None
    return None


def _record(source, pointer, label):
    return {
        **{field: source[field] for field in ('url', 'sha256', 'retrieved_at')},
        'record_id': source['data'].get('key'),
        'pointer': pointer,
        'label': label,
    }


def _subject_options(sources, vocabulary, limit):
    evidence = {}
    for source, scope in sources:
        for field in ('genres', 'subjects'):
            labels = source['data'].get(field)
            if not isinstance(labels, list):
                continue
            for index, label in enumerate(labels):
                if isinstance(label, str):
                    evidence.setdefault(normalized_title(label), []).append(
                        _record(source, f'/{field}/{index}', f'{scope}: {label}')
                    )
    options = []
    for name, aliases in vocabulary.items():
        records = [
            item
            for key in dict.fromkeys(map(normalized_title, (name, *aliases)))
            if key not in AMBIGUOUS_SUBJECT_LABELS
            for item in evidence.get(key, [])
        ]
        if records:
            # Keep the first evidence pointer for each displayed label.
            by_label = {}
            for record in records:
                by_label.setdefault(record['label'], record)
            options.append(
                {
                    'value': name,
                    'name': name,
                    'records': list(by_label.values()),
                }
            )
    return options[:limit]


def _series_options(work_source, sources):
    options = []
    links = series_links(work_source['data'])
    keys = list(dict.fromkeys(key for key, _, _ in links))
    for key in keys[:MAX_SERIES]:
        source = next((s for s in sources if series_name(s['data'], key)), None)
        if source is None:
            continue
        title = series_name(source['data'], key)
        matching = [(position, ptr) for link, position, ptr in links if link == key]
        positions = {position for position, _ in matching if position is not None}
        position = next(iter(positions)) if len(positions) == 1 else None
        options.append(
            {
                'value': title,
                'name': f'{title} · {position}' if position else title,
                'position': position,
                'record_id': key,
                'records': [
                    _record(work_source, ptr, 'Explicit work membership')
                    for _, ptr in matching
                ]
                + [_record(source, '/name', f'Open Library series {key}')],
            }
        )
    return options


def classification_options(state):
    """Use the last applied selection, even if a new search is in progress."""
    context = state.get('classification_context') or {}
    if not context:
        return {}
    saved = state.get('accepted_sources') or {}
    sources = [
        saved[digest]
        for digest in context['sources']
        if digest in saved and digest == fingerprint(saved[digest]['data'])
    ]
    work = next(
        (
            s
            for s in sources
            if context.get('work') and s['data'].get('key') == context['work']
        ),
        None,
    )
    edition = next(
        (
            s
            for s in sources
            if context.get('edition') and s['data'].get('key') == context['edition']
        ),
        None,
    )
    subject_sources = [
        (source, scope)
        for source, scope in ((work, 'Work'), (edition, 'Edition'))
        if source
    ]
    grouped = {
        'main_genre': _subject_options(subject_sources, GENRES, 4),
        'subgenre': _subject_options(subject_sources, SUBGENRES, 3),
        'series_name': _series_options(work, sources) if work else [],
    }
    for field, options in grouped.items():
        for option in options:
            option['suggestion_id'] = fingerprint((context['receipt'], field, option))
            option['evidence'] = ' · '.join(item['label'] for item in option['records'])
    return grouped


def apply_classification(document):
    data = document['data']
    state = data['metadata_lookup']
    selection = state.pop('classification_choice', None)
    for field, options in classification_options(state).items():
        chosen = next(
            (option for option in options if option['suggestion_id'] == selection), None
        )
        if chosen:
            break
    else:
        raise ReviewError(
            'This suggestion is no longer available. Reload Book to choose a current suggestion.'
        )

    book = data.get('book') or {}
    reading = data.get('reading') or {}
    updates = [(book, field, chosen['value'])]
    if field == 'series_name':
        updates.append((reading, 'series_or_standalone', 'Series'))
        if chosen['position']:
            updates.append((book, 'series_position', chosen['position']))
    conflicts = [
        CLASSIFICATION_LABELS[name]
        for section, name, value in updates
        if section.get(name)
        and (
            section[name] != value
            if name == 'series_position'
            else normalized_title(section[name]) != normalized_title(value)
        )
    ]
    if conflicts:
        raise ReviewError(
            f'Your saved {", ".join(conflicts)} was kept. Edit it in Book or Reading to change it.'
        )

    timestamp = datetime.now(UTC).isoformat()
    history = state.setdefault('history', [])
    if not isinstance(history, list):
        raise ReviewError('The saved catalogue history is invalid.')
    data['book'] = book
    if field == 'series_name':
        data['reading'] = reading
    for section, name, value in updates:
        if section.get(name):
            continue
        section[name] = value
        history.append(
            {
                'field': f'reading.{name}' if name == 'series_or_standalone' else name,
                'label': CLASSIFICATION_LABELS[name],
                'accepted_at': timestamp,
                'previous_value': None,
                'accepted_value': value,
                'source': {
                    'provider': 'openlibrary',
                    'record_id': chosen.get('record_id')
                    or chosen['records'][0]['record_id'],
                    'scope': 'series' if field == 'series_name' else 'subject',
                    'records': chosen['records'],
                },
            }
        )
    state['classification_message'] = (
        f'Applied {chosen["name"]}. You can edit the saved fields directly.'
    )
