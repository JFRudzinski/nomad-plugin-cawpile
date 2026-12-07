from datetime import date
from typing import TYPE_CHECKING

from nomad.datamodel.data import ArchiveSection, EntryData, UseCaseElnCategory
from nomad.metainfo import MEnum, Quantity, SchemaPackage, Section, SubSection
from nomad.metainfo.data_type import m_int32

if TYPE_CHECKING:
    from nomad.datamodel import EntryArchive
    from structlog.stdlib import BoundLogger


m_package = SchemaPackage()

_FACETS = (
    'characters',
    'atmosphere',
    'writing',
    'plot',
    'intrigue',
    'logic',
    'enjoyment',
)
_MIN_FACET_SCORE = 1
_MAX_FACET_SCORE = 10

# The CAWPILE workbook compares the unrounded mean to exclusive upper bounds.
_HALF_STAR_THRESHOLDS = (
    (1.65, 1.0),
    (2.299, 1.5),
    (3.4, 2.0),
    (4.599, 2.5),
    (5.75, 3.0),
    (7.0, 3.5),
    (7.95, 4.0),
    (9.0, 4.5),
)


def _calendar_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return None
    return day if day.isoformat() == value else None


def _score_quantity(label: str, description: str) -> Quantity:
    return Quantity(
        type=m_int32().no_auto_conversion(),
        label=label,
        description=description,
        a_eln={
            'component': 'NumberEditQuantity',
            'minValue': _MIN_FACET_SCORE,
            'maxValue': _MAX_FACET_SCORE,
        },
    )


class BookAuthor(ArchiveSection):
    m_def = Section(label='Author')

    name = Quantity(
        type=str,
        description='Author name as credited for this book.',
        a_eln={'component': 'StringEditQuantity'},
    )


class BookDetails(ArchiveSection):
    m_def = Section(
        label='Book metadata',
        a_display={'visible': {'exclude': ['author_display', 'publication_year_term']}},
    )

    title = Quantity(type=str, a_eln={'component': 'StringEditQuantity'})
    authors = SubSection(section_def=BookAuthor, repeats=True)
    author_display = Quantity(
        type=str,
        description='Author names in entry order for the search results table.',
    )
    publisher = Quantity(type=str, a_eln={'component': 'StringEditQuantity'})
    isbn = Quantity(
        type=str,
        label='ISBN',
        description='ISBN-10 or ISBN-13 for this edition, if available.',
        a_eln={'component': 'StringEditQuantity'},
    )
    publication_year = Quantity(
        type=int, a_eln={'component': 'NumberEditQuantity', 'minValue': 1}
    )
    publication_year_term = Quantity(
        type=str, description='Publication year as an exact dashboard term.'
    )
    work_format = Quantity(
        type=MEnum(
            'Novel',
            'Short Stories',
            'Novella',
            'Manga',
            'Graphic Novel',
            'Comic',
            'Non-fiction',
            'Essay',
            'Poems',
            'Play',
            'Other',
        ),
        label='Book format',
        description='Form of the book, such as a novel or comic.',
        a_eln={'component': 'EnumEditQuantity'},
    )
    main_genre = Quantity(type=str, a_eln={'component': 'StringEditQuantity'})
    subgenre = Quantity(
        type=str, label='Notable subgenre', a_eln={'component': 'StringEditQuantity'}
    )
    age_category = Quantity(
        type=MEnum("Children's", 'Middle Grade', 'Young adult', 'New adult', 'Adult'),
        a_eln={'component': 'EnumEditQuantity'},
    )
    original_language = Quantity(type=str, a_eln={'component': 'StringEditQuantity'})
    translator = Quantity(type=str, a_eln={'component': 'StringEditQuantity'})
    catalog_page_count = Quantity(
        type=int,
        description='Total pages in the edition.',
        a_eln={'component': 'NumberEditQuantity', 'minValue': 1},
    )

    def normalize(self, archive: 'EntryArchive', logger: 'BoundLogger') -> None:
        super().normalize(archive, logger)
        authors = [author.name.strip() for author in self.authors if author.name]
        self.author_display = ', '.join(filter(None, authors)) or None
        self.publication_year_term = (
            str(self.publication_year) if self.publication_year is not None else None
        )


