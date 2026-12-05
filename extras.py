"""Further report sections: calendar, milestones, popularity, countries, genre trend."""

import json
from datetime import date, timedelta
from html import escape

MONTHS = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]
# Validated categorical colours for the dark card surface, in fixed order.
COLORS = ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181"]
LEVELS = ["#2c2c30", "#184f95", "#256abf", "#3987e5", "#86b6ef"]

STYLE = """
.cover{width:48px;height:48px;border-radius:6px;object-fit:cover;background:#2c2c30;flex:none}
.heat{display:grid;grid-auto-flow:column;grid-template-rows:repeat(7,1fr);gap:2px}
.heat i{aspect-ratio:1;border-radius:2px;min-width:0}
.heat{grid-template-columns:repeat(27,1fr);margin-bottom:8px}
.scroll{overflow-x:auto}
"""


def _number(value):
    return f"{value:,}".replace(",", ".")


def _section(title, body):
    return f"<section><h2>{title}</h2>{body}</section>"


def _note(text):
    return f'<p class="muted">{text}</p>'


def _coverage(value):
    return _note(f"Bekannt für {value:.1f} % der Listens.".replace(".", ",", 1))


def _table(rows):
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    return f"<table>{body}</table>"


def _level(count, peak):
    return 0 if not count else min(4, 1 + (4 * count - 1) // peak)


def _heatmap(year, counts, peak):
    """Two half-year grids, so the calendar fits a phone screen."""
    grids = ""
    for first, end in ((date(year, 1, 1), date(year, 7, 1)), (date(year, 7, 1), date(year + 1, 1, 1))):
        cells = ["<i></i>"] * first.weekday()
        day = first
        while day < end:
            n = counts.get(day, 0)
            cells.append(
                f'<i style="background:{LEVELS[_level(n, peak)]}" '
                f'title="{day:%d.%m.%Y}: {n} Listens"></i>'
            )
            day += timedelta(days=1)
        label = "Januar – Juni" if first.month == 1 else "Juli – Dezember"
        grids += f'<p class="muted">{label}</p><div class="heat">{"".join(cells)}</div>'
    return grids


def _calendar(data):
    counts = data["day_counts"]
    peak = max(counts.values())
    years = sorted({d.year for d in counts})
    maps = "".join(
        (f"<h3>{y}</h3>" if len(years) > 1 else "") + _heatmap(y, counts, peak) for y in years
    )
    return _section("Dein Kalender", maps + _note(
        f"Jede Spalte ist eine Woche (Montag oben). Je heller, desto mehr; Maximum {_number(peak)}."))


def sections(data):
    parts = [_calendar(data)]
    parts.append(_section("Meilensteine", _table(
        (f"{_number(n)}.", f"{day:%d.%m.%Y}", f"{escape(track)}<br><small>{escape(artist)}</small>")
        for n, day, artist, track in data["milestones"])))

    pop = data["mainstream"]
    if pop:
        rows = [
            (label, escape(entry[0]), f"{_number(entry[1])} Hörer")
            for label, entry in (("Bekanntester", pop["most_popular"]), ("Geheimtipp", pop["most_obscure"]))
            if entry
        ]
        parts.append(_section("Mainstream-Wert", (
            f'<div class="tile"><b>{_number(pop["median_listeners"])}</b><span>So viele ListenBrainz-'
            "Nutzer haben den Künstler eines typischen Listens von dir gehört (Median).</span></div>"
            + _table(rows) + _note("Vergleich unter deinen Top-20-Künstlern, Stand des letzten Abrufs.")
            + _coverage(pop["coverage_percent"]))))

    lands = data["countries"]
    if lands["top"]:
        parts.append(_section("Woher deine Musik kommt", _table(
            (escape(name), f"{_number(n)}×") for name, n in lands["top"])
            + _coverage(lands["coverage_percent"])))

    trend = data["genre_trend"]
    if trend["series"] and len(trend["periods"]) > 1:
        labels = _labels(data)
        table = _table([["", *labels]] + [
            [escape(g), *(f"{v:.0f} %" for v in values)] for g, values in trend["series"]])
        parts.append(_section("Genre-Verlauf", (
            '<div class="chart" style="height:280px"><canvas id="trend" role="img" '
            'aria-label="Genre-Verlauf"></canvas></div>'
            f'<details class="songs"><summary>Als Tabelle</summary><div class="scroll">{table}</div></details>'
            + _note("Anteil der Listens mit bekanntem Genre. Ein Listen kann mehrere Genres haben. "
            "Zeiträume ohne Daten fehlen auf der Achse."))))
    return parts


def _labels(data):
    periods = data["genre_trend"]["periods"]
    return [str(p) for p in periods] if data["year"] is None else [MONTHS[p - 1] for p in periods]


def script(data):
    trend = data["genre_trend"]
    payload = json.dumps({
        "labels": _labels(data),
        "datasets": [
            {"label": g, "data": values, "borderColor": c, "backgroundColor": c,
             "borderWidth": 2, "pointRadius": 4}
            for (g, values), c in zip(trend["series"], COLORS)
        ],
    }).replace("<", "\\u003c")
    return (
        "<script>if (window.Chart && document.getElementById('trend')) "
        f"new Chart(document.getElementById('trend'), {{type: 'line', data: {payload}, options: "
        "{maintainAspectRatio: false, interaction: {mode: 'index', intersect: false}, "
        "scales: {y: {beginAtZero: true, grid: {color: '#2c2c30'}, ticks: {callback: v => v + ' %'}}, "
        "x: {grid: {display: false}}}}});</script>"
    )
