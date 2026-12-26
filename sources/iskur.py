from __future__ import annotations

from typing import Any
import re

import requests

from .common import (
    JobPosting,
    absolute_url,
    detect_city,
    detect_employment_type,
    extract_p94_info,
    make_soup,
    normalize_text,
    request_with_retry,
    safe_get_text,
)

BASE = "https://www.iskur.gov.tr"
# Not: İŞKUR siteleri bazı ortamlarda yurt dışı IP / bot koruması nedeniyle timeout verebilir.
# Bu sayfa en azından kamu ilanları landing sayfası olarak denenecek.
URLS = [
    "https://www.iskur.gov.tr/ilanlar/kamu-memur-alim-ilanlari/",
    "https://esube.iskur.gov.tr/Istihdam/AcikIsIlanAra.aspx",
]

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) kamu-ilan-takip/1.0",
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.5",
}


def _parse_generic_links(html: str, page_url: str, cities: list[str]) -> list[JobPosting]:
    soup = make_soup(html)
    posts: list[JobPosting] = []
    seen = set()
    for a in soup.select("a[href]"):
        href = (a.get("href") or "").strip()
        if not href or href.startswith("javascript:") or href.startswith("#"):
            continue
        url = absolute_url(page_url, href)
        if not any(x in url.lower() for x in ["ilan", "is-ilan", "kamu"]):
            continue
        title = safe_get_text(a)
        container = a.find_parent(["article", "li", "tr", "div"]) or a
        blob = normalize_text(container.get_text(" ", strip=True))
        if len(title) < 8:
            h = container.find(["h1", "h2", "h3", "h4", "strong"])
            title = safe_get_text(h)
        if len(title) < 8 or len(blob) < 20:
            continue
        key = (url + "|" + title.lower()).strip()
        if key in seen:
            continue
        seen.add(key)
        city = detect_city(blob, cities)
        employment = detect_employment_type(blob)
        kpss_type, min_score = extract_p94_info(blob)
        m = re.search(r"(\d{2}[./]\d{2}[./]\d{4})", blob)
        posts.append(
            JobPosting(
                source="iskur.gov.tr",
                title=title[:200],
                organization="İŞKUR / Kamu ilanı",
                city=city,
                employment_type=employment,
                kpss_type=kpss_type or "",
                min_score=min_score,
                deadline=m.group(1) if m else "",
                url=url,
                description=blob[:1000],
            )
        )
    return posts


def fetch(config: dict[str, Any], session: requests.Session) -> tuple[list[JobPosting], list[str]]:
    errors: list[str] = []
    cities = config.get("filters", {}).get("cities", [])
    all_posts: list[JobPosting] = []
    seen = set()
    any_ok = False

    cfg_url = ""
    for src in config.get("sources", []):
        if isinstance(src, dict) and src.get("name") == "iskur.gov.tr" and src.get("enabled", True):
            cfg_url = str(src.get("url") or "").strip()
            break
    urls = ([cfg_url] if cfg_url else []) + [u for u in URLS if u != cfg_url]

    for url in urls:
        try:
            r = request_with_retry(session, "GET", url, retries=2, headers=DEFAULT_HEADERS, timeout=(10, 30))
            if not r.ok:
                errors.append(f"iskur.gov.tr HTTP {r.status_code}: {url}")
                continue
            any_ok = True
            for p in _parse_generic_links(r.text, url, cities):
                key = p.url + "|" + p.title.lower()
                if key not in seen:
                    seen.add(key)
                    all_posts.append(p)
        except Exception as e:
            errors.append(f"iskur.gov.tr erişim hatası ({url}): {e.__class__.__name__}")

    if not any_ok and not all_posts and not errors:
        errors.append("iskur.gov.tr: erişilemedi")
    if not all_posts:
        errors.append("iskur.gov.tr: bu ortamdan erişim/ayrıştırma sınırlı (timeout veya dinamik sayfa).")
    return all_posts, errors
