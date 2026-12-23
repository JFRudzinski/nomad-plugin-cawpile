"""Open Library discovery keeps work metadata distinct from edition metadata."""

import json
import re
from dataclasses import replace
from urllib.parse import urlencode

from nomad_plugin_cawpile.metadata.classification import (
    MAX_SERIES,
    series_links,
    series_name,
)
from nomad_plugin_cawpile.metadata.http import JsonClient, ProviderError
from nomad_plugin_cawpile.metadata.isbn import canonical_isbn
from nomad_plugin_cawpile.metadata.models import (
    EDITION_CANDIDATE_LIMIT,
    MAX_LOOKUP_RESULTS,
    SEARCH_CANDIDATE_LIMIT,
    BookMetadata,
    LookupQuery,
    LookupResult,
    MetadataCandidate,
    normalized_title,
)

PROVIDER = 'openlibrary'
SEARCH_FIELDS = ','.join(
    (
        'key',
        'title',
        'author_name',
        'author_key',
        'first_publish_year',
        'editions',
        'editions.key',
        'editions.title',
        'editions.language',
    )
)
MAX_AUTHORS = 5
MAX_BROAD_QUERY_LENGTH = 3000
MAX_TITLE_VARIANTS = 32
MIN_WORDS_FOR_OMISSION = 3
ID_PATTERN = re.compile(r'^/(works/OL[0-9]+W|books/OL[0-9]+M|authors/OL[0-9]+A)$')


def _text(value):
    return ' '.join(value.split()) if isinstance(value, str) else None


def _texts(values):
    if not isinstance(values, list):
        return ()
    return tuple(dict.fromkeys(t for value in values if (t := _text(value))))


def _positive_integer(value):
    return value if type(value) is int and value > 0 else None


def _year(value):
    if not isinstance(value, str):
        return None
    years = set(re.findall(r'(?<![0-9])([12][0-9]{3})(?![0-9])', value))
    return int(years.pop()) if len(years) == 1 else None


def _record_id(value, kind):
    if not isinstance(value, str):
        return None
    value = value if value.startswith('/') else f'/{kind}/{value}'
    return (
        value if ID_PATTERN.fullmatch(value) and value.startswith(f'/{kind}/') else None
    )


def _references(values, kind):
    if not isinstance(values, list):
        return ()
    return tuple(
        dict.fromkeys(
            record_id
            for value in values
            if isinstance(value, dict)
            if (record_id := _record_id(value.get('key'), kind))
        )
    )


def _author_references(record):
    refs, warnings = [], []
    for credit in (
        record.get('authors', []) if isinstance(record.get('authors'), list) else []
    ):
        if not isinstance(credit, dict):
            continue
        role = (_text(credit.get('role')) or 'author').casefold()
        if role not in ('author', 'writer'):
            warnings.append('non_author_credit_omitted')
            continue
        ref = credit.get('author', credit)
        record_id = (
            _record_id(ref.get('key'), 'authors') if isinstance(ref, dict) else None
        )
        if record_id and record_id not in refs:
            refs.append(record_id)
    if len(refs) > MAX_AUTHORS:
        warnings.append('author_fetch_limit_reached')
    if len(refs) > 1 and any(
        isinstance(c, dict) and not c.get('role') for c in record.get('authors', [])
    ):
        warnings.append('author_roles_unverified')
    return tuple(refs), tuple(warnings)


def _named_credits(record, roles):
    credits = record.get('contributors', [])
    return (
        _texts(
            [
                c.get('name')
                for c in credits
                if isinstance(c, dict)
                and (_text(c.get('role')) or '').casefold() in roles
            ]
        )
        if isinstance(credits, list)
        else ()
    )


def _languages(record, field='languages'):
    values = record.get(field, [])
    if not isinstance(values, list):
        return ()
    return tuple(
        dict.fromkeys(
            key.rsplit('/', 1)[-1]
            for value in values
            if isinstance(value, dict)
            if isinstance(key := value.get('key'), str)
            and re.fullmatch(r'/languages/[a-z]{3}', key)
        )
    )


