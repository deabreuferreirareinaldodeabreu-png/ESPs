# JARVIS Intelligence

Global intelligence command center. JARVIS retrieves live weather, hazards, environmental readings, and public news, then can ask Grok to brief or answer from those facts only.

## Run

```bash
cd jarvis
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8787
```

Open http://127.0.0.1:8787

Grok calls require `XAI_API_KEY` in the server environment. Without that key, the desk still shows retrieved data and reports that Grok did not generate a briefing.

Optional: `XAI_MODEL` defaults to `grok-4.7`.

## What it does

- City search and live forecasts from Open-Meteo, including next rainfall, 48-hour and 14-day outlooks
- Official U.S. alerts from the National Weather Service, with model signals labeled separately
- Interactive map with USGS earthquakes, NASA EONET events, RainViewer radar, and NASA GIBS imagery
- Air quality, historical weather comparison, configurable alert thresholds
- Existing research missions, verification, and reports

- Watchfloor monitoring of technology, science, and aerospace feeds
- Mission research across Wikipedia, Wikidata, news indexes, arXiv, PubMed, Crossref, OpenAlex, GitHub, the Federal Register, and Launch Library
- Cross-source verification with corroborated, single-source, and contested findings
- Company dossiers for a standing AI watchlist
- Trend signals drawn from the current watchfloor
- Mission history and filed reports stored in local SQLite

Research questions cannot contain URLs. Collectors only contact an allowlisted set of public hosts.

## Tests

```bash
cd jarvis
pytest
```
