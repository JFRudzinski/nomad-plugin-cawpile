# ruff: noqa: PLR2004 -- Explicit fixture values and request counts are test expectations.
import copy
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from nomad_plugin_cawpile.metadata import (
    BookLookupService,
    LookupQuery,
    OpenLibraryProvider,
)
from nomad_plugin_cawpile.metadata.http import HttpResponse, ProviderError
from nomad_plugin_cawpile.metadata.isbn import canonical_isbn
from nomad_plugin_cawpile.metadata.models import (
    BookMetadata,
    LookupResult,
    MetadataCandidate,
    fingerprint,
    normalized_title,
)
from nomad_plugin_cawpile.metadata.openlibrary import MAX_AUTHORS
from nomad_plugin_cawpile.metadata.service import assess_candidate, rank_candidates


@pytest.mark.parametrize(
    ('value', 'expected'),
    [
        ('0-14-032872-6', '9780140328721'),
        ('978 0 14 032872 1', '9780140328721'),
        ('000753227x', '9780007532278'),
        ('9791090636071', '9791090636071'),
    ],
)
def test_isbn_equivalence(value, expected):
    assert canonical_isbn(value) == expected


@pytest.mark.parametrize(
    'value',
    [
        '',
        '9780140328722',
        '0140328725',
        '01403287X6',
        '9770140328722',
        'ISBN:9780140328721',
        '９７８０１４０３２８７２１',
        None,
        9780140328721,
    ],
)
def test_invalid_isbn_never_queries(value):
    with pytest.raises(ValueError):
        canonical_isbn(value)


@pytest.mark.parametrize(
    'kwargs',
    [
        {},
        {'author': 'An author'},
        {'title': '  '},
        {'title': 1},
        {'title': 'Book', 'publication_year': True},
        {'title': 'Book', 'publication_year': 0},
        {'title': 'Book', 'isbn': 'invalid'},
    ],
)
def test_query_validation(kwargs):
    with pytest.raises(ValueError):
        LookupQuery(**kwargs)


def test_query_is_immutable_normalized_and_fingerprinted():
    query = LookupQuery(title='  A   shared title ', author=' ')
    assert query.title == 'A shared title'
    assert query.author is None
    assert query.fingerprint == LookupQuery(title='A shared title').fingerprint
    assert (
        query.fingerprint
        != LookupQuery(title='A shared title', author='Someone').fingerprint
    )
    with pytest.raises(AttributeError):
        query.title = 'Changed'


def test_title_alone_search_preserves_ambiguity_and_work_scope(client_factory):
    docs = [
        {
            'key': '/works/OL1W',
            'title': 'A shared title',
            'author_name': ['One Author'],
            'first_publish_year': 1954,
            'editions': {
                'docs': [
                    {
                        'key': '/books/OL1M',
                        'title': 'A shared title',
                        'language': ['eng'],
                    }
                ]
            },
            'isbn': ['9780140328721'],
            'number_of_pages': 96,
            'publisher': ['A publisher'],
        },
        {
            'key': '/works/OL2W',
            'title': 'A shared title',
            'author_name': ['Another Author'],
        },
    ]
    original = copy.deepcopy(docs)
    client, transport, _ = client_factory([{'docs': docs, 'numFound': 2}])
    result = BookLookupService(OpenLibraryProvider(client)).lookup(
        LookupQuery(title='A shared title')
    )
    assert len(result.candidates) == 2
    assert result.requires_selection
    assert 'title_only_search' in result.warnings
    assert all(
        c.scope == 'work' and 'edition_not_identified' in c.warnings
        for c in result.candidates
    )
    first = result.candidates[0].metadata
    assert first.suggested_edition_ids == ('/books/OL1M',)
    assert first.first_publication_year == 1954
    assert first.isbns == first.publishers == first.edition_languages == ()
    assert first.edition_publication_year is first.catalog_page_count is None
    assert len(transport.calls) == 1
    sent = parse_qs(urlsplit(transport.calls[0][0]).query)
    assert sent['q'] == ['title:"A shared title"']
    assert sent['limit'] == ['50']
    assert docs == original