class ReadingDetails(ArchiveSection):
    m_def = Section(label='Reading details')

    status = Quantity(
        type=MEnum('Planned', 'Reading', 'Finished', 'DNF'),
        description='Use DNF for a book you stopped before finishing.',
        a_eln={'component': 'EnumEditQuantity'},
    )
    started_on = Quantity(
        type=str,
        label='Date started',
        description='Calendar date in YYYY-MM-DD format.',
        a_eln={'component': 'StringEditQuantity'},
    )
    ended_on = Quantity(
        type=str,
        label='Date finished or stopped',
        description='Calendar date in YYYY-MM-DD format.',
        a_eln={'component': 'StringEditQuantity'},
    )
    reported_month = Quantity(
        type=str,
        label='Reporting month override',
        description=(
            'Optional YYYY-MM value. Leave it blank to group the entry by its finish '
            'or stop date.'
        ),
        a_eln={'component': 'StringEditQuantity'},
    )
    reporting_month = Quantity(
        type=str, description='Month used in the reading dashboard (YYYY-MM).'
    )
    reporting_year = Quantity(type=int, description='Year of the reporting month.')
    days_read = Quantity(
        type=int, label='Reading days', description='Days from start to end, inclusive.'
    )
    medium = Quantity(
        type=MEnum('Physical', 'E-book', 'Audiobook', 'Mixed media'),
        label='Reading medium',
        a_eln={'component': 'EnumEditQuantity'},
    )
    pages_read = Quantity(
        type=int, a_eln={'component': 'NumberEditQuantity', 'minValue': 0}
    )
    hours_listened = Quantity(
        type=float, a_eln={'component': 'NumberEditQuantity', 'minValue': 0}
    )
    dnf_reason = Quantity(
        type=str, label='DNF reason', a_eln={'component': 'StringEditQuantity'}
    )
    acquisition = Quantity(
        type=str, label='Acquired', a_eln={'component': 'StringEditQuantity'}
    )
    is_reread = Quantity(
        type=bool, label='Reread', a_eln={'component': 'BoolEditQuantity'}
    )
    series_or_standalone = Quantity(
        type=MEnum('Series', 'Standalone'),
        label='Series or standalone',
        a_eln={'component': 'EnumEditQuantity'},
    )
    series_started = Quantity(type=bool, a_eln={'component': 'BoolEditQuantity'})
    series_continued = Quantity(type=bool, a_eln={'component': 'BoolEditQuantity'})
    series_finished = Quantity(type=bool, a_eln={'component': 'BoolEditQuantity'})
    series_dnf = Quantity(
        type=bool, label='Series DNF', a_eln={'component': 'BoolEditQuantity'}
    )
    language_read_in = Quantity(type=str, a_eln={'component': 'StringEditQuantity'})
    is_translated = Quantity(
        type=bool, label='Translated book', a_eln={'component': 'BoolEditQuantity'}
    )

    def normalize(self, archive: 'EntryArchive', logger: 'BoundLogger') -> None:
        super().normalize(archive, logger)
        start = _calendar_date(self.started_on)
        end = _calendar_date(self.ended_on)
        if self.started_on and start is None:
            logger.warning('Date started must use YYYY-MM-DD.')
        if self.ended_on and end is None:
            logger.warning('Date finished or stopped must use YYYY-MM-DD.')

        self.days_read = None
        if start is not None and end is not None:
            if end >= start:
                self.days_read = (end - start).days + 1
            else:
                logger.warning('Date finished or stopped is earlier than date started.')

        override = None
        if self.reported_month:
            override = _calendar_date(f'{self.reported_month}-01')
            if override is None:
                logger.warning('Reporting month override must use YYYY-MM.')
        reporting_date = override or end
        self.reporting_month = (
            reporting_date.isoformat()[:7] if reporting_date else None
        )
        self.reporting_year = reporting_date.year if reporting_date else None


