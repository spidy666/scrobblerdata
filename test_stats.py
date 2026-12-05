from datetime import date, datetime, timezone

import pytest

import db
import stats


def ts(*args):
    """Unix timestamp for a Europe/Berlin wall-clock time."""
    return int(datetime(*args, tzinfo=stats.TZ).timestamp())


def utc(*args):
    return int(datetime(*args, tzinfo=timezone.utc).timestamp())


@pytest.fixture
def conn():
    connection = db.connect(":memory:")
    yield connection
    connection.close()


def add(conn, when, artist="A", track=None, release="R", duration_ms=None, mbid=None):
    db.insert_listens(conn, [{
        "listened_at": when, "artist_name": artist, "track_name": track or f"t{when}",
        "release_name": release, "recording_msid": None, "recording_mbid": mbid,
        "duration_ms": duration_ms, "submission_client": None,
    }])


def test_new_year_midnight_uses_berlin_time(conn):
    add(conn, utc(2011, 12, 31, 22, 59))  # 23:59 in Berlin
    add(conn, utc(2011, 12, 31, 23, 0))   # 00:00 on 1 Jan in Berlin
    listens = db.load_listens(conn)
    assert stats.listens_per_year(listens) == {2011: 1, 2012: 1}
    report = stats.build_report(listens, 2012)
    assert report["first_listen"]["when"].replace(tzinfo=None) == datetime(2012, 1, 1, 0, 0)
    assert report["per_month"][0] == 1 and report["per_hour"][0] == 1


def test_summer_time_hour_and_weekday(conn):
    add(conn, utc(2012, 6, 30, 22, 30))  # Sunday 00:30 CEST
    listens = db.load_listens(conn)
    assert stats.per_hour(listens)[0] == 1
    assert stats.per_weekday(listens)[6] == 1
    assert stats.per_month(listens)[6] == 1


def test_longest_streak_across_dst_change(conn):
    for day in (24, 25, 26):  # clocks change on 25 March 2012
        add(conn, ts(2012, 3, day, 23, 30))
    add(conn, ts(2012, 3, 26, 23, 45))
    add(conn, ts(2012, 3, 28, 12, 0))
    assert stats.longest_streak(db.load_listens(conn)) == (3, date(2012, 3, 24), date(2012, 3, 26))


def test_streak_of_empty_history():
    assert stats.longest_streak([]) == (0, None, None)


def test_new_artists(conn):
    add(conn, ts(2011, 12, 31, 23, 59), artist="Old")
    add(conn, ts(2012, 1, 1, 0, 0), artist="OLD ")  # same artist, other spelling
    add(conn, ts(2012, 2, 1, 12, 0), artist="New")
    add(conn, ts(2012, 2, 2, 12, 0), artist="New")
    add(conn, ts(2013, 1, 1, 12, 0), artist="Later")
    result = stats.new_artists(db.load_listens(conn), 2012)
    assert result["count"] == 1
    assert result["top"] == [("New", 2)]
    assert result["artist_percent"] == 50
    assert result["listen_percent"] == pytest.approx(200 / 3)
    assert result["has_earlier_data"]


def test_dedupe_window(conn):
    start = ts(2012, 5, 1, 12, 0)
    for offset in (0, 1, 2, 3, 200):
        add(conn, start + offset, track="Song")
    kept, removed = stats.dedupe(db.load_listens(conn))
    assert [x[0] - start for x in kept] == [0, 200]  # the 1s chain counts once
    assert len(removed) == 3


def test_listening_time_prefers_own_duration_then_musicbrainz(conn):
    add(conn, ts(2012, 1, 1, 1), duration_ms=100_000, mbid="x")
    add(conn, ts(2012, 1, 1, 2), mbid="y")
    add(conn, ts(2012, 1, 1, 3), mbid="unknown")
    add(conn, ts(2012, 1, 1, 4))
    db.save_info(conn, {"x": {"length_ms": 1}, "y": {"length_ms": 200_000}, "unknown": {}})
    result = stats.listening_time(db.load_listens(conn))
    assert result["total_ms"] == 100_000 + 200_000 + 2 * stats.DEFAULT_DURATION_MS
    assert result["estimated_percent"] == 50


def test_previous_year_and_all_time(conn):
    add(conn, ts(2011, 5, 1, 12))
    add(conn, ts(2012, 5, 1, 12))
    listens = db.load_listens(conn)
    assert stats.build_report(listens, 2012)["previous"]["listens"] == 1
    assert stats.build_report(listens, 2011)["previous"] is None
    assert stats.build_report(listens)["summary"]["listens"] == 2
    assert stats.build_report(listens, 1999) is None


