# ruff: noqa: PLR2004 -- Explicit fixture values and action counts are test expectations.
import asyncio
import copy
import sys
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from nomad.datamodel import EntryArchive
from nomad.utils import get_logger

from nomad_plugin_cawpile.actions import ACTION_ID, book_metadata_action
from nomad_plugin_cawpile.actions.lookup import execute_lookup
from nomad_plugin_cawpile.actions.models import BookLookupRequest
from nomad_plugin_cawpile.metadata import BookLookupService, OpenLibraryProvider
from nomad_plugin_cawpile.metadata.eln import (
    COMMANDS,
    candidate_rows,
    replace_lookup_state,
    run_command,
)
from nomad_plugin_cawpile.metadata.enrichment import (
    ReviewError,
    apply_preview,
    book_fingerprint,
    build_preview,
)
from nomad_plugin_cawpile.metadata.models import fingerprint
from nomad_plugin_cawpile.schema_packages.schema_package import (
    BookLookupCandidate,
    BookMetadataLookup,
)


@pytest.fixture
def resolved_report(edition, work, client_factory):
    client, _, _ = client_factory(
        [edition, work, {'key': '/authors/OL1A', 'name': 'Right Author'}]
    )
    request = BookLookupRequest(
        user_id='reader',
        upload_id='project',
        entry_id='entry',
        operation='resolve',
        record_id='/books/OL1M',
        title='A shared title',
    )
    return execute_lookup(request, BookLookupService(OpenLibraryProvider(client)))


class MemoryStore:
    def __init__(self, document):
        self.document = copy.deepcopy(document)
        self.saves = 0

    def load(self):
        return copy.deepcopy(self.document)

    def save(self, expected, updated):
        assert self.document == expected
        self.document = copy.deepcopy(updated)
        self.saves += 1


def test_translated_candidate_label_keeps_the_matching_edition_visible():
    row = candidate_rows(
        {
            'candidates': [
                {
                    'record_id': '/works/OL17764836W',
                    'provider': 'openlibrary',
                    'url': 'https://openlibrary.org/works/OL17764836W',
                    'scope': 'work',
                    'metadata': {
                        'title': '소년이 온다',
                        'alternate_titles': ['Human Acts'],
                        'authors': ['Han Kang'],
                    },
                }
            ]
        }
    )[0]
    assert row['title'] == 'Human Acts'
    assert row['matching_edition_titles'] == 'Human Acts'
    assert row['name'] == 'Han Kang — Year not listed'
    assert row['label'] == row['name']
    section = BookLookupCandidate.m_from_dict(row)
    assert section.m_def.label_quantity == 'name'
    assert section.matching_edition_titles == 'Human Acts'


class Gateway:
    user_id, upload_id, entry_id = 'reader', 'project', 'entry'

    def __init__(self, store, report=None):
        self.store, self.report = store, report
        self.started, self.polled = [], []

    def start(self, request):
        assert self.store.saves >= 1
        assert not any(
            self.store.document['data']['metadata_lookup'][name] for name in COMMANDS
        )
        self.started.append(request)
        return 'workflow'

    def poll(self, workflow_id):
        self.polled.append(workflow_id)
        return 'COMPLETED', self.report


def trigger(store, command):
    store.document['data']['metadata_lookup'][command] = True


@pytest.mark.parametrize(
    ('scope', 'operation'),
    [('work', 'editions'), ('work', 'resolve'), ('edition', 'resolve')],
)
def test_candidate_button_uses_identity_and_preserves_search_hints(
    scope, operation, resolved_report
):
    report = copy.deepcopy(resolved_report)
    candidate = report['candidates'][0]
    record_id = '/works/OL1W' if scope == 'work' else '/books/OL1M'
    candidate.update(scope=scope, record_id=record_id)
    query = BookLookupRequest(
        user_id='reader', title='A shared title', publisher='Ranking hint'
    )
    report['query_fingerprint'] = query.query().fingerprint
    state = {
        'choose_candidate': True,
        'query_publisher': 'Ranking hint',
        'result': report,
        'lookup_query_fingerprint': query.query().fingerprint,
        'selection': {
            'record_id': record_id,
            'scope': scope,
            'operation': operation,
            'result_fingerprint': fingerprint(report),
        },
    }
    store = MemoryStore(
        {'data': {'book': {'title': query.title}, 'metadata_lookup': state}}
    )
    gateway = Gateway(store)
    result = run_command(store, gateway)
    assert len(gateway.started) == 1, result['data']['metadata_lookup']['message']
    assert gateway.started[0].record_id == record_id
    assert gateway.started[0].operation == operation
    assert gateway.started[0].publisher == 'Ranking hint'
    assert gateway.started[0].offset == 0
    assert (
        result['data']['book']
        == store.document['data']['book']
        == {'title': query.title}
    )


@pytest.mark.parametrize(
    'mutation', ['stale', 'missing', 'wrong_scope', 'invalid_operation']
)
def test_candidate_button_rejects_stale_or_invalid_identity_without_dispatch(
    mutation, resolved_report
):
    report = copy.deepcopy(resolved_report)
    selection = {
        'record_id': '/books/OL1M',
        'scope': 'edition',
        'operation': 'resolve',
        'result_fingerprint': fingerprint(report),
    }
    if mutation == 'stale':
        selection['result_fingerprint'] = 'old results'
    elif mutation == 'missing':
        selection['record_id'] = '/books/OL999M'
    elif mutation == 'wrong_scope':
        selection['scope'] = 'work'
    else:
        selection['operation'] = 'editions'
    query = BookLookupRequest(user_id='reader', title='A shared title')
    store = MemoryStore(
        {
            'data': {
                'book': {'title': query.title},
                'metadata_lookup': {
                    'choose_candidate': True,
                    'selection': selection,
                    'result': report,
                    'lookup_query_fingerprint': query.query().fingerprint,
                },
            }
        }
    )
    gateway = Gateway(store)
    result = run_command(store, gateway)
    assert not gateway.started
    assert 'failed' in result['data']['metadata_lookup']['message']
    assert not result['data']['metadata_lookup']['choose_candidate']