class CAWPILERating(ArchiveSection):
    m_def = Section(
        label='CAWPILE rating',
        a_display={'visible': {'exclude': ['star_band', 'whole_star_band']}},
    )

    rubric = Quantity(
        type=MEnum('Fiction', 'Non-fiction', 'Comics'),
        description='Choose which facet guidance applies to the book.',
        a_eln={'component': 'EnumEditQuantity'},
    )
    characters = _score_quantity(
        'C · Characters',
        'Rate the characters. For non-fiction, consider credibility and research.',
    )
    atmosphere = _score_quantity(
        'A · Atmosphere',
        'Rate the atmosphere. For non-fiction, consider authenticity and uniqueness. '
        'For comics, consider the art style.',
    )
    writing = _score_quantity(
        'W · Writing',
        'Rate the writing. For non-fiction, consider readability as well.',
    )
    plot = _score_quantity(
        'P · Plot', 'Rate the plot. For non-fiction, consider its personal impact.'
    )
    intrigue = _score_quantity(
        'I · Intrigue', 'Rate how much the work held your interest.'
    )
    logic = _score_quantity(
        'L · Logic', 'Rate the logic. For non-fiction, consider how informative it was.'
    )
    enjoyment = _score_quantity('E · Enjoyment', 'Rate how much you enjoyed the work.')
    mean_score = Quantity(
        type=float,
        label='CAWPILE mean',
        description='Mean of the seven scores, out of 10.',
    )
    stars = Quantity(
        type=float,
        label='Half-star rating',
        description='Rating out of five stars using the CAWPILE half-star thresholds.',
    )
    star_band = Quantity(
        type=str, description='Exact half-star bucket for the dashboard.'
    )
    whole_star_band = Quantity(
        type=str,
        description=(
            'Whole-star bucket from the workbook, independently of half stars. '
            'A mean of 1.0 has bucket 0, as in the workbook.'
        ),
    )

    def normalize(self, archive: 'EntryArchive', logger: 'BoundLogger') -> None:
        super().normalize(archive, logger)
        scores = [getattr(self, facet) for facet in _FACETS]
        self.mean_score = None
        self.stars = None
        self.star_band = None
        self.whole_star_band = None
        if not all(
            type(score) is int and _MIN_FACET_SCORE <= score <= _MAX_FACET_SCORE
            for score in scores
        ):
            return

        self.mean_score = sum(scores) / len(scores)
        self.stars = next(
            (
                stars
                for upper_bound, stars in _HALF_STAR_THRESHOLDS
                if self.mean_score < upper_bound
            ),
            5.0,
        )
        self.star_band = f'{self.stars:.1f}'
        # Match the workbook's inclusive ranges, including its zero-star result
        # below 1.1. Valid means are multiples of 1/7, outside the gaps.
        self.whole_star_band = next(
            (
                str(stars)
                for lower, upper, stars in (
                    (1.1, 2.29, 1),
                    (2.3, 4.59, 2),
                    (4.6, 6.99, 3),
                    (7.0, 8.99, 4),
                    (9.0, 10.0, 5),
                )
                if lower <= self.mean_score <= upper
            ),
            '0',
        )


class ReadingTracking(ArchiveSection):
    m_def = Section(label='Additional tracking')

    is_book_club_read = Quantity(
        type=bool, label='Book club read', a_eln={'component': 'BoolEditQuantity'}
    )
    book_club = Quantity(type=str, a_eln={'component': 'StringEditQuantity'})
    is_readathon_read = Quantity(
        type=bool, label='Readathon read', a_eln={'component': 'BoolEditQuantity'}
    )
    readathon = Quantity(type=str, a_eln={'component': 'StringEditQuantity'})
    reviewed = Quantity(type=bool, a_eln={'component': 'BoolEditQuantity'})
    notes = Quantity(type=str, a_eln={'component': 'RichTextEditQuantity'})
    lgbtq_representation = Quantity(
        type=MEnum('Main Character', 'Present', 'Absent'),
        label='LGBTQ+ representation',
        a_eln={'component': 'EnumEditQuantity'},
    )
    lgbtq_representation_details = Quantity(
        type=str,
        label='LGBTQ+ representation details',
        a_eln={'component': 'StringEditQuantity'},
    )
    disability_representation = Quantity(
        type=MEnum('Main Character', 'Present', 'Absent'),
        a_eln={'component': 'EnumEditQuantity'},
    )
    disability_representation_details = Quantity(
        type=str, a_eln={'component': 'StringEditQuantity'}
    )
    author_familiarity = Quantity(
        type=MEnum('New author', 'Read from before'),
        label='New to me author',
        a_eln={'component': 'EnumEditQuantity'},
    )
    author_is_poc = Quantity(
        type=MEnum('Yes', 'No', 'Unknown'),
        label='Author is a person of color',
        a_eln={'component': 'EnumEditQuantity'},
    )
    author_identity_details = Quantity(
        type=str, a_eln={'component': 'StringEditQuantity'}
    )
    author_gender = Quantity(
        type=str, label='Written by', a_eln={'component': 'StringEditQuantity'}
    )
    author_nationality = Quantity(type=str, a_eln={'component': 'StringEditQuantity'})


class BookReading(EntryData):
    """One reading of a book, with optional CAWPILE scores."""

    m_def = Section(
        label='CAWPILE Book Reading',
        categories=[UseCaseElnCategory],
        a_template={'book': {}, 'reading': {}, 'rating': {}, 'tracking': {}},
    )

    book = SubSection(section_def=BookDetails)
    reading = SubSection(section_def=ReadingDetails)
    rating = SubSection(section_def=CAWPILERating)
    tracking = SubSection(section_def=ReadingTracking)


m_package.__init_metainfo__()
