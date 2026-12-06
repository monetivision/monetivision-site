#!/usr/bin/env python3
"""Substack -> data/articles.json (yalnız standart kütüphane).

GitHub Actions IP'leri *.substack.com için 403 alır. rss2json bu durumda
saatlerce eski liste döndürebilir; o liste dosyayla aynıysa iş eskiden yeşil
kalıp ana sayfa bayat duruyordu. Kaynaklar:

- origin: RSS ve arşiv. Taze ya da dosyayla aynıysa yeter.
- live: önbelleksiz çevirici (feed2json.org). Uzun Cache-Control veya
  Cloudflare HIT ise önbellek sayılır.
- cache: toptal (yaklaşık 10 dk) ve rss2json (max-age=7200). Tek başına
  dosyayla aynı liste başarı sayılmaz. Dosyadan yeniyse, ya da iki
  önbellek aynı en yeni yazıda birleşirse kabul edilir.

Hepsi başarısız ya da bayatsa çıkış kodu 1; dosyaya dokunulmaz.
"""
import html, json, re, sys, time, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import format_datetime, parsedate_to_datetime
from pathlib import Path

CANONICAL = "https://monetivision.substack.com/feed"
ARCHIVE = "https://monetivision.substack.com/api/v1/archive?sort=new&limit=12"
POST_PREFIX = "https://monetivision.substack.com/p/"
FEED2JSON = "https://feed2json.org/convert"
TOPTAL = "https://www.toptal.com/developers/feed2json/convert"
RSS2JSON = "https://api.rss2json.com/v1/api.json"
OUT = Path(__file__).resolve().parent.parent / "data" / "articles.json"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
LIMIT = 9
ORIGIN = "origin"
LIVE = "live"
CACHE = "cache"
JSON_ACCEPT = "application/json, */*"
RSS_ACCEPT = "application/rss+xml, application/xml, text/xml, */*"


class FetchFailed(Exception):
    pass


def get(url, accept):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Accept": accept,
            "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8",
            "Cache-Control": "no-cache",
            "Referer": "https://monetivision.substack.com/",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            body = res.read()
            headers = res.headers
            ctype = (headers.get("content-type") or "").lower()
    except urllib.error.HTTPError as e:
        raise FetchFailed(f"HTTP {e.code} {e.reason} {url}") from e
    except Exception as e:
        raise FetchFailed(f"{type(e).__name__}: {e} {url}") from e
    head = body.lstrip()[:120].lower()
    if b"<html" in head or b"<!doctype" in head or "text/html" in ctype:
        raise FetchFailed(f"HTML yanıtı (engel sayfası) {url}")
    return body, headers


def cache_kind(headers, declared):
    """Uzun ömürlü ya da HIT yanıt, dosyayla aynı listeyi doğrulamaz."""
    if declared != LIVE or headers is None:
        return declared
    cache = (headers.get("cache-control") or "").lower()
    cf = (headers.get("cf-cache-status") or "").upper()
    match = re.search(r"max-age=(\d+)", cache)
    max_age = int(match.group(1)) if match else None
    if cf == "HIT" or (max_age is not None and max_age >= 60):
        return CACHE
    return LIVE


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


def stamp(row):
    return parsedate_to_datetime(row["date"]).timestamp()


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
        try:
            row = make_item(g("title"), g("link"), g("pubDate"), g("description"), image)
        except FetchFailed:
            continue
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
        try:
            row = make_item(
                post.get("title") or "",
                post.get("canonical_url") or "",
                post.get("post_date") or "",
                post.get("description") or post.get("subtitle") or "",
                post.get("cover_image") or "",
            )
        except FetchFailed:
            continue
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
        try:
            row = make_item(
                it.get("title") or "",
                it.get("link") or "",
                it.get("pubDate") or "",
                it.get("description") or "",
                image,
            )
        except FetchFailed:
            continue
        if row:
            items.append(row)
    if not items:
        raise FetchFailed("rss2json içinde yazı yok")
    return items


def parse_jsonfeed(raw):
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise FetchFailed(f"jsonfeed ayrıştırılamadı: {e}") from e
    items = []
    for it in data.get("items") or []:
        if not isinstance(it, dict):
            continue
        image = it.get("image") or ""
        if not image:
            for att in it.get("attachments") or []:
                if isinstance(att, dict) and str(att.get("mime_type") or "").startswith("image"):
                    image = att.get("url") or ""
                    break
        try:
            row = make_item(
                it.get("title") or "",
                it.get("url") or it.get("id") or "",
                it.get("date_published") or it.get("date_modified") or "",
                it.get("summary") or it.get("content_text") or it.get("content_html") or "",
                image,
            )
        except FetchFailed:
            continue
        if row:
            items.append(row)
    if not items:
        raise FetchFailed("jsonfeed içinde yazı yok")
    return items


def from_rss():
    body, _ = get(CANONICAL, RSS_ACCEPT)
    return parse_rss(body)


def from_archive():
    body, _ = get(ARCHIVE, JSON_ACCEPT)
    return parse_archive(body)


