"""Read-only Open Library candidate reports; never upload or edit NOMAD records."""

import argparse
import json
import os
import sys
from pathlib import Path

from nomad_plugin_cawpile.metadata.http import HttpPolicy, JsonClient, ProviderError
from nomad_plugin_cawpile.metadata.models import LookupQuery
from nomad_plugin_cawpile.metadata.openlibrary import OpenLibraryProvider
from nomad_plugin_cawpile.metadata.service import BookLookupService


def _validate_operation(args):
    if args.operation == 'search' and (args.record_id or args.offset):
        raise ValueError(
            'Search uses a title or ISBN; record IDs and offsets are for selected records.'
        )
    if args.operation != 'search' and not args.record_id:
        raise ValueError('Provide --record-id for resolve or editions.')
    if args.operation == 'resolve' and args.offset:
        raise ValueError('Offsets apply only to edition lists.')
    if args.broad and args.operation != 'search':
        raise ValueError('--broad applies only to book searches.')
    if args.output and args.output.exists():
        raise ValueError('The output file already exists; choose a new path.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('search', 'resolve', 'editions'))
    parser.add_argument('--title', help='A title is sufficient for search.')
    parser.add_argument('--author', help='Optional, unverified ranking hint.')
    parser.add_argument(
        '--isbn',
        help='Validate and look up this edition ISBN instead of searching by title.',
    )
    parser.add_argument(
        '--language', help='Optional edition-language hint, such as English or eng.'
    )
    parser.add_argument('--publisher', help='Optional, unverified ranking hint.')
    parser.add_argument(
        '--year', type=int, help='Optional edition-publication-year hint.'
    )
    parser.add_argument(
        '--medium', help='Optional edition-medium hint, such as Audiobook.'
    )
    parser.add_argument(
        '--record-id', help='Selected /works/OL…W or /books/OL…M identifier.'
    )
    parser.add_argument(
        '--limit', type=int, default=10, help='Maximum candidates, 1–25.'
    )
    parser.add_argument('--offset', type=int, default=0, help='Edition-list offset.')
    parser.add_argument(
        '--broad',
        action='store_true',
        help='Use broader spelling/title matches for search; exact title is the default.',
    )
    parser.add_argument(
        '--user-agent', default=os.environ.get('CAWPILE_BOOKS_USER_AGENT')
    )
    parser.add_argument(
        '--output',
        type=Path,
        help='Create a JSON report; refuses to overwrite an existing file.',
    )
    args = parser.parse_args(argv)
    try:
        query = (
            LookupQuery(
                args.title,
                args.author,
                args.isbn,
                args.language,
                args.publisher,
                args.year,
                args.medium,
            )
            if args.operation == 'search' or args.title or args.isbn
            else None
        )
        if query is None and any(
            (args.author, args.language, args.publisher, args.year, args.medium)
        ):
            raise ValueError('Provide a title or ISBN when using ranking hints.')
        _validate_operation(args)
        client = JsonClient(
            HttpPolicy(user_agent=args.user_agent) if args.user_agent else None
        )
        service = BookLookupService(OpenLibraryProvider(client))
        if args.operation == 'search':
            result = service.lookup(query, limit=args.limit, broad=args.broad)
        elif args.operation == 'resolve':
            result = service.resolve(args.record_id, query=query)
        else:
            result = service.editions(
                args.record_id, limit=args.limit, offset=args.offset, query=query
            )
        report = result.to_dict()
        report['http_requests'] = client.request_count
        report['cache_hits'] = client.cache_hits
        output = (
            json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
        )
        if args.output:
            with args.output.open('x', encoding='utf-8') as stream:
                stream.write(output)
        else:
            print(output, end='')
    except ProviderError as error:
        print(
            json.dumps(
                {
                    'status': 'error',
                    'code': error.code,
                    'message': str(error),
                    'retry_after': error.retry_after,
                }
            ),
            file=sys.stderr,
        )
        return 1
    except (ValueError, OSError) as error:
        print(
            json.dumps(
                {
                    'status': 'error',
                    'code': 'invalid_input_or_output',
                    'message': str(error),
                }
            ),
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
