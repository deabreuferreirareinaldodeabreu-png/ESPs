# JARVIS Intelligence

Open-source intelligence desk. JARVIS plans a collection, queries public research sources, checks whether independent publishers agree, and files an assessment.

## Run

```bash
cd jarvis
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8787
```

Open http://127.0.0.1:8787

## What it does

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
