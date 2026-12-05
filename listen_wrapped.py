"""listen-wrapped command line interface."""

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

import requests
from dotenv import load_dotenv

import api
import db
import report
import stats

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "listens.db"


def sync(conn, client, max_pages=None, full=False, log=print):
    """Fetch listens into the database.

    Two phases, both safe to interrupt because every page is committed:
    1. Backfill (until finished once, or again with full=True): walk backwards
       with max_ts, remembering the position in the meta table.
    2. Update: walk forwards from the newest stored listen with min_ts.
    """
    pages = 0

    def limit_reached():
        return max_pages is not None and pages >= max_pages

    def store(listens):
        nonlocal pages
        pages += 1
        new = db.insert_listens(conn, [db.parse_listen(item) for item in listens])
        stamps = [item["listened_at"] for item in listens]
        log(
            f"Seite {pages}: {len(listens)} geladen, {new} neu, {db.count(conn)} gesamt "
            f"({_day(min(stamps))} bis {_day(max(stamps))})"
        )

    if full:
        db.set_meta(conn, "backfill_done", "0")
        db.set_meta(conn, "backfill_cursor", None)

    if db.get_meta(conn, "backfill_done") != "1":
        cursor = db.get_meta(conn, "backfill_cursor")
        max_ts = None if cursor is None else int(cursor)
        while not limit_reached():
            listens = client.get_listens(max_ts=max_ts)
            if not listens:
                db.set_meta(conn, "backfill_done", "1")
                log("Historie vollständig geladen.")
                break
            store(listens)
            page_oldest = min(item["listened_at"] for item in listens)
            # +1 re-reads the boundary second, so listens sharing it are not lost.
            # Always move backwards, even if a page only holds one second.
            next_ts = page_oldest + 1
            max_ts = page_oldest if max_ts is not None and next_ts >= max_ts else next_ts
            db.set_meta(conn, "backfill_cursor", str(max_ts))

    if db.get_meta(conn, "backfill_done") == "1":
        newest = db.newest_ts(conn)
        min_ts = 0 if newest is None else newest - 1
        while not limit_reached():
            listens = client.get_listens(min_ts=min_ts)
            if not listens:
                log("Alles aktuell.")
                break
            store(listens)
            page_newest = max(item["listened_at"] for item in listens)
            next_ts = page_newest - 1
            min_ts = page_newest if next_ts <= min_ts else next_ts

    if limit_reached():
        log(f"--max-pages {max_pages} erreicht. Erneuter Aufruf macht hier weiter.")


def fetch_info(conn, client, log=print):
    """Look up length, release year and genres for new recordings."""
    missing = db.mbids_without_info(conn)
    size = api.METADATA_BATCH_SIZE
    for start in range(0, len(missing), size):
        db.save_info(conn, client.get_recording_info(missing[start : start + size]))
        log(f"Metadaten: {min(start + size, len(missing))}/{len(missing)}")


def fetch_artists(conn, client, log=print):
    """Look up country and listener count for new artists."""
    missing = db.artists_without_info(conn)
    size = api.ARTIST_BATCH_SIZE
    for start in range(0, len(missing), size):
        db.save_artists(conn, client.get_artist_info(missing[start : start + size]))
        log(f"Künstlerdaten: {min(start + size, len(missing))}/{len(missing)}")


def fetch_covers(conn, client, log=print):
    """Search covers for top albums that have none via their recordings."""
    wanted = sorted(stats.albums_without_cover(db.load_listens(conn)) - db.searched_albums(conn))
    for number, (artist, album) in enumerate(wanted, 1):
        try:
            cover = client.find_album_cover(artist, album)
        except (api.ApiError, requests.RequestException) as exc:
            log(f"Cover {number}/{len(wanted)} übersprungen ({exc}); nächster Sync versucht es erneut.")
            continue
        db.save_album_cover(conn, artist, album, cover)
        log(f"Cover {number}/{len(wanted)}: {artist} – {album}: {'gefunden' if cover else 'keines'}")


def _day(timestamp):
    return datetime.fromtimestamp(timestamp, stats.TZ).strftime("%d.%m.%Y")


def cmd_sync(args):
    user = os.getenv("LB_USER")
    if not user:
        sys.exit("LB_USER fehlt. Lege eine .env an (siehe .env.example).")
    client = api.ListenBrainzClient(user, os.getenv("LB_TOKEN") or None)
    conn = db.connect(DB_PATH)
    try:
        sync(conn, client, max_pages=args.max_pages, full=args.full)
        fetch_info(conn, client)
        fetch_artists(conn, client)
        fetch_covers(conn, client)
    except KeyboardInterrupt:
        print("\nAbgebrochen. Erneuter Aufruf setzt den Sync fort.")
        sys.exit(130)
    except api.ApiError as exc:
        sys.exit(f"{exc}\nBereits geladene Seiten sind gespeichert.")
    finally:
        print(f"Datenbank: {db.count(conn)} Listens")
        conn.close()


def cmd_export(args):
    conn = db.connect(DB_PATH)
    target = BASE_DIR / "listens.csv"
    written = db.export_csv(conn, target)
    conn.close()
    print(f"{written} Listens nach {target} exportiert.")


def cmd_report(args):
    conn = db.connect(DB_PATH)
    listens = db.load_listens(conn)
    conn.close()
    data = stats.build_report(listens, args.year)
    if data is None:
        sys.exit("Keine Listens für diesen Zeitraum. Erst 'sync' ausführen bzw. 'years' prüfen.")
    target = BASE_DIR / f"wrapped_{args.year or 'all'}.html"
    target.write_text(report.render(data), encoding="utf-8")
    print(f"Report geschrieben: {target}")


def cmd_years(args):
    conn = db.connect(DB_PATH)
    listens = db.load_listens(conn)
    conn.close()
    kept, _ = stats.dedupe(listens)
    raw = stats.listens_per_year(listens)
    for year, number in stats.listens_per_year(kept).items():
        print(f"{year}: {number} Listens ({raw[year] - number} Doppelte ausgefiltert)")


def _positive_int(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("muss mindestens 1 sein")
    return value


def build_parser():
    parser = argparse.ArgumentParser(prog="listen_wrapped.py", description="ListenBrainz Wrapped")
    commands = parser.add_subparsers(dest="command", required=True)

    p_sync = commands.add_parser("sync", help="Historie herunterladen bzw. aktualisieren")
    p_sync.add_argument("--max-pages", type=_positive_int, help="höchstens so viele Seiten laden")
    p_sync.add_argument(
        "--full", action="store_true", help="gesamte Historie erneut durchlaufen (für Nachimporte)"
    )
    p_sync.set_defaults(func=cmd_sync)

    p_export = commands.add_parser("export", help="Daten exportieren")
    p_export.add_argument("--csv", action="store_true", required=True, help="als listens.csv")
    p_export.set_defaults(func=cmd_export)

    p_report = commands.add_parser("report", help="HTML-Report erzeugen")
    p_report.add_argument("--year", type=int, help="Jahr (ohne Angabe: gesamte Zeit)")
    p_report.set_defaults(func=cmd_report)

    p_years = commands.add_parser("years", help="Jahre mit Anzahl auflisten")
    p_years.set_defaults(func=cmd_years)

    return parser


def main(argv=None):
    load_dotenv(BASE_DIR / ".env")
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
