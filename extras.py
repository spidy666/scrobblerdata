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
.week{display:grid;grid-template-columns:2em repeat(24,1fr);gap:2px;align-items:center}
.week b,.week small{font-size:.7rem;font-weight:400;color:#a9a9b2}
.week i{aspect-ratio:1;border-radius:2px}
.week.axis small{grid-column:span 6;margin-top:4px}
"""


def _number(value):
    return f"{value:,}".replace(",", ".")


def _section(title, body):
    return f"<section><h2>{title}</h2>{body}</section>"


def _note(text):
    return f'<p class="muted">{text}</p>'


def _known(percent):
    return f"Bekannt für {percent:.1f}".replace(".", ",") + " % der Listens."


def _coverage(value):
    return _note(_known(value))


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


def _chart_specs(data):
    """All extra charts as plain data; rendered both as canvas and as table."""
    specs = []

    def add(key, title, labels, series, kind="bar", horizontal=False, note=""):
        if labels:
            specs.append({"id": f"x-{key}", "title": title, "labels": labels, "series": series,
                          "type": kind, "horizontal": horizontal, "note": note})

    def listens(values):
        return [("Listens", values)]

    progress = data["artist_progress"]
    if progress and len(progress[0][1]) > 1:
        add("race", "Rennen deiner Top 5", MONTHS[: len(progress[0][1])], progress, kind="line",
            note="Aufaddierte Listens seit Januar.")
    if data["year"] is None:
        years = data["per_year"]
        add("years", "Listens pro Jahr", [str(y) for y in years], listens(list(years.values())),
            note="Jahre ohne Daten fehlen auf der Achse.")
    genres = data["genres"]["top"]
    add("genres", "Top-Genres", [g for g, _ in genres], listens([n for _, n in genres]),
        horizontal=True, note=_known(data["genres"]["coverage_percent"]))
    decades = data["decades"]["counts"]
    add("decades", "Aus welchen Jahrzehnten", [f"{d}er" for d, _ in decades],
        listens([n for _, n in decades]), note=_known(data["decades"]["coverage_percent"]))
    lands = data["countries"]["top"]
    add("countries", "Woher deine Musik kommt", [c for c, _ in lands], listens([n for _, n in lands]),
        horizontal=True, note=_known(data["countries"]["coverage_percent"]))
    return specs


def _chart_section(spec):
    height = max(220, 30 * len(spec["labels"]) + 40) if spec["horizontal"] else 240
    head = ["", *(name for name, _ in spec["series"])]
    rows = [
        [label, *(values[i] for _, values in spec["series"])]
        for i, label in enumerate(spec["labels"])
    ]
    table = _table([[escape(str(c)) for c in row] for row in [head, *rows]])
    return _section(spec["title"], (
        f'<div class="chart" style="height:{height}px"><canvas id="{spec["id"]}" role="img" '
        f'aria-label="{spec["title"]}"></canvas></div>'
        f'<details><summary>Als Tabelle</summary><div class="scroll">{table}</div></details>'
        + (_note(spec["note"]) if spec["note"] else "")))


def _week_grid(data):
    matrix = data["weekday_hour"]
    peak = max(max(row) for row in matrix)
    days = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
    cells = "".join(
        f"<b>{day}</b>" + "".join(
            f'<i style="background:{LEVELS[_level(n, peak)]}" title="{day} {hour:02d} Uhr: {n}"></i>'
            for hour, n in enumerate(row))
        for day, row in zip(days, matrix)
    )
    axis = "<b></b>" + "".join(f"<small>{h}</small>" for h in (0, 6, 12, 18))
    return _section("Wann du hörst", f'<div class="week">{cells}</div><div class="week axis">{axis}</div>'
                    + _note(f"Wochentag mal Uhrzeit. Je heller, desto mehr; Maximum {_number(peak)}."))


def blocks(data):
    """{key: section HTML} for everything this module can show; empty ones are left out."""
    result = {spec["id"][2:]: _chart_section(spec) for spec in _chart_specs(data)}
    result["week"] = _week_grid(data)
    result["calendar"] = _calendar(data)
    result["milestones"] = _section("Meilensteine", _table(
        (f"{_number(n)}.", f"{day:%d.%m.%Y}", f"{escape(track)}<br><small>{escape(artist)}</small>")
        for n, day, artist, track in data["milestones"]))

    pop = data["mainstream"]
    if pop:
        rows = [
            (label, escape(entry[0]), f"{_number(entry[1])} Hörer")
            for label, entry in (("Bekanntester", pop["most_popular"]), ("Geheimtipp", pop["most_obscure"]))
            if entry
        ]
        result["mainstream"] = _section("Mainstream-Wert", (
            f'<div class="tile"><b>{_number(pop["median_listeners"])}</b><span>So viele ListenBrainz-'
            "Nutzer haben den Künstler eines typischen Listens von dir gehört (Median).</span></div>"
            + _table(rows) + _note("Vergleich unter deinen Top-20-Künstlern, Stand des letzten Abrufs.")
            + _coverage(pop["coverage_percent"])))

    trend = data["genre_trend"]
    if trend["series"] and len(trend["periods"]) > 1:
        labels = _labels(data)
        table = _table([["", *labels]] + [
            [escape(g), *(f"{v:.0f} %" for v in values)] for g, values in trend["series"]])
        result["trend"] = _section("Genre-Verlauf", (
            '<div class="chart" style="height:280px"><canvas id="trend" role="img" '
            'aria-label="Genre-Verlauf"></canvas></div>'
            f'<details class="songs"><summary>Als Tabelle</summary><div class="scroll">{table}</div></details>'
            + _note("Anteil der Listens mit bekanntem Genre. Ein Listen kann mehrere Genres haben. "
            "Zeiträume ohne Daten fehlen auf der Achse.")))
    return result


def _labels(data):
    periods = data["genre_trend"]["periods"]
    return [str(p) for p in periods] if data["year"] is None else [MONTHS[p - 1] for p in periods]


def _js(value):
    # "<" is escaped so that names cannot close the script element.
    return json.dumps(value).replace("<", "\\u003c")


def script(data):
    specs = _chart_specs(data)
    trend = data["genre_trend"]
    if trend["series"] and len(trend["periods"]) > 1:
        specs.append({"id": "trend", "labels": _labels(data), "series": trend["series"],
                      "type": "line", "horizontal": False, "percent": True})
    return f"<script>const EXTRA = {_js(specs)}, COLORS = {_js(COLORS)};{CHART_SCRIPT}</script>"


CHART_SCRIPT = """
for (const spec of EXTRA) {
  const canvas = document.getElementById(spec.id);
  if (!window.Chart || !canvas) continue;
  const line = spec.type === "line", flat = spec.horizontal;
  const value = {beginAtZero: true, grid: {color: "#2c2c30"},
    ticks: spec.percent ? {callback: v => v + " %"} : {precision: 0}};
  const category = {grid: {display: false}, ticks: {autoSkip: !flat}};
  new Chart(canvas, {
    type: spec.type,
    data: {labels: spec.labels, datasets: spec.series.map(([label, data], i) => ({
      label, data, borderColor: COLORS[i], backgroundColor: COLORS[i],
      borderWidth: line ? 2 : 0, pointRadius: 4, borderRadius: 4, maxBarThickness: 22}))},
    options: {maintainAspectRatio: false, indexAxis: flat ? "y" : "x",
      interaction: {mode: "index", intersect: false, axis: flat ? "y" : "x"},
      plugins: {legend: {display: spec.series.length > 1}},
      scales: flat ? {x: value, y: category} : {x: category, y: value}}
  });
}
"""