def test_opening_options_migrates_legacy_hints_without_a_catalogue_request():
    store = MemoryStore(
        {
            'data': {
                'book': {'title': 'A book'},
                'metadata_lookup': {
                    'open_options': True,
                    'query_publisher': 'Preserved hint',
                    'result_limit': 5,
                },
            }
        }
    )
    gateway = Gateway(store)
    result = run_command(store, gateway)
    assert result['data']['metadata_lookup']['more_options'] == {
        'query_publisher': 'Preserved hint',
        'result_limit': 5,
    }
    assert not gateway.started and not gateway.polled


def test_edition_names_use_publisher_year_and_explicit_translator(resolved_report):
    candidate = copy.deepcopy(resolved_report['candidates'][0])
    candidate['metadata']['translators'] = ['A Translator']
    duplicate = copy.deepcopy(candidate)
    duplicate['record_id'] = '/books/OL2M'
    rows = candidate_rows({'candidates': [candidate, duplicate]})
    assert rows[0]['name'].startswith('Example Press — 1988 — A Translator')
    assert rows[0]['name'] != rows[1]['name']
    section = BookMetadataLookup.m_from_dict({'candidates': rows})
    assert section.candidates[0].m_def.name == 'BookEditionCandidate'
    assert section.candidates[0].translators == 'A Translator'


@pytest.mark.parametrize('timeout', [False, True])
def test_automatic_loading_is_bounded_and_can_resume_without_redispatch(
    timeout,
    resolved_report,
):
    store = MemoryStore(
        {
            'data': {
                'book': {'title': 'A shared title'},
                'metadata_lookup': {'find_candidates': True},
            }
        }
    )
    gateway = Gateway(store, copy.deepcopy(resolved_report))
    gateway.report['operation'] = 'search'
    timer = SimpleNamespace(seconds=0)
    original_start = gateway.start

    def start(request):
        gateway.report['request_fingerprint'] = request.fingerprint
        return original_start(request)

    def poll(workflow_id):
        # The recoverable action identifier is durable before the first wait.
        assert store.document['data']['metadata_lookup']['workflow_id'] == workflow_id
        gateway.polled.append(workflow_id)
        if timeout or timer.seconds < 2:
            return 'RUNNING', None
        return 'COMPLETED', gateway.report

    def sleep(seconds):
        timer.seconds += seconds

    gateway.start, gateway.poll = start, poll
    result = run_command(
        store, gateway, wait_seconds=3, clock=lambda: timer.seconds, sleep=sleep
    )
    state = result['data']['metadata_lookup']
    assert len(gateway.started) == 1
    if timeout:
        assert timer.seconds == 3
        assert state['result'] is None
        assert 'Load lookup results' in state['message']
        gateway.poll = lambda _: ('COMPLETED', gateway.report)
        trigger(store, 'load_results')
        state = run_command(store, gateway)['data']['metadata_lookup']
    else:
        assert timer.seconds == 2
    assert state['workflow_status'] == 'COMPLETED'
    assert not state['candidates']
    assert candidate_rows(state['result'])[0]['position'] == 1
    assert len(gateway.started) == 1
    before = store.load()
    run_command(store, gateway, wait_seconds=3)
    assert store.load() == before


@pytest.mark.parametrize('command', ['show_editions', 'review_candidate'])
@pytest.mark.parametrize('position', [1, 2])
def test_selection_collects_a_completed_legacy_lookup_before_selecting(
    command,
    position,
    resolved_report,
):
    query = BookLookupRequest(user_id='reader', title='A shared title')
    report = copy.deepcopy(resolved_report)
    report.update(operation='search', request_fingerprint=query.fingerprint)
    report['candidates'][0].update(record_id='/works/OL1W', scope='work')
    other = copy.deepcopy(report['candidates'][0])
    other['record_id'] = '/works/OL2W'
    report['candidates'] = [report['candidates'][0], other]
    store = MemoryStore(
        {
            'data': {
                'book': {'title': query.title},
                'metadata_lookup': {
                    command: True,
                    'selected_candidate': position,
                    'workflow_id': 'workflow',
                    'workflow_status': 'PENDING',
                    'request_fingerprint': query.fingerprint,
                    'lookup_query_fingerprint': query.query().fingerprint,
                },
            }
        }
    )
    gateway = Gateway(store, report)
    result = run_command(store, gateway)
    assert len(gateway.started) == 1
    assert gateway.started[0].record_id == f'/works/OL{position}W'
    assert 'failed' not in result['data']['metadata_lookup']['message']


