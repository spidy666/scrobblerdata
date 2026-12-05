"""Render the report data from stats.build_report as a standalone HTML page."""

import json
from html import escape

CHART_JS = "https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"
MONTHS = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]
WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]

STYLE = """
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:#0f0f12;color:#f4f4f6;font:16px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:640px;margin:0 auto;padding:16px}
header{padding:40px 22px;border-radius:20px;background:linear-gradient(135deg,#4a1d96,#9d174d 60%,#c2410c)}
h1{margin:0;font-size:clamp(2rem,10vw,3.2rem);line-height:1.05}
section{background:#1a1a19;border-radius:16px;padding:18px;margin-top:14px}
h2{margin:0 0 12px;font-size:1.15rem}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.tile{background:#26262a;border-radius:12px;padding:12px;min-width:0}
.tile b{display:block;font-size:1.6rem;overflow-wrap:anywhere}
.muted,.tile span,li small{color:#a9a9b2;font-size:.85rem}
ol{list-style:none;margin:0;padding:0;counter-reset:r}
li{counter-increment:r;display:flex;gap:12px;align-items:center;padding:7px 0;border-top:1px solid #2c2c30}
li:first-child{border:0}
li::before{content:counter(r);width:1.6em;font-weight:700;color:#a9a9b2;text-align:right}
li div{flex:1;min-width:0;overflow-wrap:anywhere}
li small{display:block}
.chart{position:relative;height:220px}
details{margin-top:8px;color:#a9a9b2;font-size:.85rem}
table{border-collapse:collapse;width:100%}
td,th{text-align:right;padding:3px 6px;border-top:1px solid #2c2c30}
td:first-child,th:first-child{text-align:left}
"""

SCRIPT = """
if (window.Chart) {
  Chart.defaults.color = "#a9a9b2";
  for (const c of CHARTS) {
    new Chart(document.getElementById(c.id), {
      type: "bar",
      data: {labels: c.labels, datasets: [{label: "Listens", data: c.values,
        backgroundColor: "#3987e5", borderRadius: 4, maxBarThickness: 28}]},
      options: {maintainAspectRatio: false, interaction: {mode: "index", intersect: false},
        plugins: {legend: {display: false}},
        scales: {x: {grid: {display: false}},
                 y: {beginAtZero: true, grid: {color: "#2c2c30"}, ticks: {precision: 0}}}}
    });
  }
} else {
  document.querySelectorAll(".chart").forEach(e => e.remove());
  document.querySelectorAll("details").forEach(e => e.open = true);
}
"""


def number(value):
    """German thousands separator."""
    return f"{value:,}".replace(",", ".")


def percent(value):
    return f"{value:.1f}".replace(".", ",") + " %"


def day(value):
    return value.strftime("%d.%m.%Y")


def hours(ms):
    return f"{number(round(ms / 3_600_000))} h" if ms >= 36_000_000 else (
        f"{ms / 3_600_000:.1f}".replace(".", ",") + " h")


def _section(title, body):
    return f"<section><h2>{title}</h2>{body}</section>"


def _tiles(items):
    cells = "".join(
        f'<div class="tile"><span>{label}</span><b>{value}</b>'
        f'{f"<span>{note}</span>" if note else ""}</div>'
        for label, value, note in items
    )
    return f'<div class="grid">{cells}</div>'


def _ranking(entries):
    """entries: [(title, subtitle or None, count)]"""
    rows = "".join(
        f"<li><div>{escape(title)}{f'<small>{escape(sub)}</small>' if sub else ''}</div>"
        f"<span>{number(count)}×</span></li>"
        for title, sub, count in entries
    )
    return f"<ol>{rows}</ol>" if rows else '<p class="muted">Keine Daten.</p>'


def _ranking_plain(counts):
    """Chronological decade table."""
    rows = "".join(f"<tr><td>{d}er</td><td>{number(c)}×</td></tr>" for d, c in counts)
    return f"<table>{rows}</table>"


def _chart(chart_id, title, labels, values):
    rows = "".join(f"<tr><td>{label}</td><td>{number(v)}</td></tr>" for label, v in zip(labels, values))
    return _section(
        title,
        f'<div class="chart"><canvas id="{chart_id}" role="img" aria-label="{title}"></canvas></div>'
        f"<details><summary>Als Tabelle</summary><table><tr><th></th><th>Listens</th></tr>"
        f"{rows}</table></details>",
    )


def _change(now, before):
    if not before:
        return "–"
    delta = 100 * (now - before) / before
    return ("+" if delta >= 0 else "−") + percent(abs(delta))


def _comparison(data):
    now, before = data["summary"], data["previous"]
    rows = [(label, number(now[k]), number(before[k]), _change(now[k], before[k])) for label, k in
            (("Listens", "listens"), ("Künstler", "artists"), ("Alben", "albums"), ("Tracks", "tracks"))]
    rows.append(("Hörzeit", hours(now["total_ms"]), hours(before["total_ms"]),
                 _change(now["total_ms"], before["total_ms"])))
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    year = data["year"]
    return _section(
        f"Vergleich mit {year - 1}",
        f"<table><tr><th></th><th>{year}</th><th>{year - 1}</th><th>Änderung</th></tr>{body}</table>",
    )


