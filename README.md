# listen-wrapped

Speichert deine ListenBrainz-Historie lokal in SQLite und erzeugt daraus ein
Jahresrückblick als HTML.

## Einrichtung (PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

In `.env` den Benutzernamen prüfen (`LB_USER`). Optional das User-Token von
<https://listenbrainz.org/settings/> als `LB_TOKEN` eintragen.

`tzdata` wird unter Windows für die Zeitzone Europe/Berlin gebraucht.

## Beispiele

```powershell
python listen_wrapped.py sync                 # laden bzw. aktualisieren
python listen_wrapped.py sync --max-pages 1   # Test: nur eine Seite
python listen_wrapped.py sync --full          # nach Nachimporten älterer Listens
python listen_wrapped.py years                # Jahre mit Anzahl
python listen_wrapped.py report --year 2012   # wrapped_2012.html
python listen_wrapped.py report               # wrapped_all.html
python listen_wrapped.py export --csv         # listens.csv
python -m pytest                              # Tests
```

Der Sync kann jederzeit mit Strg+C abgebrochen werden; der nächste Aufruf macht
weiter.

Im Report startet „Story starten“ eine Folien-Ansicht: rechts tippen geht weiter,
links zurück (am Rechner: Pfeiltasten, Esc schließt).

## Wie gerechnet wird

- Alle Auswertungen in Europe/Berlin.
- Gleicher Künstler und Track innerhalb von 2 Sekunden zählt nur einmal, auch als längere Kette
  (die Datenbank bleibt unverändert).
- Hörzeit: Dauer aus dem Listen, sonst Tracklänge aus MusicBrainz (über die
  ListenBrainz-Metadaten-API), sonst 3:30. Der Report nennt den geschätzten Anteil.
- Namen werden ohne Groß-/Kleinschreibung verglichen; ein Album ist die
  Kombination aus Künstler und Albumtitel.
- „Neu entdeckt“: in keinem früheren Jahr der gespeicherten Daten gehört.
- Vorjahresvergleich immer mit dem ganzen Vorjahr.
- Genres: bis zu drei offizielle MusicBrainz-Genres je Track (sonst die des
  Künstlers); ein Listen zählt für jedes davon.
- Jahrzehnte: nach der Erstveröffentlichung der Aufnahme laut MusicBrainz.
- Hör-Alter (Spielerei): Fünfjahresfenster der Erscheinungsjahre mit den meisten
  Listens, gerechnet als wärst du in dessen Mitte 18 gewesen (Bezug: Report-Jahr);
  erst ab 20 Listens mit bekanntem Jahr.
- Hörtyp: Entdecker (ab 50 % neue Künstler), Nachteule (ab 25 % 22–5 Uhr),
  Frühaufsteher (ab 25 % 5–9 Uhr), Wochenendhörer (ab 40 % Sa/So), Treuer Fan
  (Top-Künstler ab 20 %), Dauerschleife (Top-10-Tracks ab 30 %), sonst Allrounder.
- Mainstream-Wert: Median der ListenBrainz-Hörerzahl des Künstlers über deine
  Listens. Herkunftsland: erster genannter Künstler laut MusicBrainz.
- Cover: über die Aufnahme, wenn der Albumtitel passt; sonst sucht `sync` für
  Top-Alben nach Künstler und Titel (Zusätze wie „(Deluxe)“ werden ignoriert).
- Meilensteine zählen innerhalb des Report-Zeitraums.
- Ohne `--year` summiert das Monatsdiagramm alle Jahre je Kalendermonat.

Albumcover werden beim Öffnen vom Cover Art Archive (archive.org) geladen.
Die Diagramme laden Chart.js von einem CDN; ohne Internet zeigt der Report
stattdessen Tabellen.
