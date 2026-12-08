"""Bounded, cached JSON reads with a process-wide Open Library rate limit."""

import copy
import json
import math
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from http import HTTPStatus
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from nomad_plugin_cawpile.metadata.models import SourceSnapshot, fingerprint

BASE_URL = 'https://openlibrary.org'
MAX_RESPONSE_BYTES = 5 * 1024 * 1024
MAX_REDIRECTS = 3
MAX_RETRIES = 3
MAX_CACHE_ENTRIES = 32
RETRY_STATUSES = {408, 429, 500, 502, 503, 504}


class ProviderError(Exception):
    def __init__(self, code: str, message: str, *, retry_after: float | None = None):
        super().__init__(message)
        self.code = code
        self.retry_after = retry_after


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: Mapping[str, str]
    body: bytes


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: PLR0913 - urllib's required override signature
        return None


def http_get(url: str, headers: Mapping[str, str], timeout: float) -> HttpResponse:
    opener = build_opener(_NoRedirect())
    try:
        response = opener.open(Request(url, headers=dict(headers)), timeout=timeout)
    except HTTPError as error:
        response = error
    with response:
        body = response.read(MAX_RESPONSE_BYTES + 1)
        return HttpResponse(response.code, dict(response.headers.items()), body)


class RateLimiter:
    """All default clients in one process share this limiter, including retries."""

    def __init__(self, *, clock=time.monotonic, sleep=time.sleep):
        self.clock = clock
        self.sleep = sleep
        self.next_request = 0.0
        self.lock = threading.Lock()

    def wait(self):
        with self.lock:
            delay = max(0, self.next_request - self.clock())
            if delay:
                self.sleep(delay)
            self.next_request = self.clock() + 1


_LIMITER = RateLimiter()


@dataclass(frozen=True)
class HttpPolicy:
    user_agent: str = (
        'nomad-plugin-cawpile/0.1 (https://github.com/JFRudzinski/nomad-plugin-cawpile)'
    )
    timeout: float = 10
    retries: int = 2
    cache_ttl: float = 86400
    max_retry_wait: float = 30

    def __post_init__(self):
        if (
            not self.user_agent.strip()
            or '\r' in self.user_agent
            or '\n' in self.user_agent
        ):
            raise ValueError('Provide a valid application User-Agent.')
        if any(
            not math.isfinite(v) or v <= 0 for v in (self.timeout, self.max_retry_wait)
        ):
            raise ValueError('Timeout and maximum retry wait must be positive.')
        if not math.isfinite(self.cache_ttl) or self.cache_ttl < 0:
            raise ValueError('Cache lifetime must be nonnegative.')
        if type(self.retries) is not int or not 0 <= self.retries <= MAX_RETRIES:
            raise ValueError('Retries must be an integer from zero to three.')


@dataclass(frozen=True)
class HttpRuntime:
    """Replace time and transport together for deterministic offline tests."""

    transport: Callable = http_get
    clock: Callable = time.monotonic
    sleep: Callable = time.sleep
    now: Callable = lambda: datetime.now(UTC)
    limiter: RateLimiter | None = None


