"""External evidence search. Every connector fails soft: one outage never breaks a check."""

import hashlib
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import unquote, urlsplit

import httpx

from backend.config import get_settings
from backend.services.gemini_client import log_usage

log = logging.getLogger(__name__)

TIMEOUT = httpx.Timeout(8, connect=5)
HEADERS = {"User-Agent": "web:truthpulse-video:1.0 (fact-checking research app)"}
MAX_URL_LENGTH = 2000

FACT_CHECKERS = {
    "snopes.com", "politifact.com", "factcheck.org", "fullfact.org", "altnews.in", "boomlive.in",
    "factly.in", "africacheck.org", "chequeado.com", "factcheck.afp.com", "leadstories.com",
    "vishvasnews.com", "maldita.es", "correctiv.org",
}
WIRES_AND_REFERENCE = {
    "reuters.com", "apnews.com", "afp.com", "bbc.com", "bbc.co.uk", "who.int", "un.org",
    "britannica.com", "nature.com", "dw.com", "npr.org", "aljazeera.com", "thehindu.com",
}
SOCIAL = {
    "reddit.com", "bsky.app", "x.com", "twitter.com", "facebook.com", "instagram.com",
    "tiktok.com", "youtube.com", "quora.com", "threads.net", "threads.com", "pinterest.com",
}
SOCIAL_TRUST = 0.2


@dataclass(frozen=True)
class SearchHit:
    url: str
    title: str
    text: str
    source_type: str
    published: date | None = None
    language: str | None = None

    @property
    def domain(self) -> str:
        return canonical_domain(self.url)

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(f"{self.title}\n{self.text}".encode()).hexdigest()


def canonical_domain(url: str) -> str:
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
    for prefix in ("www.", "m.", "amp.", "old."):
        host = host.removeprefix(prefix)
    return host


def _matches(domain: str, known: set[str]) -> bool:
    return any(domain == k or domain.endswith("." + k) for k in known)


def trust_score(domain: str) -> float:
    """Rough source prior, used for ranking and confidence limits, never as proof."""
    if _matches(domain, SOCIAL):
        return SOCIAL_TRUST
    if _matches(domain, FACT_CHECKERS):
        return 0.95
    if _matches(domain, WIRES_AND_REFERENCE):
        return 0.9
    if re.search(r"\.(gov|edu|int)(\.[a-z]{2})?$|\.(gouv|gob|nic|ac)\.[a-z]{2}$", domain):
        return 0.9
    if _matches(domain, {"wikipedia.org"}):
        return 0.75
    return 0.5


def parse_date(value) -> date | None:
    if not value:
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, timezone.utc).date()
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()
    except ValueError:
        pass
    try:
        return parsedate_to_datetime(str(value)).date()
    except (ValueError, TypeError):
        return None


# ---------- Connectors: query -> hits ----------

# ddgs tries these in turn. Brave is left out because it returns relative redirect links, and
# Grokipedia because AI-written text is not independent evidence.
WEB_BACKENDS = "duckduckgo,yahoo,mojeek,startpage,wikipedia"


def search_ddg_web(query: str) -> list[SearchHit]:
    from ddgs import DDGS

    rows = DDGS(timeout=8).text(query, max_results=6, backend=WEB_BACKENDS)
    return [SearchHit(r["href"], r.get("title", ""), r.get("body", ""), "ddg") for r in rows]


def search_ddg_news(query: str) -> list[SearchHit]:
    from ddgs import DDGS

    rows = DDGS(timeout=8).news(query, max_results=5)
    return [
        SearchHit(r["url"], r.get("title", ""), r.get("body", ""), "ddg", parse_date(r.get("date")))
        for r in rows
    ]


def search_bluesky(query: str) -> list[SearchHit]:
    # The documented public.api.bsky.app host answers 403 for post search; this one works.
    response = httpx.get(
        "https://api.bsky.app/xrpc/app.bsky.feed.searchPosts",
        params={"q": query, "limit": 5, "sort": "top"}, headers=HEADERS, timeout=TIMEOUT,
    )
    response.raise_for_status()
    hits = []
    for post in response.json().get("posts", []):
        handle = post["author"]["handle"]
        record = post.get("record", {})
        languages = record.get("langs") or [None]
        hits.append(SearchHit(
            f"https://bsky.app/profile/{handle}/post/{post['uri'].rsplit('/', 1)[-1]}",
            f"Bluesky post by @{handle}", record.get("text", ""), "bluesky",
            parse_date(record.get("createdAt")), languages[0],
        ))
    return hits


