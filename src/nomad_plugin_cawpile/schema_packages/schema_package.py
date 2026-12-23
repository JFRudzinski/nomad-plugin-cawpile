from typing import TYPE_CHECKING

from nomad.datamodel.data import ArchiveSection, EntryData, UseCaseElnCategory
from nomad.metainfo import JSON, MEnum, Quantity, SchemaPackage, Section, SubSection
from nomad.metainfo.data_type import m_int32

from nomad_plugin_cawpile.reading import (
    calendar_date,
    calendar_month,
    catalogue_pages_owned,
    reading_date_errors,
)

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


def _lookup_button(label, description):
    return Quantity(
        type=bool,
        description=description,
        a_eln={'component': 'ActionEditQuantity', 'label': label},
    )


class BookClassificationSuggestion(ArchiveSection):
    m_def = Section(
        label='Catalogue suggestion',
        label_quantity='name',
        a_display={'visible': {'exclude': ['suggestion_id']}},
    )
    name = Quantity(type=str)
    evidence = Quantity(type=str, label='Open Library evidence')
    suggestion_id = Quantity(type=str)
    use_suggestion = _lookup_button(
        'Use this suggestion',
        'Fill the suggested classification if its fields are blank. Saved values can be edited directly.',
    )


class BookDetails(ArchiveSection):
    m_def = Section(
        label='Book metadata',
        a_display={
            'visible': {
                'exclude': [
                    'author_display',
                    'publication_year_term',
                    'first_publication_year',
                ]
            }
        },
    )

    title = Quantity(type=str, a_eln={'component': 'StringEditQuantity'})
    catalogue_notice = Quantity(type=str, label='Check retained fields')
    classification_notice = Quantity(type=str, label='Catalogue suggestion status')
    english_title = Quantity(
        type=str,
        description='English title verified from an English-language edition, when available.',
        a_eln={'component': 'StringEditQuantity'},
    )
    work_title = Quantity(
        type=str,
        label='Catalogue work title',
        description='Canonical work title from the catalogue. This can be the original-language title, but the catalogue does not guarantee that it is the original title.',
        a_eln={'component': 'StringEditQuantity'},
    )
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
        type=int,
        label='Original publication year',
        description='First publication year of the work, rather than the year of a translation or reprint. Existing values change only through explicit review.',
        a_eln={'component': 'NumberEditQuantity', 'minValue': 1},
    )
    edition_publication_year = Quantity(
        type=int,
        label='Edition publication year',
        a_eln={'component': 'NumberEditQuantity', 'minValue': 1},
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
    series_name = Quantity(type=str, a_eln={'component': 'StringEditQuantity'})
    series_position = Quantity(
        type=str,
        label='Position in series',
        description='A book number or range within the series, such as 0.5 or 1–3.',
        a_eln={'component': 'StringEditQuantity'},
    )
    genre_suggestions = SubSection(
        section_def=BookClassificationSuggestion,
        repeats=True,
        label='Suggested main genres',
    )
    subgenre_suggestions = SubSection(
        section_def=BookClassificationSuggestion,
        repeats=True,
        label='Suggested subgenres',
    )
    series_suggestions = SubSection(
        section_def=BookClassificationSuggestion, repeats=True, label='Suggested series'
    )
    age_category = Quantity(
        type=MEnum("Children's", 'Middle Grade', 'Young adult', 'New adult', 'Adult'),
        a_eln={'component': 'EnumEditQuantity'},
    )
    original_language = Quantity(
        type=str,
        description='Original language as entered, or a catalogue ISO code when explicitly supplied. Never inferred from the edition language.',
        a_eln={'component': 'StringEditQuantity'},
    )
    edition_language = Quantity(
        type=str,
        label='Edition language (ISO code)',
        description='Language code for a selected catalogue edition; separate from the work’s original language and the language you read in.',
        a_eln={'component': 'StringEditQuantity'},
    )
    first_publication_year = Quantity(
        type=int,
        label='First publication year of work',
        description='First publication of the work, distinct from the selected edition’s publication year.',
        a_eln={'component': 'NumberEditQuantity', 'minValue': 1},
    )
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
    m_def = Section(
        label='Reading details',
        a_display={
            'visible': {
                'exclude': [
                    'reporting_month',
                    'reporting_year',
                    'page_count_origin',
                    'selected_edition_pages',
                    'catalogue_pages_cleared',
                ]
            }
        },
    )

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
        label='Reading month',
        description=(
            'This month groups the entry in your reading charts. It defaults to '
            'the current month. Choose a past month to log an earlier reading.'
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
        type=int,
        description='Enter the pages you read, including a partial count at any status.',
        a_eln={'component': 'NumberEditQuantity', 'minValue': 0},
    )
    pages_notice = Quantity(type=str, label='Pages read note')
    date_notice = Quantity(type=str, label='Reading date issue')
    page_count_origin = Quantity(type=JSON)
    selected_edition_pages = Quantity(type=int)
    catalogue_pages_cleared = Quantity(type=bool)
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
        start = calendar_date(self.started_on)
        end = calendar_date(self.ended_on)
        errors = reading_date_errors(self.m_to_dict())
        for error in errors.values():
            logger.warning(error)
        self.date_notice = ' '.join(errors.values()) or None
        self.days_read = (
            (end - start).days + 1 if start and end and end >= start else None
        )

        reporting_date = calendar_month(self.reported_month) or end
        self.reporting_month = (
            reporting_date.isoformat()[:7] if reporting_date else None
        )
        self.reporting_year = reporting_date.year if reporting_date else None

        notices = []
        if self.status != 'Finished' and catalogue_pages_owned(self.m_to_dict()):
            notices.append(
                'Review the automatic edition total for this unfinished reading.'
            )
        elif self.catalogue_pages_cleared:
            notices.append(
                'Cleared the automatic total because the status is no longer Finished.'
            )
        if self.selected_edition_pages and self.pages_read is None:
            notices.append(
                f'The selected edition lists {self.selected_edition_pages} pages.'
            )
        self.pages_notice = ' '.join(notices) or None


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


class BookLookupCandidate(ArchiveSection):
    m_def = Section(label='Book candidate', label_quantity='name')
    name = Quantity(type=str)
    label = Quantity(type=str, label='Candidate')
    position = Quantity(type=int, label='Candidate number')
    result_fingerprint = Quantity(type=str)
    title = Quantity(type=str)
    english_title = Quantity(type=str)
    work_title = Quantity(type=str, label='Catalogue work title')
    matching_edition_titles = Quantity(type=str, label='Matching edition titles')
    authors = Quantity(type=str)
    translators = Quantity(type=str, label='Translators')
    kind = Quantity(type=str, label='Work or edition')
    record_id = Quantity(type=str, label='Catalogue identifier')
    source_url = Quantity(type=str, label='Source URL')
    publication_year = Quantity(type=int, label='Edition publication year')
    first_publication_year = Quantity(type=int, label='First publication year')
    publication_date = Quantity(type=str, label='Edition publication date')
    publisher = Quantity(type=str)
    isbn = Quantity(type=str, label='ISBN')
    catalog_page_count = Quantity(type=int, label='Catalogue page count')
    language = Quantity(type=str, label='Edition language')
    format = Quantity(type=str)
    original_language = Quantity(type=str, label='Original language (ISO code)')
    warnings = Quantity(type=str)


_CANDIDATE_INTERNAL = ['name', 'label', 'position', 'result_fingerprint']


class BookWorkCandidate(BookLookupCandidate):
    m_def = Section(
        label='Book candidate',
        label_quantity='name',
        a_display={
            'visible': {
                'exclude': [
                    *_CANDIDATE_INTERNAL,
                    'publication_year',
                    'publication_date',
                    'publisher',
                    'translators',
                    'isbn',
                    'catalog_page_count',
                    'language',
                    'format',
                ]
            },
            'order': [
                'title',
                'authors',
                'first_publication_year',
                'choose_book',
                'review_work',
                'english_title',
                'work_title',
                'matching_edition_titles',
                'warnings',
                'kind',
                'source_url',
                'record_id',
            ],
        },
    )
    choose_book = _lookup_button(
        'Find editions', 'Find the editions of this book and open the first edition.'
    )
    review_work = _lookup_button(
        'Continue without an edition',
        'Fill work metadata in Book. Confirm before replacing or clearing earlier catalogue values.',
    )
    authors = Quantity(
        type=str,
        label='Catalogue author/contributor names',
        description='Some catalogue work records mix authors and translators. Check ambiguous credits against the edition.',
    )


class BookEditionCandidate(BookLookupCandidate):
    m_def = Section(
        label='Edition candidate',
        label_quantity='name',
        a_display={
            'visible': {'exclude': _CANDIDATE_INTERNAL},
            'order': [
                'title',
                'publisher',
                'publication_year',
                'translators',
                'language',
                'format',
                'catalog_page_count',
                'isbn',
                'authors',
                'choose_edition',
                'publication_date',
                'english_title',
                'work_title',
                'first_publication_year',
                'warnings',
                'kind',
                'source_url',
                'record_id',
                'original_language',
            ],
        },
    )
    choose_edition = _lookup_button(
        'Choose this edition',
        'Fill Book from this edition. Confirm before replacing or clearing earlier catalogue values.',
    )


class BookLookupOptions(ArchiveSection):
    m_def = Section(
        label='More search options',
        description='Optional precise search hints, pagination, and recovery controls.',
        a_display={'visible': {'exclude': ['refresh_preview']}},
    )
    query_isbn = Quantity(
        type=str,
        label='ISBN instead of title search',
        a_eln={'component': 'StringEditQuantity'},
    )
    query_language = Quantity(
        type=str,
        label='Edition-language hint',
        a_eln={'component': 'StringEditQuantity'},
    )
    query_publisher = Quantity(
        type=str, label='Publisher hint', a_eln={'component': 'StringEditQuantity'}
    )
    query_publication_year = Quantity(
        type=int,
        label='Edition-year hint',
        a_eln={'component': 'NumberEditQuantity', 'minValue': 1},
    )
    query_medium = Quantity(
        type=str, label='Medium hint', a_eln={'component': 'StringEditQuantity'}
    )
    result_limit = Quantity(
        type=int,
        default=10,
        label='Candidates per page',
        a_eln={'component': 'NumberEditQuantity', 'minValue': 1, 'maxValue': 25},
    )
    edition_page = Quantity(
        type=int,
        default=1,
        label='Edition page',
        a_eln={'component': 'NumberEditQuantity', 'minValue': 1},
    )
    show_editions = _lookup_button(
        'Load edition page', 'Load this page of the chosen book’s editions.'
    )
    load_results = _lookup_button(
        'Load lookup results',
        'Collect a slow or interrupted action without another catalogue request.',
    )
    refresh_preview = _lookup_button(
        'Refresh saved preview',
        'Rebuild proposals from the saved source after editing book metadata.',
    )
    find_candidates = _lookup_button(
        'Find book candidates',
        'Search with these optional hints and return to the book candidates.',
    )


class BookMetadataChange(ArchiveSection):
    m_def = Section(
        label='Proposed field change',
        label_quantity='label',
        a_display={'visible': {'exclude': ['field']}},
    )
    field = Quantity(type=str)
    label = Quantity(type=str, label='Book field')
    current_display = Quantity(type=str, label='Current value')
    proposed_display = Quantity(type=str, label='Proposed value')
    accept = Quantity(
        type=bool, label='Apply this change', a_eln={'component': 'BoolEditQuantity'}
    )


class BookMetadataLookup(ArchiveSection):
    m_def = Section(
        label='Find book metadata',
        description='Choose a book or edition to fill Book. You can review changes to earlier catalogue values before confirming. Edit the result directly in Book. Use Load lookup results if the lookup takes longer than 25 seconds.',
        a_display={
            'visible': {
                'exclude': [
                    'more_options',
                    'selection',
                    'choose_candidate',
                    'query_isbn',
                    'query_language',
                    'query_publisher',
                    'query_publication_year',
                    'query_medium',
                    'result_limit',
                    'workflow_status',
                    'workflow_id',
                    'load_results',
                    'selected_candidate',
                    'edition_page',
                    'show_editions',
                    'review_candidate',
                    'refresh_preview',
                    'command_receipt',
                    'request',
                    'request_fingerprint',
                    'lookup_query_fingerprint',
                    'result',
                    'preview',
                    'history',
                    'edition_work_id',
                    'accepted_sources',
                    'book_result',
                    'edition_result',
                    'candidates',
                    'load_edition_page',
                    'changes',
                    'apply_changes',
                    'fill_receipt',
                    'filled_receipt',
                    'filled_workflow_id',
                    'catalogue_fields',
                    'catalogue_work',
                    'replacement',
                    'replacement_token',
                    'confirm_replacement',
                    'cancel_replacement',
                    'cancelled_receipt',
                    'retained_metadata',
                    'classification_context',
                    'classification_choice',
                    'apply_classification',
                    'classification_message',
                ]
            }
        },
    )
    query_title = Quantity(
        type=str,
        label='Title',
        description='Defaults to the title in Book metadata. A title alone is sufficient.',
        a_eln={'component': 'StringEditQuantity'},
    )
    query_author = Quantity(
        type=str,
        label='Author (optional)',
        a_eln={'component': 'StringEditQuantity'},
    )
    open_options = _lookup_button(
        'More search options',
        'Open optional ISBN, language, publisher, year, and medium hints, plus pagination and lookup recovery.',
    )
    query_isbn = Quantity(
        type=str,
        label='ISBN lookup instead of title search',
        a_eln={'component': 'StringEditQuantity'},
    )
    query_language = Quantity(
        type=str,
        label='Optional edition-language hint',
        a_eln={'component': 'StringEditQuantity'},
    )
    query_publisher = Quantity(
        type=str,
        label='Optional publisher hint',
        a_eln={'component': 'StringEditQuantity'},
    )
    query_publication_year = Quantity(
        type=int,
        label='Optional edition-year hint',
        a_eln={'component': 'NumberEditQuantity', 'minValue': 1},
    )
    query_medium = Quantity(
        type=str,
        label='Optional medium hint',
        a_eln={'component': 'StringEditQuantity'},
    )
    result_limit = Quantity(
        type=int,
        default=10,
        label='Candidates per page',
        a_eln={'component': 'NumberEditQuantity', 'minValue': 1, 'maxValue': 25},
    )
    find_candidates = _lookup_button(
        'Find book candidates', 'Start an explicit Open Library title or ISBN lookup.'
    )
    find_broad_candidates = _lookup_button(
        'Broader title search',
        'Try spelling variants and relaxed title matching when the exact title search misses your book. Results are ordered by relevance and require selection.',
    )
    workflow_status = Quantity(type=str, label='Lookup status')
    workflow_id = Quantity(type=str, label='NOMAD action identifier')
    message = Quantity(type=str, label='Metadata lookup message')
    load_results = _lookup_button(
        'Load lookup results',
        'Recover a slow or interrupted lookup; results normally load automatically within 25 seconds. Does not query Open Library.',
    )
    candidates = SubSection(section_def=BookLookupCandidate, repeats=True)
    book_candidates = SubSection(
        section_def=BookWorkCandidate, repeats=True, label='Book candidates'
    )
    edition_candidates = SubSection(
        section_def=BookEditionCandidate, repeats=True, label='Edition candidates'
    )
    edition_summary = Quantity(type=str, label='Edition results')
    previous_editions = _lookup_button(
        'Previous edition page',
        'Load the preceding page while preserving book candidates.',
    )
    next_editions = _lookup_button(
        'Next edition page',
        'Load more editions of the chosen book while preserving book candidates.',
    )
    load_edition_page = _lookup_button(
        'Load edition page', 'Load the requested edition page.'
    )
    more_options = SubSection(
        section_def=BookLookupOptions, label='More search options'
    )
    selection = Quantity(type=JSON)
    choose_candidate = _lookup_button(
        'Choose candidate', 'Select a candidate using its catalogue identifier.'
    )
    selected_candidate = Quantity(
        type=int,
        default=1,
        label='Selected candidate number',
        a_eln={'component': 'NumberEditQuantity', 'minValue': 1, 'maxValue': 25},
    )
    edition_page = Quantity(
        type=int,
        default=1,
        label='Edition page',
        description='Start at page 1. Increase this number and use Show editions to view the next page.',
        a_eln={'component': 'NumberEditQuantity', 'minValue': 1},
    )
    show_editions = _lookup_button(
        'Show editions of selected work',
        'List a page of editions belonging to the selected work.',
    )
    review_candidate = _lookup_button(
        'Review selected book',
        'Resolve the selected work or edition through the reusable lookup action.',
    )
    changes = SubSection(section_def=BookMetadataChange, repeats=True)
    refresh_preview = _lookup_button(
        'Refresh saved preview',
        'Rebuild field proposals from the stored source after a local edit; does not query Open Library.',
    )
    apply_changes = _lookup_button(
        'Apply checked changes',
        'Apply only checked bibliographic changes and retain their source history.',
    )
    command_receipt = Quantity(type=str)
    fill_receipt = Quantity(type=str)
    filled_receipt = Quantity(type=str)
    filled_workflow_id = Quantity(type=str)
    catalogue_fields = Quantity(type=JSON)
    catalogue_work = Quantity(type=JSON)
    replacement = Quantity(type=JSON)
    replacement_token = Quantity(type=str)
    confirm_replacement = Quantity(type=bool)
    cancel_replacement = Quantity(type=bool)
    cancelled_receipt = Quantity(type=str)
    retained_metadata = Quantity(type=JSON, shape=['*'])
    classification_context = Quantity(type=JSON)
    classification_choice = Quantity(type=str)
    apply_classification = Quantity(type=bool)
    classification_message = Quantity(type=str)
    edition_work_id = Quantity(type=str)
    request = Quantity(type=JSON)
    request_fingerprint = Quantity(type=str)
    lookup_query_fingerprint = Quantity(type=str)
    result = Quantity(type=JSON)
    book_result = Quantity(type=JSON)
    edition_result = Quantity(type=JSON)
    preview = Quantity(type=JSON)
    history = Quantity(type=JSON, shape=['*'])
    accepted_sources = Quantity(type=JSON)

    def normalize(self, archive: 'EntryArchive', logger: 'BoundLogger') -> None:
        super().normalize(archive, logger)
        from nomad_plugin_cawpile.metadata.eln import normalize_lookup

        normalize_lookup(self, archive, logger)


class BookReading(EntryData):
    """One reading of a book, with optional CAWPILE scores."""

    m_def = Section(
        label='CAWPILE Book Reading',
        categories=[UseCaseElnCategory],
        a_template={
            'book': {},
            'reading': {},
            'rating': {},
            'tracking': {},
            'metadata_lookup': {'more_options': {}},
        },
    )

    book = SubSection(section_def=BookDetails)
    reading = SubSection(section_def=ReadingDetails)
    rating = SubSection(section_def=CAWPILERating)
    tracking = SubSection(section_def=ReadingTracking)
    metadata_lookup = SubSection(section_def=BookMetadataLookup)

    def normalize(self, archive: 'EntryArchive', logger: 'BoundLogger') -> None:
        super().normalize(archive, logger)
        lookup = self.metadata_lookup
        if lookup is not None and self.book is not None:
            if not lookup.query_title:
                lookup.query_title = self.book.title
            retained = lookup.retained_metadata or []
            lines = [
                f'{item["label"]} (catalogue: {item["catalogue_value"]})'
                if item.get('catalogue_value')
                else item['label']
                for item in retained
            ]
            self.book.catalogue_notice = (
                'Your values were kept for: ' + '; '.join(lines) if lines else None
            )
            self.book.classification_notice = lookup.classification_message
            if lookup.classification_context:
                from nomad_plugin_cawpile.metadata.classification import (
                    classification_options,
                )

                options = classification_options(
                    {
                        'classification_context': lookup.classification_context,
                        'accepted_sources': lookup.accepted_sources,
                    }
                )
                for field, attr in (
                    ('main_genre', 'genre_suggestions'),
                    ('subgenre', 'subgenre_suggestions'),
                    ('series_name', 'series_suggestions'),
                ):
                    setattr(
                        self.book,
                        attr,
                        [
                            BookClassificationSuggestion(
                                **{
                                    key: row[key]
                                    for key in ('name', 'evidence', 'suggestion_id')
                                }
                            )
                            for row in options.get(field, [])
                        ],
                    )


m_package.__init_metainfo__()
