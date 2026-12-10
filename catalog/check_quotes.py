"""Check that each catalog quote appears verbatim on its live source page.

Fetches each quoted source URL once (politely, one request per second) and compares
whitespace- and quote-normalized text. Pages that cannot be read (blocked or rendered by JavaScript)
are reported separately and need a manual check.
"""

import html
import io
import re
import sys
import time
import unicodedata
import urllib.request
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from catalog.load import load_catalog  # noqa: E402
from pypdf import PdfReader  # noqa: E402

AGENT = "BridgePath-catalog-check/0.1 (quote verification)"


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", html.unescape(text))
    text = re.sub(r"[­​]", "", text)
    text = re.sub(r"[„“”«»\"']", '"', text).replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", text).strip().lower()


def contains_quote(text: str, quote: str) -> bool:
    """Match a nonempty quote against already normalized source text."""
    normalized = normalize(quote)
    return bool(normalized and normalized in text)


def decode(data: bytes, charset: str | None) -> str:
    for encoding in (charset, "utf-8"):
        try:
            return data.decode(encoding) if encoding else data.decode("utf-8")
        except (LookupError, UnicodeDecodeError):
            continue
    return data.decode("cp1252", "replace")


def page_text(url: str) -> str | None:
    request = urllib.request.Request(url, headers={"User-Agent": AGENT})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            kind = response.headers.get("Content-Type", "")
            data = response.read()
            charset = response.headers.get_content_charset()
    except Exception:
        return None
    if "pdf" in kind:
        try:
            pages = PdfReader(io.BytesIO(data)).pages
            return normalize(" ".join(page.extract_text() or "" for page in pages))
        except Exception:
            return None
    if "html" not in kind:
        return None
    raw = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", decode(data, charset))
    return normalize(re.sub(r"(?s)<[^>]+>", " ", raw))


def main() -> None:
    catalog = load_catalog()
    urls = {source["id"]: source["url"] for source in catalog["sources"]}
    quotes = defaultdict(list)
    for edge in catalog["relationships"]:
        if edge["properties"].get("quote"):
            quotes[edge["to"]].append((edge["from"], edge["properties"]["quote"]))
    for contact in catalog["contacts"]:
        if quote := contact.get("quote"):
            urls[contact["id"]] = contact["url"]
            quotes[contact["id"]].append((contact["id"], quote))
    found, missing, unreadable = 0, [], []
    for source, items in sorted(quotes.items()):
        text = page_text(urls[source])
        time.sleep(1)
        for requirement, quote in items:
            if not text:
                unreadable.append((requirement, source, urls[source]))
            elif contains_quote(text, quote):
                found += 1
            else:
                missing.append((requirement, source, quote))
    total = sum(map(len, quotes.values()))
    print(f"{found}/{total} quotes found verbatim on the live page.")
    if unreadable:
        print(f"Incomplete check: {len(unreadable)} quotes could not be checked against unreadable sources.")
    for requirement, source, quote in missing:
        print(f"NOT FOUND  {requirement} <- {source}: {quote[:100]}")
    for requirement, source, url in unreadable:
        print(f"UNREADABLE {requirement} <- {source}: {url}")
    sys.exit(1 if missing or unreadable else 0)


if __name__ == "__main__":
    main()
