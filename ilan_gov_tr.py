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

BASE = "https://www.ilan.gov.tr"
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) kamu-ilan-takip/1.0",
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.5",
}

# Search URLs to try. ilan.gov.tr is a SPA (Angular) and mostly renders client-side.
# Keep best-effort static parsing, but do not treat this source as fully reliable.
SEARCH_URLS = [
    "https://www.ilan.gov.tr/ilan/kategori/9/kamu-isci-alim-ilanlari",
    "https://www.ilan.gov.tr/ilan/kategori/12/kamu-personel-alim-ilanlari",
    "https://www.ilan.gov.tr/ilan/kategori/8/kamu-akademik-personel",
    "https://www.ilan.gov.tr/ilan/arama?aranan=personel",
    "https://www.ilan.gov.tr/ilan/arama?aranan=sozlesmeli+personel",
    "https://www.ilan.gov.tr/ilan/arama?aranan=teknisyen",
]


def _parse_cards(html: str, cities: list[str]) -> list[JobPosting]:
    soup = make_soup(html)
    postings: list[JobPosting] = []
    seen = set()

    # Generic: anchors that look like ilan detail links
    for a in soup.select("a[href]"):
        href = a.get("href") or ""
        if "/ilan/" not in href:
            continue
        url = absolute_url(BASE, href)
        if not url or url in seen:
            continue
        title = safe_get_text(a)
        if len(title) < 8:
            # maybe parent card holds title
            parent = a.find_parent(["article", "li", "div"])
            title = safe_get_text(parent)[:200] if parent else title
        if len(title) < 8:
            continue
        # skip obvious category links
        if "/ilan/kategori/" in url:
            continue
        seen.add(url)

        container = a.find_parent(["article", "li", "div"]) or a
        blob = normalize_text(container.get_text(" ", strip=True))
        city = detect_city(blob, cities)
        employment = detect_employment_type(blob)
        kpss_type, min_score = extract_p94_info(blob)
        # org/deadline heuristics
        org = ""
        deadline = ""
        # try to find date-like token
        m = re.search(r"(\d{2}[./]\d{2}[./]\d{4})", blob)
        if m:
            deadline = m.group(1)
        postings.append(
            JobPosting(
                source="ilan.gov.tr",
                title=title[:200],
                organization=org,
                city=city,
                employment_type=employment,
                kpss_type=kpss_type or "",
                min_score=min_score,
                deadline=deadline,
                url=url,
                description=blob[:500],
            )
        )
    return postings


def fetch(config: dict[str, Any], session: requests.Session) -> tuple[list[JobPosting], list[str]]:
    errors: list[str] = []
    cities = config.get("filters", {}).get("cities", [])
    all_posts: list[JobPosting] = []
    seen = set()
    any_ok = False

    cfg_urls: list[str] = []
    for src in config.get("sources", []):
        if isinstance(src, dict) and src.get("name") == "ilan.gov.tr" and src.get("enabled", True):
            if src.get("url"):
                cfg_urls.append(str(src["url"]))
            for u in src.get("extra_urls") or []:
                cfg_urls.append(str(u))
    urls = cfg_urls + [u for u in SEARCH_URLS if u not in cfg_urls]

    for url in urls:
        try:
            r = request_with_retry(session, "GET", url, retries=2, headers=DEFAULT_HEADERS, timeout=(10, 30))
            if not r.ok:
                errors.append(f"ilan.gov.tr HTTP {r.status_code}: {url}")
                continue
            any_ok = True
            posts = _parse_cards(r.text, cities)
            for p in posts:
                if p.url not in seen:
                    seen.add(p.url)
                    all_posts.append(p)
        except Exception as e:
            errors.append(f"ilan.gov.tr erişim hatası ({url}): {e.__class__.__name__}")

    if not any_ok and not all_posts and not errors:
        errors.append("ilan.gov.tr: erişilemedi")
    if not all_posts:
        errors.append("ilan.gov.tr: içerik JavaScript ile yükleniyor; statik taramada ilan ayrıştırılamadı (SPA).")
    return all_posts, errors