def _isbns(record):
    result, warnings = [], []
    for name in ('isbn_13', 'isbn_10'):
        values = record.get(name, [])
        if not isinstance(values, list):
            warnings.append('invalid_source_isbn')
            continue
        for value in values:
            try:
                result.append(canonical_isbn(value))
            except ValueError:
                warnings.append('invalid_source_isbn')
    return tuple(dict.fromkeys(result)), tuple(dict.fromkeys(warnings))


def _candidate(record_id, metadata, warnings=()):
    return MetadataCandidate(
        PROVIDER,
        record_id,
        f'https://openlibrary.org{record_id}',
        'work' if record_id.startswith('/works/') else 'edition',
        metadata,
        warnings,
    )


def _edition(record):
    record_id = _record_id(record.get('key'), 'books')
    title = _text(record.get('title'))
    if not record_id or not title:
        raise ProviderError(
            'invalid_response', 'An edition has no valid identifier or title.'
        )
    isbns, warnings = _isbns(record)
    author_ids, author_warnings = _author_references(record)
    work_ids = _references(record.get('works'), 'works')
    if len(work_ids) > 1:
        warnings += ('multiple_works_in_edition',)
    return _candidate(
        record_id,
        BookMetadata(
            title=title,
            authors=_named_credits(record, ('author', 'writer')),
            author_credit_record_id=record_id
            if _named_credits(record, ('author', 'writer'))
            else None,
            translators=_named_credits(
                record, ('translator', 'translated by', 'translation')
            ),
            english_title=title if _languages(record) == ('eng',) else None,
            english_title_edition_id=record_id
            if _languages(record) == ('eng',)
            else None,
            author_ids=author_ids,
            work_ids=work_ids,
            isbns=isbns,
            publishers=_texts(record.get('publishers')),
            edition_publication_date=_text(record.get('publish_date')),
            edition_publication_year=_year(record.get('publish_date')),
            edition_languages=_languages(record),
            original_languages=_languages(record, 'translated_from'),
            physical_format=_text(record.get('physical_format')),
            catalog_page_count=_positive_integer(record.get('number_of_pages')),
            source_subjects=_texts(record.get('subjects')),
        ),
        warnings + author_warnings,
    )


def _work(record):
    record_id = _record_id(record.get('key'), 'works')
    title = _text(record.get('title'))
    if not record_id or not title:
        raise ProviderError(
            'invalid_response', 'A work has no valid identifier or title.'
        )
    author_ids, warnings = _author_references(record)
    return _candidate(
        record_id,
        BookMetadata(
            title=title,
            work_title=title,
            original_languages=_languages(record, 'original_languages'),
            author_ids=author_ids,
            work_ids=(record_id,),
            first_publication_year=_year(record.get('first_publish_date')),
            source_subjects=_texts(record.get('subjects')),
        ),
        warnings,
    )


def _search_candidate(record):
    candidate = _work(record)
    editions = record.get('editions', {})
    docs = editions.get('docs', []) if isinstance(editions, dict) else []
    docs = (
        [doc for doc in docs if isinstance(doc, dict)] if isinstance(docs, list) else []
    )
    english = next(
        (
            doc
            for doc in docs
            if doc.get('language') == ['eng']
            and _text(doc.get('title'))
            and _record_id(doc.get('key'), 'books')
        ),
        None,
    )
    author_ids = (
        tuple(
            key
            for value in record.get('author_key', [])
            if (key := _record_id(value, 'authors'))
        )
        if isinstance(record.get('author_key'), list)
        else ()
    )
    return replace(
        candidate,
        warnings=('author_roles_unverified',)
        if len(_texts(record.get('author_name'))) > 1
        else candidate.warnings,
        metadata=replace(
            candidate.metadata,
            authors=_texts(record.get('author_name')),
            author_ids=author_ids,
            alternate_titles=_texts([doc.get('title') for doc in docs]),
            english_title=_text(english['title']) if english else None,
            english_title_edition_id=_record_id(english['key'], 'books')
            if english
            else None,
            suggested_edition_ids=_references(docs, 'books'),
            first_publication_year=_positive_integer(record.get('first_publish_year')),
        ),
    )