def test_english_work_title_proposals_have_verified_edition_provenance(
    work, edition, client_factory
):
    work = {**work, 'title': '소년이 온다'}
    edition = {**edition, 'title': 'Human Acts'}
    client, _, _ = client_factory(
        [work, edition, {'key': '/authors/OL1A', 'name': 'Han Kang'}]
    )
    request = BookLookupRequest(
        user_id='reader',
        operation='resolve',
        record_id='/works/OL1W',
        title='Human Acts',
        title_edition_id='/books/OL1M',
    )
    report = execute_lookup(request, BookLookupService(OpenLibraryProvider(client)))
    preview = build_preview({'title': 'Human Acts'}, report)
    changes = {c['field']: c for c in preview['changes']}
    assert changes['work_title']['proposed_value'] == '소년이 온다'
    assert changes['english_title']['proposed_value'] == 'Human Acts'
    assert changes['english_title']['source']['records'][0]['url'].endswith(
        '/books/OL1M.json'
    )
    assert changes['work_title']['source']['records'][0]['url'].endswith(
        '/works/OL1W.json'
    )
    assert (
        not {'isbn', 'publisher', 'catalog_page_count', 'edition_language'}
        & changes.keys()
    )
    empty_preview = build_preview({}, report)
    assert (
        next(c for c in empty_preview['changes'] if c['field'] == 'title')[
            'proposed_value'
        ]
        == 'Human Acts'
    )
    updated, history = apply_preview({'title': 'Human Acts'}, report, preview)
    assert updated['title'] == updated['english_title'] == 'Human Acts'
    assert updated['work_title'] == '소년이 온다'
    assert history


def test_preview_preserves_existing_values_and_preselects_only_empty_fields(
    resolved_report,
):
    book = {
        'title': 'A shared title',
        'authors': [{'name': 'Unverified Author'}],
        'publisher': 'Unverified publisher',
        'original_language': 'French',
        'main_genre': 'My genre',
    }
    before = copy.deepcopy(book)
    preview = build_preview(book, resolved_report)
    changes = {c['field']: c for c in preview['changes']}
    assert not changes['authors']['accept'] and not changes['publisher']['accept']
    assert changes['isbn']['accept'] and changes['publication_year']['accept']
    assert changes['publication_year']['proposed_value'] == 1954
    assert changes['edition_publication_year']['proposed_value'] == 1988
    updated, history = apply_preview(
        book, resolved_report, preview, now=datetime(2026, 12, 8, tzinfo=UTC)
    )
    assert book == before
    assert updated['authors'] == before['authors']
    assert updated['publisher'] == before['publisher']
    assert updated['isbn'] == '9780140328721'
    assert updated['publication_year'] == 1954
    assert updated['edition_publication_year'] == 1988
    assert 'first_publication_year' not in updated
    assert updated['edition_language'] == 'eng'
    assert (
        updated['original_language'] == 'French' and updated['main_genre'] == 'My genre'
    )
    assert all(h['source']['records'] and h['accepted_at'] for h in history)


def test_explicit_correction_replaces_whole_author_list_with_provenance(
    resolved_report,
):
    book = {'authors': [{'name': 'Possibly wrong author'}]}
    preview = build_preview(book, resolved_report)
    for change in preview['changes']:
        change['accept'] = change['field'] == 'authors'
    updated, history = apply_preview(book, resolved_report, preview)
    assert updated == {'authors': [{'name': 'Right Author'}]}
    assert history[0]['previous_value'] == book['authors']
    assert history[0]['source']['records'][0]['pointer'] == '/name'
    assert history[0]['source']['record_id'] == '/books/OL1M'


@pytest.mark.parametrize(
    'mutation', ['book', 'report', 'proposal', 'personal_field', 'duplicate']
)
def test_stale_or_tampered_preview_cannot_apply(mutation, resolved_report):
    book = {'title': 'A shared title'}
    preview = build_preview(book, resolved_report)
    if mutation == 'book':
        book['publisher'] = 'New edit'
    elif mutation == 'report':
        resolved_report['candidates'][0]['metadata']['catalog_page_count'] = 999
    elif mutation == 'proposal':
        preview['changes'][0]['proposed_value'] = 'Edited proposal'
    elif mutation == 'personal_field':
        preview['changes'][0]['field'] = 'hours_listened'
    else:
        preview['changes'].append(copy.deepcopy(preview['changes'][0]))
    with pytest.raises(ReviewError):
        apply_preview(book, resolved_report, preview)


def test_corrupt_source_snapshot_is_rejected(resolved_report):
    resolved_report['sources'][0]['data']['title'] = 'Changed response'
    with pytest.raises(ReviewError, match='snapshot changed'):
        build_preview({}, resolved_report)


def test_incomplete_authors_are_not_proposed(resolved_report):
    resolved_report['candidates'][0]['warnings'] += ('author_fetch_limit_reached',)
    assert 'authors' not in {
        c['field'] for c in build_preview({}, resolved_report)['changes']
    }


def test_derived_book_fields_do_not_invalidate_review():
    assert book_fingerprint({'title': 'Book'}) == book_fingerprint(
        {'title': 'Book', 'author_display': 'Derived', 'publication_year_term': '2026'}
    )


def test_action_input_and_registration():
    entry = book_metadata_action.load()
    assert entry.task_queue == 'cpu-task-queue'
    assert len(entry.activities) == 1
    assert (
        BookLookupRequest(user_id='reader', title='Only a title').query().author is None
    )
    assert ACTION_ID.endswith(':book_metadata_action')


@pytest.mark.parametrize(
    'kwargs',
    [
        {'operation': 'search'},
        {'operation': 'editions', 'record_id': '/books/OL1M'},
        {'operation': 'resolve', 'record_id': 'https://other.invalid/book'},
        {'operation': 'search', 'title': 'Book', 'limit': 100},
        {'operation': 'search', 'title': 'Book', 'personal_notes': 'must not be sent'},
    ],
)
def test_action_request_rejects_bad_inputs(kwargs):
    with pytest.raises(ValueError):
        BookLookupRequest(user_id='reader', **kwargs)


