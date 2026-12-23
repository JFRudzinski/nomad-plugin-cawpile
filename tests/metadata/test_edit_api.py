import pytest
from fastapi import HTTPException
from nomad.app.v1.routers.entries import ArchiveChange

from nomad_plugin_cawpile.metadata.edit_api import (
    BOOK_SCHEMA,
    disown_edited_book_fields,
    prepare_reading_edits,
)


def test_touching_a_saved_catalogue_field_makes_it_manual_even_for_the_same_value():
    document = {
        'data': {
            'm_def': BOOK_SCHEMA,
            'metadata_lookup': {
                'catalogue_fields': {
                    'authors': 'previous-author-value',
                    'publisher': 'previous-publisher-value',
                }
            },
        }
    }
    changes = [ArchiveChange(path='data/book/authors/0/name', new_value='Same Name')]
    forwarded = disown_edited_book_fields(document, changes)
    assert forwarded[:1] == changes
    assert forwarded[-1].path == 'data/metadata_lookup/catalogue_fields'
    assert forwarded[-1].new_value == {'publisher': 'previous-publisher-value'}
    unrelated = [ArchiveChange(path='data/reading/status', new_value='Finished')]
    assert disown_edited_book_fields(document, unrelated) == unrelated


def test_ordinary_entry_keeps_its_own_metadata_lookup_field():
    document = {'data': {'m_def': 'other.Schema', 'metadata_lookup': 'custom data'}}
    changes = [ArchiveChange(path='data/metadata_lookup', new_value='edited data')]
    assert disown_edited_book_fields(document, changes) == changes


def reading_document(**reading):
    return {'data': {'m_def': BOOK_SCHEMA, 'reading': reading}}


def reading_change(field, value):
    return ArchiveChange(path=f'data/reading/{field}', new_value=value)


def test_legacy_reading_month_is_fixed_on_first_edit():
    changes = [reading_change('ended_on', '2024-03-01')]
    result = prepare_reading_edits(
        reading_document(ended_on='2024-02-29'), changes, '2026-12'
    )
    assert result == [*changes, reading_change('reported_month', '2024-02')]
    assert (
        prepare_reading_edits(
            reading_document(reported_month='2024-01', ended_on='2024-02-29'),
            changes,
            '2026-12',
        )
        == changes
    )
    assert prepare_reading_edits(reading_document(), changes, '2026-12') == [
        *changes,
        reading_change('reported_month', '2026-12'),
    ]


@pytest.mark.parametrize(
    ('field', 'value'),
    [
        ('ended_on', '2025-02-29'),
        ('ended_on', '2024-02-28'),
        ('reported_month', '2024-13'),
        ('reported_month', ''),
    ],
)
def test_invalid_dates_are_rejected_at_the_save_boundary(field, value):
    document = reading_document(started_on='2024-02-29', reported_month='2023-10')
    with pytest.raises(HTTPException, match='422'):
        prepare_reading_edits(document, [reading_change(field, value)], '2026-12')
    assert document == reading_document(
        started_on='2024-02-29', reported_month='2023-10'
    )


@pytest.mark.parametrize('status', ['Reading', 'DNF', 'Planned', None])
def test_only_automatic_totals_clear_when_changing_status(status):
    reported_month = '2024-02'
    changes = [reading_change('status', status)]
    original = reading_document(
        status='Finished',
        pages_read=96,
        reported_month=reported_month,
        page_count_origin={'catalogue': 96},
        selected_edition_pages=96,
    )
    adjusted = prepare_reading_edits(original, changes, None)
    assert adjusted == [
        *changes,
        ArchiveChange(path='data/reading/pages_read', action='remove'),
        ArchiveChange(path='data/reading/page_count_origin', action='remove'),
        reading_change('catalogue_pages_cleared', True),
    ]
    same_count = [*changes, reading_change('pages_read', 96)]
    assert prepare_reading_edits(original, same_count, None) == [
        *same_count,
        reading_change('page_count_origin', {'manual': True}),
        reading_change('catalogue_pages_cleared', False),
    ]


def test_manual_blank_and_no_page_default_on_regular_save():
    document = reading_document(
        status='DNF', reported_month='2024-02', selected_edition_pages=96
    )
    finished = [reading_change('status', 'Finished')]
    assert prepare_reading_edits(document, finished, None) == finished
    clear = [ArchiveChange(path='data/reading/pages_read', action='remove')]
    assert prepare_reading_edits(document, clear, None)[1] == reading_change(
        'page_count_origin', {'manual': True}
    )


def test_raw_replacement_does_not_write_when_the_baseline_changed(tmp_path):
    import json
    from contextlib import contextmanager
    from types import SimpleNamespace

    from nomad_plugin_cawpile.metadata.eln import RawEntryStore
    from nomad_plugin_cawpile.metadata.enrichment import ReviewError

    entry = tmp_path / 'reading.archive.json'
    current = {'data': {'book': {'title': 'Edited in another tab'}}}
    entry.write_text(json.dumps(current))

    @contextmanager
    def read(_mainfile):
        yield json.loads(entry.read_text())

    context = SimpleNamespace(
        update_entry=read,
        upload_files=SimpleNamespace(
            raw_file_object=lambda _mainfile: SimpleNamespace(os_path=str(entry)),
        ),
    )
    store = RawEntryStore(context, entry.name)
    with pytest.raises(ReviewError, match='changed'):
        store.save({'data': {'book': {'title': 'Earlier version'}}}, {'data': {}})
    assert json.loads(entry.read_text()) == current
    new_value = {'data': {'book': {'title': 'Approved replacement'}}}
    store.save(current, new_value)
    assert store.load() == new_value
    assert list(tmp_path.iterdir()) == [entry]
