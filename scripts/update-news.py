#!/usr/bin/env python3
"""Refresh SoneePlay's anime news snapshot from public RSS/Atom feeds."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from urllib.request import Request, urlopen
from urllib.parse import urljoin, urlencode
from xml.etree import ElementTree as ET
from pathlib import Path
import json
import re
import time

FEEDS = [
    ("Anime News Network", "https://www.animenewsnetwork.com/news/rss.xml?ann-edition=us"),
    ("Crunchyroll News", "https://cr-news-api-service.prd.crunchyrollsvc.com/v1/en-US/rss"),
    ("Anime Corner", "https://animecorner.me/category/anime/feed/"),
    ("Toy People", "https://www.toy-people.com/en/?feed=rss2"),
    ("Anime Fandom & Memes", "https://news.google.com/rss/search?q=anime+fandom+OR+anime+memes+OR+anime+cosplay+viral&hl=en-US&gl=US&ceid=US:en"),
    ("Anime Funny Moments", "https://news.google.com/rss/search?q=anime+funny+moments+OR+anime+bloopers+OR+anime+comedy+viral&hl=en-US&gl=US&ceid=US:en"),
    ("Anime Fandom Culture", "https://news.google.com/rss/search?q=anime+fan+reactions+OR+anime+fan+art+OR+anime+convention+OR+cosplay+community&hl=en-US&gl=US&ceid=US:en"),
]
OUTPUT = Path("data/anime-news.json")
USER_AGENT = "SoneePlayNewsBot/1.0 (+https://winlinepartners-web.github.io/SoneePlay/)"

def canonical_news_url(url):
    return (url or "").split("#", 1)[0].rstrip("/")

def merge_news_items(previous_items, fresh_items):
    """Merge fresh feed entries into the archive without dropping older articles."""
    merged = {}
    for row in previous_items or []:
        if not isinstance(row, dict) or not row.get("url"):
            continue
        key = canonical_news_url(row["url"])
        if key:
            merged[key] = dict(row)

    for row in fresh_items or []:
        if not isinstance(row, dict) or not row.get("url"):
            continue
        key = canonical_news_url(row["url"])
        if not key:
            continue
        previous = merged.get(key, {})
        combined = {**previous, **row}
        for field in ("image", "title_ru", "summary_ru", "source_ru"):
            if not row.get(field) and previous.get(field):
                combined[field] = previous[field]
        combined["url"] = row.get("url") or previous.get("url") or key
        merged[key] = combined

    return sorted(
        merged.values(),
        key=lambda row: row.get("published_at") or "",
        reverse=True,
    )

def tag_name(tag):
    return tag.rsplit("}", 1)[-1].lower()

class PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
    def handle_data(self, data):
        self.parts.append(data)
    def text(self):
        return re.sub(r"\s+", " ", unescape(" ".join(self.parts))).strip()

class OpenGraph(HTMLParser):
    def __init__(self):
        super().__init__()
        self.image = ""
        self.description = ""
    def handle_starttag(self, tag, attrs):
        if tag.lower() != "meta":
            return
        data = {str(k).lower(): v or "" for k, v in attrs}
        key = (data.get("property") or data.get("name") or "").lower()
        if key == "og:image" and not self.image:
            self.image = data.get("content", "")
        if key in ("og:description", "description") and not self.description:
            self.description = data.get("content", "")

def request_bytes(url, limit=4_000_000):
    req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, text/html;q=0.9"})
    with urlopen(req, timeout=18) as response:
        return response.read(limit)

def first_text(node, names):
    for child in node.iter():
        if child is node:
            continue
        if tag_name(child.tag) in names and child.text:
            return child.text.strip()
    return ""

def item_link(node):
    for child in node:
        if tag_name(child.tag) == "link":
            href = child.attrib.get("href")
            if href:
                return href.strip()
            if child.text and child.text.strip():
                return child.text.strip()
    guid = first_text(node, {"guid", "id"})
    return guid if guid.startswith(("http://", "https://")) else ""

def strip_html(value, limit=500):
    parser = PlainText()
    parser.feed(value or "")
    return parser.text()[:limit]

def parse_date(value):
    if not value:
        return ""
    try:
        dt = parsedate_to_datetime(value)
    except Exception:
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except Exception:
            return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()

def feed_image(node, description, page_url):
    image = ""
    for child in node.iter():
        name = tag_name(child.tag)
        if name in ("thumbnail", "content", "enclosure"):
            candidate = child.attrib.get("url") or child.attrib.get("href")
            if candidate and re.match(r"^https?://", candidate):
                image = candidate
                break
    if not image:
        match = re.search(r'<img[^>]+(?:src|data-src)=["\']([^"\']+)', description or "", re.I)
        if match:
            image = urljoin(page_url, unescape(match.group(1)))
    return image

def scrape_open_graph(url):
    try:
        raw = request_bytes(url, 1_500_000).decode("utf-8", "replace")
        parser = OpenGraph()
        parser.feed(raw)
        return urljoin(url, parser.image) if parser.image else ""
    except Exception:
        return ""

def read_feed(source, url):
    raw = request_bytes(url)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        # Some publisher feeds contain bare ampersands in otherwise valid XML.
        text = raw.decode("utf-8", "replace")
        text = re.sub(r"&(?!#(?:x[0-9a-fA-F]+|[0-9]+);|amp;|lt;|gt;|quot;|apos;)", "&amp;", text)
        root = ET.fromstring(text)
    entries = [node for node in root.iter() if tag_name(node.tag) in ("item", "entry")]
    rows = []
    for entry in entries:
        title = first_text(entry, {"title"})
        link = item_link(entry)
        if not title or not link or not link.startswith(("http://", "https://")):
            continue
        description = first_text(entry, {"description", "summary", "encoded", "content"})
        published = parse_date(first_text(entry, {"pubdate", "published", "updated", "date"}))
        current_year = datetime.now(timezone.utc).year
        if published and not any(published.startswith(str(year)) for year in (current_year, current_year + 1)):
            continue
        rows.append({
            "title": strip_html(title, 220),
            "url": link,
            "summary": strip_html(description, 480),
            "published_at": published,
            "source": source,
            "image": feed_image(entry, description, link),
        })
    return rows

def has_russian_text(value):
    letters = len(re.findall(r"[A-Za-zА-Яа-яЁё]", value or ""))
    cyrillic = len(re.findall(r"[А-Яа-яЁё]", value or ""))
    return bool(letters and cyrillic / letters > 0.12)

ACTIVE_TRANSLATION_PROVIDER = None
TRANSLATION_UNAVAILABLE = False

def translate_to_russian(value):
    """Translate news text, reuse a working provider, and stop retrying if all are blocked."""
    global ACTIVE_TRANSLATION_PROVIDER, TRANSLATION_UNAVAILABLE
    value = (value or "").strip()
    if not value or has_russian_text(value) or TRANSLATION_UNAVAILABLE:
        return value

    params = {"client": "gtx", "sl": "auto", "tl": "ru", "dt": "t", "q": value}
    endpoints = [
        ("google", "https://translate.google.com/translate_a/single?" + urlencode(params)),
        ("google-api", "https://translate.googleapis.com/translate_a/single?" + urlencode(params)),
        ("chrome", "https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=en&tl=ru&" + urlencode({"q": value})),
        ("mymemory", "https://api.mymemory.translated.net/get?" + urlencode({"q": value, "langpair": "en|ru"})),
    ]
    if ACTIVE_TRANSLATION_PROVIDER:
        endpoints.sort(key=lambda item: item[0] != ACTIVE_TRANSLATION_PROVIDER)

    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "application/json,text/plain,*/*",
        "Referer": "https://translate.google.com/",
    }
    for provider, endpoint in endpoints:
        try:
            req = Request(endpoint, headers=headers)
            with urlopen(req, timeout=8) as response:
                raw = response.read(1_000_000).decode("utf-8", "replace")
            data = json.loads(raw)
            translated = ""
            if provider == "mymemory":
                translated = (data.get("responseData") or {}).get("translatedText", "")
            elif isinstance(data, list) and data and isinstance(data[0], list):
                translated = "".join(
                    segment[0] for segment in data[0]
                    if isinstance(segment, list) and segment and segment[0]
                )
            elif isinstance(data, str):
                translated = data
            translated = unescape(translated).strip()
            if translated and has_russian_text(translated):
                ACTIVE_TRANSLATION_PROVIDER = provider
                return translated
            print(f"Translation provider {provider} returned no verified Russian text")
        except Exception as exc:
            status = getattr(exc, "code", "")
            print(f"Translation provider {provider} failed: {type(exc).__name__} {status}")
        time.sleep(0.25)

    TRANSLATION_UNAVAILABLE = True
    print("All translation providers are unavailable; skipping repeated requests for this run.")
    return value

def classify_news_category(row):
    source = (row.get("source") or "").lower()
    text = " ".join(str(row.get(key) or "") for key in ("title", "summary", "title_ru", "summary_ru")).lower()
    funny_terms = r"\b(meme|funny|hilarious|joke|laugh|comedy|bloopers?|funny moments?|unexpected moment|viral moment)\b|мем|смешн|забавн|юмор|курьёз|смешной момент|угар"
    fandom_terms = r"\b(fandom|fan community|fan art|fan-made|cosplay|cosplayer|convention|fan event|fan reaction|fan gathering|community event)\b|фандом|фанат|фан-арт|коспле|конвент|сообществ|фанатск"
    if "funny" in source or "memes" in source or re.search(funny_terms, text):
        return "funny"
    if any(term in source for term in ("toy people", "anime community", "fandom", "fan culture")) or re.search(fandom_terms, text):
        return "fandoms"
    return "industry"

def translate_news_item(row):
    title = row.get("title", "")
    summary = row.get("summary", "")
    marker = " ⟪SONEEPLAY_SPLIT⟫ "
    translated = translate_to_russian(title + (marker + summary if summary else ""))
    if marker in translated:
        title_ru, summary_ru = translated.split(marker, 1)
    else:
        title_ru = translate_to_russian(title)
        summary_ru = translate_to_russian(summary)
    row["title_ru"] = title_ru.strip() or title
    row["summary_ru"] = summary_ru.strip() or summary
    row["source_ru"] = {
        "Anime News Network": "Новости Anime News Network",
        "Crunchyroll News": "Новости Crunchyroll",
        "Anime Corner": "Новости Anime Corner",
        "Toy People": "Новости Toy People",
        "Anime Fandom & Memes": "Аниме-фандомы и мемы",
        "Anime Funny Moments": "Забавные моменты аниме",
        "Anime Fandom Culture": "Аниме-фандомы и культура сообщества",
    }.get(row.get("source", ""), row.get("source", "Источник"))
    row["category"] = classify_news_category(row)
    return row

def main():
    old_items = []
    try:
        old_payload = json.loads(OUTPUT.read_text(encoding="utf-8"))
        old_items = old_payload.get("items", []) if isinstance(old_payload, dict) else []
    except Exception:
        old_items = []
    previous = {
        canonical_news_url(row.get("url")): row
        for row in old_items
        if isinstance(row, dict) and row.get("url")
    }

    gathered = []
    errors = []
    for source, url in FEEDS:
        try:
            rows = read_feed(source, url)
            gathered.extend(rows)
            print(f"{source}: {len(rows)} posts")
        except Exception as exc:
            errors.append(f"{source}: {type(exc).__name__}: {exc}")
            print(errors[-1])

    if not gathered and old_items:
        print("All news feeds failed or returned no entries; preserving the previous news snapshot.")
        return

    ordered = merge_news_items(old_items, gathered)
    translated_count = 0
    reused_count = 0
    for row in ordered:
        cached = previous.get(canonical_news_url(row["url"]))
        if (cached and cached.get("title") == row["title"]
                and cached.get("summary") == row["summary"]
                and has_russian_text(cached.get("title_ru", ""))
                and (not row["summary"] or has_russian_text(cached.get("summary_ru", "")))):
            row["title_ru"] = cached["title_ru"]
            row["summary_ru"] = cached.get("summary_ru", "")
            row["source_ru"] = cached.get("source_ru", row["source"])
            reused_count += 1
        else:
            translate_news_item(row)
            if has_russian_text(row.get("title_ru", "")):
                translated_count += 1
            if not TRANSLATION_UNAVAILABLE:
                time.sleep(0.6)
        if not row["image"]:
            row["image"] = scrape_open_graph(row["url"])
            time.sleep(0.12)
    print(f"Russian translations: {translated_count} new, {reused_count} reused")
    if TRANSLATION_UNAVAILABLE and translated_count == 0 and reused_count == 0:
        print("Translation services failed before translating any items; keeping the previous news snapshot.")
        return
    if TRANSLATION_UNAVAILABLE:
        print("Translation limit reached; publishing completed Russian translations and retrying remaining items on the next refresh.")

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "items": ordered,
        "sources": [name for name, _ in FEEDS],
        "feed_errors": errors,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Saved {len(payload['items'])} unique posts to {OUTPUT}")

if __name__ == "__main__":
    main()
