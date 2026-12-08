import json
from datetime import UTC, datetime, timedelta

import pytest

from nomad_plugin_cawpile.metadata.http import (
    HttpPolicy,
    HttpResponse,
    HttpRuntime,
    JsonClient,
    RateLimiter,
)


class FakeTime:
    def __init__(self):
        self.seconds = 0
        self.sleeps = []

    def clock(self):
        return self.seconds

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.seconds += seconds

    def now(self):
        return datetime(2026, 12, 8, tzinfo=UTC) + timedelta(seconds=self.seconds)


class FakeTransport:
    def __init__(self, replies, timer):
        self.replies = list(replies)
        self.calls = []
        self.timer = timer

    def __call__(self, url, headers, timeout):
        self.calls.append((url, dict(headers), timeout, self.timer.clock()))
        assert self.replies, f'Unexpected request to {url}'
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, HttpResponse):
            return reply
        return HttpResponse(200, {}, json.dumps(reply).encode())


@pytest.fixture
def client_factory():
    def make(replies, policy=None, timer=None, limiter=None):
        timer = timer or FakeTime()
        transport = FakeTransport(replies, timer)
        runtime = HttpRuntime(
            transport=transport,
            clock=timer.clock,
            sleep=timer.sleep,
            now=timer.now,
            limiter=limiter or RateLimiter(clock=timer.clock, sleep=timer.sleep),
        )
        client = JsonClient(policy or HttpPolicy(), runtime)
        return client, transport, timer

    return make


@pytest.fixture
def work():
    return {
        'key': '/works/OL1W',
        'title': 'A shared title',
        'first_publish_date': '1954',
        'authors': [{'author': {'key': '/authors/OL1A'}}],
        'subjects': ['Fiction', 'Source-specific subject'],
    }


@pytest.fixture
def edition():
    return {
        'key': '/books/OL1M',
        'title': 'A shared title',
        'works': [{'key': '/works/OL1W'}],
        'isbn_10': ['0140328726'],
        'isbn_13': ['9780140328721'],
        'publishers': ['Example Press'],
        'publish_date': 'October 1, 1988',
        'number_of_pages': 96,
        'languages': [{'key': '/languages/eng'}],
        'physical_format': 'Paperback',
    }