def test_bad_existing_hints_do_not_filter_out_candidates(client_factory):
    docs = [
        {
            'key': '/works/OL1W',
            'title': 'A shared title',
            'author_name': ['Actual Author'],
        }
    ]
    client, transport, _ = client_factory([{'docs': docs, 'numFound': 1}])
    query = LookupQuery(
        title='A shared title',
        author='Possibly wrong author',
        publisher='Possibly wrong publisher',
        publication_year=1901,
        language='German',
        medium='Audiobook',
    )
    result = BookLookupService(OpenLibraryProvider(client)).lookup(query)
    assert len(result.candidates) == 1
    sent = parse_qs(urlsplit(transport.calls[0][0]).query)
    assert set(sent) == {'q', 'limit', 'fields'}
    assert sent['q'] == ['title:"A shared title"']
    evidence = {e.field: e.comparison for e in result.candidates[0].evidence}
    assert evidence['author'] == 'differs'
    assert evidence['publication_year'] == evidence['medium'] == 'unknown'


def test_rank_title_twins_duplicates_and_box_sets_without_guessing():
    def candidate(record_id, title, author):
        return MetadataCandidate(
            'openlibrary',
            record_id,
            '',
            'work',
            BookMetadata(title=title, authors=(author,)),
        )

    candidates = (
        candidate('/works/OL1W', 'A shared title / Another novel', 'Right Author'),
        candidate('/works/OL2W', 'A shared title', 'Other Author'),
        candidate('/works/OL3W', 'A shared title', 'Right Author'),
        candidate('/works/OL4W', 'A shared title', 'Right Author'),
    )
    result = rank_candidates(
        LookupQuery(title='A shared title', author='Right Author'),
        LookupResult('openlibrary', candidates, 4),
    )
    assert [c.record_id for c in result.candidates[:2]] == [
        '/works/OL3W',
        '/works/OL4W',
    ]
    assert all('possible_duplicate_work' in c.warnings for c in result.candidates[:2])
    assert 'possible_collection' in result.candidates[-1].warnings
    assert len(result.candidates) == len(candidates)
    assert result.requires_selection


def test_translated_title_can_match_search_edition_title_without_claiming_language(
    client_factory,
):
    doc = {
        'key': '/works/OL1W',
        'title': 'Le Petit Prince',
        'author_name': ['Antoine de Saint-Exupéry'],
        'editions': {
            'docs': [
                {'key': '/books/OL1M', 'title': 'Der kleine Prinz', 'language': ['ger']}
            ]
        },
    }
    client, _, _ = client_factory([{'docs': [doc], 'numFound': 1}])
    candidate = (
        BookLookupService(OpenLibraryProvider(client))
        .lookup(LookupQuery(title='Der kleine Prinz', language='German'))
        .candidates[0]
    )
    assert {e.field: e.comparison for e in candidate.evidence} == {
        'title': 'agrees',
        'language': 'unknown',
    }
    assert candidate.metadata.edition_languages == ()


def test_edition_language_and_medium_hints_distinguish_print_and_audio(
    edition, client_factory
):
    print_record = copy.deepcopy(edition)
    audio_record = copy.deepcopy(edition)
    audio_record.update(key='/books/OL2M', physical_format='Audio CD')
    client, _, _ = client_factory(
        [{'entries': [print_record, audio_record], 'size': 2}]
    )
    query = LookupQuery(title='A shared title', language='English', medium='Audiobook')
    result = BookLookupService(OpenLibraryProvider(client)).editions(
        '/works/OL1W', query=query
    )
    assert result.candidates[0].record_id == '/books/OL2M'
    signals = {e.field: e.comparison for e in result.candidates[1].evidence}
    assert signals['medium'] == 'differs'
    assert signals['language'] == 'agrees'
    assert result.candidates[0].metadata.catalog_page_count == 96
    assert 'hours_listened' not in result.to_dict()['candidates'][0]['metadata']
    assert 'original_language' not in result.to_dict()['candidates'][0]['metadata']


