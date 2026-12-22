"""All catalogue I/O runs in an explicit CPU action, never an ordinary normalizer."""

import json
from datetime import timedelta
from functools import lru_cache

from temporalio import activity, workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from nomad_plugin_cawpile.actions.models import BookLookupRequest
    from nomad_plugin_cawpile.metadata import BookLookupService, OpenLibraryProvider
    from nomad_plugin_cawpile.metadata.http import HttpPolicy, JsonClient, ProviderError


@lru_cache(maxsize=1)
def lookup_service():
    from nomad.config import config

    from nomad_plugin_cawpile.actions import ACTION_ID

    entry_point = config.get_plugin_entry_point(ACTION_ID)
    return BookLookupService(
        OpenLibraryProvider(
            JsonClient(
                HttpPolicy(
                    user_agent=entry_point.user_agent,
                    retries=1,
                    max_retry_wait=5,
                )
            )
        )
    )


def execute_lookup(request: BookLookupRequest, service: BookLookupService) -> dict:
    query = request.query()
    try:
        if request.operation == 'search':
            result = service.lookup(
                query, limit=request.limit, broad=request.search_mode == 'broad'
            )
        elif request.operation == 'editions':
            result = service.editions(
                request.record_id,
                limit=request.limit,
                offset=request.offset,
                query=query,
            )
        else:
            result = service.resolve(
                request.record_id,
                query=query,
                title_edition_id=request.title_edition_id,
            )
        report = result.to_dict()
    except ProviderError as error:
        report = {
            'status': 'error',
            'code': error.code,
            'message': str(error),
            'retry_after': error.retry_after,
        }
    report.update(operation=request.operation, request_fingerprint=request.fingerprint)
    if len(json.dumps(report, ensure_ascii=False).encode()) > 1024 * 1024:
        return {
            'status': 'error',
            'code': 'result_too_large',
            'message': 'The catalogue result is too large to save. Request fewer candidates.',
            'operation': request.operation,
            'request_fingerprint': request.fingerprint,
        }
    return report


@activity.defn
def lookup_books(request: BookLookupRequest) -> dict:
    return execute_lookup(request, lookup_service())


@workflow.defn
class BookLookupWorkflow:
    @workflow.run
    async def run(self, request: BookLookupRequest) -> dict:
        # HTTP retries are bounded in the client. A crashed action requires an
        # explicit new request instead of silently querying catalogues again.
        return await workflow.execute_activity(
            lookup_books,
            request,
            start_to_close_timeout=timedelta(minutes=10),
            retry_policy=RetryPolicy(maximum_attempts=1),
        )
