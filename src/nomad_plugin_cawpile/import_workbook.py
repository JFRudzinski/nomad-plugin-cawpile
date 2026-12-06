"""Convert CAWPILE workbooks and safely resume imports into a NOMAD project."""

import argparse
import hashlib
import json
import math
import os
from collections import Counter
from datetime import date, datetime
from http import HTTPStatus
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import requests
from nomad.datamodel import EntryArchive
from nomad.utils import get_logger
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.utils.datetime import from_excel

from nomad_plugin_cawpile.schema_packages.schema_package import BookReading

SCHEMA = BookReading.m_def.qualified_name()
MONTHS = (
    'January',
    'February',
    'March',
    'April',
    'May',
    'June',
    'July',
    'August',
    'September',
    'October',
    'November',
    'December',
)
TEXT_FIELDS = {
    'book': {
        'A': 'title',
        'D': 'publisher',
        'H': 'work_format',
        'I': 'main_genre',
        'J': 'subgenre',
        'K': 'age_category',
        'AV': 'translator',
        'AW': 'original_language',
    },
    'reading': {
        'E': 'medium',
        'AE': 'dnf_reason',
        'AF': 'acquisition',
        'AO': 'series_or_standalone',
        'AT': 'language_read_in',
    },
    'tracking': {
        'AJ': 'book_club',
        'AL': 'readathon',
        'AX': 'lgbtq_representation',
        'AY': 'lgbtq_representation_details',
        'AZ': 'disability_representation',
        'BA': 'disability_representation_details',
        'BB': 'author_familiarity',
        'BC': 'author_is_poc',
        'BD': 'author_identity_details',
        'BE': 'author_gender',
        'BF': 'author_nationality',
        'BH': 'notes',
    },
}
BOOLEAN_FIELDS = {
    'reading': {
        'AP': 'series_started',
        'AQ': 'series_continued',
        'AR': 'series_finished',
        'AS': 'series_dnf',
        'AU': 'is_translated',
    },
    'tracking': {'AI': 'is_book_club_read', 'AK': 'is_readathon_read'},
}
FACETS = dict(
    zip(
        'MNOPQRS',
        (
            'characters',
            'atmosphere',
            'writing',
            'plot',
            'intrigue',
            'logic',
            'enjoyment',
        ),
        strict=True,
    )
)
HEADER_CHECKS = {
    'A': 'Title',
    'B': 'Month',
    'C': 'Author',
    'F': 'Pages read',
    'G': 'Hours listened',
    'L': 'Publication Year',
    'AB': 'DNF',
    'AG': 'Date started',
    'AH': 'Date finished',
    'AN': 'Is this a re-read?',
    'BG': 'Reviewed',
    'BH': 'Notes',
}
LOGGER = get_logger(__name__)
MAX_SCORE = 10


def _integer(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f'Expected an integer, received {value!r}')
    if not math.isfinite(value) or int(value) != value:
        raise ValueError(f'Expected an integer, received {value!r}')
    return int(value)


def _boolean(value):
    if value in (True, 'TRUE', 'True', 1):
        return True
    if value in (False, 'FALSE', 'False', 0):
        return False
    raise ValueError(f'Expected a boolean, received {value!r}')


def _date(value, epoch):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = from_excel(value, epoch)
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError('Dates must use YYYY-MM-DD')
    return value


def read_workbook(path: Path, year: int):
    """Return deterministic archives and a report without writing or uploading."""
    date(year, 1, 1)
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook['CAWPILE']
        headers = {
            get_column_letter(i): cell.value for i, cell in enumerate(sheet[1], 1)
        }
        for column, expected in HEADER_CHECKS.items():
            if headers.get(column) != expected:
                raise ValueError(
                    f'Unexpected header in {column}1, expected {expected!r}'
                )
        archives, records, warnings = {}, [], []
        for cells in sheet.iter_rows(min_row=2):
            values = {
                cell.column_letter: cell.value
                for cell in cells
                if cell.value is not None and cell.value != ''
            }
            if 'A' not in values:
                continue
            row = cells[0].row
            try:
                data = _convert_row(values, workbook.epoch, year, row, warnings)
                archive = EntryArchive.m_from_dict({'data': {'m_def': SCHEMA, **data}})
                for section in (
                    archive.data.book,
                    archive.data.reading,
                    archive.data.rating,
                ):
                    section.normalize(archive, LOGGER)
                errors, _ = archive.data.m_validate()
                if errors:
                    raise ValueError('; '.join(errors))
            except (TypeError, ValueError) as error:
                raise ValueError(f'Cannot convert row {row}: {error}') from error
            filename = f'cawpile-{year}-row-{row:04d}.archive.json'
            archives[filename] = {
                'metadata': {'entry_name': data['book']['title']},
                'data': {'m_def': SCHEMA, **data},
            }
            records.append(archive.data)
        return archives, {
            'source_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
            'sheet': 'CAWPILE',
            'year': year,
            'summary': _summary(records),
            'warnings': warnings,
        }
    finally:
        workbook.close()


