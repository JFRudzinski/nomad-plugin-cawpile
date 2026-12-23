import copy
from datetime import UTC, datetime

import pytest
from nomad.datamodel import EntryArchive
from nomad.utils import get_logger

from nomad_plugin_cawpile.metadata.classification import (
    MAX_SERIES,
    apply_classification,
    classification_options,
)
from nomad_plugin_cawpile.metadata.enrichment import ReviewError
from nomad_plugin_cawpile.metadata.models import fingerprint
from nomad_plugin_cawpile.metadata.openlibrary import OpenLibraryProvider
from nomad_plugin_cawpile.schema_packages.schema_package import BookReading


def series(key, name):
    return {'links': {'self': key}, 'type': {'key': key}, 'name': name}


def membership(key, position):
    return {'series': {'key': key}, 'position': position}


def classification_state(
    *items, work='/works/OL1W', edition='/books/OL1M', receipt='selection'
):
    sources = {}
    for path, data in items:
        digest = fingerprint(data)
        sources[digest] = {
            'sha256': digest,
            'data': data,
            'url': f'https://openlibrary.org{path}.json',
            'retrieved_at': datetime(2026, 12, 23, tzinfo=UTC).isoformat(),
        }
    return {
        'accepted_sources': sources,
        'classification_context': {
            'work': work,
            'edition': edition,
            'sources': list(sources),
            'receipt': receipt,
        },
    }


@pytest.fixture
def classified():
    work = {
        'key': '/works/OL1W',
        'title': 'A shared title',
        'subjects': [
            'Fiction',
            'Korea, fiction',
            'Ficción histórica',
            'Literary Fiction',
            'Fiction, psychological',
        ],
        'series': [
            membership('/series/OL1L', '0.5'),
            membership('/series/OL2L', '1–3'),
        ],
    }
    edition = {
        'key': '/books/OL1M',
        'subjects': ['Fiction / Literary'],
        'series': ['Famous publisher collection'],
    }
    return classification_state(
        (work['key'], work),
        (edition['key'], edition),
        ('/series/OL1L', series('/series/OL1L', 'First series')),
        ('/series/OL2L', series('/series/OL2L', 'Second series')),
    )


def test_classification_uses_both_sources_and_offers_explicit_series_choices(
    classified,
):
    proposals = classification_options(classified)
    assert [row['name'] for row in proposals['main_genre']] == [
        'Literary fiction',
        'Historical fiction',
    ]
    literary = proposals['main_genre'][0]
    assert {r['label'] for r in literary['records']} == {
        'Work: Literary Fiction',
        'Edition: Fiction / Literary',
    }
    assert proposals['subgenre'][0]['name'] == 'Psychological fiction'
    assert [(row['value'], row['position']) for row in proposals['series_name']] == [
        ('First series', '0.5'),
        ('Second series', '1–3'),
    ]
    assert all(
        r['pointer'].startswith('/series/') or r['pointer'] == '/name'
        for r in proposals['series_name'][1]['records']
    )


def test_missing_membership_and_unverified_edition_series_never_propose_series(
    classified,
):
    classified['classification_context']['work'] = None
    assert classification_options(classified)['series_name'] == []
    edition = next(
        s
        for s in classified['accepted_sources'].values()
        if s['data'].get('key') == '/books/OL1M'
    )
    edition['data']['subjects'] = ['Fantasy']
    assert classification_options(classified)['main_genre'] == []


def test_apply_validates_receipt_and_keeps_manual_values(classified):
    proposals = classification_options(classified)
    document = {
        'data': {
            'metadata_lookup': classified,
            'book': {'main_genre': 'My genre'},
            'reading': {'series_or_standalone': 'Standalone'},
        }
    }
    classified['classification_choice'] = proposals['main_genre'][0]['suggestion_id']
    with pytest.raises(ReviewError, match='saved Main genre'):
        apply_classification(document)
    classified['classification_choice'] = proposals['series_name'][0]['suggestion_id']
    with pytest.raises(ReviewError, match='Series or standalone'):
        apply_classification(document)
    assert document['data']['book'] == {'main_genre': 'My genre'}

    del document['data']['reading']['series_or_standalone']
    classified['classification_context']['receipt'] = 'another selection'
    classified['classification_choice'] = proposals['series_name'][0]['suggestion_id']
    with pytest.raises(ReviewError, match='no longer available'):
        apply_classification(document)
    classified['classification_choice'] = classification_options(classified)[
        'series_name'
    ][1]['suggestion_id']
    apply_classification(document)
    assert document['data']['book'] == {
        'main_genre': 'My genre',
        'series_name': 'Second series',
        'series_position': '1–3',
    }
    assert document['data']['reading']['series_or_standalone'] == 'Series'
    assert {item['source']['record_id'] for item in classified['history']} == {
        '/series/OL2L'
    }


def test_suggestions_render_as_named_book_subsections_without_write(classified):
    archive = EntryArchive(
        data=BookReading.m_from_dict({'book': {}, 'metadata_lookup': classified})
    )
    before = copy.deepcopy(classified)
    archive.data.normalize(archive, get_logger(__name__))
    assert archive.data.book.genre_suggestions[0].name == 'Literary fiction'
    assert archive.data.book.series_suggestions[0].name == 'First series · 0.5'
    assert archive.data.book.main_genre is None
    assert archive.data.book.series_name is None
    assert classified == before


def test_provider_bounds_and_verifies_optional_series_requests(client_factory, work):
    keys = [f'/series/OL{index}L' for index in range(MAX_SERIES + 2)]
    work['series'] = [membership(key, index) for index, key in enumerate(keys)]
    client, transport, _ = client_factory(
        [
            work,
            {'key': '/authors/OL1A', 'name': 'Right Author'},
            series('/series/OL123L', 'An unrelated series'),
            *(
                series(key, f'Series {index}')
                for index, key in enumerate(keys[1:MAX_SERIES], 1)
            ),
        ]
    )
    resolved = OpenLibraryProvider(client).resolve(work['key'])
    assert len(transport.calls) == MAX_SERIES + 2
    assert len(resolved.sources) == MAX_SERIES + 1
    assert {'linked_series_unavailable', 'series_fetch_limit_reached'} <= set(
        resolved.candidates[0].warnings
    )


def test_isbn_discovery_does_not_fetch_optional_series_names(
    client_factory, edition, work
):
    from nomad_plugin_cawpile.metadata.models import LookupQuery

    work['series'] = [membership('/series/OL1L', 1)]
    client, transport, _ = client_factory(
        [edition, work, {'key': '/authors/OL1A', 'name': 'Right Author'}]
    )
    discovered = OpenLibraryProvider(client).search(LookupQuery(isbn='9780140328721'))
    assert discovered.candidates[0].metadata.title == work['title']
    assert not any('/series/' in url for url, *_ in transport.calls)