def test_trigger_is_durable_before_launch_and_reprocessing_does_nothing():
    store = MemoryStore(
        {
            'data': {
                'book': {'title': 'Only a title'},
                'metadata_lookup': {'find_candidates': True},
            }
        }
    )
    gateway = Gateway(store)
    result = run_command(store, gateway)
    assert len(gateway.started) == 1
    assert (
        gateway.started[0].title == 'Only a title' and gateway.started[0].author is None
    )
    assert result['data']['metadata_lookup']['workflow_id'] == 'workflow'
    run_command(store, gateway)
    assert len(gateway.started) == 1
    assert not gateway.polled


def test_crash_after_launch_does_not_repeat_the_action():
    store = MemoryStore(
        {
            'data': {
                'book': {'title': 'Book'},
                'metadata_lookup': {'find_candidates': True},
            }
        }
    )
    gateway = Gateway(store)
    original = gateway.start

    def crash(request):
        original(request)
        raise KeyboardInterrupt('worker stopped after dispatch')

    gateway.start = crash
    with pytest.raises(KeyboardInterrupt):
        run_command(store, gateway)
    run_command(store, gateway)
    assert len(gateway.started) == 1
    assert not store.document['data']['metadata_lookup']['find_candidates']


def test_initial_save_failure_prevents_action_launch():
    store = MemoryStore(
        {
            'data': {
                'book': {'title': 'Book'},
                'metadata_lookup': {'find_candidates': True},
            }
        }
    )
    gateway = Gateway(store)

    def fail(*args):
        raise ReviewError('concurrent edit')

    store.save = fail
    with pytest.raises(ReviewError):
        run_command(store, gateway)
    assert gateway.started == []


def test_selection_fills_book_and_reloading_does_not_replace_later_manual_edits(
    resolved_report,
):
    query = BookLookupRequest(
        user_id='reader',
        upload_id='project',
        entry_id='entry',
        operation='resolve',
        record_id='/books/OL1M',
        title='A shared title',
    )
    document = {
        'data': {
            'book': {
                'title': 'A shared title',
                'publisher': 'Existing',
                'authors': [{'name': 'Old author'}],
                'publication_year': 2001,
                'main_genre': 'My genre',
            },
            'reading': {'hours_listened': 3},
            'rating': {'characters': 8},
            'tracking': {'notes': 'My notes'},
            'metadata_lookup': {
                'workflow_id': 'workflow',
                'request_fingerprint': query.fingerprint,
                'lookup_query_fingerprint': query.query().fingerprint,
                'load_results': True,
            },
        }
    }
    original = copy.deepcopy(document)
    store = MemoryStore(document)
    gateway = Gateway(store, resolved_report)
    loaded = run_command(store, gateway)
    assert loaded['data']['book']['publisher'] == 'Existing'
    assert loaded['data']['book']['authors'] == [{'name': 'Old author'}]
    assert loaded['data']['book']['publication_year'] == 2001
    assert len(loaded['data']['metadata_lookup']['retained_metadata']) == 3
    assert loaded['data']['book']['edition_publication_year'] == 1988
    assert loaded['data']['book']['main_genre'] == 'My genre'
    assert loaded['data']['book']['isbn'] == '9780140328721'
    assert not loaded['data']['metadata_lookup']['changes']
    assert loaded['data']['metadata_lookup']['preview'] is None
    assert loaded['data']['metadata_lookup']['filled_workflow_id'] == 'workflow'
    assert loaded['data']['reading'] == {
        **original['data']['reading'],
        'selected_edition_pages': 96,
    }
    for key in ('rating', 'tracking'):
        assert loaded['data'][key] == original['data'][key]
    section = BookMetadataLookup.m_from_dict(loaded['data']['metadata_lookup'])
    serialized = section.m_to_dict()
    serialized['result']['m_def'] = (
        f'{BookMetadataLookup.m_def.qualified_name()}.result'
    )
    score = serialized['result']['candidates'][0]['ranking_score']
    serialized['result']['candidates'][0]['ranking_score'] = int(score)
    store.document['data']['metadata_lookup'] = serialized
    store.document['data']['book']['publisher'] = 'Manual correction after selection'
    history = copy.deepcopy(serialized['history'])
    trigger(store, 'load_results')
    repeated = run_command(store, gateway)
    assert repeated['data']['book']['publisher'] == 'Manual correction after selection'
    assert repeated['data']['metadata_lookup']['history'] == history
    assert repeated['data']['metadata_lookup']['accepted_sources']
    assert not gateway.started
    before = store.load()
    run_command(store, gateway)
    assert store.load() == before


def test_catalogue_default_reaches_the_processed_reading_immediately(
    monkeypatch, resolved_report
):
    from nomad.datamodel import EntryMetadata
    from nomad.datamodel.context import ServerContext

    from nomad_plugin_cawpile.metadata import eln
    from nomad_plugin_cawpile.schema_packages.schema_package import BookReading

    request = BookLookupRequest(
        user_id='reader',
        operation='resolve',
        record_id='/books/OL1M',
        title='A shared title',
    )
    resolved_report['request_fingerprint'] = request.fingerprint
    document = {
        'data': {
            'book': {'title': request.title},
            'reading': {'status': 'Finished', 'reported_month': '2024-12'},
            'metadata_lookup': {
                'workflow_id': 'workflow',
                'load_results': True,
                'request_fingerprint': request.fingerprint,
                'lookup_query_fingerprint': request.query().fingerprint,
            },
        }
    }
    store = MemoryStore(document)
    monkeypatch.setattr(eln, 'RawEntryStore', lambda *_: store)
    monkeypatch.setattr(
        eln, 'NomadActionGateway', lambda _: Gateway(store, resolved_report)
    )
    archive = EntryArchive(
        m_context=ServerContext(None),
        metadata=EntryMetadata(mainfile='test.archive.json'),
        data=BookReading.m_from_dict(document['data']),
    )
    eln.normalize_lookup(archive.data.metadata_lookup, archive, get_logger(__name__))
    assert (
        archive.data.reading.pages_read
        == store.document['data']['reading']['pages_read']
        == 96
    )
    assert archive.data.reading.reporting_month == '2024-12'