def search_reddit(query: str) -> list[SearchHit]:
    # Reddit refuses anonymous requests from many networks; that is treated as "no results".
    response = httpx.get(
        "https://www.reddit.com/search.json",
        params={"q": query, "limit": 5, "sort": "relevance", "raw_json": 1},
        headers=HEADERS, timeout=TIMEOUT,
    )
    response.raise_for_status()
    hits = []
    for child in response.json().get("data", {}).get("children", []):
        post = child.get("data", {})
        if post.get("over_18") or not post.get("permalink"):
            continue
        hits.append(SearchHit(
            "https://www.reddit.com" + post["permalink"], post.get("title", ""),
            post.get("selftext") or post.get("title", ""), "reddit",
            parse_date(post.get("created_utc")),
        ))
    return hits


def search_tavily(query: str) -> list[SearchHit]:
    response = httpx.post(
        "https://api.tavily.com/search",
        headers={"Authorization": f"Bearer {get_settings().tavily_api_key}"},
        json={"query": query, "max_results": 5, "search_depth": "basic"},
        timeout=httpx.Timeout(15, connect=5),
    )
    response.raise_for_status()
    return [
        SearchHit(r["url"], r.get("title", ""), r.get("content", ""), "tavily",
                  parse_date(r.get("published_date")))
        for r in response.json().get("results", [])
    ]


def search_gnews(query: str) -> list[SearchHit]:
    response = httpx.get(
        "https://gnews.io/api/v4/search",
        params={"q": query[:200], "max": 5, "apikey": get_settings().gnews_api_key},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    return [
        SearchHit(a["url"], a.get("title", ""), a.get("description") or "", "gnews",
                  parse_date(a.get("publishedAt")))
        for a in response.json().get("articles", [])
    ]


def connector_status() -> dict[str, bool]:
    settings = get_settings()
    return {
        "ddg": True, "bluesky": True, "reddit": True,
        "tavily": bool(settings.tavily_api_key), "gnews": bool(settings.gnews_api_key),
    }


# ---------- Dual-query fan-out ----------

# After a refusal, rest a connector instead of hammering it for every claim.
COOLDOWN_SECONDS = 300
_paused_until: dict[str, float] = {}


def _run(name: str, connector, query: str) -> list[SearchHit]:
    if _paused_until.get(name, 0) > time.monotonic():
        return []
    started = time.monotonic()
    status = 200
    try:
        return connector(query)
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        # GNews answers 400 for a key it does not recognise.
        bad_key = status == 400 and "api key" in exc.response.text.lower()
        if bad_key:
            log.warning("Search connector %s rejected its API key; check your .env", name)
        if bad_key or status in (401, 403, 429):
            _paused_until[name] = time.monotonic() + COOLDOWN_SECONDS
        # The exception text can contain the request URL with an API key: log the code only.
        log.info("Search connector %s returned HTTP %s", name, status)
        return []
    except Exception as exc:
        status = 0
        log.info("Search connector %s found nothing (%s)", name, type(exc).__name__)
        return []
    finally:
        log_usage(
            name, "search", status_code=status,
            latency_ms=int((time.monotonic() - started) * 1000),
        )


def direct_url(url: str) -> str:
    """Unwrap Yahoo redirect links so citations and trust scores use the real publisher."""
    match = re.match(r"https?://[\w.-]*search\.yahoo\.com/.*/RU=([^/]+)/", url)
    return unquote(match.group(1)) if match else url


def _clean(text: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", text or "").split())


def dual_query_search(query_en: str, query_original: str | None) -> list[SearchHit]:
    """Search with the English query and, when different, the original-language query."""
    settings = get_settings()
    queries = [query_en.strip()]
    if query_original and query_original.strip().lower() != queries[0].lower():
        queries.append(query_original.strip())

    connectors = {
        "ddg": search_ddg_web, "ddg_news": search_ddg_news,
        "bluesky": search_bluesky, "reddit": search_reddit,
    }
    if settings.tavily_api_key:
        connectors["tavily"] = search_tavily
    if settings.gnews_api_key:
        connectors["gnews"] = search_gnews

    merged: dict[str, SearchHit] = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [
            pool.submit(_run, name, connector, query[:300])
            for query in queries if query
            for name, connector in connectors.items()
        ]
        for future in as_completed(futures):
            for hit in future.result():
                text, title = _clean(hit.text), _clean(hit.title)
                url = direct_url(hit.url).split("#")[0]
                if not url.startswith(("http://", "https://")) or not (text or title):
                    continue
                if len(url) > MAX_URL_LENGTH or not canonical_domain(url):
                    continue
                known = merged.get(url)
                # Prefer the copy that carries a publication date, then the longer text.
                if known and (known.published is not None, len(known.text)) >= (
                    hit.published is not None, len(text)
                ):
                    continue
                merged[url] = SearchHit(
                    url, title[:300], text[:4000], hit.source_type, hit.published, hit.language
                )
    return list(merged.values())
