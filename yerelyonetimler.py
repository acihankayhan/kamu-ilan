from __future__ import annotations

from typing import Any
import re

import requests

from .common import JobPosting, absolute_url, detect_city, detect_employment_type, extract_p94_info, make_soup, normalize_text, safe_get_text

BASE = "https://yerelyonetimler.csb.gov.tr"
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) kamu-ilan-takip/1.0",
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.5",
}

CANDIDATE_URLS = [
    f"{BASE}/",
    f"{BASE}/duyurular",
    f"{BASE}/haberler",
    f"{BASE}/personel-ilanlari",
    f"{BASE}/ilanlar",
]

KEYWORDS_HINT = [
    "personel al", "sözleşmeli", "sozlesmeli", "işçi al", "isci al", "usta", "teknisyen", "şoför", "sofor", "memur", "makine"
]


def _parse(html: str, cities: list[str]) -> list[JobPosting]:
    soup = make_soup(html)
    posts: list[JobPosting] = []
    seen = set()

    for a in soup.select("a[href]"):
        href = a.get("href") or ""
        url = absolute_url(BASE, href)
        if not url.startswith(BASE):
            continue
        title = safe_get_text(a)
        container = a.find_parent(["li", "article", "div", "tr"]) or a
        blob = normalize_text(container.get_text(" ", strip=True))
        hay = (title + " " + blob).lower()
        if not any(k in hay for k in KEYWORDS_HINT):
            continue
        if len(title) < 6:
            h = container.find(["h1", "h2", "h3", "h4", "strong"])
            title = safe_get_text(h)
        if len(title) < 6:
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
                source="yerelyonetimler.csb.gov.tr",
                title=title[:200],
                organization="Yerel Yönetimler (CSB)",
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
            r = session.get(url, headers=DEFAULT_HEADERS, timeout=30)
            if not r.ok:
                # some paths may not exist; only record main failures
                if url == BASE + "/":
                    errors.append(f"yerelyonetimler.csb.gov.tr HTTP {r.status_code}: {url}")
                continue
            any_ok = True
            for p in _parse(r.text, cities):
                if p.url not in seen:
                    seen.add(p.url)
                    out.append(p)
        except Exception as e:
            if url == BASE + "/":
                errors.append(f"yerelyonetimler.csb.gov.tr erişim hatası: {e.__class__.__name__}")
    if not any_ok and not errors:
        errors.append("yerelyonetimler.csb.gov.tr: erişilemedi")
    return out, errors
