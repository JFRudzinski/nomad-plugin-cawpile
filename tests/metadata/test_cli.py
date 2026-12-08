# ruff: noqa: PLR2004 -- CLI exit status 2 denotes invalid input/output.
import json

import pytest

from nomad_plugin_cawpile.metadata import cli
from nomad_plugin_cawpile.metadata.http import HttpResponse


def test_title_only_cli_emits_reusable_dry_run_json(
    monkeypatch, capsys, client_factory
):
    client, transport, _ = client_factory(
        [
            {
                'numFound': 1,
                'docs': [
                    {
                        'key': '/works/OL1W',
                        'title': 'A shared title',
                        'author_name': ['An author'],
                    },
                ],
            }
        ]
    )
    monkeypatch.setattr(cli, 'JsonClient', lambda policy: client)
    assert cli.main(['search', '--title', 'A shared title']) == 0
    report = json.loads(capsys.readouterr().out)
    assert report['mode'] == 'dry_run'
    assert report['requires_selection']
    assert report['query']['author'] is None
    assert report['query_fingerprint']
    assert report['candidates'][0]['scope'] == 'work'
    assert report['http_requests'] == len(transport.calls) == 1


def test_cli_no_matches_and_error_have_different_exit_codes(
    monkeypatch, capsys, client_factory
):
    client, _, _ = client_factory(
        [{'numFound': 0, 'docs': []}, HttpResponse(403, {}, b'')]
    )
    monkeypatch.setattr(cli, 'JsonClient', lambda policy: client)
    assert cli.main(['search', '--title', 'Uncatalogued']) == 0
    assert json.loads(capsys.readouterr().out)['status'] == 'no_matches'
    assert cli.main(['search', '--title', 'Another title']) == 1
    assert json.loads(capsys.readouterr().err)['code'] == 'http_error'


@pytest.mark.parametrize(
    'args',
    [
        ['search'],
        ['search', '--isbn', 'bad'],
        ['resolve'],
        ['search', '--title', 'Book', '--record-id', '/books/OL1M'],
        ['resolve', '--record-id', '/books/OL1M', '--author', 'Hint alone'],
    ],
)
def test_invalid_cli_inputs_do_not_query(args, monkeypatch, capsys, client_factory):
    client, transport, _ = client_factory([])
    monkeypatch.setattr(cli, 'JsonClient', lambda policy: client)
    assert cli.main(args) == 2
    assert json.loads(capsys.readouterr().err)['status'] == 'error'
    assert not transport.calls


def test_cli_creates_report_but_cannot_overwrite_it(
    tmp_path, monkeypatch, capsys, client_factory
):
    client, _, _ = client_factory([{'numFound': 0, 'docs': []}])
    monkeypatch.setattr(cli, 'JsonClient', lambda policy: client)
    destination = tmp_path / 'candidates.json'
    args = ['search', '--title', 'Uncatalogued', '--output', str(destination)]
    assert cli.main(args) == 0
    before = destination.read_bytes()
    assert json.loads(before)['status'] == 'no_matches'
    assert cli.main(args) == 2
    assert destination.read_bytes() == before
    assert 'error' in capsys.readouterr().err
