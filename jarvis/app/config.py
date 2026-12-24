"""Runtime limits and the hosts the collectors are allowed to contact."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "jarvis.db"
STATIC_DIR = Path(__file__).resolve().parent / "static"

USER_AGENT = (
    "JARVIS-Intelligence/1.0 (open-source research desk; "
    "mailto:jarvis@localhost)"
)

REQUEST_TIMEOUT = 14.0
MAX_REDIRECTS = 3
MONITOR_INTERVAL_SEC = 15 * 60
MISSION_COOLDOWN_SEC = 6
MAX_QUERY_LEN = 180
MAX_DOCUMENTS = 48

# Collectors may only open these hosts. User text is never turned into a URL.
ALLOWED_HOSTS = {
    "en.wikipedia.org",
    "www.wikidata.org",
    "query.wikidata.org",
    "export.arxiv.org",
    "arxiv.org",
    "news.google.com",
    "www.bing.com",
    "hn.algolia.com",
    "api.crossref.org",
    "eutils.ncbi.nlm.nih.gov",
    "api.openalex.org",
    "ll.thespacedevs.com",
    "www.nasa.gov",
    "www.nature.com",
    "techcrunch.com",
    "www.theverge.com",
    "feeds.arstechnica.com",
    "feeds.bbci.co.uk",
    "hnrss.org",
    "phys.org",
    "www.space.com",
    "spacenews.com",
    "www.technologyreview.com",
    "api.github.com",
    "github.com",
    "www.federalregister.gov",
    "geocoding-api.open-meteo.com",
    "api.open-meteo.com",
    "air-quality-api.open-meteo.com",
    "archive-api.open-meteo.com",
    "earthquake.usgs.gov",
    "eonet.gsfc.nasa.gov",
    "api.weather.gov",
    "api.rainviewer.com",
    "gibs.earthdata.nasa.gov",
    "api.x.ai",
}

DOMAINS = ("general", "technology", "ai", "science", "aerospace")
DEPTHS = ("scan", "standard", "deep")

AI_COMPANIES = [
    "OpenAI",
    "Anthropic",
    "Google DeepMind",
    "Meta AI",
    "xAI",
    "Mistral AI",
    "Cohere",
    "NVIDIA",
    "Microsoft",
    "Amazon",
    "Apple",
    "Hugging Face",
    "Scale AI",
    "Perplexity",
    "Stability AI",
]
