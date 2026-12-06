from nomad.config.models.plugins import AppEntryPoint
from nomad.config.models.ui import (
    AlignEnum,
    App,
    Axis,
    BreakpointEnum,
    Column,
    Dashboard,
    Format,
    Layout,
    Menu,
    MenuItemHistogram,
    MenuItemTerms,
    ModeEnum,
    QueryModeEnum,
    SearchQuantities,
    WidgetHistogram,
    WidgetTerms,
)

_SCHEMA = 'nomad_plugin_cawpile.schema_packages.schema_package.BookReading'


def _quantity(path: str) -> str:
    return f'data.{path}#{_SCHEMA}'


def _terms(path: str, title: str) -> MenuItemTerms:
    return MenuItemTerms(
        search_quantity=_quantity(path), title=title, query_mode=QueryModeEnum.OR
    )


def _widget_layout(index: int) -> dict[BreakpointEnum, Layout]:
    return {
        breakpoint: Layout(
            x=(index % per_row) * width, y=(index // per_row) * 3, w=width, h=3
        )
        for breakpoint, per_row, width in (
            (BreakpointEnum.SM, 1, 12),
            (BreakpointEnum.MD, 2, 9),
            (BreakpointEnum.LG, 3, 8),
            (BreakpointEnum.XL, 3, 10),
            (BreakpointEnum.XXL, 3, 12),
        )
    }


_SEARCH_FIELDS = (
    'book.title',
    'book.authors.name',
    'book.author_display',
    'book.publisher',
    'book.isbn',
    'book.publication_year',
    'book.work_format',
    'book.main_genre',
    'book.age_category',
    'book.original_language',
    'reading.reporting_month',
    'reading.reporting_year',
    'reading.status',
    'reading.medium',
    'reading.pages_read',
    'reading.hours_listened',
    'reading.language_read_in',
    'reading.is_translated',
    'reading.series_or_standalone',
    'reading.is_reread',
    'rating.mean_score',
    'rating.stars',
    'rating.star_band',
)

app_entry_point = AppEntryPoint(
    name='CAWPILE',
    description='Search reading records and compare CAWPILE ratings.',
    app=App(
        label='CAWPILE',
        path='cawpile',
        category='Reading',
        description='Search reading records and compare CAWPILE ratings.',
        filters_locked={'section_defs.definition_qualified_name': [_SCHEMA]},
        search_quantities=SearchQuantities(
            include=[_quantity(path) for path in _SEARCH_FIELDS]
        ),
        columns=[
            Column(
                search_quantity=_quantity('book.title'), title='Title', selected=True
            ),
            Column(
                search_quantity=_quantity('book.author_display'),
                title='Authors',
                selected=True,
            ),
            Column(
                search_quantity=_quantity('reading.reporting_month'),
                title='Reporting month',
                selected=True,
            ),
            Column(
                search_quantity=_quantity('reading.status'),
                title='Status',
                selected=True,
            ),
            Column(
                search_quantity=_quantity('book.main_genre'),
                title='Main genre',
                selected=True,
            ),
            Column(
                search_quantity=_quantity('reading.medium'),
                title='Reading medium',
                selected=True,
            ),
            Column(
                search_quantity=_quantity('reading.pages_read'),
                title='Pages read',
                selected=True,
                align=AlignEnum.RIGHT,
                format=Format(mode=ModeEnum.SEPARATORS, decimals=0),
            ),
            Column(
                search_quantity=_quantity('rating.mean_score'),
                title='CAWPILE score (/10)',
                selected=True,
                align=AlignEnum.RIGHT,
                format=Format(mode=ModeEnum.STANDARD, decimals=2),
            ),
            Column(
                search_quantity=_quantity('rating.stars'),
                title='Stars (/5)',
                selected=True,
                align=AlignEnum.RIGHT,
                format=Format(mode=ModeEnum.STANDARD, decimals=1),
            ),
        ],
        menu=Menu(
            title='Filters',
            items=[
                Menu(
                    title='Reading',
                    items=[
                        MenuItemHistogram(
                            title='Reporting year',
                            x=Axis(search_quantity=_quantity('reading.reporting_year')),
                            show_statistics=False,
                        ),
                        _terms('reading.reporting_month', 'Reporting month'),
                        _terms('reading.status', 'Status'),
                        _terms('reading.medium', 'Reading medium'),
                        _terms('reading.language_read_in', 'Language read in'),
                        _terms('reading.is_translated', 'Translated'),
                        _terms('reading.series_or_standalone', 'Series or standalone'),
                        _terms('reading.is_reread', 'Reread'),
                    ],
                ),
                Menu(
                    title='Book',
                    items=[
                        _terms('book.title', 'Title'),
                        _terms('book.authors.name', 'Author'),
                        _terms('book.publisher', 'Publisher'),
                        _terms('book.main_genre', 'Main genre'),
                        _terms('book.age_category', 'Age category'),
                        _terms('book.work_format', 'Book format'),
                        _terms('book.original_language', 'Original language'),
                    ],
                ),
                Menu(
                    title='Rating',
                    items=[
                        MenuItemHistogram(
                            title='CAWPILE score (/10)',
                            x=Axis(search_quantity=_quantity('rating.mean_score')),
                        ),
                        _terms('rating.star_band', 'Stars (/5)'),
                    ],
                ),
            ],
        ),
        dashboard=Dashboard(
            widgets=[
                WidgetTerms(
                    title='Reading records by month',
                    search_quantity=_quantity('reading.reporting_month'),
                    show_input=False,
                    query_mode=QueryModeEnum.OR,
                    layout=_widget_layout(0),
                ),
                WidgetTerms(
                    title='Main genre',
                    search_quantity=_quantity('book.main_genre'),
                    show_input=False,
                    query_mode=QueryModeEnum.OR,
                    layout=_widget_layout(1),
                ),
                WidgetTerms(
                    title='Reading medium',
                    search_quantity=_quantity('reading.medium'),
                    show_input=False,
                    query_mode=QueryModeEnum.OR,
                    layout=_widget_layout(2),
                ),
                WidgetTerms(
                    title='Star ratings (/5)',
                    search_quantity=_quantity('rating.star_band'),
                    show_input=False,
                    query_mode=QueryModeEnum.OR,
                    layout=_widget_layout(3),
                ),
                WidgetHistogram(
                    title='Pages read',
                    x=Axis(search_quantity=_quantity('reading.pages_read')),
                    autorange=True,
                    n_bins=20,
                    layout=_widget_layout(4),
                ),
            ]
        ),
    ),
)