def test_resolve_keeps_work_year_separate_and_follows_bounded_author_links(
    edition, work, client_factory
):
    client, transport, _ = client_factory(
        [edition, work, {'key': '/authors/OL1A', 'name': 'Right Author'}]
    )
    result = OpenLibraryProvider(client).resolve('/books/OL1M')
    metadata = result.candidates[0].metadata
    assert metadata.edition_publication_year == 1988
    assert metadata.first_publication_year == 1954
    assert metadata.authors == ('Right Author',)
    assert metadata.isbns == ('9780140328721',)
    assert len(result.sources) == len(transport.calls) == 3
    assert all(source.sha256 == fingerprint(source.data) for source in result.sources)
    serialized = result.to_dict()
    serialized['sources'][0]['data']['title'] = 'Changed copy'
    assert result.sources[0].data['title'] == 'A shared title'


def test_edition_translators_are_separate_from_authors_and_require_an_explicit_role(
    edition, client_factory
):
    edition['contributors'] = [
        {'name': 'Deborah Smith', 'role': 'Translator'},
        {'name': 'Deborah Smith', 'role': 'translator'},
        {'name': 'An illustrator', 'role': 'Illustrator'},
        {'name': 'Unknown role'},
        None,
        'Translated by an ambiguous credit',
    ]
    client, _, _ = client_factory([{'entries': [edition], 'size': 1}])
    candidate = OpenLibraryProvider(client).editions('/works/OL1W').candidates[0]
    assert candidate.metadata.translators == ('Deborah Smith',)
    assert candidate.metadata.authors == ()


@pytest.mark.parametrize('mismatch', ['work', 'language', 'identifier', 'missing'])
def test_english_title_requires_a_verified_english_edition_of_the_selected_work(
    mismatch,
    edition,
    work,
    client_factory,
):
    work = {**work, 'title': '소년이 온다'}
    edition = {**edition, 'title': 'Human Acts'}
    if mismatch == 'work':
        edition['works'] = [{'key': '/works/OL999W'}]
    elif mismatch == 'language':
        edition['languages'] = [{'key': '/languages/kor'}]
    elif mismatch == 'identifier':
        edition['key'] = '/books/OL999M'
    else:
        edition = HttpResponse(404, {}, b'')
    client, _, _ = client_factory(
        [work, edition, {'key': '/authors/OL1A', 'name': 'Han Kang'}]
    )
    result = OpenLibraryProvider(client).resolve(
        '/works/OL1W', title_edition_id='/books/OL1M'
    )
    assert result.candidates[0].metadata.english_title is None
    assert result.candidates[0].metadata.work_title == '소년이 온다'
    assert any('english_title_edition_not_' in w for w in result.candidates[0].warnings)
    assert not any(
        source.data.get('key', '').startswith('/books/') for source in result.sources
    )


def test_isbn_lookup_requires_confirmation_and_reports_conflicting_hints(
    edition, work, client_factory
):
    client, _, _ = client_factory(
        [edition, work, {'key': '/authors/OL1A', 'name': 'Right Author'}]
    )
    query = LookupQuery(
        isbn='0140328726', title='Completely different title', author='Wrong Author'
    )
    result = BookLookupService(OpenLibraryProvider(client)).lookup(query)
    evidence = {e.field: e.comparison for e in result.candidates[0].evidence}
    assert evidence == {'isbn': 'agrees', 'title': 'differs', 'author': 'differs'}
    assert result.requires_selection


def test_inconsistent_isbn_response_is_never_confirmed(edition, client_factory):
    edition.update(works=[], isbn_10=[], isbn_13=['9780007532278', 'invalid'])
    client, _, _ = client_factory([edition])
    candidate = (
        BookLookupService(OpenLibraryProvider(client))
        .lookup(LookupQuery(isbn='0140328726'))
        .candidates[0]
    )
    assert 'isbn_not_confirmed' in candidate.warnings
    assert 'invalid_source_isbn' in candidate.warnings
    assert candidate.evidence[0].comparison == 'differs'


