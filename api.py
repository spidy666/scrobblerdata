"""Minimal ListenBrainz API client with rate limiting and retries."""

import time

import requests

API_ROOT = "https://api.listenbrainz.org/1"
PAGE_SIZE = 1000
METADATA_BATCH_SIZE = 50
MAX_RETRIES = 6
TIMEOUT_SECONDS = 60


class ApiError(RuntimeError):
    pass


class ListenBrainzClient:
    def __init__(self, user, token=None, session=None, sleep=time.sleep, log=print):
        self.user = user
        self.session = session or requests.Session()
        self.session.headers["User-Agent"] = "listen-wrapped/1.0"
        if token:
            self.session.headers["Authorization"] = f"Token {token}"
        self.sleep = sleep
        self.log = log

    def get_listens(self, min_ts=None, max_ts=None, count=PAGE_SIZE):
        """Return one page of raw listens, newest first. Both bounds are exclusive."""
        params = {"count": count}
        if min_ts is not None:
            params["min_ts"] = min_ts
        if max_ts is not None:
            params["max_ts"] = max_ts
        url = f"{API_ROOT}/user/{requests.utils.quote(self.user, safe='')}/listens"
        return self._get(url, params)["payload"]["listens"]

    def get_recording_lengths(self, mbids):
        """Return {mbid: length_ms or None} for up to METADATA_BATCH_SIZE recordings.

        Uses ListenBrainz's metadata endpoint, which serves MusicBrainz data.
        """
        data = self._get(f"{API_ROOT}/metadata/recording/", {"recording_mbids": ",".join(mbids)})
        return {m: ((data.get(m) or {}).get("recording") or {}).get("length") or None for m in mbids}

    def _get(self, url, params):
        for attempt in range(MAX_RETRIES + 1):
            backoff = min(2 ** attempt, 60)
            try:
                response = self.session.get(url, params=params, timeout=TIMEOUT_SECONDS)
            except (requests.ConnectionError, requests.Timeout) as exc:
                reason = type(exc).__name__
            else:
                status = response.status_code
                if status == 200:
                    self._respect_rate_limit(response.headers)
                    return response.json()
                if status != 429 and status < 500:
                    raise ApiError(f"HTTP {status}: {response.text[:200]}")
                reason = f"HTTP {status}"
                if status == 429:
                    backoff = max(backoff, _header_int(response.headers, "X-RateLimit-Reset-In", 0))
            if attempt < MAX_RETRIES:
                self.log(f"  {reason} - Wiederholung in {backoff}s ({attempt + 1}/{MAX_RETRIES})")
                self.sleep(backoff)
        raise ApiError(f"Abbruch nach {MAX_RETRIES} Wiederholungen: {reason}")

    def _respect_rate_limit(self, headers):
        if _header_int(headers, "X-RateLimit-Remaining", 1) <= 0:
            wait = _header_int(headers, "X-RateLimit-Reset-In", 1) + 1
            self.log(f"  Rate-Limit erreicht, warte {wait}s")
            self.sleep(wait)


def _header_int(headers, name, default):
    try:
        return int(headers.get(name, default))
    except (TypeError, ValueError):
        return default