def test_source_numbers_survive_browser_serialization(resolved_report):
    source = resolved_report['sources'][0]
    source['data']['weight'] = 1.0
    source['sha256'] = fingerprint(source['data'])
    preview = build_preview({}, resolved_report)
    saved = copy.deepcopy(resolved_report)
    saved['sources'][0]['data']['weight'] = 1
    updated, history = apply_preview({}, saved, preview)
    assert updated['isbn'] == '9780140328721'
    assert history
    saved['sources'][0]['data']['weight'] = 2
    with pytest.raises(ReviewError, match='snapshot changed'):
        apply_preview({}, saved, preview)


def test_nested_provider_definition_remains_protected(resolved_report):
    source = resolved_report['sources'][0]
    source['data']['m_def'] = 'provider data'
    source['sha256'] = fingerprint(source['data'])
    preview = build_preview({}, resolved_report)
    source['data']['m_def'] = 'changed provider data'
    with pytest.raises(ReviewError, match='snapshot changed'):
        apply_preview({}, resolved_report, preview)


def test_query_change_rejects_loading_old_result(resolved_report):
    store = MemoryStore(
        {
            'data': {
                'book': {'title': 'Changed title'},
                'metadata_lookup': {
                    'load_results': True,
                    'workflow_id': 'workflow',
                    'request_fingerprint': resolved_report['request_fingerprint'],
                    'lookup_query_fingerprint': 'old query',
                },
            }
        }
    )
    gateway = Gateway(store, resolved_report)
    result = run_command(store, gateway)
    assert 'Search inputs changed' in result['data']['metadata_lookup']['message']
    assert result['data']['book'] == {'title': 'Changed title'}


def test_ordinary_normalization_has_no_action_or_catalogue_calls(monkeypatch):
    from nomad_plugin_cawpile.metadata import eln

    def forbidden(*args):
        raise AssertionError('No command requested')

    monkeypatch.setattr(eln, 'NomadActionGateway', forbidden)
    section = BookMetadataLookup()
    section.normalize(EntryArchive(), get_logger(__name__))
    assert not any(getattr(section, name) for name in COMMANDS)


def test_repeated_preview_rows_are_replaced_on_update():
    section = BookMetadataLookup.m_from_dict(
        {'changes': [{'field': 'title', 'accept': True}]}
    )
    section.result = {'old': 'result'}
    replace_lookup_state(section, {'changes': [], 'result': None})
    assert len(section.changes) == 0
    assert section.result is None


def test_gateway_rejects_other_entry_action_before_fetching_result(monkeypatch):
    from nomad_plugin_cawpile.metadata.eln import NomadActionGateway

    record = SimpleNamespace(
        action_id=ACTION_ID,
        upload_id='project',
        input_data={'entry_id': 'another entry'},
    )
    repository = SimpleNamespace(require_for_user=lambda workflow_id, user_id: record)

    def forbidden(*args):
        raise AssertionError('Reject the foreign action before retrieving its result.')

    monkeypatch.setitem(
        sys.modules,
        'nomad.actions.manager',
        SimpleNamespace(
            action_service=SimpleNamespace(repository=repository),
            get_action_status=forbidden,
            get_action_result=forbidden,
        ),
    )
    archive = SimpleNamespace(
        m_context=SimpleNamespace(upload=SimpleNamespace(main_author='reader')),
        metadata=SimpleNamespace(upload_id='project', entry_id='entry'),
    )
    with pytest.raises(ReviewError, match='does not belong'):
        NomadActionGateway(archive).poll('workflow')


def test_registered_workflow_passes_temporal_sandbox_validation():
    from temporalio import workflow
    from temporalio.worker.workflow_sandbox import SandboxedWorkflowRunner

    from nomad_plugin_cawpile.actions.lookup import BookLookupWorkflow

    async def prepare():
        SandboxedWorkflowRunner().prepare_workflow(
            workflow._Definition.must_from_class(BookLookupWorkflow)
        )

    asyncio.run(prepare())


def test_second_lookup_is_not_started_while_first_is_running():
    store = MemoryStore(
        {
            'data': {
                'book': {'title': 'Book'},
                'metadata_lookup': {
                    'workflow_id': 'workflow',
                    'workflow_status': 'PENDING',
                    'find_candidates': True,
                },
            }
        }
    )
    gateway = Gateway(store)
    gateway.poll = lambda workflow_id: ('RUNNING', None)
    result = run_command(store, gateway)
    assert not gateway.started
    assert 'still running' in result['data']['metadata_lookup']['message']