def test_author_roles_and_fetch_bound(work, client_factory):
    work['authors'] = [
        {'author': {'key': '/authors/OL999A'}, 'role': 'translator'},
        *[{'author': {'key': f'/authors/OL{i}A'}} for i in range(1, MAX_AUTHORS + 3)],
    ]
    replies = [
        work,
        *[
            {'key': f'/authors/OL{i}A', 'name': f'Author {i}'}
            for i in range(1, MAX_AUTHORS + 1)
        ],
    ]
    client, transport, _ = client_factory(replies)
    candidate = OpenLibraryProvider(client).resolve('/works/OL1W').candidates[0]
    assert len(candidate.metadata.authors) == MAX_AUTHORS
    assert 'non_author_credit_omitted' in candidate.warnings
    assert 'author_fetch_limit_reached' in candidate.warnings
    assert len(transport.calls) == MAX_AUTHORS + 1
    assert not any('OL999A' in call[0] for call in transport.calls)


def test_missing_author_and_ambiguous_dates_are_explicit(edition, client_factory):
    edition.update(
        works=[],
        publish_date='1988 / 1994',
        authors=[{'key': '/authors/OL1A'}],
        number_of_pages=True,
    )
    from nomad_plugin_cawpile.metadata.http import HttpResponse

    client, _, _ = client_factory([edition, HttpResponse(404, {}, b'')])
    candidate = OpenLibraryProvider(client).resolve('/books/OL1M').candidates[0]
    assert candidate.metadata.edition_publication_year is None
    assert candidate.metadata.catalog_page_count is None
    assert 'linked_author_not_found' in candidate.warnings
    assert 'author_not_resolved' in candidate.warnings


def test_malformed_and_repeated_records_are_flagged(client_factory):
    doc = {'key': '/works/OL1W', 'title': 'A shared title'}
    client, _, _ = client_factory(
        [{'docs': [doc, None, {'key': '//evil.invalid/work'}, doc], 'numFound': 100}]
    )
    result = OpenLibraryProvider(client).search(LookupQuery(title='A shared title'))
    assert len(result.candidates) == 1
    assert result.truncated
    assert set(result.warnings) == {
        'malformed_candidate_omitted',
        'duplicate_record_omitted',
        'exact_title_only',
        'title_search_window_limited',
    }


@pytest.mark.parametrize('response', [{}, {'docs': None}, {'error': 'bad query'}])
def test_invalid_search_shape_is_not_an_empty_match(response, client_factory):
    client, _, _ = client_factory([response])
    with pytest.raises(ProviderError, match='search result list'):
        OpenLibraryProvider(client).search(LookupQuery(title='Book'))


def test_no_matches_and_missing_records(client_factory):
    from nomad_plugin_cawpile.metadata.http import HttpResponse

    client, _, _ = client_factory(
        [
            {'docs': [], 'numFound': 0},
            HttpResponse(404, {}, b''),
        ]
    )
    provider = OpenLibraryProvider(client)
    assert (
        provider.search(LookupQuery(title='Uncatalogued book')).to_dict()['status']
        == 'no_matches'
    )
    assert provider.resolve('/works/OL999W').to_dict()['status'] == 'no_matches'


@pytest.mark.parametrize(
    'record_id',
    [
        'https://evil.invalid/book',
        '/books/OL1M.json',
        '/authors/OL1A',
        'OL1W',
        '../books/OL1M',
    ],
)
def test_selected_ids_are_validated_without_requests(record_id, client_factory):
    client, transport, _ = client_factory([])
    with pytest.raises(ValueError):
        OpenLibraryProvider(client).resolve(record_id)
    assert transport.calls == []


@pytest.mark.parametrize('limit', [0, -1, 26, True, 1.5])
def test_bounded_search_before_network(limit, client_factory):
    client, transport, _ = client_factory([])
    with pytest.raises(ValueError):
        BookLookupService(OpenLibraryProvider(client)).lookup(
            LookupQuery(title='Book'), limit=limit
        )
    assert transport.calls == []


def test_search_pool_has_its_own_request_bound(client_factory):
    client, transport, _ = client_factory([])
    with pytest.raises(ValueError):
        OpenLibraryProvider(client).search(LookupQuery(title='Book'), limit=51)
    assert transport.calls == []


