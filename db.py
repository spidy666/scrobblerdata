"""SQLite storage for listens."""

import csv
import json
import sqlite3

COLUMNS = (
    "listened_at",
    "artist_name",
    "track_name",
    "release_name",
    "recording_msid",
    "recording_mbid",
    "duration_ms",
    "submission_client",
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS listens (
    listened_at       INTEGER NOT NULL,  -- Unix timestamp, UTC
    artist_name       TEXT NOT NULL,
    track_name        TEXT NOT NULL,
    release_name      TEXT,
    recording_msid    TEXT,
    recording_mbid    TEXT,
    duration_ms       INTEGER,
    submission_client TEXT,
    UNIQUE (listened_at, artist_name, track_name)
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS recording_info (  -- cache of MusicBrainz data
    recording_mbid TEXT PRIMARY KEY,
    length_ms      INTEGER,  -- NULL: MusicBrainz has no value
    release_year   INTEGER,
    genres         TEXT      -- JSON list
);
CREATE TABLE IF NOT EXISTS recording_links (
    recording_mbid TEXT PRIMARY KEY,
    artist_mbid    TEXT,     -- first credited artist
    release_name   TEXT,     -- release the cover belongs to
    cover_url      TEXT
);
CREATE TABLE IF NOT EXISTS album_search (  -- covers found by artist + album name
    artist_name  TEXT NOT NULL,
    release_name TEXT NOT NULL,
    cover_url    TEXT,        -- NULL: searched, nothing found
    PRIMARY KEY (artist_name, release_name)
);
CREATE TABLE IF NOT EXISTS artist_info (
    artist_mbid TEXT PRIMARY KEY,
    country     TEXT,        -- English area name from MusicBrainz
    listeners   INTEGER      -- ListenBrainz users who played the artist
);
"""


def connect(path):
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


def parse_listen(raw):
    """Convert one API listen object into a row dict."""
    meta = raw.get("track_metadata") or {}
    info = meta.get("additional_info") or {}
    mapping = meta.get("mbid_mapping") or {}
    return {
        "listened_at": int(raw["listened_at"]),
        "artist_name": meta.get("artist_name") or "",
        "track_name": meta.get("track_name") or "",
        "release_name": meta.get("release_name") or None,
        "recording_msid": raw.get("recording_msid") or info.get("recording_msid"),
        "recording_mbid": mapping.get("recording_mbid") or info.get("recording_mbid") or None,
        "duration_ms": _duration_ms(info, mapping),
        "submission_client": info.get("submission_client") or None,
    }


def _duration_ms(info, mapping):
    # additional_info may carry "duration_ms" or "duration" (seconds).
    candidates = (
        (info.get("duration_ms"), 1),
        (info.get("duration"), 1000),
        (mapping.get("duration_ms"), 1),
    )
    for value, factor in candidates:
        try:
            ms = int(float(value) * factor)
        except (TypeError, ValueError, OverflowError):
            continue
        if ms > 0:
            return ms
    return None


def insert_listens(conn, rows):
    """Insert rows, skipping duplicates. Returns the number of new rows."""
    before = conn.total_changes
    placeholders = ", ".join(f":{c}" for c in COLUMNS)
    with conn:
        conn.executemany(
            f"INSERT OR IGNORE INTO listens ({', '.join(COLUMNS)}) VALUES ({placeholders})",
            rows,
        )
    return conn.total_changes - before


def count(conn):
    return conn.execute("SELECT COUNT(*) FROM listens").fetchone()[0]


def newest_ts(conn):
    return conn.execute("SELECT MAX(listened_at) FROM listens").fetchone()[0]


def get_meta(conn, key):
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row[0] if row else None


def set_meta(conn, key, value):
    with conn:
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, value))


def mbids_without_info(conn):
    """Recording MBIDs that have not been looked up yet."""
    rows = conn.execute(
        "SELECT DISTINCT recording_mbid FROM listens "
        "WHERE recording_mbid IS NOT NULL "
        "AND recording_mbid NOT IN (SELECT recording_mbid FROM recording_links)"
    )
    return [row[0] for row in rows]


def save_info(conn, infos):
    """Store {mbid: {"length_ms": .., "release_year": .., "genres": [..]}}."""
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO recording_info VALUES (?, ?, ?, ?)",
            [
                (mbid, i.get("length_ms"), i.get("release_year"), json.dumps(i.get("genres") or []))
                for mbid, i in infos.items()
            ],
        )
    _save_links(conn, infos)


def _save_links(conn, infos):
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO recording_links VALUES (?, ?, ?, ?)",
            [
                (mbid, i.get("artist_mbid"), i.get("release_name"), i.get("cover_url"))
                for mbid, i in infos.items()
            ],
        )


def artists_without_info(conn):
    rows = conn.execute(
        "SELECT DISTINCT artist_mbid FROM recording_links WHERE artist_mbid IS NOT NULL "
        "AND artist_mbid NOT IN (SELECT artist_mbid FROM artist_info)"
    )
    return [row[0] for row in rows]


def save_artists(conn, artists):
    """Store {artist_mbid: (country, listeners)}."""
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO artist_info VALUES (?, ?, ?)",
            [(mbid, country, listeners) for mbid, (country, listeners) in artists.items()],
        )


def searched_albums(conn):
    return set(conn.execute("SELECT artist_name, release_name FROM album_search"))


def save_album_cover(conn, artist, release, cover_url):
    with conn:
        conn.execute("INSERT OR REPLACE INTO album_search VALUES (?, ?, ?)", (artist, release, cover_url))


def load_listens(conn):
    """All listens, oldest first, with the best known duration.

    Returns tuples (listened_at, artist, track, release, duration_ms,
    release_year, genres, artist_mbid, cover_url, country, artist_listeners).
    The cover is only used if its release title matches the listen's album.
    """
    rows = conn.execute(
        "SELECT l.listened_at, l.artist_name, l.track_name, l.release_name, "
        "       COALESCE(l.duration_ms, r.length_ms), r.release_year, r.genres, k.artist_mbid, "
        "       COALESCE(CASE WHEN LOWER(k.release_name) = LOWER(l.release_name) "
        "                THEN k.cover_url END, s.cover_url), "
        "       a.country, a.listeners "
        "FROM listens l LEFT JOIN recording_info r USING (recording_mbid) "
        "LEFT JOIN recording_links k USING (recording_mbid) "
        "LEFT JOIN artist_info a ON a.artist_mbid = k.artist_mbid "
        "LEFT JOIN album_search s ON s.artist_name = l.artist_name AND s.release_name = l.release_name "
        "ORDER BY l.listened_at, l.artist_name, l.track_name"
    )
    return [row[:6] + (tuple(json.loads(row[6] or "[]")),) + row[7:] for row in rows]


def export_csv(conn, path):
    """Write all listens to CSV, oldest first. Returns the number of rows."""
    rows = conn.execute(f"SELECT {', '.join(COLUMNS)} FROM listens ORDER BY listened_at")
    written = 0
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(COLUMNS)
        for row in rows:
            writer.writerow(row)
            written += 1
    return written
