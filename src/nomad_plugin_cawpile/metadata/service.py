"""Pure candidate ranking shared by form actions, scripts, and dashboards."""

import re
import unicodedata
from collections import Counter
from dataclasses import replace
from difflib import SequenceMatcher

from nomad_plugin_cawpile.metadata.models import (
    EDITION_CANDIDATE_LIMIT,
    MAX_LOOKUP_RESULTS,
    SEARCH_CANDIDATE_LIMIT,
    BookMetadata,
    LookupQuery,
    LookupResult,
    MatchEvidence,
    MetadataCandidate,
    MetadataProvider,
)

LANGUAGES = {
    'en': 'eng',
    'eng': 'eng',
    'english': 'eng',
    'de': 'ger',
    'deu': 'ger',
    'ger': 'ger',
    'german': 'ger',
    'deutsch': 'ger',
    'fr': 'fre',
    'fra': 'fre',
    'fre': 'fre',
    'french': 'fre',
    'es': 'spa',
    'spa': 'spa',
    'spanish': 'spa',
    'ja': 'jpn',
    'jpn': 'jpn',
    'japanese': 'jpn',
}
COLLECTION_PATTERN = re.compile(
    r'\bbox(?:ed)? set\b|\bomnibus\b|\bcomplete (?:works|novels)\b|'
    r'\bbooks collection\b|\bnovels\s*\(| / ',
    re.IGNORECASE,
)
DERIVATIVE_PATTERN = re.compile(
    r'\bsummary of\b|\bstudy guide\b|\bworkbook\b|\banalysis of\b', re.IGNORECASE
)


def _normalized(value):
    value = unicodedata.normalize('NFKD', value).casefold()
    value = ''.join(c for c in value if not unicodedata.combining(c))
    return ' '.join(re.findall(r'\w+', value))


def _similarity(left, right):
    return SequenceMatcher(None, _normalized(left), _normalized(right)).ratio()


def _medium(value):
    value = _normalized(value)
    if any(term in value for term in ('audio', 'mp3', 'spoken word')):
        return 'audio'
    if any(term in value for term in ('ebook', 'e book', 'kindle', 'digital text')):
        return 'ebook'
    if any(
        term in value
        for term in ('physical', 'paperback', 'hardcover', 'hardback', 'board book')
    ):
        return 'physical'
    return None


def _identity_evidence(query: LookupQuery, metadata: BookMetadata):
    score, evidence, warnings = 0.0, [], []
    if query.isbn:
        if query.isbn in metadata.isbns:
            evidence.append(
                MatchEvidence(
                    'isbn',
                    'agrees',
                    'The edition lists the requested ISBN or its equivalent.',
                )
            )
            score += 100
        else:
            comparison = 'differs' if metadata.isbns else 'unknown'
            evidence.append(
                MatchEvidence(
                    'isbn',
                    comparison,
                    'The returned edition does not confirm the requested ISBN.',
                )
            )
            warnings.append('isbn_not_confirmed')
    if query.title:
        similarity = max(
            _similarity(query.title, title)
            for title in (metadata.title, *metadata.alternate_titles)
        )
        score += 60 * similarity
        agrees = any(
            _normalized(query.title) == _normalized(title)
            for title in (metadata.title, *metadata.alternate_titles)
        )
        evidence.append(
            MatchEvidence(
                'title',
                'agrees' if agrees else 'differs',
                'Title wording agrees.'
                if agrees
                else 'Title wording differs; check subtitles, translations, and collections.',
            )
        )
    if query.author:
        if metadata.authors:
            similarity = max(
                _similarity(query.author, author) for author in metadata.authors
            )
            score += 20 * similarity
            agrees = any(
                _normalized(query.author) == _normalized(author)
                for author in metadata.authors
            )
            evidence.append(
                MatchEvidence(
                    'author',
                    'agrees' if agrees else 'differs',
                    'Comparison with the unverified author hint.',
                )
            )
        else:
            evidence.append(
                MatchEvidence(
                    'author', 'unknown', 'No resolved author names are available.'
                )
            )
    return score, evidence, warnings


def _edition_hints(query: LookupQuery, metadata: BookMetadata):
    hints = []
    if query.publisher:
        hints.append(
            (
                'publisher',
                any(
                    _normalized(query.publisher) == _normalized(p)
                    for p in metadata.publishers
                )
                if metadata.publishers
                else None,
            )
        )
    if query.publication_year is not None:
        hints.append(
            (
                'publication_year',
                query.publication_year == metadata.edition_publication_year
                if metadata.edition_publication_year is not None
                else None,
            )
        )
    if query.language:
        language = LANGUAGES.get(_normalized(query.language))
        if language is None and re.fullmatch(r'[a-z]{3}', query.language):
            language = query.language
        available = {LANGUAGES.get(code, code) for code in metadata.edition_languages}
        hints.append(
            ('language', language in available if language and available else None)
        )
    if query.medium:
        expected, actual = (
            _medium(query.medium),
            _medium(metadata.physical_format or ''),
        )
        hints.append(('medium', expected == actual if expected and actual else None))
    return hints


