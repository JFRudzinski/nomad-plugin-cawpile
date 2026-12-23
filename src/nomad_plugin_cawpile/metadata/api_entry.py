"""NOMAD entry point for serialized CAWPILE archive saves."""

from nomad.config.models.plugins import APIEntryPoint


class BookEditAPI(APIEntryPoint):
    def load(self):
        from nomad_plugin_cawpile.metadata.edit_api import app

        return app


book_edit_api = BookEditAPI(name='CAWPILE entry edits', prefix='cawpile')