def test_author_hint_ranks_the_retrieval_pool_before_the_display_cutoff(client_factory):
    docs = [
        {
            'key': f'/works/OL{i}W',
            'title': 'A shared title',
            'author_name': ['Other Author'],
        }
        for i in range(1, 21)
    ]
    docs.append(
        {'key': '/works/OL21W', 'title': 'A shared title', 'author_name': ['Han Kang']}
    )
    client, transport, _ = client_factory([{'docs': docs, 'numFound': 722}])
    result = BookLookupService(OpenLibraryProvider(client)).lookup(
        LookupQuery(title='A shared title', author='Han'), limit=10
    )
    assert len(result.candidates) == 10
    assert result.candidates[0].metadata.authors == ('Han Kang',)
    assert result.total is None and result.truncated
    assert 'title_search_window_limited' in result.warnings
    assert parse_qs(urlsplit(transport.calls[0][0]).query)['limit'] == ['50']


def test_empty_exact_title_search_does_not_fall_back_to_fuzzy_search(client_factory):
    client, transport, _ = client_factory([{'docs': [], 'numFound': 0}])
    result = BookLookupService(OpenLibraryProvider(client)).lookup(
        LookupQuery(title='A shared title', author='Incorrect hint')
    )
    assert not result.candidates and result.total == 0
    assert len(result.sources) == len(transport.calls) == 1
    assert 'exact_title_only' in result.warnings


@pytest.mark.parametrize(
    ('title', 'matches'),
    [
        ('Human Acts', True),
        ('HUMAN ACTS', True),
        ('Human—Acts', True),
        ('Human act', False),
        ('On Human Acts', False),
        ('Human Acts: A Novel', False),
        ('Canadian Human Rights Act', False),
        ('Summary of Human Acts', False),
    ],
)
def test_search_rejects_stemming_substrings_subtitles_and_derivatives(
    title, matches, client_factory
):
    client, _, _ = client_factory(
        [{'docs': [{'key': '/works/OL1W', 'title': title}], 'numFound': 1}]
    )
    result = BookLookupService(OpenLibraryProvider(client)).lookup(
        LookupQuery(title='Human Acts')
    )
    assert bool(result.candidates) is matches
    assert result.total == int(matches)


def test_title_query_quotes_catalogue_syntax_literally(client_factory):
    title = 'A "quoted" title: Han OR someone \\ else'
    client, transport, _ = client_factory(
        [{'docs': [{'key': '/works/OL1W', 'title': title}], 'numFound': 1}]
    )
    OpenLibraryProvider(client).search(LookupQuery(title=title))
    sent = parse_qs(urlsplit(transport.calls[0][0]).query)['q'][0]
    assert json.loads(sent.removeprefix('title:')) == title


@pytest.mark.parametrize('author', [None, 'Han'])
def test_human_acts_translated_work_is_in_the_shortlist(author, client_factory):
    fixture = json.loads(
        (Path(__file__).parents[1] / 'data/openlibrary/human_acts.json').read_text()
    )
    client, _, _ = client_factory([fixture['response']])
    result = BookLookupService(OpenLibraryProvider(client)).lookup(
        LookupQuery(title='Human Acts', author=author), limit=10
    )
    candidate = next(
        c for c in result.candidates if c.record_id == '/works/OL17764836W'
    )
    assert 'Han Kang' in candidate.metadata.authors
    assert 'Human Acts' in candidate.metadata.alternate_titles
    assert candidate.metadata.suggested_edition_ids == ('/books/OL26362025M',)
    assert candidate.scope == 'work' and not candidate.metadata.isbns
    assert result.candidates[0] == candidate


def test_editions_are_bounded_and_linked_to_selected_work(edition, client_factory):
    wrong = copy.deepcopy(edition)
    wrong.update(key='/books/OL2M', works=[{'key': '/works/OL2W'}])
    client, transport, _ = client_factory([{'entries': [edition, wrong], 'size': 100}])
    result = OpenLibraryProvider(client).editions('/works/OL1W', limit=2, offset=10)
    assert len(result.candidates) == 1
    assert result.truncated
    assert 'unlinked_edition_omitted' in result.warnings
    assert parse_qs(urlsplit(transport.calls[0][0]).query) == {
        'limit': ['2'],
        'offset': ['10'],
    }