def _favorite(fav):
    return _section("Dein Lieblingssong", (
        f"<p><b>{escape(fav['track'])}</b><br><span class=\"muted\">{escape(fav['artist'])}</span></p>"
        + _tiles([
            ("Gehört", f"{number(fav['count'])}×", ""),
            ("Zum ersten Mal", day(fav["first"]), "in diesem Zeitraum"),
            ("Am häufigsten", day(fav["best_day"]), f"{number(fav['best_day_count'])}× an diesem Tag"),
        ])
    ))


def _coverage(value):
    return f'<p class="muted">Bekannt für {percent(value)} der Listens (MusicBrainz).</p>'


def render(data):
    year = data["year"]
    title = f"Dein Wrapped {year}" if year else "Dein Wrapped: die gesamte Zeit"
    summary = data["summary"]
    first = data["first_listen"]
    streak, streak_from, streak_to = data["streak"]
    active_day, active_count = data["most_active_day"]

    parts = [
        f"<header><h1>{title}</h1></header>",
        _section("Überblick", _tiles([
            ("Listens", number(summary["listens"]), ""),
            ("Minuten gehört", number(round(summary["total_ms"] / 60_000)),
             f"{hours(summary['total_ms'])}, {percent(summary['estimated_percent'])} der Listens mit 3:30 geschätzt"),
            ("Künstler", number(summary["artists"]), ""),
            ("Alben", number(summary["albums"]), ""),
            ("Tracks", number(summary["tracks"]), ""),
        ])),
        _section("Top-Künstler", _ranking([(a, None, c) for a, c in data["top_artists"]])),
        _section("Top-Alben", _ranking([(t, a, c) for (t, a), c in data["top_albums"]])),
        _section("Top-Tracks", _ranking([(t, a, c) for (t, a), c in data["top_tracks"]])),
        _section("Top-Künstler pro Monat" + ("" if year else " (alle Jahre summiert)"), "<table>" + "".join(
            f"<tr><td>{MONTHS[m - 1]}</td><td>{escape(a)}</td><td>{number(c)}×</td></tr>"
            for m, a, c in data["monthly_top_artists"]) + "</table>"),
        _chart("months", "Listens pro Monat" + ("" if year else " (alle Jahre summiert)"),
               MONTHS, data["per_month"]),
        _chart("weekdays", "Wochentage", WEEKDAYS, data["per_weekday"]),
        _chart("clock", "Listening Clock (Uhrzeit)", [f"{h:02d}" for h in range(24)], data["per_hour"]),
        _section("Highlights", _tiles([
            ("Längste Serie", f"{streak} {'Tag' if streak == 1 else 'Tage'}",
             f"{day(streak_from)} – {day(streak_to)}"),
            ("Aktivster Tag", day(active_day), f"{number(active_count)} Listens"),
        ]) + (
            f'<p><span class="muted">Erster Listen {"des Jahres" if year else "überhaupt"}, '
            f'{first["when"].strftime("%d.%m.%Y um %H:%M Uhr")}</span><br>'
            f"<b>{escape(first['track'])}</b> von {escape(first['artist'])}</p>"
        )),
    ]

    genres, eras = data["genres"], data["decades"]
    if genres["top"]:
        parts.insert(5, _section("Top-Genres", _ranking([(g, None, c) for g, c in genres["top"]])
                                 + _coverage(genres["coverage_percent"])))
    if eras["counts"]:
        parts.insert(6 if genres["top"] else 5, _section(
            "Aus welchen Jahrzehnten", _ranking_plain(eras["counts"]) + _coverage(eras["coverage_percent"])))
    if data["favorite_track"]:
        parts.insert(2, _favorite(data["favorite_track"]))

    new = data["new_artists"]
    if new:
        note = "" if new["has_earlier_data"] else (
            '<p class="muted">Es gibt keine älteren Daten, daher gilt jeder Künstler als neu.</p>')
        parts.append(_section("Neu entdeckt", _tiles([
            ("Neue Künstler", number(new["count"]), f"{percent(new['artist_percent'])} aller Künstler"),
            ("Anteil an den Listens", percent(new["listen_percent"]), ""),
        ]) + note + _ranking([(a, None, c) for a, c in new["top"]])))
    if data["previous"]:
        parts.append(_comparison(data))
    if data["duplicates_removed"]:
        parts.append(
            f'<p class="muted">{number(data["duplicates_removed"])} Doppel-Einträge (gleicher Track '
            f"innerhalb von 2 Sekunden) wurden nicht mitgezählt.</p>")
    parts.append('<p class="muted">Alle Zeiten in Europe/Berlin. Quelle: ListenBrainz.</p>')

    charts = [
        {"id": "months", "labels": MONTHS, "values": data["per_month"]},
        {"id": "weekdays", "labels": WEEKDAYS, "values": data["per_weekday"]},
        {"id": "clock", "labels": [f"{h:02d}" for h in range(24)], "values": data["per_hour"]},
    ]
    return (
        '<!doctype html>\n<html lang="de"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{title}</title><style>{STYLE}</style></head><body><main>"
        + "\n".join(parts)
        + f'</main><script src="{CHART_JS}"></script>'
        + f"<script>const CHARTS = {json.dumps(charts)};{SCRIPT}</script></body></html>\n"
    )