def _bounds(limit, offset=0, *, maximum=MAX_LOOKUP_RESULTS):
    if type(limit) is not int or not 1 <= limit <= maximum:
        raise ValueError(f'Limit must be an integer from 1 to {maximum}.')
    if type(offset) is not int or offset < 0:
        raise ValueError('Offset must be a nonnegative integer.')


def _broader_title_query(title):
    # Open Library does not reliably forward Lucene fuzzy terms to translated
    # edition titles. Use bounded, literal phrase variants for common typing
    # errors, then rank returned complete titles locally.
    title = ' '.join(title.split())
    variants = [title]
    seen = {title.casefold()}

    def proposals():
        for i in range(len(title) - 1):
            if title[i : i + 2].isalpha():
                yield title[:i] + title[i + 1] + title[i] + title[i + 2 :]
        words = title.split()
        if len(words) >= MIN_WORDS_FOR_OMISSION:
            for i in range(len(words)):
                yield ' '.join(words[:i] + words[i + 1 :])
        for i, char in enumerate(title):
            if char.isalpha():
                yield title[:i] + title[i + 1 :]
        for alphabet in ('aeiou', 'abcdefghijklmnopqrstuvwxyz'):
            for i, char in enumerate(title):
                if char.isalpha():
                    for letter in alphabet:
                        yield title[:i] + letter + title[i + 1 :]
            for i in range(len(title) + 1):
                for letter in alphabet:
                    yield title[:i] + letter + title[i:]

    for variant in proposals():
        if variant.casefold() in seen:
            continue
        candidate = f'title:({" OR ".join(json.dumps(v, ensure_ascii=False) for v in [*variants, variant])})'
        if (
            len(urlencode({'q': candidate})) > MAX_BROAD_QUERY_LENGTH
            or len(variants) >= MAX_TITLE_VARIANTS
        ):
            break
        variants.append(variant)
        seen.add(variant.casefold())
    phrases = ' OR '.join(json.dumps(v, ensure_ascii=False) for v in variants)
    words = ' '.join(json.dumps(w, ensure_ascii=False) for w in title.split())
    return f'title:({phrases}) OR title:({words})'


