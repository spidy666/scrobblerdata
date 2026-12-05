"""Pure statistics functions.

A "listen" is a tuple (listened_at, artist, track, release, duration_ms,
release_year, genres, artist_mbid, cover_url, country, artist_listeners) with a
UTC Unix timestamp; all functions expect lists sorted by listened_at.
Names are compared case-insensitively and shown in their most common spelling.
"""

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Berlin")
DEFAULT_DURATION_MS = 210_000  # 3:30
DUPLICATE_WINDOW_SECONDS = 2
TOP_N = 10
AGE_WINDOW_YEARS = 5
AGE_AT_FORMATIVE_MUSIC = 18
AGE_MIN_LISTENS = 20


def local(timestamp):
    return datetime.fromtimestamp(timestamp, TZ)


def _norm(name):
    return (name or "").strip().casefold()


def dedupe(listens, window=DUPLICATE_WINDOW_SECONDS):
    """Drop repeats of a track within `window` seconds. Returns (kept, removed).

    A chain of repeats, each within the window of the one before, counts once.
    """
    last_seen = {}
    kept, removed = [], []
    for listen in listens:
        key = (_norm(listen[1]), _norm(listen[2]))
        if key in last_seen and listen[0] - last_seen[key] <= window:
            removed.append(listen)
        else:
            kept.append(listen)
        last_seen[key] = listen[0]
    return kept, removed


def filter_year(listens, year):
    return [x for x in listens if local(x[0]).year == year]


def listens_per_year(listens):
    return dict(sorted(Counter(local(x[0]).year for x in listens).items()))


def _artist_key(listen):
    return _norm(listen[1]) or None


def _album_key(listen):
    return (_norm(listen[1]), _norm(listen[3])) if _norm(listen[3]) else None


def _track_key(listen):
    return (_norm(listen[1]), _norm(listen[2]))


def distinct_counts(listens):
    def distinct(key):
        return len({key(x) for x in listens} - {None})

    return {
        "listens": len(listens),
        "artists": distinct(_artist_key),
        "albums": distinct(_album_key),
        "tracks": distinct(_track_key),
    }


def _top(listens, key, label, n=TOP_N):
    counts = Counter()
    spellings = defaultdict(Counter)
    for listen in listens:
        k = key(listen)
        if k is not None:
            counts[k] += 1
            spellings[k][label(listen)] += 1
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:n]
    return [(spellings[k].most_common(1)[0][0], number) for k, number in ranked]


def top_artists(listens, n=TOP_N):
    """[(artist, count)]"""
    return _top(listens, _artist_key, lambda x: x[1], n)


def top_albums(listens, n=TOP_N):
    """[((album, artist), count)]"""
    return _top(listens, _album_key, lambda x: (x[3], x[1]), n)


def top_tracks(listens, n=TOP_N):
    """[((track, artist), count)]"""
    return _top(listens, _track_key, lambda x: (x[2], x[1]), n)


def listening_time(listens):
    """Total time in ms and the percentage of listens that had to be estimated."""
    estimated = sum(1 for x in listens if not x[4])
    total = sum(x[4] or DEFAULT_DURATION_MS for x in listens)
    percent = 100 * estimated / len(listens) if listens else 0.0
    return {"total_ms": total, "estimated_percent": percent}


def per_month(listens):
    counts = Counter(local(x[0]).month for x in listens)
    return [counts[m] for m in range(1, 13)]


def per_weekday(listens):
    """Monday first."""
    counts = Counter(local(x[0]).weekday() for x in listens)
    return [counts[d] for d in range(7)]


def per_hour(listens):
    counts = Counter(local(x[0]).hour for x in listens)
    return [counts[h] for h in range(24)]


def longest_streak(listens):
    """(days, first_date, last_date) of the longest run of consecutive local days."""
    best = (0, None, None)
    start = previous = None
    for day in sorted({local(x[0]).date() for x in listens}):
        if previous is None or day - previous != timedelta(days=1):
            start = day
        previous = day
        length = (day - start).days + 1
        if length > best[0]:
            best = (length, start, day)
    return best


def most_active_day(listens):
    """(date, count); the earliest day wins a tie."""
    counts = Counter(local(x[0]).date() for x in listens)
    if not counts:
        return None
    return min(counts.items(), key=lambda item: (-item[1], item[0]))


def new_artists(listens, year):
    """Artists heard in `year` but never before. `listens` is the full history."""
    start = date(year, 1, 1)
    earlier = {_artist_key(x) for x in listens if local(x[0]).date() < start}
    in_year = filter_year(listens, year)
    all_keys = {_artist_key(x) for x in in_year} - {None}
    new_keys = all_keys - earlier
    new_listens = [x for x in in_year if _artist_key(x) in new_keys]
    return {
        "count": len(new_keys),
        "artist_percent": 100 * len(new_keys) / len(all_keys) if all_keys else 0.0,
        "listen_percent": 100 * len(new_listens) / len(in_year) if in_year else 0.0,
        "top": top_artists(new_listens),
        "has_earlier_data": bool(earlier),
    }