def _convert_row(values, epoch, year, row, warnings):
    data = {section: {} for section in ('book', 'reading', 'rating', 'tracking')}
    for fields_by_section, convert in ((TEXT_FIELDS, str), (BOOLEAN_FIELDS, _boolean)):
        for section, fields in fields_by_section.items():
            for column, field in fields.items():
                if column in values:
                    data[section][field] = convert(values[column])
    if 'C' in values:
        data['book']['authors'] = [{'name': str(values['C'])}]
    for section, field, column in (
        ('book', 'publication_year', 'L'),
        ('reading', 'pages_read', 'F'),
    ):
        if column in values:
            data[section][field] = _integer(values[column])
            if data[section][field] < 0:
                raise ValueError(f'{column}{row} must be nonnegative')
    data['reading'].update(_reading_values(values, epoch, year, row, warnings))
    data['rating'] = _rating_values(values, row)
    if 'BG' in values:
        try:
            data['tracking']['reviewed'] = _boolean(values['BG'])
        except ValueError:
            warnings.append(
                {
                    'cell': f'BG{row}',
                    'value': values['BG'],
                    'message': 'Review state is ambiguous and remains unset. Notes preserved.',
                }
            )
    for column in sorted(values.keys() - set(_KNOWN_COLUMNS)):
        warnings.append(
            {
                'cell': f'{column}{row}',
                'value': values[column],
                'message': 'Unmapped source value retained in this report.',
            }
        )
    return data


def _rating_values(values, row):
    rating = {}
    for column, field in FACETS.items():
        if column in values:
            rating[field] = _integer(values[column])
            if not 1 <= rating[field] <= MAX_SCORE:
                raise ValueError(f'{column}{row} must be between 1 and 10')
    return rating


def _reading_values(values, epoch, year, row, warnings):
    reading = {}
    if 'G' in values:
        hours = float(values['G'])
        if not math.isfinite(hours) or hours < 0:
            raise ValueError('Hours listened must be finite and nonnegative')
        reading['hours_listened'] = hours
    for column, field in (('AG', 'started_on'), ('AH', 'ended_on')):
        if column in values:
            reading[field] = _date(values[column], epoch)
    if 'AN' in values:
        if values['AN'] not in ('First time', 'Re-read'):
            raise ValueError('Unknown reread value')
        reading['is_reread'] = values['AN'] == 'Re-read'
    if 'AB' in values and _boolean(values['AB']):
        reading['status'] = 'DNF'
    elif 'AH' in values:
        reading['status'] = 'Finished'
    elif 'AG' in values:
        reading['status'] = 'Reading'
    else:
        reading['status'] = 'Planned'
    if 'B' in values:
        reported_month = f'{year}-{MONTHS.index(values["B"]) + 1:02d}'
        reading['reported_month'] = reported_month
        if 'AH' in values and reading['ended_on'][:7] != reported_month:
            warnings.append(
                {
                    'cell': f'B{row}',
                    'message': 'Reporting month differs from finish date; both preserved.',
                }
            )
    return reading


_KNOWN_COLUMNS = (
    'A B C D E F G H I J K L M N O P Q R S T U V W X Y Z AA AB AC AD AE AF '
    'AG AH AI AJ AK AL AM AN AO AP AQ AR AS AT AU AV AW AX AY AZ BA BB BC BD BE BF BG BH'
).split()


def _summary(records):
    scores = [
        entry.rating.mean_score
        for entry in records
        if entry.rating.mean_score is not None
    ]
    return {
        'entries': len(records),
        'rereads': sum(entry.reading.is_reread is True for entry in records),
        'dnfs': sum(entry.reading.status == 'DNF' for entry in records),
        'pages_read': sum(entry.reading.pages_read or 0 for entry in records),
        'hours_listened': sum(entry.reading.hours_listened or 0 for entry in records),
        'genres': len(
            {entry.book.main_genre for entry in records if entry.book.main_genre}
        ),
        'translations': sum(entry.reading.is_translated is True for entry in records),
        'mean_score': sum(scores) / len(scores) if scores else None,
        'months': dict(
            sorted(
                Counter(
                    entry.reading.reporting_month
                    for entry in records
                    if entry.reading.reporting_month
                ).items()
            )
        ),
        'stars': dict(
            sorted(
                Counter(
                    entry.rating.star_band
                    for entry in records
                    if entry.rating.star_band
                ).items()
            )
        ),
    }


