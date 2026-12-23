#!/usr/bin/env python3
"""Build 15 verified anime sticker packs from public Stickers.wiki pack pages.

Each source pack must provide at least 40 distinct CDN image URLs. Only image
links embedded in the pack page are used; the script never fabricates hashes.
"""
from __future__ import annotations

import json
import re
import sys
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = ROOT / "data" / "anime-stickers.json"
PACKS = [
    ("one-piece", "Ван-Пис", "https://stickers.wiki/telegram/onepiecematrix/"),
    ("naruto", "Наруто", "https://stickers.wiki/telegram/captainnaruto/"),
    ("spy-family", "Семья шпиона", "https://stickers.wiki/telegram/spyxfamily_sticker/"),
    ("danganronpa", "Danganronpa", "https://stickers.wiki/telegram/killingharmony/"),
    ("attack-on-titan", "Атака титанов", "https://stickers.wiki/telegram/leviiiackermann/"),
    ("bleach", "Блич", "https://stickers.wiki/telegram/aizenlove_by_demybot/"),
    ("jujutsu-kaisen", "Магическая битва", "https://stickers.wiki/telegram/satorugojo/"),
    ("chainsaw-man", "Человек-бензопила", "https://stickers.wiki/telegram/chainsawwwman/"),
    ("tokyo-ghoul", "Токийский гуль", "https://stickers.wiki/telegram/toyko_ghoul/"),
    ("jojo", "Невероятные приключения ДжоДжо", "https://stickers.wiki/telegram/jojo_achub/"),
    ("hunter-x-hunter", "Охотник × Охотник", "https://stickers.wiki/telegram/hunterhunteron/"),
    ("re-zero", "Re:Zero", "https://stickers.wiki/telegram/rezerokara/"),
    ("my-hero-academia", "Моя геройская академия", "https://stickers.wiki/telegram/chibi_bnha/"),
    ("dragon-ball", "Жемчуг дракона", "https://stickers.wiki/telegram/dragon_ball_line/"),
    ("evangelion", "Евангелион", "https://stickers.wiki/telegram/line_evangelion/"),
]

def asset_url(value: str, base: str) -> str | None:
    if not value:
        return None
    absolute = urljoin(base, value.strip())
    parsed = urlparse(absolute)
    if parsed.scheme != "https" or parsed.hostname != "assets.stickers.wiki":
        return None
    if not parsed.path.startswith("/img/"):
        return None
    if not re.search(r"\.(?:webp|png|jpe?g|gif)$", parsed.path, re.I):
        return None
    return absolute

class PackParser(HTMLParser):
    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.images: list[tuple[str, str]] = []
        self.seen: set[str] = set()
        self.anchor: dict[str, str] | None = None

    def add(self, url: str | None, alt: str = "") -> None:
        if url and url not in self.seen:
            self.seen.add(url)
            self.images.append((url, re.sub(r"\s+", " ", alt).strip()))

    def handle_starttag(self, tag: str, attrs):
        values = dict(attrs)
        if tag == "a":
            href = asset_url(values.get("href", ""), self.base)
            if href:
                self.anchor = {"url": href, "alt": ""}
        elif tag == "img":
            alt = values.get("alt", "")
            src = asset_url(values.get("data-src") or values.get("data-original") or values.get("src", ""), self.base)
            if self.anchor:
                self.anchor["alt"] = alt or self.anchor["alt"]
                self.add(self.anchor["url"], self.anchor["alt"])
            else:
                self.add(src, alt)

    def handle_data(self, data: str):
        if self.anchor and not self.anchor["alt"]:
            self.anchor["alt"] = (self.anchor.get("alt", "") + " " + data).strip()

    def handle_endtag(self, tag: str):
        if tag == "a" and self.anchor:
            self.add(self.anchor["url"], self.anchor["alt"])
            self.anchor = None

def fetch_page(url: str) -> str:
    request = Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; SoneePlayStickerCatalog/1.0)",
        "Accept": "text/html,application/xhtml+xml",
    })
    last_error = None
    for attempt in range(3):
        try:
            with urlopen(request, timeout=35) as response:
                return response.read().decode("utf-8", errors="replace")
        except (HTTPError, URLError, TimeoutError) as error:
            last_error = error
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Cannot fetch {url}: {last_error}")

def main() -> int:
    payload = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    existing = [item for item in payload.get("items", []) if not str(item.get("id", "")).startswith("scraped-")]
    existing_urls = {item.get("image") for item in existing}
    generated = []
    failures = []

    for series_id, title, source in PACKS:
        try:
            parser = PackParser(source)
            parser.feed(fetch_page(source))
            blocked = re.compile(
                r"middle finger|offensive|swear|\bfuck\b|\bshit\b|\bbitch\b|asshole|retard|"
                r"пош[её]л\s+нахуй|долба[её]б|пизд|хуй|сука|бля|сись|груд[ьи]|breast|boob|nude|naked|porn|\bsex\b|nsfw",
                re.I,
            )
            selected = [
                (url, alt) for url, alt in parser.images
                if url not in existing_urls and not blocked.search(alt or "")
            ][:40]
            if len(selected) < 40:
                failures.append(f"{title}: found only {len(selected)} unique CDN images (need 40)")
                continue
            existing_urls.update(url for url, _ in selected)
            for index, (image, alt) in enumerate(selected, 1):
                generated.append({
                    "id": f"scraped-{series_id}-{index:02d}",
                    "index": index,
                    "type": "gif" if urlparse(image).path.lower().endswith(".gif") else "sticker",
                    "series": series_id,
                    "seriesTitle": title,
                    "pack": f"series-{series_id}",
                    "packTitle": title,
                    "character": (alt or title)[:100],
                    "tags": f"{alt} {title} anime reaction sticker".strip(),
                    "image": image,
                    "source": source,
                })
            print(f"OK {title}: {len(selected)} stickers")
        except Exception as error:
            failures.append(f"{title}: {error}")

    if failures:
        for failure in failures:
            print("ERROR " + failure, file=sys.stderr)
        raise SystemExit("Sticker sync aborted: every new pack must contain 40 source images.")

    payload["items"] = existing + generated
    payload["total"] = len(payload["items"])
    payload["version"] = 17
    payload["generated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    DATA_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Built {len(PACKS)} new packs / {len(generated)} stickers; total library: {payload['total']}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