def from_converter(base, parse):
    url = base + "?" + urllib.parse.urlencode({"url": CANONICAL, "_": str(int(time.time()))})
    body, headers = get(url, JSON_ACCEPT)
    return parse(body), headers


def from_feed2json():
    return from_converter(FEED2JSON, parse_jsonfeed)


def from_toptal():
    return from_converter(TOPTAL, parse_jsonfeed)


def from_rss2json():
    url = RSS2JSON + "?" + urllib.parse.urlencode({"rss_url": CANONICAL, "count": "12"})
    body, headers = get(url, JSON_ACCEPT)
    return parse_rss2json(body), headers


SOURCES = (
    ("rss", from_rss, ORIGIN),
    ("archive", from_archive, ORIGIN),
    ("feed2json", from_feed2json, LIVE),
    ("toptal", from_toptal, CACHE),
    ("rss2json", from_rss2json, CACHE),
)


def unpack(loaded):
    if isinstance(loaded, tuple) and len(loaded) == 2 and isinstance(loaded[0], list):
        return loaded
    if isinstance(loaded, list):
        return loaded, None
    raise FetchFailed("beklenmeyen kaynak yanıtı")


def prepare(items):
    rows = [row for row in items if row["link"].startswith(POST_PREFIX)]
    rows.sort(key=stamp, reverse=True)
    return rows[:LIMIT]


def drops_known_posts(items, disk_items):
    if not disk_items:
        return False
    have = {row["link"] for row in items}
    missing = [row for row in disk_items if row.get("link") not in have]
    if not missing:
        return False
    if len(items) < LIMIT:
        return True
    oldest = min(stamp(row) for row in items)
    return any(stamp(row) >= oldest for row in missing)


def load_disk_items(path=OUT):
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise SystemExit(f"{path} okunamadı: {e}")
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    rows = []
    for row in items:
        if not isinstance(row, dict):
            continue
        link = https(row.get("link"))
        title = (row.get("title") or "").strip()
        date = (row.get("date") or "").strip()
        if not link or not title or not date:
            continue
        rows.append({
            "title": title,
            "link": link,
            "date": date,
            "summary": row.get("summary") or "",
            "image": https(row.get("image")),
        })
    return rows


def remember_images(images, items):
    for row in items:
        if row.get("image"):
            images.setdefault(row["link"], row["image"])


def with_images(items, images):
    filled = []
    for row in items:
        image = row.get("image") or images.get(row["link"], "")
        filled.append({**row, "image": image})
    return filled


def apply_disk(items, disk_items):
    """Aynı yazının kayıtlı özet ve kapağını koru; çeviriciler küçük fark üretir."""
    by_link = {row["link"]: row for row in disk_items}
    out = []
    for row in items:
        prev = by_link.get(row["link"])
        if not prev or prev.get("date") != row["date"]:
            out.append(row)
            continue
        out.append({
            "title": prev["title"],
            "link": row["link"],
            "date": prev["date"],
            "summary": prev.get("summary") or row.get("summary") or "",
            "image": prev.get("image") or row.get("image") or "",
        })
    return out


def pick(got, disk_ts):
    origins = [g for g in got if g["kind"] == ORIGIN]
    if origins:
        return max(origins, key=lambda g: g["ts"])
    lives = [g for g in got if g["kind"] == LIVE]
    if lives:
        best = max(lives, key=lambda g: g["ts"])
        newer_cache = [g for g in got if g["kind"] == CACHE and g["ts"] > best["ts"]]
        if newer_cache:
            return max(newer_cache, key=lambda g: g["ts"])
        return best
    newer = [g for g in got if disk_ts is None or g["ts"] > disk_ts]
    if newer:
        return max(newer, key=lambda g: g["ts"])
    # Tek önbellek dosyayla aynıysa bu, 6 Aralık koşusundaki bayat rss2json.
    # İki bağımsız önbellek aynı en yeni yazıda birleşirse liste güncel sayılır.
    agreed = [
        g for g in got
        if g["kind"] == CACHE and (disk_ts is None or g["ts"] == disk_ts)
    ]
    if len(agreed) >= 2:
        link = agreed[0]["items"][0]["link"]
        if all(g["items"][0]["link"] == link for g in agreed):
            return max(agreed, key=lambda g: len(g["items"]))
    return None


def collect(sources, disk_items, log=None):
    log = log or (lambda message: print(message, file=sys.stderr))
    disk_ts = stamp(max(disk_items, key=stamp)) if disk_items else None
    images = {}
    remember_images(images, disk_items)
    got = []
    errors = []

    def reject(name, reason):
        errors.append(f"{name}: {reason}")
        log(f"feed source rejected: {name}: {reason}")

    for name, loader, declared in sources:
        try:
            items, headers = unpack(loader())
            items = prepare(items)
            if not items:
                raise FetchFailed("yayın bağlantısı yok")
            remember_images(images, items)
            kind = cache_kind(headers, declared)
            ts = stamp(items[0])
            if disk_ts is not None and ts < disk_ts:
                reject(name, f"en yeni yazı dosyadan eski ({items[0]['date']})")
                continue
            if drops_known_posts(items, disk_items):
                reject(name, "dosyadaki yazıları eksiltiyor")
                continue
            got.append({"name": name, "kind": kind, "items": items, "ts": ts})
        except FetchFailed as e:
            errors.append(f"{name}: {e}")
            log(f"feed source failed: {name}: {e}")

    chosen = pick(got, disk_ts)
    if chosen is None:
        for row in got:
            if row["kind"] == CACHE:
                reject(row["name"], f"önbellek {OUT.name} dosyasından yeni değil ({row['items'][0]['date']})")
        log(f"all Substack sources failed or were stale; not updating {OUT}")
        for err in errors:
            log(f"  {err}")
        raise SystemExit(1)
    items = apply_disk(with_images(chosen["items"], images), disk_items)
    return chosen["name"], items


