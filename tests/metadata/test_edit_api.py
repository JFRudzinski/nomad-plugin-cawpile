from nomad.app.v1.routers.entries import ArchiveChange

from nomad_plugin_cawpile.metadata.edit_api import (
    BOOK_SCHEMA,
    disown_edited_book_fields,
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


def test_raw_replacement_does_not_write_when_the_baseline_changed(tmp_path):
    import json
    from contextlib import contextmanager
    from types import SimpleNamespace

    import pytest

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
