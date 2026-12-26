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

BASE = "https://www.resmigazete.gov.tr"
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) kamu-ilan-takip/1.0",
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.5",
}

CANDIDATE_URLS = [
    f"{BASE}/ilanlar",
    f"{BASE}/ilanlar?ilanTip=personel",
    f"{BASE}/",
]


def _parse_links(html: str, page_url: str, cities: list[str]) -> list[JobPosting]:
    soup = make_soup(html)
    posts: list[JobPosting] = []
    seen = set()

    for a in soup.select("a[href]"):
        href = (a.get("href") or "").strip()
        if not href or href.startswith("javascript:") or href.startswith("#"):
            continue
        url = absolute_url(page_url, href)
        if "resmigazete.gov.tr" not in url.lower():
            continue
        if not any(x in url.lower() for x in ["ilan", "personel", "duyuru"]):
            continue
        title = safe_get_text(a)
        container = a.find_parent(["li", "tr", "article", "div"]) or a
        blob = normalize_text(container.get_text(" ", strip=True))
        if len(title) < 8:
            h = container.find(["h1", "h2", "h3", "h4", "strong"])
            title = safe_get_text(h)
        if len(title) < 8 or len(blob) < 15:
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
                source="resmigazete.gov.tr",
                title=title[:220],
                organization="Resmî Gazete / ilan",
                city=city,
                employment_type=employment,
                kpss_type=kpss_type or "",
                min_score=min_score,
                deadline=m.group(1) if m else "",
                url=url,
                description=blob[:1200],
            )
        )
    return posts


def fetch(config: dict[str, Any], session: requests.Session) -> tuple[list[JobPosting], list[str]]:
    errors: list[str] = []
    cities = config.get("filters", {}).get("cities", [])
    out: list[JobPosting] = []
    seen = set()
    any_ok = False

    cfg_url = ""
    for src in config.get("sources", []):
        if isinstance(src, dict) and src.get("name") == "resmigazete.gov.tr" and src.get("enabled", True):
            cfg_url = str(src.get("url") or "").strip()
            break
    urls = ([cfg_url] if cfg_url else []) + [u for u in CANDIDATE_URLS if u != cfg_url]

    for url in urls:
        try:
            r = request_with_retry(session, "GET", url, retries=2, headers=DEFAULT_HEADERS, timeout=(10, 30))
            if not r.ok:
                errors.append(f"resmigazete.gov.tr HTTP {r.status_code}: {url}")
                continue
            any_ok = True
            for p in _parse_links(r.content.decode("utf-8", errors="ignore"), url, cities):
                key = p.url + "|" + p.title.lower()
                if key not in seen:
                    seen.add(key)
                    out.append(p)
        except Exception as e:
            errors.append(f"resmigazete.gov.tr erişim hatası ({url}): {e.__class__.__name__}")

    if not any_ok and not out and not errors:
        errors.append("resmigazete.gov.tr: erişilemedi")
    if not out:
        errors.append("resmigazete.gov.tr: ilan sayfası ayrıştırılamadı (yapı farklı olabilir).")
    return out, errors
