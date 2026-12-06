import json
from datetime import datetime
from unittest.mock import Mock
from zipfile import ZipFile

import pytest
import requests
from openpyxl import Workbook

from nomad_plugin_cawpile.import_workbook import (
    HEADER_CHECKS,
    read_workbook,
    upload_archives,
    write_export,
)


def make_workbook(path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = 'CAWPILE'
    for column, header in HEADER_CHECKS.items():
        sheet[f'{column}1'] = header
    values = {
        'A': 'Synthetic Book',
        'B': 'April',
        'C': 'Example Author',
        'E': 'Physical',
        'F': 120,
        'L': 2024,
        'AB': False,
        'AG': datetime(2026, 4, 29),
        'AH': datetime(2026, 5, 1),
        'AI': False,
        'AN': 'Re-read',
        'AU': False,
        'BG': 'A synthetic note',
        'BH': 'A synthetic note',
        'BI': 'Unmapped note',
        'T': 99,
        'AA': 1,
    }
    values.update(dict.fromkeys('MNOPQRS', 7))
    for column, value in values.items():
        sheet[f'{column}2'] = value
    sheet['M100'] = '=1+2'
    sheet['AB100'] = False
    workbook.save(path)


def test_conversion_preserves_calendar_dates_blanks_and_false(tmp_path):
    path = tmp_path / 'source.xlsx'
    make_workbook(path)

    archives, report = read_workbook(path, 2026)

    assert len(archives) == 1
    archive = archives['cawpile-2026-row-0002.archive.json']
    reading = archive['data']['reading']
    assert reading['reported_month'] == '2026-04'
    assert reading['ended_on'] == '2026-05-01'
    assert reading['is_translated'] is False
    assert reading['is_reread'] is True
    assert 'hours_listened' not in reading
    assert 'reviewed' not in archive['data']['tracking']
    assert archive['data']['tracking']['notes'] == 'A synthetic note'
    assert 'catalog_page_count' not in archive['data']['book']
    assert report['summary']['stars'] == {'4.0': 1}
    assert report['summary']['months'] == {'2026-04': 1}
    assert {warning['cell'] for warning in report['warnings']} == {'B2', 'BG2', 'BI2'}
    assert list(tmp_path.iterdir()) == [path]


def test_non_integer_scores_fail_before_export(tmp_path):
    path = tmp_path / 'source.xlsx'
    make_workbook(path)
    from openpyxl import load_workbook

    workbook = load_workbook(path)
    workbook['CAWPILE']['M2'] = 7.5
    workbook.save(path)

    with pytest.raises(ValueError, match='row 2'):
        read_workbook(path, 2026)


def test_export_retries_and_conflicts(tmp_path):
    archives = {'row.archive.json': {'data': {'title': 'Example'}}}
    output = tmp_path / 'export'
    write_export(output, archives, {})
    write_export(output, archives, {})
    with ZipFile(output / 'readings.zip') as bundle:
        assert bundle.namelist() == ['row.archive.json']
    archive_path = output / 'row.archive.json'
    archive_path.write_text('a local edit')

    with pytest.raises(ValueError, match='Local archive conflict'):
        write_export(output, archives, {})
    assert archive_path.read_text() == 'a local edit'


def response(payload, status=200):
    result = requests.Response()
    result.status_code = status
    result._content = json.dumps(payload).encode()
    return result


def test_upload_preflights_every_file_before_mutation():
    archives = {'a.archive.json': {'data': {}}, 'b.archive.json': {'data': {}}}
    session = Mock()
    session.get.side_effect = [
        response({'data': {}}),
        response({}, 404),
        response({'data': {'edited': True}}),
    ]

    with pytest.raises(ValueError, match='Remote archive conflict'):
        upload_archives(
            'http://localhost/api/v1', 'project', archives, session, apply=True
        )
    session.put.assert_not_called()


def test_upload_retry_skips_identical_and_rejects_concurrent_conflict():
    archives = {'a.archive.json': {'data': {}}, 'b.archive.json': {'data': {}}}
    session = Mock()
    session.get.side_effect = [
        response({'data': {}}),
        response(archives['a.archive.json']),
        response({}, 404),
    ]
    session.put.return_value = response({}, 409)

    with pytest.raises(requests.HTTPError):
        upload_archives(
            'http://localhost/api/v1', 'project', archives, session, apply=True
        )
    assert session.put.call_count == 1
    assert session.put.call_args.kwargs['params']['overwrite_if_exists'] == 'false'


def test_upload_dry_run_and_successful_retry():
    archives = {'a.archive.json': {'data': {}}}
    session = Mock()
    session.get.side_effect = [response({'data': {}}), response({}, 404)]
    result = upload_archives('http://localhost/api/v1', 'project', archives, session)
    assert result == {'missing': 1, 'identical': 0, 'uploaded': 0}
    session.put.assert_not_called()

    session.get.side_effect = [
        response({'data': {}}),
        response(archives['a.archive.json']),
    ]
    result = upload_archives(
        'http://localhost/api/v1', 'project', archives, session, apply=True
    )
    assert result == {'missing': 0, 'identical': 1, 'uploaded': 0}
    session.put.assert_not_called()


def test_upload_stops_on_processing_failure():
    session = Mock()
    session.get.side_effect = [response({'data': {}}), response({}, 404)]
    session.put.return_value = response(
        {'processing': {'entry': {'process_status': 'FAILURE'}}}
    )
    with pytest.raises(ValueError, match='Processing failed'):
        upload_archives(
            'http://localhost/api/v1',
            'project',
            {'row.archive.json': {}},
            session,
            apply=True,
        )


def test_upload_missing_file_is_processed_once():
    session = Mock()
    session.get.side_effect = [response({'data': {}}), response({}, 404)]
    session.put.return_value = response(
        {'processing': {'entry': {'process_status': 'SUCCESS'}}}
    )
    result = upload_archives(
        'http://localhost/api/v1',
        'project',
        {'row.archive.json': {}},
        session,
        apply=True,
    )
    assert result == {'missing': 1, 'identical': 0, 'uploaded': 1}
    assert session.put.call_count == 1
