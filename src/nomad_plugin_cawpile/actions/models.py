"""Small serializable action inputs usable by ELNs and submission dashboards."""

from dataclasses import asdict
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from nomad_plugin_cawpile.metadata.models import LookupQuery, fingerprint


class BookLookupRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    user_id: str = Field(min_length=1)
    upload_id: str | None = None
    entry_id: str | None = None
    operation: Literal['search', 'editions', 'resolve'] = 'search'
    search_mode: Literal['exact', 'broad'] = 'exact'
    title: str | None = Field(default=None, max_length=1000)
    author: str | None = Field(default=None, max_length=500)
    isbn: str | None = Field(default=None, max_length=100)
    language: str | None = Field(default=None, max_length=100)
    publisher: str | None = Field(default=None, max_length=500)
    publication_year: int | None = Field(default=None, ge=1, strict=True)
    medium: str | None = Field(default=None, max_length=100)
    record_id: str | None = Field(
        default=None, pattern=r'^/(works/OL[0-9]+W|books/OL[0-9]+M)$'
    )
    title_edition_id: str | None = Field(default=None, pattern=r'^/books/OL[0-9]+M$')
    limit: int = Field(default=10, ge=1, le=25, strict=True)
    offset: int = Field(default=0, ge=0, strict=True)

    @model_validator(mode='after')
    def validate_request(self):
        if self.search_mode != 'exact' and self.operation != 'search':
            raise ValueError('Broader title matching applies only to book searches.')
        if self.title_edition_id and (
            self.operation != 'resolve'
            or not (self.record_id or '').startswith('/works/')
        ):
            raise ValueError(
                'An English title edition requires a selected work to resolve.'
            )
        if self.operation == 'search' and (self.record_id or self.offset):
            raise ValueError('Search uses a title or ISBN, not a selected record.')
        if self.operation != 'search' and not self.record_id:
            raise ValueError('Select a work or edition first.')
        if self.operation == 'editions' and not self.record_id.startswith('/works/'):
            raise ValueError('Editions can be listed only for a work.')
        self.query()
        return self

    def query(self) -> LookupQuery | None:
        values = {
            name: getattr(self, name) for name in LookupQuery.__dataclass_fields__
        }
        if self.operation == 'search' or self.title or self.isbn:
            return LookupQuery(**values)
        if any(value is not None for value in values.values()):
            raise ValueError('Ranking hints require a title or ISBN.')
        return None

    def bibliographic_input(self) -> dict:
        query = self.query()
        return {
            'operation': self.operation,
            'search_mode': self.search_mode,
            'record_id': self.record_id,
            'title_edition_id': self.title_edition_id,
            'limit': self.limit,
            'offset': self.offset,
            'query': asdict(query) if query else None,
        }

    @property
    def fingerprint(self) -> str:
        return fingerprint(self.bibliographic_input())
