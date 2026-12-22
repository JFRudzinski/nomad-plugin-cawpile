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
        search_quantity=_quantity(path),
        title=title,
        query_mode=QueryModeEnum.OR,
        options=5,
    )


# Rows follow the user's reviewed arrangement. The top histogram spans two
# columns, and the final four cards use balanced pairs to avoid a lone card.
_DASHBOARD_ROWS = (
    ('reading.reporting_month', 'book.main_genre'),
    ('book.publication_year_term', 'reading.medium', 'reading.acquisition'),
    ('reading.series_or_standalone', 'reading.language_read_in', 'rating.star_band'),
    ('book.authors.name', 'book.publisher', 'book.work_format'),
    (
        'tracking.author_is_poc',
        'tracking.author_identity_details',
        'rating.whole_star_band',
    ),
    (
        'tracking.author_nationality',
        'tracking.lgbtq_representation',
        'book.age_category',
    ),
    ('reading.pages_read', 'reading.hours_listened', 'reading.is_reread'),
    ('tracking.lgbtq_representation_details', 'book.original_language'),
    ('tracking.author_familiarity', 'tracking.author_gender'),
)
_DASHBOARD_ORDER = tuple(path for row in _DASHBOARD_ROWS for path in row)


def _dashboard_layouts() -> dict[str, dict[BreakpointEnum, Layout]]:
    layouts = {path: {} for path in _DASHBOARD_ORDER}
    for breakpoint, columns in (
        (BreakpointEnum.SM, 12),
        (BreakpointEnum.MD, 18),
        (BreakpointEnum.LG, 24),
        (BreakpointEnum.XL, 30),
        (BreakpointEnum.XXL, 36),
    ):
        if breakpoint == BreakpointEnum.SM:
            rows = [(path,) for path in _DASHBOARD_ORDER]
        elif breakpoint == BreakpointEnum.MD:
            rows = [(_DASHBOARD_ORDER[0],), (_DASHBOARD_ORDER[1],)] + [
                _DASHBOARD_ORDER[index : index + 2]
                for index in range(2, len(_DASHBOARD_ORDER), 2)
            ]
        else:
            rows = _DASHBOARD_ROWS
        y = 0
        for row in rows:
            height = 7 if 'book.main_genre' in row else 5
            weights = (2, 1) if row == _DASHBOARD_ROWS[0] else (1,) * len(row)
            x = 0
            for path, weight in zip(row, weights, strict=True):
                width = columns * weight // sum(weights)
                layouts[path][breakpoint] = Layout(x=x, y=y, w=width, h=height)
                x += width
            y += height
    return layouts


_WIDGET_LAYOUTS = _dashboard_layouts()


def _widget_layout(path: str) -> dict[BreakpointEnum, Layout]:
    return _WIDGET_LAYOUTS[path]


# Every populated workbook pie chart has a corresponding Terms widget. Numeric
# page and listening-hour plots use histograms and can be filtered by month.
_TERM_WIDGETS = (
    ('book.main_genre', 'Main genre'),
    ('rating.star_band', 'Half-star ratings (/5)'),
    ('rating.whole_star_band', 'Whole-star ratings (/5)'),
    ('reading.medium', 'Reading medium'),
    ('book.work_format', 'Book format'),
    ('book.age_category', 'Age category'),
    ('book.publication_year_term', 'Original publication year'),
    ('reading.acquisition', 'How you got it'),
    ('reading.is_reread', 'Rereads'),
    ('reading.series_or_standalone', 'Series or standalone'),
    ('reading.language_read_in', 'Language read in'),
    ('book.original_language', 'Original language'),
    ('book.authors.name', 'Books per author'),
    ('book.publisher', 'Books per publisher'),
    ('tracking.author_familiarity', 'New or returning author'),
    ('tracking.author_is_poc', 'POC author'),
    ('tracking.author_identity_details', 'Author identity breakdown'),
    ('tracking.author_gender', 'Written by'),
    ('tracking.author_nationality', 'Author nationality'),
    ('tracking.lgbtq_representation', 'LGBTQ+ representation'),
    ('tracking.lgbtq_representation_details', 'LGBTQ+ representation breakdown'),
)


def _histogram(path: str, title: str) -> MenuItemHistogram:
    return MenuItemHistogram(
        title=title, x=Axis(search_quantity=_quantity(path)), autorange=True
    )