def test_monthly_top_artist_and_favorite_track(conn):
    add(conn, ts(2012, 1, 1, 10), artist="A", track="x")
    add(conn, ts(2012, 3, 5, 10), artist="B", track="y")
    add(conn, ts(2012, 3, 5, 11), artist="B", track="y")
    add(conn, ts(2012, 3, 6, 11), artist="B", track="y")
    listens = db.load_listens(conn)
    assert stats.monthly_top_artists(listens) == [(1, "A", 1), (3, "B", 3)]
    favorite = stats.favorite_track(listens)
    assert (favorite["track"], favorite["count"]) == ("y", 3)
    assert favorite["first"] == favorite["best_day"] == date(2012, 3, 5)
    assert favorite["best_day_count"] == 2


def test_genres_and_decades_report_coverage(conn):
    add(conn, ts(2012, 1, 1, 10), mbid="x")
    add(conn, ts(2012, 1, 2, 10))
    db.save_info(conn, {"x": {"release_year": 1999, "genres": ["rock", "pop"]}})
    listens = db.load_listens(conn)
    assert stats.top_genres(listens) == {"top": [("pop", 1), ("rock", 1)], "coverage_percent": 50}
    assert stats.decades(listens) == {"counts": [(1990, 1)], "coverage_percent": 50}


def test_listening_age(conn):
    for i in range(20):
        add(conn, ts(2012, 1, 1, 12, i), mbid="x" if i < 15 else "y")
    db.save_info(conn, {"x": {"release_year": 2005}, "y": {"release_year": 1980}})
    age = stats.listening_age(db.load_listens(conn), 2012)
    assert (age["from"], age["to"], age["age"]) == (2003, 2007, 25)
    assert stats.listening_age(db.load_listens(conn)[:19], 2012) is None


def test_top_artist_tracks_and_listener_types(conn):
    for i in range(4):
        add(conn, ts(2012, 1, 2, 23, i), artist="A", track="x" if i else "z")
    listens = db.load_listens(conn)
    assert stats.top_artist_tracks(listens) == [("A", 4, [("x", 3), ("z", 1)])]
    types = dict(stats.listener_types(listens))
    assert set(types) == {"night_owl", "loyal_fan", "repeat"}
    assert stats.listener_types([]) == []


def test_milestones_and_day_counts(conn):
    for i in range(101):
        add(conn, ts(2012, 1, 1, 12) + i * 60, track=f"n{i + 1}")
    listens = db.load_listens(conn)
    assert [(m[0], m[3]) for m in stats.milestones(listens)] == [(1, "n1"), (100, "n100")]
    assert stats.day_counts(listens) == {date(2012, 1, 1): 101}


def test_artist_data_covers_and_genre_trend(conn):
    add(conn, ts(2012, 1, 1, 10), artist="A", release="R", mbid="x")
    add(conn, ts(2012, 2, 1, 10), artist="B", release="Other", mbid="y")
    db.save_info(conn, {
        "x": {"genres": ["rock"], "artist_mbid": "a", "release_name": "r", "cover_url": "u"},
        "y": {"genres": ["pop"], "artist_mbid": "b", "release_name": "R", "cover_url": "v"},
    })
    db.save_artists(conn, {"a": ("Germany", 10), "b": (None, 500)})
    listens = db.load_listens(conn)
    assert stats.countries(listens) == {"top": [("Germany", 1)], "coverage_percent": 50}
    popular = stats.mainstream(listens)
    assert popular["most_popular"] == ("B", 500) and popular["most_obscure"] == ("A", 10)
    assert stats.album_covers(listens, [(("R", "A"), 1), (("Other", "B"), 1)]) == ["u", None]
    trend = stats.genre_trend(listens, by_year=False)
    assert trend == {"periods": [1, 2], "series": [("pop", [0, 100]), ("rock", [100, 0])]}


def test_weekday_hour_and_artist_progress(conn):
    add(conn, ts(2012, 1, 2, 23), artist="A")  # a Monday
    add(conn, ts(2012, 3, 5, 23), artist="A")
    listens = db.load_listens(conn)
    assert stats.weekday_hour(listens)[0][23] == 2
    assert stats.artist_progress(listens) == [("A", [1, 1, 2])]
    assert stats.artist_progress([]) == []


def test_searched_cover_fills_gap(conn):
    add(conn, ts(2012, 1, 1, 10), artist="A", release="R (Deluxe)")
    assert stats.albums_without_cover(db.load_listens(conn)) == {("A", "R (Deluxe)")}
    db.save_album_cover(conn, "A", "R (Deluxe)", "u")
    listens = db.load_listens(conn)
    assert stats.albums_without_cover(listens) == set()
    assert listens[0][8] == "u"