def assess_candidate(
    query: LookupQuery, candidate: MetadataCandidate
) -> MetadataCandidate:
    """Scores order proposals; they are not probabilities or permission to apply."""
    metadata = candidate.metadata
    score, evidence, warnings = _identity_evidence(query, metadata)
    warnings.extend(candidate.warnings)
    if candidate.scope == 'work':
        warnings.append('edition_not_identified')
    for name, agrees in _edition_hints(query, metadata):
        comparison = 'unknown' if agrees is None else 'agrees' if agrees else 'differs'
        evidence.append(
            MatchEvidence(
                name,
                comparison,
                'Optional, unverified hint; this is not an exclusion rule.',
            )
        )
        if agrees:
            score += 5
    possible_collection = (
        bool(COLLECTION_PATTERN.search(metadata.title))
        or 'multiple_works_in_edition' in warnings
    )
    if possible_collection and not COLLECTION_PATTERN.search(query.title or ''):
        warnings.append('possible_collection')
        score -= 40
    if DERIVATIVE_PATTERN.search(metadata.title) and not DERIVATIVE_PATTERN.search(
        query.title or ''
    ):
        warnings.append('possible_summary_or_study_guide')
        score -= 40
    return replace(
        candidate,
        ranking_score=round(score, 3),
        evidence=tuple(evidence),
        warnings=tuple(dict.fromkeys(warnings)),
    )


def rank_candidates(query: LookupQuery, result: LookupResult) -> LookupResult:
    candidates = [assess_candidate(query, candidate) for candidate in result.candidates]
    counts = Counter(
        (
            _normalized(c.metadata.title),
            tuple(_normalized(a) for a in c.metadata.authors),
        )
        for c in candidates
        if c.scope == 'work'
    )
    candidates = [
        replace(
            c, warnings=tuple(dict.fromkeys((*c.warnings, 'possible_duplicate_work')))
        )
        if c.scope == 'work'
        and counts[
            (
                _normalized(c.metadata.title),
                tuple(_normalized(a) for a in c.metadata.authors),
            )
        ]
        > 1
        else c
        for c in candidates
    ]
    # Stable ties preserve the provider's ordering. Different work IDs are not merged
    # merely because their names agree; their edition relationships may differ.
    candidates.sort(key=lambda c: c.ranking_score, reverse=True)
    warnings = result.warnings
    if query.title and not query.author and not query.isbn:
        warnings += ('title_only_search',)
    return replace(
        result,
        candidates=tuple(candidates),
        query=query,
        warnings=tuple(dict.fromkeys(warnings)),
    )


class BookLookupService:
    """A UI-independent read-only service. No NOMAD archive or credentials needed."""

    def __init__(self, provider: MetadataProvider):
        self.provider = provider

    def lookup(
        self, query: LookupQuery, *, limit: int = 10, broad: bool = False
    ) -> LookupResult:
        if type(limit) is not int or not 1 <= limit <= MAX_LOOKUP_RESULTS:
            raise ValueError(
                f'Limit must be an integer from 1 to {MAX_LOOKUP_RESULTS}.'
            )
        result = rank_candidates(
            query,
            self.provider.search(
                query,
                limit=limit if query.isbn else SEARCH_CANDIDATE_LIMIT,
                broad=broad,
            ),
        )
        return replace(
            result,
            candidates=result.candidates[:limit],
            truncated=result.truncated or len(result.candidates) > limit,
        )

    def resolve(
        self,
        record_id: str,
        *,
        query: LookupQuery | None = None,
        title_edition_id: str | None = None,
    ) -> LookupResult:
        result = self.provider.resolve(record_id, title_edition_id=title_edition_id)
        return rank_candidates(query, result) if query else result

    def editions(
        self,
        work_id: str,
        *,
        limit: int = 10,
        offset: int = 0,
        query: LookupQuery | None = None,
    ) -> LookupResult:
        if (
            type(limit) is not int
            or not 1 <= limit <= MAX_LOOKUP_RESULTS
            or type(offset) is not int
            or offset < 0
        ):
            raise ValueError(
                'Choose a page size from 1 to 25 and a nonnegative offset.'
            )
        window = (EDITION_CANDIDATE_LIMIT // limit) * limit
        start = (offset // window) * window
        result = self.provider.editions(work_id, limit=window, offset=start)
        result = rank_candidates(query, result) if query else result
        page = result.candidates[offset - start : offset - start + limit]
        warnings = result.warnings
        if result.total is None or result.total > start + window:
            warnings += ('edition_ranking_window_limited',)
        return replace(
            result,
            candidates=page,
            truncated=result.total is None or result.total > offset + len(page),
            warnings=warnings,
        )
