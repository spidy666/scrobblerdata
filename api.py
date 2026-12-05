"""Minimal ListenBrainz API client with rate limiting and retries."""

import re
import time

import requests

API_ROOT = "https://api.listenbrainz.org/1"
MUSICBRAINZ_ARTISTS = "https://musicbrainz.org/ws/2/artist"
ARTIST_BATCH_SIZE = 50
MUSICBRAINZ_RELEASE_GROUPS = "https://musicbrainz.org/ws/2/release-group"
COVER_ART_ROOT = "https://coverartarchive.org/release-group"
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
        params = {"recording_mbids": ",".join(mbids), "inc": "artist tag release"}
        data = self._get(f"{API_ROOT}/metadata/recording/", params)
        return {mbid: parse_recording_info(data.get(mbid) or {}) for mbid in mbids}

    def get_artist_info(self, mbids):
        """Return {artist_mbid: (country, listeners)} for up to ARTIST_BATCH_SIZE artists."""
        listeners = self._get(f"{API_ROOT}/popularity/artist", None, json={"artist_mbids": mbids})
        listeners = {x["artist_mbid"]: x.get("total_user_count") for x in listeners}
        # MusicBrainz allows one request per second and must not see the LB token.
        self.sleep(1.1)
        found = self._get(
            MUSICBRAINZ_ARTISTS,
            {"query": " OR ".join(f"arid:{m}" for m in mbids), "fmt": "json", "limit": len(mbids)},
            headers={"Authorization": None},
        )
        countries = {x["id"]: _country(x) for x in found.get("artists", [])}
        return {m: (countries.get(m), listeners.get(m)) for m in mbids}

    def find_album_cover(self, artist, album):
        """Cover URL of the release group matching artist and title, or None."""
        title = base_title(album)
        self.sleep(1.1)  # MusicBrainz: one request per second, no LB token
        found = self._get(
            MUSICBRAINZ_RELEASE_GROUPS,
            {"query": f'releasegroup:"{_quote(title)}" AND artist:"{_quote(artist)}"',
             "fmt": "json", "limit": 5},
            headers={"Authorization": None},
        )
        for group in found.get("release-groups", []):
            if _plain(base_title(group.get("title", ""))) != _plain(title):
                continue
            url = f"{COVER_ART_ROOT}/{group['id']}/front-250"
            # Only check that an image exists; the report loads it later.
            response = self.session.head(
                url, headers={"Authorization": None}, timeout=TIMEOUT_SECONDS
            )
            if response.status_code in (200, 307):
                return url
            if response.status_code != 404:
                raise ApiError(f"Cover Art Archive: HTTP {response.status_code}")
        return None

    def _get(self, url, params, json=None, headers=None):
        """GET, or POST if a JSON body is given."""
        for attempt in range(MAX_RETRIES + 1):
            backoff = min(2 ** attempt, 60)
            try:
                if json is None:
                    response = self.session.get(
                        url, params=params, headers=headers, timeout=TIMEOUT_SECONDS
                    )
                else:
                    response = self.session.post(url, json=json, timeout=TIMEOUT_SECONDS)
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


def base_title(title):
    """Album title without a trailing edition note such as "(Deluxe Version)"."""
    return re.sub(r"\s*[(\[][^()\[\]]*[)\]]\s*$", "", title).strip() or title


def _plain(title):
    return re.sub(r"\W+", "", title.casefold())


def _quote(text):
    return text.replace("\\", "\\\\").replace('"', '\\"')


def parse_recording_info(entry):
    recording = entry.get("recording") or {}
    tags = entry.get("tag") or {}
    year = str(recording.get("first_release_date") or "")[:4]
    artists = (entry.get("artist") or {}).get("artists") or [{}]
    release = entry.get("release") or {}
    cover = None
    if release.get("caa_id") and release.get("caa_release_mbid"):
        cover = (
            "https://coverartarchive.org/release/"
            f"{release['caa_release_mbid']}/{release['caa_id']}-250.jpg"
        )
    return {
        "artist_mbid": artists[0].get("artist_mbid"),
        "release_name": release.get("name"),
        "cover_url": cover,
        "length_ms": recording.get("length") or None,
        "release_year": int(year) if year.isdigit() else None,
        # Recording genres first; fall back to the artist's genres.
        "genres": _genres(tags.get("recording")) or _genres(tags.get("artist")),
    }


def _country(artist):
    """The artist's area name if it is a country, else None."""
    area = artist.get("area") or {}
    if area.get("type") == "Country":
        return area.get("name")
    return artist.get("country")  # ISO code as a fallback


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
