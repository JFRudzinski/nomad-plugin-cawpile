# ruff: noqa: PLR2004 -- Explicit retry times and request counts are test expectations.
from datetime import timedelta
from email.utils import format_datetime
from urllib.error import URLError

import pytest

from nomad_plugin_cawpile.metadata.http import (
    MAX_CACHE_ENTRIES,
    MAX_REDIRECTS,
    MAX_RESPONSE_BYTES,
    HttpPolicy,
    HttpResponse,
    JsonClient,
    ProviderError,
    RateLimiter,
)


def test_cache_isolation_expiry_and_request_headers(client_factory):
    client, transport, timer = client_factory(
        [{'title': 'First'}, {'title': 'Updated'}], HttpPolicy(cache_ttl=10)
    )
    first = client.get('/works/OL1W.json')
    original_digest = first.sha256
    first.data['title'] = 'Mutated by caller'
    cached = client.get('/works/OL1W.json')
    assert cached.data['title'] == 'First'
    assert cached.sha256 == original_digest
    assert cached.retrieved_at == first.retrieved_at
    assert client.cache_hits == 1
    assert len(transport.calls) == 1
    timer.sleep(11)
    assert client.get('/works/OL1W.json').data['title'] == 'Updated'
    assert len(transport.calls) == 2
    _, headers, timeout, _ = transport.calls[0]
    assert 'nomad-plugin-cawpile' in headers['User-Agent']
    assert headers['Accept'] == 'application/json'
    assert 'Authorization' not in headers
    assert timeout == HttpPolicy().timeout


def test_negative_cache_is_shorter_than_normal_cache(client_factory):
    client, transport, timer = client_factory(
        [HttpResponse(404, {}, b''), {'title': 'Now found'}]
    )
    assert client.get('/books/OL1M.json') is None
    assert client.get('/books/OL1M.json') is None
    assert len(transport.calls) == 1
    timer.sleep(301)
    assert client.get('/books/OL1M.json').data['title'] == 'Now found'


def test_cache_has_a_fixed_entry_bound(client_factory):
    client, _, _ = client_factory([{'key': 'value'}] * (MAX_CACHE_ENTRIES + 2))
    for i in range(MAX_CACHE_ENTRIES + 1):
        client.get(f'/works/OL{i}W.json')
    assert len(client.cache) == MAX_CACHE_ENTRIES
    client.get('/works/OL0W.json')
    assert client.request_count == MAX_CACHE_ENTRIES + 2


def test_rate_limit_is_shared_across_clients_and_charges_redirects(client_factory):
    first, first_transport, timer = client_factory(
        [
            HttpResponse(302, {'Location': '/books/OL1M.json'}, b''),
            {'title': 'Edition'},
        ]
    )
    limiter = first.limiter
    second, second_transport, _ = client_factory(
        [{'title': 'Work'}], timer=timer, limiter=limiter
    )
    first.get('/isbn/9780140328721.json')
    second.get('/works/OL1W.json')
    assert [call[3] for call in first_transport.calls] == [0, 1]
    assert second_transport.calls[0][3] == 2
    assert JsonClient().limiter is JsonClient().limiter


@pytest.mark.parametrize(
    'location',
    [
        'https://evil.invalid/books/OL1M.json',
        '//evil.invalid/work.json',
        'http://openlibrary.org/books/OL1M.json',
        '/account/login',
    ],
)
def test_redirects_cannot_send_queries_to_another_service(location, client_factory):
    client, transport, _ = client_factory(
        [HttpResponse(302, {'Location': location}, b'')]
    )
    with pytest.raises(ProviderError, match='Unexpected Open Library API URL'):
        client.get('/isbn/9780140328721.json')
    assert len(transport.calls) == 1


def test_redirect_loop_is_bounded(client_factory):
    client, transport, _ = client_factory(
        [HttpResponse(302, {'Location': '/books/OL1M.json'}, b'')] * (MAX_REDIRECTS + 1)
    )
    with pytest.raises(ProviderError, match='Invalid API redirect'):
        client.get('/isbn/9780140328721.json')
    assert len(transport.calls) == MAX_REDIRECTS + 1


def test_retry_after_seconds_and_http_date_are_respected(client_factory):
    client, transport, timer = client_factory([])
    later = format_datetime(timer.now() + timedelta(seconds=7), usegmt=True)
    transport.replies.extend(
        [
            HttpResponse(429, {'Retry-After': '3'}, b''),
            HttpResponse(503, {'retry-after': later}, b''),
            {'title': 'Recovered'},
        ]
    )
    assert client.get('/works/OL1W.json').data['title'] == 'Recovered'
    assert [call[3] for call in transport.calls] == [0, 3, 7]


def test_long_retry_after_returns_error_instead_of_retrying_early(client_factory):
    client, transport, _ = client_factory(
        [HttpResponse(429, {'Retry-After': '120'}, b'')]
    )
    with pytest.raises(ProviderError) as caught:
        client.get('/works/OL1W.json')
    assert caught.value.code == 'rate_limited'
    assert caught.value.retry_after == 120
    assert len(transport.calls) == 1


@pytest.mark.parametrize(
    ('error', 'code'),
    [
        (TimeoutError(), 'timeout'),
        (URLError(TimeoutError()), 'timeout'),
        (URLError('DNS lookup failed'), 'network_error'),
    ],
)
def test_network_failure_has_bounded_retries_and_no_cached_success(
    error, code, client_factory
):
    client, transport, _ = client_factory([error] * 3)
    with pytest.raises(ProviderError) as caught:
        client.get('/works/OL1W.json')
    assert caught.value.code == code
    assert len(transport.calls) == HttpPolicy().retries + 1
    assert not client.cache


@pytest.mark.parametrize(
    'body', [b'<html>Unavailable</html>', b'[]', b'null', b'{"pages":NaN}', b'\xff']
)
def test_bad_json_is_not_cached(body, client_factory):
    client, _, _ = client_factory([HttpResponse(200, {}, body)])
    with pytest.raises(ProviderError) as caught:
        client.get('/works/OL1W.json')
    assert caught.value.code == 'invalid_response'
    assert not client.cache


def test_response_size_is_bounded(client_factory):
    client, _, _ = client_factory(
        [HttpResponse(200, {}, b' ' * (MAX_RESPONSE_BYTES + 1))]
    )
    with pytest.raises(ProviderError, match='size limit'):
        client.get('/works/OL1W.json')


def test_nonretryable_http_status(client_factory):
    client, transport, _ = client_factory([HttpResponse(403, {}, b'')])
    with pytest.raises(ProviderError) as caught:
        client.get('/works/OL1W.json')
    assert caught.value.code == 'http_error'
    assert len(transport.calls) == 1


@pytest.mark.parametrize(
    'policy',
    [
        {'timeout': 0},
        {'cache_ttl': -1},
        {'max_retry_wait': float('nan')},
        {'retries': 4},
        {'retries': True},
        {'user_agent': 'App\nInjected: header'},
    ],
)
def test_invalid_policy_is_rejected(policy):
    with pytest.raises(ValueError):
        HttpPolicy(**policy)


def test_rate_limiter_serializes_non_cached_requests(client_factory):
    client, transport, timer = client_factory([{'n': 1}, {'n': 2}])
    limiter = RateLimiter(clock=timer.clock, sleep=timer.sleep)
    client.limiter = limiter
    client.get('/works/OL1W.json')
    client.get('/works/OL2W.json')
    assert transport.calls[1][3] - transport.calls[0][3] >= 1
