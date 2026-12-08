"""Read-only metadata lookup shared by future ELN and dashboard actions."""

from nomad_plugin_cawpile.metadata.models import LookupQuery, MetadataProvider
from nomad_plugin_cawpile.metadata.openlibrary import OpenLibraryProvider
from nomad_plugin_cawpile.metadata.service import BookLookupService

__all__ = [
    'BookLookupService',
    'LookupQuery',
    'MetadataProvider',
    'OpenLibraryProvider',
]