class OpenLibraryProvider:
    def __init__(self, client: JsonClient | None = None):
        self.client = client or JsonClient()

    def search(
        self, query: LookupQuery, *, limit: int = 10, broad: bool = False
    ) -> LookupResult:
        _bounds(limit, maximum=SEARCH_CANDIDATE_LIMIT)
        if query.isbn:
            result = self._resolve(f'/isbn/{query.isbn}.json')
            return replace(result, query=query)
        # Existing author/language/publisher/year/medium are unverified hints.
        # Keep them out of the server query so they cannot suppress the right book.
        params = {'limit': limit, 'fields': SEARCH_FIELDS}
        phrase = f'title:{json.dumps(query.title, ensure_ascii=False)}'
        if broad:
            phrase = _broader_title_query(query.title)
        source = self.client.get(
            '/search.json',
            {'q': phrase, **params},
        )
        if source is None or not isinstance(source.data.get('docs'), list):
            raise ProviderError(
                'invalid_response', 'Open Library returned no search result list.'
            )
        warnings = ['broader_title_search' if broad else 'exact_title_only']
        candidates, seen = [], set()
        for doc in source.data['docs'][:limit]:
            try:
                candidate = _search_candidate(doc) if isinstance(doc, dict) else None
            except ProviderError:
                candidate = None
            if candidate is None:
                warnings.append('malformed_candidate_omitted')
            elif not broad and normalized_title(query.title) not in {
                normalized_title(title)
                for title in (
                    candidate.metadata.title,
                    *candidate.metadata.alternate_titles,
                )
            }:
                # The catalogue's phrase query still stems words and allows
                # subtitles. CAWPILE only offers the known, complete title.
                continue
            elif candidate.record_id not in seen:
                candidates.append(candidate)
                seen.add(candidate.record_id)
            else:
                warnings.append('duplicate_record_omitted')
        total = source.data.get('numFound', source.data.get('num_found'))
        total = total if type(total) is int and total >= 0 else None
        complete = total is not None and total <= len(source.data['docs'][:limit])
        if not complete:
            warnings.append('title_search_window_limited')
        return LookupResult(
            PROVIDER,
            tuple(candidates),
            total if broad else len(candidates) if complete else None,
            truncated=not complete,
            sources=(source,),
            query=query,
            warnings=tuple(dict.fromkeys(warnings)),
        )

    def resolve(
        self, record_id: str, *, title_edition_id: str | None = None
    ) -> LookupResult:
        if not (_record_id(record_id, 'works') or _record_id(record_id, 'books')):
            raise ValueError('Select an Open Library work or edition identifier.')
        if not record_id.startswith('/'):
            raise ValueError('Record identifiers must include /works/ or /books/.')
        if title_edition_id and (
            not _record_id(record_id, 'works')
            or not _record_id(title_edition_id, 'books')
        ):
            raise ValueError(
                'An English title edition requires a valid work and edition.'
            )
        return self._resolve(
            f'{record_id}.json', title_edition_id=title_edition_id, include_series=True
        )

    def _resolve(self, path, *, title_edition_id=None, include_series=False):
        source = self.client.get(path)
        if source is None:
            return LookupResult(PROVIDER, (), 0)
        record_id = source.data.get('key')
        candidate = (
            _work(source.data)
            if _record_id(record_id, 'works')
            else _edition(source.data)
        )
        if path.startswith('/isbn/') and candidate.scope != 'edition':
            raise ProviderError(
                'invalid_response', 'An ISBN lookup did not return an edition.'
            )
        # A redirect or unexpected response must not resolve a different selected record.
        if (
            path.startswith(('/works/', '/books/'))
            and path != f'{candidate.record_id}.json'
        ):
            raise ProviderError(
                'invalid_response',
                'The selected identifier and returned record differ.',
            )
        sources = [source]
        work_source = source if candidate.scope == 'work' else None
        metadata, warnings = candidate.metadata, list(candidate.warnings)
        author_ids = metadata.author_ids
        if title_edition_id:
            metadata = self._english_title(
                record_id, title_edition_id, metadata, sources, warnings
            )
        if candidate.scope == 'edition' and len(metadata.work_ids) == 1:
            work_source = self.client.get(f'{metadata.work_ids[0]}.json')
            if work_source:
                work = _work(work_source.data)
                if work.record_id != metadata.work_ids[0]:
                    raise ProviderError(
                        'invalid_response', 'A linked work identifier changed.'
                    )
                sources.append(work_source)
                if (
                    author_ids
                    and work.metadata.author_ids
                    and set(author_ids) != set(work.metadata.author_ids)
                ):
                    warnings.append('edition_and_work_authors_differ')
                author_ids = author_ids or work.metadata.author_ids
                warnings.extend(work.warnings)
                metadata = replace(
                    metadata,
                    first_publication_year=work.metadata.first_publication_year,
                    work_title=work.metadata.title,
                    original_languages=work.metadata.original_languages
                    or metadata.original_languages,
                    source_subjects=metadata.source_subjects
                    or work.metadata.source_subjects,
                )
            else:
                warnings.append('linked_work_not_found')
        if metadata.author_credit_record_id:
            names, author_sources, author_warnings = metadata.authors, [], []
            author_ids = ()
            warnings = [
                w
                for w in warnings
                if w not in ('author_roles_unverified', 'author_fetch_limit_reached')
            ]
        else:
            names, author_sources, author_warnings = self._resolve_authors(author_ids)
        sources.extend(author_sources)
        warnings.extend(author_warnings)
        if include_series and work_source:
            series_sources, series_warnings = self._series_sources(work_source.data)
            sources.extend(series_sources)
            warnings.extend(series_warnings)
        metadata = replace(metadata, authors=names, author_ids=author_ids)
        candidate = replace(
            candidate, metadata=metadata, warnings=tuple(dict.fromkeys(warnings))
        )
        return LookupResult(PROVIDER, (candidate,), 1, sources=tuple(sources))

    def _series_sources(self, work):
        keys = list(dict.fromkeys(key for key, _, _ in series_links(work)))
        sources = []
        warnings = ['series_fetch_limit_reached'] if len(keys) > MAX_SERIES else []
        for key in keys[:MAX_SERIES]:
            try:
                source = self.client.get(f'{key}.json')
            except ProviderError:
                warnings.append('linked_series_unavailable')
                continue
            if source and series_name(source.data, key):
                sources.append(source)
            else:
                warnings.append('linked_series_unavailable')
        return sources, warnings

    def _english_title(self, record_id, title_edition_id, metadata, sources, warnings):
        title_source = self.client.get(f'{title_edition_id}.json')
        if title_source and title_source.data.get('key') == title_edition_id:
            title_edition = _edition(title_source.data)
            if (
                record_id in title_edition.metadata.work_ids
                and title_edition.metadata.english_title
            ):
                sources.append(title_source)
                metadata = replace(
                    metadata,
                    english_title=title_edition.metadata.english_title,
                    english_title_edition_id=title_edition_id,
                    alternate_titles=(title_edition.metadata.english_title,),
                )
            else:
                warnings.append('english_title_edition_not_verified')
        else:
            warnings.append('english_title_edition_not_found')
        return metadata

    def _resolve_authors(self, author_ids):
        warnings, sources = [], []
        if len(author_ids) > MAX_AUTHORS:
            warnings.append('author_fetch_limit_reached')
        names = []
        for author_id in author_ids[:MAX_AUTHORS]:
            author_source = self.client.get(f'{author_id}.json')
            if author_source and author_source.data.get('key') == author_id:
                sources.append(author_source)
                name = _text(author_source.data.get('name'))
                if name:
                    names.append(name)
                else:
                    warnings.append('author_name_missing')
            else:
                warnings.append('linked_author_not_found')
        if not names:
            warnings.append('author_not_resolved')
        return tuple(dict.fromkeys(names)), sources, warnings

    def editions(
        self, work_id: str, *, limit: int = 10, offset: int = 0
    ) -> LookupResult:
        _bounds(limit, offset, maximum=EDITION_CANDIDATE_LIMIT)
        if _record_id(work_id, 'works') != work_id:
            raise ValueError('Select a /works/OL…W identifier.')
        source = self.client.get(
            f'{work_id}/editions.json', {'limit': limit, 'offset': offset}
        )
        if source is None:
            return LookupResult(PROVIDER, (), 0)
        entries = source.data.get('entries')
        if not isinstance(entries, list):
            raise ProviderError(
                'invalid_response', 'Open Library returned no edition list.'
            )
        candidates, seen, warnings = [], set(), []
        for entry in entries[:limit]:
            try:
                candidate = _edition(entry) if isinstance(entry, dict) else None
            except ProviderError:
                candidate = None
            if candidate is None:
                warnings.append('malformed_candidate_omitted')
            elif work_id not in candidate.metadata.work_ids:
                warnings.append('unlinked_edition_omitted')
            elif candidate.record_id not in seen:
                candidates.append(candidate)
                seen.add(candidate.record_id)
        total = source.data.get('size')
        total = total if type(total) is int and total >= 0 else None
        return LookupResult(
            PROVIDER,
            tuple(candidates),
            total,
            truncated=total is None or total > offset + len(entries[:limit]),
            sources=(source,),
            warnings=tuple(dict.fromkeys(warnings)),
        )
