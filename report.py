"""Render the report data from stats.build_report as a standalone HTML page."""

import json
from html import escape

import extras
import story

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
h2.chapter{margin:34px 4px 0;font-size:1.7rem;scroll-margin-top:56px}
nav{position:sticky;top:0;z-index:5;display:flex;gap:6px;overflow-x:auto;padding:10px 0;background:#0f0f12}
nav a{flex:1;text-align:center;white-space:nowrap;padding:6px 8px;border-radius:99px;background:#26262a;color:#f4f4f6;text-decoration:none;font-size:.85rem}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.tile{background:#26262a;border-radius:12px;padding:12px;min-width:0}
.tile b{display:block;font-size:clamp(1.1rem,5.2vw,1.6rem);overflow-wrap:anywhere}
.muted,.tile span,li small{color:#a9a9b2;font-size:.85rem}
ol{list-style:none;margin:0;padding:0;counter-reset:r}
li{counter-increment:r;display:flex;gap:12px;align-items:center;padding:7px 0;border-top:1px solid #2c2c30}
li:first-child{border:0}
li::before{content:counter(r);width:1.6em;font-weight:700;color:#a9a9b2;text-align:right}
li div{flex:1;min-width:0;overflow-wrap:anywhere}
li small{display:block}
.chart{position:relative;height:220px}
.songs summary{font-size:1rem;color:#f4f4f6;padding:6px 0}
#card{display:block;width:100%;max-width:360px;height:auto;margin:0 auto;border-radius:14px}
.button{display:block;text-align:center;background:#f4f4f6;color:#0f0f12;border-radius:99px;padding:12px;font-weight:700;text-decoration:none}
details{margin-top:8px;color:#a9a9b2;font-size:.85rem}
table{border-collapse:collapse;width:100%}
td,th{text-align:right;padding:3px 6px;border-top:1px solid #2c2c30}
td:first-child,th:first-child{text-align:left}
"""

SCRIPT = """
if (window.Chart) {
  Chart.defaults.color = "#a9a9b2";
  Chart.defaults.locale = "de-DE";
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
  document.querySelectorAll("details:not(.songs)").forEach(e => e.open = true);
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


def _cover(url):
    if not url:
        return '<span class="cover"></span>'
    return f'<img class="cover" src="{escape(url)}" alt="" loading="lazy">'


def _ranking(entries, covers=None):
    """entries: [(title, subtitle or None, count)]"""
    images = [_cover(u) for u in covers] if covers else [""] * len(entries)
    rows = "".join(
        f"<li>{image}<div>{escape(title)}{f'<small>{escape(sub)}</small>' if sub else ''}</div>"
        f"<span>{number(count)}×</span></li>"
        for (title, sub, count), image in zip(entries, images)
    )
    return f"<ol>{rows}</ol>" if rows else '<p class="muted">Keine Daten.</p>'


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


TYPES = {
    "explorer": ("Entdecker", "{} deiner Künstler waren neu"),
    "night_owl": ("Nachteule", "{} zwischen 22 und 5 Uhr"),
    "early_bird": ("Frühaufsteher", "{} zwischen 5 und 9 Uhr"),
    "weekend": ("Wochenendhörer", "{} am Samstag und Sonntag"),
    "loyal_fan": ("Treuer Fan", "{} gingen an deinen Top-Künstler"),
    "repeat": ("Dauerschleife", "{} gingen an deine Top-10-Tracks"),
    "allrounder": ("Allrounder", "keine Gewohnheit sticht heraus"),
}


def _types(matches):
    return _section("Dein Hörtyp", _tiles([
        (TYPES[k][1].format(percent(v)) if v is not None else TYPES[k][1], TYPES[k][0], "")
        for k, v in matches
    ]))


def _age(age):
    return _section("Dein Hör-Alter", (
        f'<div class="tile"><b>{age["age"]} Jahre</b><span>Deine meiste Musik stammt von '
        f'{age["from"]}–{age["to"]}. Gerechnet, als wärst du damals 18 gewesen.</span></div>'
        + _coverage(age["coverage_percent"])
    ))


def _artist_tracks(entries):
    body = "".join(
        f"<details{' open' if i == 0 else ''} class=\"songs\"><summary>{escape(artist)} "
        f"({number(count)}×)</summary>{_ranking([(t, None, n) for t, n in tracks])}</details>"
        for i, (artist, count, tracks) in enumerate(entries)
    )
    return _section("Top-Songs deiner Top-Künstler", body)


def _card(data):
    card = {
        "title": f"Wrapped {data['year']}" if data["year"] else "Mein Wrapped",
        "minutes": number(round(data["summary"]["total_ms"] / 60_000)),
        "artists": [a for a, _ in data["top_artists"][:5]],
        "tracks": [t for (t, _), _ in data["top_tracks"][:5]],
        "type": TYPES[data["listener_types"][0][0]][0],
        "file": f"wrapped_{data['year'] or 'all'}.png",
        "covers": [u for u in data["album_covers"] if u][:4],
    }
    # "<" is escaped so that names cannot close the script element.
    payload = json.dumps(card).replace("<", "\\u003c")
    html = _section("Deine Karte", (
        '<canvas id="card" width="1080" height="1920" aria-label="Teilbare Karte"></canvas>'
        '<p><a id="card-download" class="button">Als Bild speichern</a></p>'))
    return html, f"<script>const CARD = {payload};{CARD_SCRIPT}</script>"


CARD_SCRIPT = """
(() => {
  const canvas = document.getElementById("card"), g = canvas.getContext("2d");
  const back = g.createLinearGradient(0, 0, 1080, 1920);
  back.addColorStop(0, "#4a1d96"); back.addColorStop(.55, "#9d174d"); back.addColorStop(1, "#c2410c");
  g.fillStyle = back; g.fillRect(0, 0, 1080, 1920);
  function text(value, y, size, weight, alpha) {
    g.font = `${weight} ${size}px system-ui, "Segoe UI", sans-serif`;
    g.fillStyle = `rgba(255,255,255,${alpha})`;
    let out = value;
    while (g.measureText(out).width > 920 && out.length > 1) out = out.slice(0, -2) + "…";
    g.fillText(out, 80, y);
  }
  text(CARD.title, 190, 96, 800, 1);
  let y = 330;
  for (const [heading, items] of [["Top-Künstler", CARD.artists], ["Top-Songs", CARD.tracks]]) {
    text(heading, y, 44, 600, .75); y += 85;
    items.forEach((item, i) => { text(`${i + 1}  ${item}`, y, 52, 700, 1); y += 84; });
    y += 80;
  }
  text("Minuten gehört", 1650, 40, 600, .75); text(CARD.minutes, 1750, 90, 800, 1);
  text(`Hörtyp: ${CARD.type}`, 1850, 44, 600, 1);
  const link = document.getElementById("card-download");
  link.download = CARD.file;
  const save = () => { link.href = canvas.toDataURL("image/png"); };
  save();
  // Covers arrive later; CORS mode keeps the canvas exportable.
  CARD.covers.forEach((url, i) => {
    const image = new Image();
    image.crossOrigin = "anonymous";
    // Centre the row, however many covers there are.
    const left = (1080 - CARD.covers.length * 235 + 20) / 2;
    image.onload = () => { g.drawImage(image, left + i * 235, 1375, 215, 215); save(); };
    image.src = url;
  });
})();
"""


def _story_slides(data):
    summary, year = data["summary"], data["year"]
    t, big = story.text, story.big
    slides = [
        t("Dein Wrapped") + big(str(year) if year else "Die ganze Zeit") + t("Tippe, um weiterzugehen."),
        t("Du hast so viele Minuten gehört:") + big(number(round(summary["total_ms"] / 60_000)))
        + t(f"{number(summary['listens'])} Listens, {number(summary['artists'])} Künstler"),
    ]
    artist, count = data["top_artists"][0]
    slides.append(t("Dein Top-Künstler") + big(artist) + t(f"{number(count)}× gehört"))
    slides.append(t("Deine Top 5") + _ranking([(a, None, c) for a, c in data["top_artists"][:5]]))
    fav = data["favorite_track"]
    slides.append(t("Dein Lieblingssong") + big(fav["track"]) + t(f"{fav['artist']}, {number(fav['count'])}×"))
    if data["genres"]["top"]:
        slides.append(t("Deine Top-Genres")
                      + _ranking([(g, None, c) for g, c in data["genres"]["top"][:5]])
                      + _coverage(data["genres"]["coverage_percent"]))
    kind, value = data["listener_types"][0]
    name, reason = TYPES[kind]
    slides.append(t("Dein Hörtyp") + big(name)
                  + t(reason.format(percent(value)) if value is not None else reason))
    age = data["listening_age"]
    if age:
        slides.append(t("Dein Hör-Alter") + big(f"{age['age']} Jahre")
                      + t(f"Deine meiste Musik stammt von {age['from']}–{age['to']}.")
                      + _coverage(age["coverage_percent"]))
    new = data["new_artists"]
    if new and new["has_earlier_data"]:
        slides.append(t("Neu entdeckt") + big(number(new["count"])) + t("Künstler, die du vorher nie gehört hattest"))
    streak = data["streak"][0]
    slides.append(t("Deine längste Serie") + big(f"{streak} {'Tag' if streak == 1 else 'Tage'}") + t("am Stück mit Musik"))
    slides.append('<img id="story-card" alt="Deine Wrapped-Karte">'
                  + t("Zum Speichern: lange drücken oder den Knopf unter dem Report nutzen."))
    return slides


def render(data):
    year = data["year"]
    title = f"Dein Wrapped {year}" if year else "Dein Wrapped: die gesamte Zeit"
    summary = data["summary"]
    first = data["first_listen"]
    streak, streak_from, streak_to = data["streak"]
    active_day, active_count = data["most_active_day"]

    extra = extras.blocks(data)
    card_html, card_script = _card(data)
    all_years = "" if year else " (alle Jahre summiert)"

    overview = [
        _section("In Zahlen", _tiles([
            ("Listens", number(summary["listens"]), ""),
            ("Minuten gehört", number(round(summary["total_ms"] / 60_000)),
             f"{hours(summary['total_ms'])}, {percent(summary['estimated_percent'])} der Listens mit 3:30 geschätzt"),
            ("Künstler", number(summary["artists"]), ""),
            ("Alben", number(summary["albums"]), ""),
            ("Tracks", number(summary["tracks"]), ""),
        ])),
        _types(data["listener_types"]),
        _age(data["listening_age"]) if data["listening_age"] else "",
        _comparison(data) if data["previous"] else "",
    ]

    new = data["new_artists"]
    discovered = ""
    if new:
        note = "" if new["has_earlier_data"] else (
            '<p class="muted">Es gibt keine älteren Daten, daher gilt jeder Künstler als neu.</p>')
        discovered = _section("Neu entdeckt", _tiles([
            ("Neue Künstler", number(new["count"]), f"{percent(new['artist_percent'])} aller Künstler"),
            ("Anteil an den Listens", percent(new["listen_percent"]), ""),
        ]) + note + _ranking([(a, None, c) for a, c in new["top"]]))

    artists = [
        _section("Top-Künstler", _ranking([(a, None, c) for a, c in data["top_artists"]])),
        _artist_tracks(data["top_artist_tracks"]),
        extra.get("race", ""),
        _section("Top-Künstler pro Monat" + all_years, "<table>" + "".join(
            f"<tr><td>{MONTHS[m - 1]}</td><td>{escape(a)}</td><td>{number(c)}×</td></tr>"
            for m, a, c in data["monthly_top_artists"]) + "</table>"),
        discovered,
        extra.get("mainstream", ""),
        extra.get("countries", ""),
    ]

    music = [
        _favorite(data["favorite_track"]) if data["favorite_track"] else "",
        _section("Top-Tracks", _ranking([(t, a, c) for (t, a), c in data["top_tracks"]])),
        _section("Top-Alben", _ranking([(t, a, c) for (t, a), c in data["top_albums"]], data["album_covers"])),
        *(extra.get(key, "") for key in ("genres", "trend", "decades")),
    ]

    times = [
        extra.get("years", ""),
        _chart("months", "Listens pro Monat" + all_years, MONTHS, data["per_month"]),
        extra["calendar"],
        _chart("weekdays", "Wochentage", WEEKDAYS, data["per_weekday"]),
        _chart("clock", "Listening Clock (Uhrzeit)", [f"{h:02d}" for h in range(24)], data["per_hour"]),
        extra["week"],
        _section("Highlights", _tiles([
            ("Längste Serie", f"{streak} {'Tag' if streak == 1 else 'Tage'}",
             f"{day(streak_from)} – {day(streak_to)}"),
            ("Aktivster Tag", day(active_day), f"{number(active_count)} Listens"),
        ]) + (
            f'<p><span class="muted">Erster Listen {"des Jahres" if year else "überhaupt"}, '
            f'{first["when"].strftime("%d.%m.%Y um %H:%M Uhr")}</span><br>'
            f"<b>{escape(first['track'])}</b> von {escape(first['artist'])}</p>"
        )),
        extra["milestones"],
    ]

    chapters = [
        ("ueberblick", "Überblick", overview),
        ("kuenstler", "Künstler", artists),
        ("musik", "Musik", music),
        ("zeiten", "Zeiten", times),
        ("teilen", "Teilen", [card_html]),
    ]
    nav = "".join(f'<a href="#{key}">{label}</a>' for key, label, _ in chapters)
    parts = [f"<header><h1>{title}</h1></header>{story.START_BUTTON}<nav>{nav}</nav>"]
    for key, label, blocks in chapters:
        parts.append(f'<h2 class="chapter" id="{key}">{label}</h2>')
        parts.extend(block for block in blocks if block)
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
        f"<title>{title}</title><style>{STYLE}{extras.STYLE}{story.STYLE}</style></head><body><main>"
        + "\n".join(parts)
        + f'</main>{story.overlay(_story_slides(data))}<script src="{CHART_JS}"></script>'
        + f"<script>const CHARTS = {json.dumps(charts)};{SCRIPT}</script>{card_script}<script>{story.SCRIPT}</script>{extras.script(data)}</body></html>\n"
    )