def _json_bytes(value):
    return (
        json.dumps(value, ensure_ascii=False, indent=2, default=str) + '\n'
    ).encode()


def write_export(output_dir: Path, archives, report):
    """Write new files and leave identical exports intact. Reject changed archives."""
    if any(
        (parent / '.git').exists()
        for parent in (output_dir.resolve(), *output_dir.resolve().parents)
    ):
        raise ValueError('Store private exports outside Git repositories')
    output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    files = {name: _json_bytes(payload) for name, payload in archives.items()}
    for name, content in files.items():
        path = output_dir / name
        if path.exists() and path.read_bytes() != content:
            raise ValueError(f'Local archive conflict: {name}')
    for name, content in files.items():
        path = output_dir / name
        if not path.exists():
            with path.open('xb') as stream:
                stream.write(content)
    (output_dir / 'conversion-report.json').write_bytes(_json_bytes(report))
    with ZipFile(output_dir / 'readings.zip', 'w', compression=ZIP_DEFLATED) as bundle:
        for name, content in files.items():
            bundle.writestr(name, content)


def upload_archives(api_url, upload_id, archives, session, apply=False):
    """Preflight every remote file before uploading missing files individually."""
    base = f'{api_url.rstrip("/")}/uploads/{upload_id}'
    response = session.get(base, timeout=30, allow_redirects=False)
    response.raise_for_status()
    if response.json()['data'].get('publish_time'):
        raise ValueError('Import requires an unpublished project')
    missing = []
    for name, payload in archives.items():
        response = session.get(f'{base}/raw/{name}', timeout=30, allow_redirects=False)
        if response.status_code == HTTPStatus.NOT_FOUND:
            missing.append(name)
        else:
            response.raise_for_status()
            if response.json() != payload:
                raise ValueError(f'Remote archive conflict: {name}')
    if apply:
        for name in missing:
            response = session.put(
                f'{base}/raw/',
                data=_json_bytes(archives[name]),
                params={
                    'file_name': name,
                    'overwrite_if_exists': 'false',
                    'wait_for_processing': 'true',
                },
                headers={'Content-Type': 'application/octet-stream'},
                timeout=300,
                allow_redirects=False,
            )
            response.raise_for_status()
            processing = response.json().get('processing', {})
            if processing.get('entry', {}).get('process_status') != 'SUCCESS':
                raise ValueError(
                    f'Processing failed for {name}; inspect the NOMAD project'
                )
    return {
        'missing': len(missing),
        'identical': len(archives) - len(missing),
        'uploaded': len(missing) if apply else 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workbook', type=Path)
    parser.add_argument('--year', type=int, required=True)
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument(
        '--write', action='store_true', help='Write private archives, ZIP, and report'
    )
    parser.add_argument('--api-url', default='http://localhost/backend/api/v1')
    parser.add_argument('--upload-id', help='Existing private NOMAD project to resume')
    parser.add_argument(
        '--apply', action='store_true', help='Upload missing files using NOMAD_PAT'
    )
    args = parser.parse_args()
    if args.write and args.output_dir is None:
        parser.error('--write requires --output-dir outside the public repositories')
    if args.apply and (not args.upload_id or not args.write):
        parser.error('--apply requires --upload-id, --write, and --output-dir')
    try:
        archives, report = read_workbook(args.workbook, args.year)
        if args.write:
            destination_path = args.output_dir / 'destination.json'
            destination = {
                'api_url': args.api_url.rstrip('/'),
                'upload_id': args.upload_id,
            }
            if destination_path.exists() and args.upload_id:
                if json.loads(destination_path.read_text()) != destination:
                    raise ValueError(
                        'This export is already assigned to a different project'
                    )
            write_export(args.output_dir, archives, report)
            if args.upload_id:
                destination_path.write_bytes(_json_bytes(destination))
        result = {'summary': report['summary'], 'warnings': len(report['warnings'])}
        if args.upload_id:
            token = os.environ.get('NOMAD_PAT')
            if not token:
                raise ValueError('Set NOMAD_PAT for scripted upload preflight or apply')
            with requests.Session() as session:
                session.headers['Authorization'] = f'Bearer {token}'
                result['upload'] = upload_archives(
                    args.api_url, args.upload_id, archives, session, args.apply
                )
        print(json.dumps(result, indent=2))
    except (ValueError, KeyError, requests.RequestException) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
