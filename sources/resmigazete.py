from __future__ import annotations

from typing import Any
import re

import requests

from .common import JobPosting, absolute_url, detect_city, detect_employment_type, extract_p94_info, make_soup, normalize_text, request_with_retry, safe_get_text

BASE = "https://www.resmigazete.gov.tr"
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) kamu-ilan-takip/1.0",
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.5",
}

# Resmi Gazete has ilan/personel sections; exact structure can vary. We try common pages.
CANDIDATE_URLS = [
    f"{BASE}/ilanlar",
    f"{BASE}/ilanlar?ilanTip=personel",
    f"{BASE}/",
]

KEYWORDS_HINT = ["personel alım", "işçi alım", "sözleşmeli personel", "teknisyen", "şoför", "usta", "makine"]


def _parse(html: str, cities: list[str]) -> list[JobPosting]:
    soup = make_soup(html)
    posts: list[JobPosting] = []
    seen = set()
    for a in soup.select("a[href]"):
        href = a.get("href") or ""
        url = absolute_url(BASE, href)
        if BASE not in url:
            continue
        text = safe_get_text(a)
        container = a.find_parent(["li", "article", "div", "tr"]) or a
        blob = normalize_text(container.get_text(" ", strip=True))
        hay = (text + " " + blob).lower()
        if not any(k in hay for k in KEYWORDS_HINT) and "/ilan" not in url.lower():
            continue
        if len(text) < 6:
            h = container.find(["h1", "h2", "h3", "h4", "strong"])
            text = safe_get_text(h)
        if len(text) < 6:
            continue
        key = url + "|" + text.lower()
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
                source="resmigazete.gov.tr",
                title=text[:200],
                organization="Resmî Gazete ilanı",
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
    for url in CANDIDATE_URLS:
        try:
            r = request_with_retry(session, "GET", url, retries=2, headers=DEFAULT_HEADERS, timeout=(10, 30))
            if not r.ok:
                errors.append(f"Resmî Gazete HTTP {r.status_code}: {url}")
                continue
            any_ok = True
            for p in _parse(r.text, cities):
                if p.url not in seen:
                    seen.add(p.url)
                    out.append(p)
        except Exception as e:
            errors.append(f"Resmî Gazete erişim hatası ({url}): {e.__class__.__name__}")
    if not any_ok and not errors:
        errors.append("Resmî Gazete: erişilemedi")
    # Note: RSS/structured feed would be better; this is best-effort.
    if any_ok and not out:
        # not an error, just no obvious matches on landing pages
        pass
    return out, errors
