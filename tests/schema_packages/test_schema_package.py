import json
from pathlib import Path

import pytest
from nomad.client import normalize_all, parse
from nomad.datamodel import EntryArchive
from nomad.utils import get_logger

from nomad_plugin_cawpile.schema_packages.schema_package import (
    BookDetails,
    BookMetadataLookup,
    BookReading,
    CAWPILERating,
    ReadingDetails,
)

FACETS = (
    'characters',
    'atmosphere',
    'writing',
    'plot',
    'intrigue',
    'logic',
    'enjoyment',
)
LOGGER = get_logger(__name__)


def test_lookup_title_defaults_to_book_title_and_preserves_an_override():
    reading = BookReading(
        book=BookDetails(title='Human Acts'), metadata_lookup=BookMetadataLookup()
    )
    reading.normalize(EntryArchive(), LOGGER)
    assert reading.metadata_lookup.query_title == 'Human Acts'
    reading.metadata_lookup.query_title = 'A different title'
    reading.normalize(EntryArchive(), LOGGER)
    assert reading.metadata_lookup.query_title == 'A different title'


def test_search_form_hides_rare_inputs_and_manual_candidate_numbers():
    hidden = BookMetadataLookup.m_def.a_display.visible.exclude
    assert {
        'query_isbn',
        'query_language',
        'query_publisher',
        'selected_candidate',
        'workflow_id',
        'more_options',
    } <= set(hidden)
    assert 'query_title' not in hidden and 'query_author' not in hidden


def test_reading_archive():
    fixture = Path(__file__).parents[1] / 'data/test.archive.yaml'
    archive = parse(str(fixture))[0]
    normalize_all(archive)

    reading = archive.data
    assert isinstance(reading, BookReading)
    assert reading.book.title == 'The Lantern Observatory'
    assert [author.name for author in reading.book.authors] == [
        'Avery Vale',
        'Riley Strand',
    ]
    assert reading.book.author_display == 'Avery Vale, Riley Strand'
    assert reading.book.publication_year_term == str(reading.book.publication_year)
    assert (reading.book.catalog_page_count, reading.reading.pages_read) == (280, 260)
    assert (
        reading.reading.days_read,
        reading.reading.reporting_month,
        reading.reading.reporting_year,
    ) == (4, '2026-03', 2026)
    assert reading.reading.is_translated is False
    assert (
        reading.rating.mean_score,
        reading.rating.stars,
        reading.rating.star_band,
    ) == (
        7.0,
        4.0,
        '4.0',
    )


def test_empty_draft_created_from_schema(tmp_path):
    mainfile = tmp_path / 'draft.archive.json'
    mainfile.write_text(
        json.dumps({'data': {'m_def': BookReading.m_def.qualified_name()}})
    )

    archive = parse(str(mainfile))[0]
    normalize_all(archive)

    assert isinstance(archive.data, BookReading)
    assert archive.data.book is None or archive.data.book.title is None
    assert archive.data.rating is None or archive.data.rating.stars is None


@pytest.mark.parametrize(
    ('total', 'stars'),
    [
        (7, 1.0),
        (11, 1.0),
        (12, 1.5),
        (16, 1.5),
        (17, 2.0),
        (23, 2.0),
        (24, 2.5),
        (32, 2.5),
        (33, 3.0),
        (40, 3.0),
        (41, 3.5),
        (48, 3.5),
        (49, 4.0),
        (55, 4.0),
        (56, 4.5),
        (62, 4.5),
        (63, 5.0),
        (70, 5.0),
    ],
)
def test_workbook_half_star_thresholds(total, stars):
    whole, remainder = divmod(total, len(FACETS))
    scores = {facet: whole + (i < remainder) for i, facet in enumerate(FACETS)}
    rating = CAWPILERating(**scores)

    rating.normalize(EntryArchive(), LOGGER)

    assert rating.mean_score == total / len(FACETS)
    assert rating.stars == stars
    assert rating.star_band == f'{stars:.1f}'


@pytest.mark.parametrize('invalid_score', [None, 0, 11])
def test_invalid_or_incomplete_scores_clear_derived_values(invalid_score):
    rating = CAWPILERating(**dict.fromkeys(FACETS, 8))
    archive = EntryArchive()
    rating.normalize(archive, LOGGER)
    assert rating.star_band == '4.5'

    rating.enjoyment = invalid_score
    rating.normalize(archive, LOGGER)

    assert rating.mean_score is None
    assert rating.stars is None
    assert rating.star_band is None
    assert rating.whole_star_band is None


@pytest.mark.parametrize('total', range(7, 71))
def test_workbook_whole_stars_for_every_possible_score(total):
    whole, remainder = divmod(total, len(FACETS))
    rating = CAWPILERating(
        **{facet: whole + (i < remainder) for i, facet in enumerate(FACETS)}
    )

    rating.normalize(EntryArchive(), LOGGER)

    # The workbook uses a separate whole-star scale, rather than rounding its
    # half stars. These are the score-total boundaries for seven integer facets.
    expected = sum(total >= boundary for boundary in (8, 17, 33, 49, 63))
    assert rating.whole_star_band == str(expected)


def test_publication_year_terms_follow_edits():
    reading = BookReading(book={'publication_year': 2020})
    reading.book.normalize(EntryArchive(), LOGGER)
    assert reading.book.publication_year_term == '2020'

    reading.book.publication_year = 2026
    reading.book.normalize(EntryArchive(), LOGGER)
    assert reading.book.publication_year_term == '2026'

    reading.book.publication_year = None
    reading.book.normalize(EntryArchive(), LOGGER)
    assert reading.book.publication_year_term is None


@pytest.mark.parametrize('invalid_score', [True, 7.5])
def test_facet_rejects_non_integer_values(invalid_score):
    with pytest.raises(ValueError):
        CAWPILERating(enjoyment=invalid_score)


def test_reporting_month_and_duration_follow_edits():
    reading = ReadingDetails(
        status='DNF', started_on='2026-02-28', ended_on='2026-02-28'
    )
    archive = EntryArchive()
    reading.normalize(archive, LOGGER)
    assert (reading.days_read, reading.reporting_month) == (1, '2026-02')

    reading.ended_on = '2026-03-01'
    reading.normalize(archive, LOGGER)
    assert (reading.days_read, reading.reporting_month) == (2, '2026-03')

    reading.reported_month = '2025-12'
    reading.started_on = '2026-03-02'
    reading.normalize(archive, LOGGER)
    assert reading.days_read is None
    assert (reading.reporting_month, reading.reporting_year) == ('2025-12', 2025)

    reading.reported_month = None
    reading.ended_on = None
    reading.normalize(archive, LOGGER)
    assert reading.reporting_month is None
    assert reading.reporting_year is None
