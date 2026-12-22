"""Provider-neutral inputs and proposals; these objects never modify an entry."""

import hashlib
import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from typing import Any, Literal, Protocol

from nomad_plugin_cawpile.metadata.isbn import canonical_isbn

MAX_LOOKUP_RESULTS = 25
SEARCH_CANDIDATE_LIMIT = 50
EDITION_CANDIDATE_LIMIT = 100


def normalized_title(value: str) -> str:
    value = unicodedata.normalize('NFKC', value).casefold()
    return re.sub(r'[\W_]+', ' ', value).strip()


@dataclass(frozen=True)
class LookupQuery:
    title: str | None = None
    author: str | None = None
    isbn: str | None = None
    language: str | None = None
    publisher: str | None = None
    publication_year: int | None = None
    medium: str | None = None

    def __post_init__(self):
        for name in ('title', 'author', 'isbn', 'language', 'publisher', 'medium'):
            value = getattr(self, name)
            if value is not None and not isinstance(value, str):
                raise ValueError(f'{name} must be text.')
            object.__setattr__(
                self, name, ' '.join(value.split()) or None if value else None
            )
        if self.isbn:
            object.__setattr__(self, 'isbn', canonical_isbn(self.isbn))
        if not self.title and not self.isbn:
            raise ValueError('Provide a title or ISBN. An author is optional.')
        if self.publication_year is not None and (
            type(self.publication_year) is not int or self.publication_year < 1
        ):
            raise ValueError('Publication year must be a positive integer.')

    @property
    def fingerprint(self) -> str:
        return fingerprint(asdict(self))


def fingerprint(value: Any) -> str:
    # JSON has one number type. Browser saves turn integral floats (60.0) into
    # integers (60); neither source identity nor concurrency checks should change.
    def json_numbers(item):
        if isinstance(item, float) and item.is_integer():
            return int(item)
        if isinstance(item, dict):
            return {key: json_numbers(value) for key, value in item.items()}
        if isinstance(item, (list, tuple)):
            return [json_numbers(value) for value in item]
        return item

    encoded = json.dumps(
        json_numbers(value),
        sort_keys=True,
        ensure_ascii=False,
        separators=(',', ':'),
        allow_nan=False,
    )
    return hashlib.sha256(encoded.encode()).hexdigest()


@dataclass(frozen=True)
class SourceSnapshot:
    url: str
    retrieved_at: str
    sha256: str
    data: dict


@dataclass(frozen=True)
class BookMetadata:
    title: str
    work_title: str | None = None
    english_title: str | None = None
    english_title_edition_id: str | None = None
    authors: tuple[str, ...] = ()
    translators: tuple[str, ...] = ()
    alternate_titles: tuple[str, ...] = ()
    author_ids: tuple[str, ...] = ()
    author_credit_record_id: str | None = None
    work_ids: tuple[str, ...] = ()
    suggested_edition_ids: tuple[str, ...] = ()
    isbns: tuple[str, ...] = ()
    publishers: tuple[str, ...] = ()
    edition_publication_date: str | None = None
    edition_publication_year: int | None = None
    first_publication_year: int | None = None
    first_publication_year_source_sha256: str | None = None
    edition_languages: tuple[str, ...] = ()
    original_languages: tuple[str, ...] = ()
    physical_format: str | None = None
    catalog_page_count: int | None = None
    source_subjects: tuple[str, ...] = ()


@dataclass(frozen=True)
class MatchEvidence:
    field: str
    comparison: Literal['agrees', 'differs', 'unknown']
    explanation: str


@dataclass(frozen=True)
class MetadataCandidate:
    provider: str
    record_id: str
    url: str
    scope: Literal['work', 'edition']
    metadata: BookMetadata
    warnings: tuple[str, ...] = ()
    ranking_score: float = 0
    evidence: tuple[MatchEvidence, ...] = ()


@dataclass(frozen=True)
class LookupResult:
    provider: str
    candidates: tuple[MetadataCandidate, ...]
    total: int | None
    truncated: bool = False
    sources: tuple[SourceSnapshot, ...] = ()
    query: LookupQuery | None = None
    warnings: tuple[str, ...] = ()
    mode: str = field(default='dry_run', init=False)
    requires_selection: bool = field(default=True, init=False)

    def to_dict(self) -> dict:
        result = asdict(self)
        result['query_fingerprint'] = self.query.fingerprint if self.query else None
        result['status'] = 'candidates' if self.candidates else 'no_matches'
        return result


class MetadataProvider(Protocol):
    def search(
        self, query: LookupQuery, *, limit: int = 10, broad: bool = False
    ) -> LookupResult: ...

    def resolve(
        self, record_id: str, *, title_edition_id: str | None = None
    ) -> LookupResult: ...

    def editions(
        self, work_id: str, *, limit: int = 10, offset: int = 0
    ) -> LookupResult: ...
