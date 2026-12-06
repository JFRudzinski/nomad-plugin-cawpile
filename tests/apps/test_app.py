from nomad.config.models.ui import WidgetHistogram, WidgetTerms

from nomad_plugin_cawpile.apps import app_entry_point
from nomad_plugin_cawpile.schema_packages.schema_package import BookReading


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
            'reading.reporting_month',
            'book.main_genre',
            'reading.medium',
            'rating.star_band',
        )
    }
    assert {
        widget.x.search_quantity
        for widget in widgets
        if isinstance(widget, WidgetHistogram)
    } == {f'data.reading.pages_read#{schema}'}
