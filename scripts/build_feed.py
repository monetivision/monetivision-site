#!/usr/bin/env python3
"""Substack -> data/articles.json (yalnız standart kütüphane).

Actions'ta bot gibi görünen User-Agent Cloudflare 403 alıyordu. Eski betik bu
hatada çıkış 0 verdiği için iş yeşil kalıp dosya bayat kalıyordu. İstek gerçek
bir Chrome User-Agent'ı ile gider. O da 403 olursa arşiv API'si, o da olmazsa
rss2json denenir. Hepsi başarısızsa çıkış kodu 1; mevcut dosyaya dokunulmaz.
"""
import html, json, re, sys, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import format_datetime, parsedate_to_datetime
from pathlib import Path

CANONICAL = "https://monetivision.substack.com/feed"
ARCHIVE = "https://monetivision.substack.com/api/v1/archive?sort=new&limit=12"
RSS2JSON = "https://api.rss2json.com/v1/api.json?" + urllib.parse.urlencode(
    {"rss_url": CANONICAL}
)
OUT = Path(__file__).resolve().parent.parent / "data" / "articles.json"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
LIMIT = 9


class FetchFailed(Exception):
    pass


def get(url, accept):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Accept": accept,
            "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8",
            "Referer": "https://monetivision.substack.com/",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            body = res.read()
            ctype = (res.headers.get("content-type") or "").lower()
    except urllib.error.HTTPError as e:
        raise FetchFailed(f"HTTP {e.code} {e.reason} {url}") from e
    except Exception as e:
        raise FetchFailed(f"{type(e).__name__}: {e} {url}") from e
    head = body.lstrip()[:120].lower()
    if b"<html" in head or b"<!doctype" in head or "text/html" in ctype:
        raise FetchFailed(f"HTML yanıtı (engel sayfası) {url}")
    return body


def https(url):
    url = (url or "").strip()
    return url if url.startswith("https://") else ""


def summary(text):
    plain = re.sub(r"<[^>]+>", " ", html.unescape(text or ""))
    return re.sub(r"\s+", " ", plain).strip()[:220]


def as_rfc822(value):
    raw = (value or "").strip()
    if not raw:
        raise FetchFailed("yazı tarihi boş")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}", raw):
        raw = raw.replace(" ", "T") + "Z"
    if raw.endswith("Z") and "T" in raw:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    else:
        dt = parsedate_to_datetime(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return format_datetime(dt.astimezone(timezone.utc), usegmt=True)


def make_item(title, link, date, desc, image):
    link = https(link)
    if not (title or "").strip() or not link:
        return None
    return {
        "title": title.strip(),
        "link": link,
        "date": as_rfc822(date),
        "summary": summary(desc),
        "image": https(image),
    }


def parse_rss(raw):
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as e:
        raise FetchFailed(f"RSS ayrıştırılamadı: {e}") from e
    items = []
    for it in root.iter("item"):
        g = lambda t, node=it: (node.findtext(t) or "").strip()
        enc = it.find("enclosure")
        image = enc.get("url") if enc is not None else ""
        row = make_item(g("title"), g("link"), g("pubDate"), g("description"), image)
        if row:
            items.append(row)
    if not items:
        raise FetchFailed("RSS içinde yazı yok")
    return items


def parse_archive(raw):
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise FetchFailed(f"arşiv JSON ayrıştırılamadı: {e}") from e
    posts = data if isinstance(data, list) else data.get("posts") or data.get("items") or []
    if not isinstance(posts, list):
        raise FetchFailed("arşiv yanıtında yazı listesi yok")
    items = []
    for post in posts:
        if not isinstance(post, dict):
            continue
        row = make_item(
            post.get("title") or "",
            post.get("canonical_url") or "",
            post.get("post_date") or "",
            post.get("description") or post.get("subtitle") or "",
            post.get("cover_image") or "",
        )
        if row:
            items.append(row)
    if not items:
        raise FetchFailed("arşiv içinde yazı yok")
    return items


def parse_rss2json(raw):
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise FetchFailed(f"rss2json ayrıştırılamadı: {e}") from e
    if data.get("status") != "ok":
        raise FetchFailed(f"rss2json status={data.get('status')}")
    items = []
    for it in data.get("items") or []:
        enc = it.get("enclosure") if isinstance(it.get("enclosure"), dict) else {}
        image = enc.get("link") or enc.get("thumbnail") or it.get("thumbnail") or ""
        row = make_item(it.get("title") or "", it.get("link") or "", it.get("pubDate") or "", it.get("description") or "", image)
        if row:
            items.append(row)
    if not items:
        raise FetchFailed("rss2json içinde yazı yok")
    return items


def from_rss():
    return parse_rss(get(CANONICAL, "application/rss+xml, application/xml, text/xml, */*"))


def from_archive():
    return parse_archive(get(ARCHIVE, "application/json, */*"))


def from_rss2json():
    return parse_rss2json(get(RSS2JSON, "application/json, */*"))


SOURCES = (
    ("rss", from_rss),
    ("archive", from_archive),
    ("rss2json", from_rss2json),
)


def collect(sources=SOURCES):
    errors = []
    for name, loader in sources:
        try:
            items = loader()
        except FetchFailed as e:
            errors.append(f"{name}: {e}")
            print(f"feed source failed: {name}: {e}", file=sys.stderr)
            continue
        items.sort(key=lambda row: parsedate_to_datetime(row["date"]).timestamp(), reverse=True)
        return name, items[:LIMIT]
    print(f"all Substack sources failed; not updating {OUT}", file=sys.stderr)
    for err in errors:
        print(f"  {err}", file=sys.stderr)
    raise SystemExit(1)


def main():
    name, items = collect()
    payload = {"feed": CANONICAL, "items": items}
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(items)} yazı <- {name} -> {OUT}")


if __name__ == "__main__":
    main()
