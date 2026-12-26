from __future__ import annotations

from typing import Any
import re

import requests

from .common import JobPosting, absolute_url, detect_city, detect_employment_type, extract_p94_info, make_soup, normalize_text, request_with_retry, safe_get_text

BASE = "https://kamuilan.gov.tr"
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) kamu-ilan-takip/1.0",
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.5",
}

SEARCH_URLS = [
    f"{BASE}/",
    f"{BASE}/ilanlar",
    f"{BASE}/is-ilanlari",
    f"{BASE}/arama?q=personel",
    f"{BASE}/arama?q=teknisyen",
    f"{BASE}/arama?q=sofor",
]


def _parse(html: str, cities: list[str]) -> list[JobPosting]:
    soup = make_soup(html)
    posts: list[JobPosting] = []
    seen = set()
    for a in soup.select("a[href]"):
        href = a.get("href") or ""
        if href.startswith("#") or href.startswith("javascript"):
            continue
        url = absolute_url(BASE, href)
        # Heuristic: keep likely listing/detail links
        if not any(x in url.lower() for x in ["/ilan", "/is-ilani", "/detay", "kamuilan.gov.tr"]):
            continue
        if url.rstrip("/") == BASE.rstrip("/"):
            continue
        title = safe_get_text(a)
        container = a.find_parent(["article", "li", "tr", "div"]) or a
        blob = normalize_text(container.get_text(" ", strip=True))
        if len(title) < 6:
            # try heading inside container
            h = container.find(["h1", "h2", "h3", "h4", "strong"])
            title = safe_get_text(h)
        if len(title) < 6:
            continue
        # skip nav links
        if len(blob) < 15:
            continue
        key = url + "|" + title.lower()
        if key in seen:
            continue
        seen.add(key)
        city = detect_city(blob, cities)
        employment = detect_employment_type(blob)
        kpss_type, min_score = extract_p94_info(blob)
        m = re.search(r"(\d{2}[./]\d{2}[./]\d{4})", blob)
        deadline = m.group(1) if m else ""
        posts.append(
            JobPosting(
                source="kamuilan.gov.tr",
                title=title[:200],
                organization="",
                city=city,
                employment_type=employment,
                kpss_type=kpss_type or "",
                min_score=min_score,
                deadline=deadline,
                url=url,
                description=blob[:500],
            )
        )
    return posts


def fetch(config: dict[str, Any], session: requests.Session) -> tuple[list[JobPosting], list[str]]:
    errors: list[str] = []
    cities = config.get("filters", {}).get("cities", [])
    out: list[JobPosting] = []
    seen = set()
    any_ok = False
    for url in SEARCH_URLS:
        try:
            r = request_with_retry(session, "GET", url, retries=2, headers=DEFAULT_HEADERS, timeout=(10, 30))
            if not r.ok:
                errors.append(f"kamuilan.gov.tr HTTP {r.status_code}: {url}")
                continue
            any_ok = True
            for p in _parse(r.text, cities):
                if p.url not in seen:
                    seen.add(p.url)
                    out.append(p)
        except Exception as e:
            errors.append(f"kamuilan.gov.tr erişim hatası ({url}): {e.__class__.__name__}")
    if not any_ok and not out and not errors:
        errors.append("kamuilan.gov.tr: erişilemedi")
    return out, errors