def test_resolution_rejects_changed_record_identity(edition, client_factory):
    edition['key'] = '/books/OL2M'
    client, _, _ = client_factory([edition])
    with pytest.raises(ProviderError, match='returned record differ'):
        OpenLibraryProvider(client).resolve('/books/OL1M')


def test_work_year_is_not_used_as_edition_hint():
    candidate = MetadataCandidate(
        'openlibrary',
        '/works/OL1W',
        '',
        'work',
        BookMetadata('Été', first_publication_year=1954),
    )
    assessed = assess_candidate(
        LookupQuery(title='Ete', publication_year=1954), candidate
    )
    assert {e.field: e.comparison for e in assessed.evidence} == {
        'title': 'agrees',
        'publication_year': 'unknown',
    }
    assert candidate.evidence == ()
    assert json.dumps(LookupResult('openlibrary', (assessed,), 1).to_dict())


def test_frozen_public_responses_remain_reviewable(client_factory):
    fixture = json.loads(
        (Path(__file__).parents[1] / 'data/openlibrary/searches.json').read_text()
    )
    for sample in fixture['samples']:
        client, _, _ = client_factory([sample['response']])
        query = LookupQuery(**sample['query'])
        result = BookLookupService(OpenLibraryProvider(client)).lookup(query, limit=3)
        assert result.total is None or result.total <= sample['response']['numFound']
        assert result.requires_selection and result.mode == 'dry_run'
        assert all(candidate.scope == 'work' for candidate in result.candidates)
        assert all(
            normalized_title(query.title)
            in {
                normalized_title(title)
                for title in (c.metadata.title, *c.metadata.alternate_titles)
            }
            for c in result.candidates
        )
        if query.title == 'The Midnight Library' and query.author:
            assert result.candidates[0].metadata.title == query.title
            assert all(
                'possible_collection' in c.warnings for c in result.candidates[1:]
            )
        elif query.title == 'The Midnight Library':
            assert (
                result.candidates[0].metadata.authors
                != result.candidates[1].metadata.authors
            )
            assert not any(
                'possible_summary_or_study_guide' in c.warnings
                for c in result.candidates
            )


def test_no_isbn_or_edition_can_be_confirmed_from_a_work_response(work, client_factory):
    client, _, _ = client_factory([work])
    with pytest.raises(ProviderError, match='did not return an edition'):
        OpenLibraryProvider(client).search(LookupQuery(isbn='0140328726'))


def test_missing_linked_work_leaves_partial_edition_with_warning(
    edition, client_factory
):
    from nomad_plugin_cawpile.metadata.http import HttpResponse

    client, _, _ = client_factory([edition, HttpResponse(404, {}, b'')])
    result = OpenLibraryProvider(client).resolve('/books/OL1M')
    candidate = result.candidates[0]
    assert 'linked_work_not_found' in candidate.warnings
    assert candidate.metadata.edition_publication_year == 1988
    assert candidate.metadata.first_publication_year is None
    assert candidate.metadata.authors == ()


def test_hint_reranking_reuses_cache_and_changes_proposal_fingerprint(client_factory):
    docs = [
        {
            'key': '/works/OL1W',
            'title': 'A shared title',
            'author_name': ['One Author'],
        },
        {
            'key': '/works/OL2W',
            'title': 'A shared title',
            'author_name': ['Another Author'],
        },
    ]
    client, transport, _ = client_factory([{'docs': docs, 'numFound': 2}])
    service = BookLookupService(OpenLibraryProvider(client))
    first = service.lookup(LookupQuery(title='A shared title'))
    second = service.lookup(
        LookupQuery(title='A shared title', author='Another Author')
    )
    assert first.candidates[0].record_id == '/works/OL1W'
    assert second.candidates[0].record_id == '/works/OL2W'
    assert first.query.fingerprint != second.query.fingerprint
    assert len(transport.calls) == client.cache_hits == 1