def test_edition_pagination_reuses_the_selected_work(resolved_report):
    query = BookLookupRequest(user_id='reader', title='A shared title').query()
    store = MemoryStore(
        {
            'data': {
                'book': {'title': query.title},
                'metadata_lookup': {
                    'result': resolved_report,
                    'lookup_query_fingerprint': query.fingerprint,
                    'selected_candidate': 1,
                    'edition_work_id': '/works/OL1W',
                    'edition_page': 2,
                    'show_editions': True,
                },
            }
        }
    )
    gateway = Gateway(store)
    result = run_command(store, gateway)
    assert gateway.started[0].operation == 'editions'
    assert gateway.started[0].record_id == '/works/OL1W'
    assert gateway.started[0].offset == 10
    assert not result['data']['metadata_lookup']['candidates']


def test_saved_sources_survive_a_subsequent_search(resolved_report):
    request = BookLookupRequest(
        user_id='reader',
        operation='resolve',
        record_id='/books/OL1M',
        title='A shared title',
    )
    state = {
        'workflow_id': 'workflow',
        'request_fingerprint': request.fingerprint,
        'lookup_query_fingerprint': request.query().fingerprint,
        'load_results': True,
    }
    resolved_report['request_fingerprint'] = request.fingerprint
    store = MemoryStore(
        {'data': {'book': {'title': request.title}, 'metadata_lookup': state}}
    )
    gateway = Gateway(store, resolved_report)
    run_command(store, gateway)
    snapshots = copy.deepcopy(
        store.document['data']['metadata_lookup']['accepted_sources']
    )
    assert snapshots
    trigger(store, 'find_candidates')
    result = run_command(store, gateway)
    assert result['data']['metadata_lookup']['result'] is None
    assert result['data']['metadata_lookup']['accepted_sources'] == snapshots


def test_legacy_apply_does_not_bypass_confirmation(resolved_report):
    book = {'title': 'A shared title'}
    preview = build_preview(book, resolved_report)
    rows = [
        {
            k: c[k]
            for k in ('field', 'label', 'current_display', 'proposed_display', 'accept')
        }
        for c in preview['changes']
    ]
    store = MemoryStore(
        {
            'data': {
                'book': book,
                'metadata_lookup': {
                    'apply_changes': True,
                    'preview': preview,
                    'changes': rows,
                    'result': resolved_report,
                    'history': 7,
                    'lookup_query_fingerprint': BookLookupRequest(
                        user_id='reader', title=book['title']
                    )
                    .query()
                    .fingerprint,
                },
            }
        }
    )
    result = run_command(store, Gateway(store))
    assert result['data']['book'] == book
    assert 'Choose a candidate again' in result['data']['metadata_lookup']['message']


def test_search_and_edition_lists_survive_review_and_allow_choosing_another_work(
    edition, work, client_factory
):
    docs = [
        {'key': f'/works/OL{i}W', 'title': 'A shared title', 'first_publish_year': 1954}
        for i in (1, 2)
    ]
    client, _, _ = client_factory(
        [
            {'docs': docs, 'numFound': 2},
            {'entries': [edition], 'size': 1},
            edition,
            work,
            {'key': '/authors/OL1A', 'name': 'Right Author'},
            {
                'entries': [
                    dict(edition, key='/books/OL2M', works=[{'key': '/works/OL2W'}])
                ],
                'size': 1,
            },
        ]
    )
    service = BookLookupService(OpenLibraryProvider(client))
    store = MemoryStore(
        {'data': {'book': {'title': 'A shared title'}, 'metadata_lookup': {}}}
    )

    class LiveGateway(Gateway):
        def start(self, request):
            identity = super().start(request)
            self.report = execute_lookup(request, service)
            return identity

    gateway = LiveGateway(store)

    def command(name, row=None, operation=None):
        if row:
            store.document['data']['metadata_lookup']['selection'] = {
                'record_id': row['record_id'],
                'scope': row['kind'],
                'result_fingerprint': row['result_fingerprint'],
                'operation': operation,
            }
        trigger(store, name)
        state = run_command(store, gateway, wait_seconds=1)['data']['metadata_lookup']
        assert 'failed' not in state['message'].lower(), state['message']
        return state

    found = command('find_candidates')
    books = copy.deepcopy(found['book_candidates'])
    listed = command('choose_candidate', books[0], 'editions')
    editions = copy.deepcopy(listed['edition_candidates'])
    reviewed = command('choose_candidate', editions[0], 'resolve')
    assert not reviewed['changes']
    assert store.document['data']['book']['publisher'] == 'Example Press'
    assert reviewed['book_candidates'] == books
    assert reviewed['edition_candidates'] == editions
    changed = command('choose_candidate', books[1], 'editions')
    assert changed['edition_candidates'][0]['record_id'] == '/books/OL2M'
    assert changed['book_candidates'] == books
    assert gateway.started[-1].record_id == '/works/OL2W'


def test_original_year_never_falls_back_to_edition_year(resolved_report):
    report = copy.deepcopy(resolved_report)
    report['candidates'][0]['metadata']['first_publication_year'] = None
    changes = {c['field']: c for c in build_preview({}, report)['changes']}
    assert 'publication_year' not in changes
    assert changes['edition_publication_year']['proposed_value'] == 1988


def test_additional_safe_metadata_proposals_and_role_ambiguity(resolved_report):
    report = copy.deepcopy(resolved_report)
    metadata = report['candidates'][0]['metadata']
    metadata.update(translators=['Named Translator'], original_languages=['kor'])
    edition_source, work_source = report['sources'][:2]
    edition_source['data']['contributors'] = [
        {'role': 'Translator', 'name': 'Named Translator'}
    ]
    work_source['data']['original_languages'] = [{'key': '/languages/kor'}]
    for source in (edition_source, work_source):
        source['sha256'] = fingerprint(source['data'])
    report['candidates'][0]['warnings'] = ['author_roles_unverified']
    changes = {c['field']: c for c in build_preview({}, report)['changes']}
    assert changes['translator']['proposed_value'] == 'Named Translator'
    assert changes['original_language']['proposed_value'] == 'kor'
    assert not changes['authors']['accept']
    assert changes['translator']['source']['records'][0]['pointer'] == '/contributors'
    assert 'eng' in candidate_rows(report)[0]['name']
    assert '96 pages' in candidate_rows(report)[0]['name']


