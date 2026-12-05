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

    def get_recording_info(self, mbids):
        """Return {mbid: info} for up to METADATA_BATCH_SIZE recordings.

        Uses ListenBrainz's metadata endpoint, which serves MusicBrainz data.
        """
        params = {"recording_mbids": ",".join(mbids), "inc": "artist tag"}
        data = self._get(f"{API_ROOT}/metadata/recording/", params)
        return {mbid: parse_recording_info(data.get(mbid) or {}) for mbid in mbids}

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


def parse_recording_info(entry):
    recording = entry.get("recording") or {}
    tags = entry.get("tag") or {}
    year = str(recording.get("first_release_date") or "")[:4]
    return {
        "length_ms": recording.get("length") or None,
        "release_year": int(year) if year.isdigit() else None,
        # Recording genres first; fall back to the artist's genres.
        "genres": _genres(tags.get("recording")) or _genres(tags.get("artist")),
    }


def _genres(tags, limit=3):
    """The most voted tags that are official MusicBrainz genres."""
    found = [t for t in tags or [] if t.get("genre_mbid") and t.get("count", 0) > 0]
    found.sort(key=lambda t: (-t["count"], t["tag"]))
    return list(dict.fromkeys(t["tag"] for t in found))[:limit]


def _header_int(headers, name, default):
    try:
        return int(headers.get(name, default))
    except (TypeError, ValueError):
        return default