def monthly_top_artists(listens):
    """[(year-independent month 1-12, artist, count)] for months with listens."""
    months = defaultdict(list)
    for listen in listens:
        months[local(listen[0]).month].append(listen)
    result = []
    for month in sorted(months):
        top = top_artists(months[month], 1)
        if top:
            result.append((month, *top[0]))
    return result


def favorite_track(listens):
    """Details about the most played track, or None."""
    top = top_tracks(listens, 1)
    if not top:
        return None
    (track, artist), count = top[0]
    key = (_norm(artist), _norm(track))
    plays = [x for x in listens if _track_key(x) == key]
    best_day, best_count = most_active_day(plays)
    return {
        "track": track,
        "artist": artist,
        "count": count,
        "first": local(plays[0][0]).date(),
        "best_day": best_day,
        "best_day_count": best_count,
    }


def top_genres(listens, n=TOP_N):
    """Each listen counts once for every genre of its recording."""
    counts = Counter(genre for x in listens for genre in x[6])
    known = sum(1 for x in listens if x[6])
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:n]
    return {"top": ranked, "coverage_percent": 100 * known / len(listens) if listens else 0.0}


def decades(listens):
    """Listens per release decade, oldest decade first."""
    counts = Counter(x[5] // 10 * 10 for x in listens if x[5])
    known = sum(counts.values())
    return {
        "counts": sorted(counts.items()),
        "coverage_percent": 100 * known / len(listens) if listens else 0.0,
    }


def listening_age(listens, reference_year):
    """A playful age: as if you were 18 when your favourite era was released.

    Takes the 5-year release window with the most listens (newest wins a tie).
    None if too few listens have a known release year.
    """
    years = Counter(x[5] for x in listens if x[5])
    known = sum(years.values())
    if known < AGE_MIN_LISTENS:
        return None
    start = max(
        # The window never reaches past the reference year.
        range(
            min(min(years), reference_year) - AGE_WINDOW_YEARS + 1,
            min(max(years), reference_year - AGE_WINDOW_YEARS + 1) + 1,
        ),
        key=lambda s: (sum(years[y] for y in range(s, s + AGE_WINDOW_YEARS)), years[s + 2], s),
    )
    middle = start + AGE_WINDOW_YEARS // 2
    return {
        "age": reference_year - middle + AGE_AT_FORMATIVE_MUSIC,
        "from": start,
        "to": start + AGE_WINDOW_YEARS - 1,
        "coverage_percent": 100 * known / len(listens),
    }


def top_artist_tracks(listens, artists=5, tracks=5):
    """[(artist, listens, [(track, count)])] for the top artists."""
    result = []
    for name, count in top_artists(listens, artists):
        own = [x for x in listens if _artist_key(x) == _norm(name)]
        result.append((name, count, [(t, n) for (t, _), n in top_tracks(own, tracks)]))
    return result


def listener_types(listens, new=None):
    """[(type id, percentage that triggered it)]; ("allrounder", None) if none apply."""
    total = len(listens)
    if not total:
        return []
    hours, weekdays = per_hour(listens), per_weekday(listens)

    def share(number):
        return 100 * number / total

    rules = [
        ("night_owl", share(sum(hours[22:]) + sum(hours[:5])), 25),
        ("early_bird", share(sum(hours[5:9])), 25),
        ("weekend", share(sum(weekdays[5:])), 40),
        ("loyal_fan", share(sum(n for _, n in top_artists(listens, 1))), 20),
        ("repeat", share(sum(n for _, n in top_tracks(listens, 10))), 30),
    ]
    if new and new["has_earlier_data"]:
        rules.insert(0, ("explorer", new["artist_percent"], 50))
    matches = [(name, value) for name, value, threshold in rules if value >= threshold]
    return matches or [("allrounder", None)]


def day_counts(listens):
    """{local date: listens}"""
    return dict(Counter(local(x[0]).date() for x in listens))


def milestones(listens):
    """[(number, date, artist, track)] for the 1st, 100th, 500th and each 1000th listen."""
    numbers = [1, 100, 500, *range(1000, len(listens) + 1, 1000)]
    return [
        (n, local(listens[n - 1][0]).date(), listens[n - 1][1], listens[n - 1][2])
        for n in numbers
        if n <= len(listens)
    ]


def mainstream(listens, artists=20):
    """How widely heard your artists are among ListenBrainz users."""
    known = sorted(x[10] for x in listens if x[10] is not None)
    if not known:
        return None
    listeners = {_artist_key(x): x[10] for x in listens if x[10] is not None}
    ranked = [
        (name, listeners[_norm(name)])
        for name, _ in top_artists(listens, artists)
        if _norm(name) in listeners
    ]
    return {
        "median_listeners": known[len(known) // 2],  # weighted by your listens
        "most_popular": max(ranked, key=lambda r: r[1], default=None),
        "most_obscure": min(ranked, key=lambda r: r[1], default=None),
        "coverage_percent": 100 * len(known) / len(listens),
    }


def countries(listens, n=TOP_N):
    counts = Counter(x[9] for x in listens if x[9])
    known = sum(counts.values())
    return {
        "top": sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:n],
        "coverage_percent": 100 * known / len(listens) if listens else 0.0,
    }


def genre_trend(listens, by_year, n=5):
    """Share of listens (with known genre) per period for the top genres.

    Periods are years (by_year) or months; empty periods are left out.
    """
    names = [genre for genre, _ in top_genres(listens, n)["top"]]
    periods = defaultdict(list)
    for x in listens:
        if x[6]:
            when = local(x[0])
            periods[when.year if by_year else when.month].append(x)
    keys = sorted(periods)
    return {
        "periods": keys,
        "series": [
            (g, [round(100 * sum(g in x[6] for x in periods[k]) / len(periods[k]), 1) for k in keys])
            for g in names
        ],
    }


def album_covers(listens, albums):
    """Cover URL (or None) for each entry of top_albums()."""
    found = {}
    for x in listens:
        key = _album_key(x)
        if key and x[8]:
            found.setdefault(key, x[8])
    return [found.get((_norm(artist), _norm(album))) for (album, artist), _ in albums]


def weekday_hour(listens):
    """7 x 24 matrix of listens, Monday first."""
    matrix = [[0] * 24 for _ in range(7)]
    for x in listens:
        when = local(x[0])
        matrix[when.weekday()][when.hour] += 1
    return matrix


def artist_progress(listens, n=5):
    """Cumulative listens per month (1-12) of the top artists in one year."""
    result = []
    for name, _ in top_artists(listens, n):
        months = per_month([x for x in listens if _artist_key(x) == _norm(name)])
        result.append((name, [sum(months[: i + 1]) for i in range(12)]))
    # Do not draw months after the last listen as if they had happened.
    last = max((local(x[0]).month for x in listens), default=0)
    return [(name, values[:last]) for name, values in result]


def albums_without_cover(listens):
    """{(artist, album)} spellings of top albums (any year or all time) lacking a cover."""
    history, _ = dedupe(listens)
    periods = [history] + [filter_year(history, y) for y in listens_per_year(history)]
    wanted = set()
    for period in periods:
        albums = top_albums(period)
        for ((album, artist), _), cover in zip(albums, album_covers(period, albums)):
            if not cover:
                key = (_norm(artist), _norm(album))
                wanted |= {(x[1], x[3]) for x in period if _album_key(x) == key}
    return wanted


def _summary(listens):
    return {**distinct_counts(listens), **listening_time(listens)}


def build_report(raw_listens, year=None):
    """All report figures for one year (or all time). None if there is no data."""
    history, removed = dedupe(raw_listens)
    if year is not None:
        listens = filter_year(history, year)
        removed = filter_year(removed, year)
    else:
        listens = history
    if not listens:
        return None
    previous = filter_year(history, year - 1) if year is not None else []
    first = listens[0]
    new = new_artists(history, year) if year is not None else None
    return {
        "year": year,
        "summary": _summary(listens),
        "duplicates_removed": len(removed),
        "top_artists": top_artists(listens),
        "top_albums": top_albums(listens),
        "top_tracks": top_tracks(listens),
        "monthly_top_artists": monthly_top_artists(listens),
        "favorite_track": favorite_track(listens),
        "genres": top_genres(listens),
        "decades": decades(listens),
        "per_month": per_month(listens),
        "day_counts": day_counts(listens),
        "weekday_hour": weekday_hour(listens),
        "per_year": listens_per_year(listens),
        "artist_progress": artist_progress(listens) if year is not None else [],
        "milestones": milestones(listens),
        "mainstream": mainstream(listens),
        "countries": countries(listens),
        "genre_trend": genre_trend(listens, by_year=year is None),
        "album_covers": album_covers(listens, top_albums(listens)),
        "per_weekday": per_weekday(listens),
        "per_hour": per_hour(listens),
        "streak": longest_streak(listens),
        "most_active_day": most_active_day(listens),
        "first_listen": {"when": local(first[0]), "artist": first[1], "track": first[2]},
        "new_artists": new,
        "listening_age": listening_age(listens, year or local(listens[-1][0]).year),
        "top_artist_tracks": top_artist_tracks(listens),
        "listener_types": listener_types(listens, new),
        "previous": _summary(previous) if previous else None,
    }