@pytest.mark.parametrize(
    'bad', [None, 'wrong_work', 'changed_source', 'conflicting_years']
)
def test_original_year_can_reuse_only_matching_valid_search_evidence(
    resolved_report, bad
):
    from nomad_plugin_cawpile.metadata.enrichment import retain_work_evidence

    report = copy.deepcopy(resolved_report)
    report['candidates'][0]['metadata']['first_publication_year'] = None
    docs = [{'key': '/works/OL1W', 'first_publish_year': 1954}]
    if bad == 'wrong_work':
        docs[0]['key'] = '/works/OL2W'
    if bad == 'conflicting_years':
        docs.append({'key': '/works/OL1W', 'first_publish_year': 1955})
    data = {'docs': docs}
    source = {
        'url': 'https://openlibrary.org/search.json',
        'data': data,
        'sha256': fingerprint(data),
        'retrieved_at': '2026-12-22T09:00:00Z',
    }
    if bad == 'changed_source':
        source['sha256'] = 'tampered'
    updated = retain_work_evidence(report, {'sources': [source]})
    changes = {c['field']: c for c in build_preview({}, updated)['changes']}
    assert report['candidates'][0]['metadata']['first_publication_year'] is None
    if bad is None:
        assert changes['publication_year']['proposed_value'] == 1954
        assert (
            changes['publication_year']['source']['records'][0]['pointer']
            == '/docs/0/first_publish_year'
        )
    else:
        assert 'publication_year' not in changes


def test_broader_action_is_a_distinct_explicit_request():
    exact = BookLookupRequest(user_id='reader', title='Humna Acts')
    broad = BookLookupRequest(user_id='reader', title='Humna Acts', search_mode='broad')
    assert exact.fingerprint != broad.fingerprint
    with pytest.raises(ValueError):
        BookLookupRequest(
            user_id='reader',
            operation='resolve',
            record_id='/works/OL1W',
            search_mode='broad',
        )


def test_old_candidate_button_flags_are_consumed_by_explicit_commands():
    row = {
        'choose_book': True,
        'choose_edition': True,
        'review_work': True,
        'name': 'Keep this row',
    }
    state = {
        'open_options': True,
        **{
            key: [copy.deepcopy(row)]
            for key in ('candidates', 'book_candidates', 'edition_candidates')
        },
    }
    store = MemoryStore({'data': {'metadata_lookup': state}})
    updated = run_command(store, Gateway(store))['data']['metadata_lookup']
    for key in ('candidates', 'book_candidates', 'edition_candidates'):
        assert updated[key] == [{'name': 'Keep this row'}]


@pytest.mark.parametrize('outcome', ['cancel', 'edit_pages', 'confirm'])
def test_continue_without_edition_clears_catalogue_values_after_confirmation(
    work, client_factory, outcome
):
    client, _, _ = client_factory(
        [work, {'key': '/authors/OL1A', 'name': 'Right Author'}]
    )
    request = BookLookupRequest(
        user_id='reader',
        operation='resolve',
        record_id='/works/OL1W',
        title='A shared title',
    )
    report = execute_lookup(request, BookLookupService(OpenLibraryProvider(client)))
    original = {
        'title': 'Old title',
        'authors': [{'name': 'Old author'}],
        'publication_year': 2000,
        'publisher': 'My edition publisher',
        'isbn': '9780140328721',
        'translator': 'My translator',
        'edition_publication_year': 1988,
        'catalog_page_count': 96,
        'original_language': 'My language',
    }
    state = {
        'load_results': True,
        'query_title': request.title,
        'workflow_id': 'work-selection',
        'catalogue_fields': {
            k: fingerprint(original[k])
            for k in (
                'title',
                'publication_year',
                'isbn',
                'edition_publication_year',
                'catalog_page_count',
            )
        },
        'request_fingerprint': request.fingerprint,
        'lookup_query_fingerprint': request.query().fingerprint,
    }
    reading = {
        'status': 'Finished',
        'pages_read': 96,
        'page_count_origin': {'catalogue': 96},
        'selected_edition_pages': 96,
        'reported_month': '2024-12',
    }
    store = MemoryStore(
        {'data': {'book': original, 'reading': reading, 'metadata_lookup': state}}
    )
    gateway = Gateway(store, report)
    staged = run_command(store, gateway)
    assert staged['data']['book'] == original
    replacement = staged['data']['metadata_lookup']['replacement']
    assert set(replacement['clears']) == {
        'ISBN',
        'Publication year of selected edition',
        'Catalog page count',
        'Pages read',
    }
    assert 'Title' in replacement['replaces']
    assert staged['data']['reading'] == reading
    if outcome == 'edit_pages':
        store.document['data']['reading'].update(
            pages_read=79, page_count_origin={'manual': True}
        )
    command = 'cancel_replacement' if outcome == 'cancel' else 'confirm_replacement'
    result = finish_replacement(store, gateway, replacement['token'], command)
    if outcome != 'confirm':
        assert result['data']['book'] == original
        assert result['data']['reading']['pages_read'] == (
            79 if outcome == 'edit_pages' else 96
        )
        return
    assert result['data']['reading'] == {
        'status': 'Finished',
        'reported_month': '2024-12',
    }
    book = result['data']['book']
    assert book['title'] == 'A shared title'
    assert book['authors'] == original['authors']
    assert book['publication_year'] == 1954
    for key in ('publisher', 'translator', 'original_language'):
        assert book[key] == original[key]
    for key in ('isbn', 'edition_publication_year', 'catalog_page_count'):
        assert key not in book
    state = result['data']['metadata_lookup']
    assert state['filled_workflow_id'] == 'work-selection'
    assert state['replacement'] is None
    assert any(
        h['field'] == 'isbn'
        and h['accepted_value'] is None
        and h['previous_value'] == original['isbn']
        for h in state['history']
    )