class JsonClient:
    """No credentials, cookies, HTML scraping, or cross-host redirects."""

    def __init__(
        self, policy: HttpPolicy | None = None, runtime: HttpRuntime | None = None
    ):
        policy, runtime = policy or HttpPolicy(), runtime or HttpRuntime()
        self.headers = {'User-Agent': policy.user_agent, 'Accept': 'application/json'}
        self.timeout, self.retries = policy.timeout, policy.retries
        self.cache_ttl, self.max_retry_wait = policy.cache_ttl, policy.max_retry_wait
        self.transport, self.limiter = runtime.transport, runtime.limiter or _LIMITER
        self.clock, self.sleep, self.now = runtime.clock, runtime.sleep, runtime.now
        self.cache: OrderedDict[str, tuple[float, SourceSnapshot | None]] = (
            OrderedDict()
        )
        self.lock = threading.RLock()
        self.request_count = 0
        self.cache_hits = 0

    def get(self, path: str, params: Mapping | None = None) -> SourceSnapshot | None:
        with self.lock:
            return self._get(path, params)

    def _get(self, path, params):
        url = urljoin(BASE_URL, path)
        self._check_url(url)
        if params:
            url += '?' + urlencode(params)
        cached = self.cache.get(url)
        if cached and cached[0] > self.clock():
            self.cache_hits += 1
            self.cache.move_to_end(url)
            return copy.deepcopy(cached[1])
        source = self._fetch(url)
        ttl = self.cache_ttl if source is not None else min(self.cache_ttl, 300)
        self.cache[url] = (self.clock() + ttl, copy.deepcopy(source))
        self.cache.move_to_end(url)
        while len(self.cache) > MAX_CACHE_ENTRIES:
            self.cache.popitem(last=False)
        return source

    @staticmethod
    def _check_url(url):
        parsed = urlsplit(url)
        if (
            parsed.scheme != 'https'
            or parsed.netloc != 'openlibrary.org'
            or parsed.fragment
            or not parsed.path.endswith('.json')
        ):
            raise ProviderError('invalid_response', 'Unexpected Open Library API URL.')

    def _retry_delay(self, headers, attempt):
        raw = next((v for k, v in headers.items() if k.lower() == 'retry-after'), None)
        if raw is not None:
            try:
                value = float(raw)
                if math.isfinite(value) and value >= 0:
                    return value
            except ValueError:
                pass
            try:
                return max(0, (parsedate_to_datetime(raw) - self.now()).total_seconds())
            except (TypeError, ValueError, OverflowError):
                pass
        return 2**attempt

    def _fetch(self, url):
        redirects = 0
        attempt = 0
        while True:
            self.limiter.wait()
            self.request_count += 1
            try:
                response = self.transport(url, self.headers, self.timeout)
            except (OSError, URLError) as error:
                if attempt < self.retries:
                    self.sleep(2**attempt)
                    attempt += 1
                    continue
                reason = error.reason if isinstance(error, URLError) else error
                code = (
                    'timeout' if isinstance(reason, TimeoutError) else 'network_error'
                )
                raise ProviderError(
                    code, 'Open Library could not be reached.'
                ) from error
            headers = {k.lower(): v for k, v in response.headers.items()}
            if response.status in (301, 302, 303, 307, 308):
                redirects += 1
                if redirects > MAX_REDIRECTS or 'location' not in headers:
                    raise ProviderError('invalid_response', 'Invalid API redirect.')
                url = urljoin(url, headers['location'])
                self._check_url(url)
                continue
            if response.status == HTTPStatus.NOT_FOUND:
                return None
            if response.status in RETRY_STATUSES:
                delay = self._retry_delay(headers, attempt)
                if attempt < self.retries and delay <= self.max_retry_wait:
                    self.sleep(delay)
                    attempt += 1
                    continue
                code = (
                    'rate_limited'
                    if response.status == HTTPStatus.TOO_MANY_REQUESTS
                    else 'unavailable'
                )
                raise ProviderError(
                    code, 'Open Library is temporarily unavailable.', retry_after=delay
                )
            if response.status != HTTPStatus.OK:
                raise ProviderError(
                    'http_error', f'Open Library returned HTTP {response.status}.'
                )
            if len(response.body) > MAX_RESPONSE_BYTES:
                raise ProviderError(
                    'invalid_response', 'Open Library response exceeded the size limit.'
                )
            try:
                data = json.loads(response.body)
                if not isinstance(data, dict):
                    raise ValueError('Expected an object.')
                digest = fingerprint(data)
            except (ValueError, UnicodeError) as error:
                raise ProviderError(
                    'invalid_response', 'Open Library returned invalid JSON.'
                ) from error
            return SourceSnapshot(url, self.now().isoformat(), digest, data)