_FILTER_GROUPS = (
    Menu(
        title='Reading',
        items=[
            _histogram('reading.reporting_year', 'Reporting year'),
            _terms('reading.reporting_month', 'Reporting month'),
            _terms('reading.status', 'Status / DNF'),
            _terms('reading.dnf_reason', 'DNF reason'),
            _terms('reading.medium', 'Reading medium'),
            _histogram('reading.pages_read', 'Pages read / book length'),
            _histogram('reading.hours_listened', 'Hours listened'),
            _terms('reading.acquisition', 'How you got it'),
            _terms('reading.language_read_in', 'Language read in'),
            _terms('reading.is_translated', 'Translated'),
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
            _terms('book.subgenre', 'Notable subgenre'),
            _terms('book.age_category', 'Age category'),
            _terms('book.work_format', 'Book format'),
            _terms('book.publication_year_term', 'Original publication year'),
            _histogram('book.publication_year', 'Original publication year range'),
            _terms('book.original_language', 'Original language'),
        ],
    ),
    Menu(
        title='Rating',
        items=[
            _histogram('rating.mean_score', 'CAWPILE score (/10)'),
            _terms('rating.star_band', 'Half-star ratings (/5)'),
            _terms('rating.whole_star_band', 'Whole-star ratings (/5)'),
        ],
    ),
    Menu(
        title='Author',
        items=[
            _terms('tracking.author_familiarity', 'New or returning author'),
            _terms('tracking.author_is_poc', 'POC author'),
            _terms('tracking.author_identity_details', 'Author identity breakdown'),
            _terms('tracking.author_gender', 'Written by'),
            _terms('tracking.author_nationality', 'Nationality'),
        ],
    ),
    Menu(
        title='Representation',
        items=[
            _terms('tracking.lgbtq_representation', 'LGBTQ+ representation'),
            _terms('tracking.lgbtq_representation_details', 'LGBTQ+ breakdown'),
            _terms('tracking.disability_representation', 'Disability representation'),
            _terms(
                'tracking.disability_representation_details', 'Disability breakdown'
            ),
        ],
    ),
    Menu(
        title='Series and activities',
        items=[
            _terms('reading.series_or_standalone', 'Series or standalone'),
            _terms('reading.series_started', 'Series started'),
            _terms('reading.series_continued', 'Series continued'),
            _terms('reading.series_finished', 'Series finished'),
            _terms('reading.series_dnf', 'Series DNF'),
            _terms('tracking.is_book_club_read', 'Book club read'),
            _terms('tracking.book_club', 'Book club'),
            _terms('tracking.is_readathon_read', 'Readathon read'),
            _terms('tracking.readathon', 'Readathon'),
            _terms('tracking.reviewed', 'Reviewed'),
        ],
    ),
)

_SEARCH_QUANTITIES = sorted(
    {_quantity(path) for path, _ in _TERM_WIDGETS}
    | {_quantity(path) for path in ('book.author_display', 'book.isbn', 'rating.stars')}
    | {
        item.search_quantity
        if isinstance(item, MenuItemTerms)
        else item.x.search_quantity
        for group in _FILTER_GROUPS
        for item in group.items
    }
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
        search_quantities=SearchQuantities(include=_SEARCH_QUANTITIES),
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
        menu=Menu(title='Filters', items=list(_FILTER_GROUPS)),
        dashboard=Dashboard(
            widgets=[
                WidgetHistogram(
                    title='Reading records per month',
                    description=(
                        'Counts in calendar-month bins, including DNFs and zero-count '
                        'months. Opens on the latest 12 months in the reading log. '
                        'Use the window controls to explore other months, or select '
                        'a bar to filter records.'
                    ),
                    x=Axis(search_quantity=_quantity('reading.reporting_month')),
                    show_input=False,
                    n_bins=12,
                    layout=_widget_layout('reading.reporting_month'),
                ),
                *[
                    WidgetTerms(
                        title=title,
                        search_quantity=_quantity(path),
                        show_input=False,
                        query_mode=QueryModeEnum.OR,
                        layout=_widget_layout(path),
                    )
                    for path, title in _TERM_WIDGETS
                ],
                WidgetHistogram(
                    title='Pages read / book length',
                    x=Axis(search_quantity=_quantity('reading.pages_read')),
                    autorange=True,
                    n_bins=20,
                    layout=_widget_layout('reading.pages_read'),
                ),
                WidgetHistogram(
                    title='Hours listened',
                    x=Axis(search_quantity=_quantity('reading.hours_listened')),
                    autorange=True,
                    n_bins=20,
                    layout=_widget_layout('reading.hours_listened'),
                ),
            ]
        ),
    ),
)