def test_edition_and_work_author_disagreement_is_flagged(edition, work, client_factory):
    edition['authors'] = [{'key': '/authors/OL2A'}]
    client, _, _ = client_factory(
        [edition, work, {'key': '/authors/OL2A', 'name': 'Different credited author'}]
    )
    candidate = OpenLibraryProvider(client).resolve('/books/OL1M').candidates[0]
    assert 'edition_and_work_authors_differ' in candidate.warnings


@pytest.mark.parametrize(
    ('title', 'requested', 'flagged'),
    [
        ('Summary of A shared title', 'A shared title', True),
        ('Summary of A shared title', 'Summary of A shared title', False),
        ('A shared title workbook', 'A shared title', True),
    ],
)
def test_derivative_title_is_visible_and_flagged(title, requested, flagged):
    candidate = MetadataCandidate(
        'openlibrary', '/works/OL1W', '', 'work', BookMetadata(title)
    )
    candidate = assess_candidate(LookupQuery(title=requested), candidate)
    assert ('possible_summary_or_study_guide' in candidate.warnings) == flagged


def test_broader_search_is_explicit_bounded_and_ranks_complete_titles(client_factory):
    docs = [
        {'key': '/works/OL2W', 'title': 'Acts and other matters'},
        {
            'key': '/works/OL1W',
            'title': '소년이 온다',
            'editions': {
                'docs': [
                    {'key': '/books/OL1M', 'title': 'Human Acts', 'language': ['eng']}
                ]
            },
        },
    ]
    client, transport, _ = client_factory([{'docs': docs, 'numFound': 2}])
    result = BookLookupService(OpenLibraryProvider(client)).lookup(
        LookupQuery(title='Humna Acts'), broad=True
    )
    assert result.candidates[0].record_id == '/works/OL1W'
    assert 'broader_title_search' in result.warnings
    query = parse_qs(urlsplit(transport.calls[0][0]).query)['q'][0]
    assert '"Human Acts"' in query and '"Humna Acts"' in query
    assert len(transport.calls[0][0]) < 4000
    assert len(transport.calls) == 1


def test_editions_are_ranked_before_paging_and_preserve_every_record(
    edition, client_factory
):
    entries = [
        dict(edition, key=f'/books/OL{i}M', title='Another translation')
        for i in range(1, 14)
    ]
    entries[-1]['title'] = 'A shared title'
    source = {'entries': entries, 'size': 13}
    client, transport, _ = client_factory([source])
    service = BookLookupService(OpenLibraryProvider(client))
    query = LookupQuery(title='A shared title')
    first = service.editions('/works/OL1W', query=query)
    second = service.editions('/works/OL1W', query=query, offset=10)
    assert first.candidates[0].record_id == '/books/OL13M'
    assert len(first.candidates) == 10 and len(second.candidates) == 3
    assert len({c.record_id for c in (*first.candidates, *second.candidates)}) == 13
    assert len(transport.calls) == 1  # Cached, same globally ranked window.
    assert not second.truncated


def test_edition_named_roles_and_explicit_original_language(
    edition, work, client_factory
):
    edition.update(
        contributors=[
            {'role': 'Author', 'name': 'Right Author'},
            {'role': 'Translator', 'name': 'A Translator'},
            {'role': 'Editor', 'name': 'An Editor'},
        ],
        translated_from=[{'key': '/languages/kor'}],
    )
    work['authors'].append({'author': {'key': '/authors/OL2A'}})
    client, transport, _ = client_factory([edition, work])
    candidate = OpenLibraryProvider(client).resolve('/books/OL1M').candidates[0]
    assert candidate.metadata.authors == ('Right Author',)
    assert candidate.metadata.translators == ('A Translator',)
    assert candidate.metadata.original_languages == ('kor',)
    assert candidate.metadata.author_credit_record_id == '/books/OL1M'
    assert 'author_roles_unverified' not in candidate.warnings
    assert len(transport.calls) == 2
