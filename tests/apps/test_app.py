from nomad.config.models.ui import MenuItemTerms, WidgetHistogram, WidgetTerms

from nomad_plugin_cawpile.apps import app_entry_point
from nomad_plugin_cawpile.schema_packages.schema_package import BookReading

EXPECTED_TERM_OPTIONS = 5


def test_app_search_is_scoped_to_book_readings():
    app = app_entry_point.app
    schema = BookReading.m_def.qualified_name()

    assert app.label == 'CAWPILE'
    assert app.path == 'cawpile'
    assert app.filters_locked == {'section_defs.definition_qualified_name': [schema]}
    assert [column.search_quantity for column in app.columns if column.selected] == [
        f'data.{path}#{schema}'
        for path in (
            'book.title',
            'book.author_display',
            'reading.reporting_month',
            'reading.status',
            'book.main_genre',
            'reading.medium',
            'reading.pages_read',
            'rating.mean_score',
            'rating.stars',
        )
    ]
    assert f'data.book.authors.name#{schema}' in app.search_quantities.include


def test_app_dashboard_uses_indexed_reading_quantities():
    widgets = app_entry_point.app.dashboard.widgets
    schema = BookReading.m_def.qualified_name()

    assert {
        widget.search_quantity for widget in widgets if isinstance(widget, WidgetTerms)
    } == {
        f'data.{path}#{schema}'
        for path in (
            'book.main_genre',
            'reading.medium',
            'rating.star_band',
            'rating.whole_star_band',
            'book.work_format',
            'book.age_category',
            'book.publication_year_term',
            'reading.acquisition',
            'reading.is_reread',
            'reading.series_or_standalone',
            'reading.language_read_in',
            'book.original_language',
            'book.authors.name',
            'book.publisher',
            'tracking.author_familiarity',
            'tracking.author_is_poc',
            'tracking.author_identity_details',
            'tracking.author_gender',
            'tracking.author_nationality',
            'tracking.lgbtq_representation',
            'tracking.lgbtq_representation_details',
        )
    }
    assert {
        widget.x.search_quantity
        for widget in widgets
        if isinstance(widget, WidgetHistogram)
    } == {
        f'data.reading.reporting_month#{schema}',
        f'data.reading.pages_read#{schema}',
        f'data.reading.hours_listened#{schema}',
    }


def test_workbook_dimensions_are_available_as_filters():
    app = app_entry_point.app
    schema = BookReading.m_def.qualified_name()
    filters = {
        item.search_quantity
        if isinstance(item, MenuItemTerms)
        else item.x.search_quantity
        for group in app.menu.items
        for item in group.items
    }
    # Month plus status covers monthly DNF counts. Month plus pages or hours
    # provides the inputs to the workbook's monthly total plots.
    assert {
        f'data.{path}#{schema}'
        for path in (
            'reading.reporting_month',
            'reading.status',
            'reading.pages_read',
            'reading.hours_listened',
            'reading.dnf_reason',
            'reading.series_started',
            'reading.series_continued',
            'reading.series_finished',
            'reading.series_dnf',
            'tracking.is_book_club_read',
            'tracking.book_club',
            'tracking.is_readathon_read',
            'tracking.readathon',
            'tracking.disability_representation',
            'tracking.disability_representation_details',
        )
    } <= filters
    assert filters <= set(app.search_quantities.include)
    assert all(
        item.options == EXPECTED_TERM_OPTIONS
        for group in app.menu.items
        for item in group.items
        if isinstance(item, MenuItemTerms)
    )