def finish_replacement(store, gateway, token, command='confirm_replacement'):
    store.document['data']['metadata_lookup']['replacement_token'] = token
    trigger(store, command)
    return run_command(store, gateway)


@pytest.mark.parametrize(
    ('status', 'count', 'manual', 'expected'),
    [
        ('Finished', None, False, 96),
        ('DNF', None, False, None),
        ('Finished', 79, True, 79),
        ('Finished', None, True, None),
    ],
)
def test_new_selection_preserves_manual_corrections_and_defaults_pages(
    resolved_report, status, count, manual, expected
):
    query = BookLookupRequest(user_id='reader', title='A shared title')
    row = candidate_rows(resolved_report)[0]
    store = MemoryStore(
        {
            'data': {
                'book': {'title': query.title, 'publisher': 'My correction'},
                'reading': {
                    'status': status,
                    'pages_read': count,
                    'page_count_origin': {'manual': True} if manual else None,
                },
                'metadata_lookup': {
                    'choose_candidate': True,
                    'edition_result': resolved_report,
                    'lookup_query_fingerprint': query.query().fingerprint,
                    'filled_receipt': 'previous explicit choice',
                    'workflow_id': 'workflow',
                    'workflow_status': 'COMPLETED',
                    'selection': {
                        'record_id': row['record_id'],
                        'scope': row['kind'],
                        'operation': 'resolve',
                        'result_fingerprint': row['result_fingerprint'],
                    },
                },
            }
        }
    )
    gateway = Gateway(store)

    def start(request):
        gateway.started.append(request)
        gateway.report = dict(resolved_report, request_fingerprint=request.fingerprint)
        return 'workflow'

    gateway.start = start
    result = run_command(store, gateway, wait_seconds=1)
    assert result['data']['book']['publisher'] == 'My correction'
    assert result['data']['reading'].get('pages_read') == expected
    assert result['data']['reading']['selected_edition_pages'] == 96
    if expected == 96:
        assert result['data']['reading']['page_count_origin'] == {'catalogue': 96}
    assert (
        result['data']['metadata_lookup']['filled_receipt']
        != 'previous explicit choice'
    )


@pytest.mark.parametrize('outcome', ['cancel', 'edit', 'supersede', 'confirm'])
def test_catalogue_replacement_rechecks_the_current_selection(resolved_report, outcome):
    request = BookLookupRequest(
        user_id='reader',
        operation='resolve',
        record_id='/books/OL1M',
        title='A shared title',
    )
    resolved_report['request_fingerprint'] = request.fingerprint
    current = {
        'title': request.title,
        'publisher': 'Earlier catalogue',
        'translator': 'Earlier translator',
    }
    store = MemoryStore(
        {
            'data': {
                'book': current,
                'metadata_lookup': {
                    'workflow_id': 'first',
                    'fill_receipt': 'first-choice',
                    'load_results': True,
                    'request_fingerprint': request.fingerprint,
                    'lookup_query_fingerprint': request.query().fingerprint,
                    'catalogue_fields': {
                        k: fingerprint(current[k]) for k in ('publisher', 'translator')
                    },
                },
            }
        }
    )
    gateway = Gateway(store, resolved_report)
    staged = run_command(store, gateway)['data']
    assert staged['book'] == current
    token = staged['metadata_lookup']['replacement']['token']
    if outcome == 'cancel':
        result = finish_replacement(store, gateway, token, 'cancel_replacement')['data']
        assert result['book'] == current
        trigger(store, 'load_results')
        loaded = run_command(store, gateway)['data']
        assert (
            loaded['book'] == current
            and loaded['metadata_lookup']['replacement'] is None
        )
    elif outcome == 'edit':
        store.document['data']['book']['publisher'] = 'Manual edit in another tab'
        result = finish_replacement(store, gateway, token)['data']
        assert result['book']['publisher'] == 'Manual edit in another tab'
        assert result['book']['translator'] == current['translator']
        assert 'changed' in result['metadata_lookup']['message']
    elif outcome == 'supersede':
        state = store.document['data']['metadata_lookup']
        state.update(workflow_id='second', fill_receipt='second-choice')
        trigger(store, 'load_results')
        staged = run_command(store, gateway)['data']
        assert staged['metadata_lookup']['replacement']['token'] != token
        result = finish_replacement(store, gateway, token)['data']
        assert result['book'] == current
    else:
        result = finish_replacement(store, gateway, token)['data']
        assert result['book']['publisher'] == 'Example Press'
        assert 'translator' not in result['book']
        history = copy.deepcopy(result['metadata_lookup']['history'])
        repeated = finish_replacement(store, gateway, token)['data']
        assert repeated['book'] == result['book']
        assert repeated['metadata_lookup']['history'] == history