def render(items):
    payload = {"feed": CANONICAL, "items": items}
    return json.dumps(payload, ensure_ascii=False, indent=1) + "\n"


def main():
    name, items = collect(SOURCES, load_disk_items())
    OUT.write_text(render(items), encoding="utf-8")
    print(f"{len(items)} yazı <- {name} -> {OUT}")


def self_test():
    old = {
        "title": "Oklo",
        "link": POST_PREFIX + "oklo",
        "date": "Tue, 01 Dec 2026 09:01:31 GMT",
        "summary": "özet",
        "image": "https://example.com/oklo.png",
    }
    new = {
        "title": "Monetivision · Haftalık ABD Piyasa Özeti",
        "link": POST_PREFIX + "monetivision-haftalk-abd-piyasa-ozeti",
        "date": "Sun, 06 Dec 2026 05:57:00 GMT",
        "summary": "30 Kasım–4 Aralık 2026",
        "image": "",
    }
    quiet = lambda *args: None

    def boom():
        raise FetchFailed("HTTP 403 Forbidden https://monetivision.substack.com/feed")

    def expect_fail(sources, disk):
        try:
            collect(sources, disk, log=quiet)
        except SystemExit as exc:
            if exc.code not in (1, "1"):
                raise SystemExit(f"expected exit 1, got {exc.code}")
        else:
            raise SystemExit("expected SystemExit")

    expect_fail((("rss", boom, ORIGIN), ("rss2json", lambda: [dict(old)], CACHE)), [old])

    name, items = collect(
        (
            ("rss", boom, ORIGIN),
            ("feed2json", lambda: [dict(new), {**old, "summary": "farklı", "image": ""}], LIVE),
            ("rss2json", lambda: [dict(old)], CACHE),
        ),
        [old],
        log=quiet,
    )
    if name != "feed2json" or items[0]["link"] != new["link"]:
        raise SystemExit(f"live relay should win, got {name} {items[0]['link']}")
    if items[1]["summary"] != "özet" or items[1]["image"] != old["image"]:
        raise SystemExit("disk summary/image was not kept")
    if items[0]["summary"] != new["summary"]:
        raise SystemExit("new post summary missing")

    name, items = collect(
        (("rss", boom, ORIGIN), ("rss2json", lambda: [dict(new), dict(old)], CACHE)),
        [old],
        log=quiet,
    )
    if name != "rss2json" or not items[0]["title"].startswith("Monetivision"):
        raise SystemExit("newer cache should be accepted")

    name, _ = collect((("rss", lambda: [dict(old)], ORIGIN),), [old], log=quiet)
    if name != "rss":
        raise SystemExit("origin should satisfy a quiet file")

    name, _ = collect(
        (("toptal", lambda: [dict(old)], CACHE), ("rss2json", lambda: [dict(old)], CACHE)),
        [old],
        log=quiet,
    )
    if name not in ("toptal", "rss2json"):
        raise SystemExit("two agreeing caches should confirm a quiet file")

    name, _ = collect(
        (
            ("rss", boom, ORIGIN),
            ("feed2json", lambda: [dict(old)], LIVE),
            ("rss2json", lambda: [dict(old)], CACHE),
        ),
        [old],
        log=quiet,
    )
    if name != "feed2json":
        raise SystemExit("live relay should satisfy a quiet file")

    expect_fail(
        (("rss", lambda: [dict(old)], ORIGIN), ("rss2json", lambda: [dict(old)], CACHE)),
        [new, old],
    )
    expect_fail(
        (("rss", boom, ORIGIN), ("rss2json", lambda: [dict(new)], CACHE)),
        [old],
    )

    stale_headers = {"cache-control": "public, max-age=7200", "cf-cache-status": "HIT"}
    expect_fail(
        (("relay", lambda: ([dict(old)], stale_headers), LIVE),),
        [old],
    )

    offsite = {**new, "link": "https://example.com/p/not-ours"}
    expect_fail((("rss", lambda: [offsite], ORIGIN),), [])

    if as_rfc822("2026-12-06T05:57:00.000Z") != "Sun, 06 Dec 2026 05:57:00 GMT":
        raise SystemExit("ISO date did not become RFC822")
    if summary("30 Kas&#305;m&#8211;4 Aral&#305;k 2026") != "30 Kasım–4 Aralık 2026":
        raise SystemExit("summary entities were not decoded")
    print("self-test ok")


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        self_test()
    else:
        main()
