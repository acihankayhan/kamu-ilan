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
    extract_p94_scores,
    make_soup,
    normalize_text,
    request_with_retry,
    safe_get_text,
    summarize_requirements,
)

BASE = "https://yerelyonetimler.csb.gov.tr"
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) kamu-ilan-takip/1.0",
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.5",
}

LIST_URLS = [
    f"{BASE}/duyurular",
    f"{BASE}/",
]

KEYWORDS_HINT = [
    "personel al", "sözleşmeli", "sozlesmeli", "işçi al", "isci al",
    "usta", "teknisyen", "şoför", "sofor", "memur", "makine", "alım ilanı",
]


def _collect_links(html: str) -> list[tuple[str, str, str]]:
    soup = make_soup(html)
    out: list[tuple[str, str, str]] = []
    seen = set()
    for a in soup.select("a[href]"):
        href = a.get("href") or ""
        url = absolute_url(BASE, href)
        if not url.startswith(BASE) or not re.search(r"-duyuru-\d+|/duyurular/", url):
            continue
        title = safe_get_text(a)
        container = a.find_parent(["li", "article", "div", "tr"]) or a
        blob = normalize_text(container.get_text(" ", strip=True))
        hay = (title + " " + blob).lower()
        if not any(k in hay for k in KEYWORDS_HINT):
            continue
        if len(title) < 8:
            continue
        if url in seen:
            continue
        seen.add(url)
        m = re.search(r"(\d{2}\s+[A-Za-zÇĞİÖŞÜçğıöşü]+\s+\d{4})", blob)
        date_txt = m.group(1) if m else ""
        out.append((url, title, date_txt))
    return out


def fetch(config: dict[str, Any], session: requests.Session) -> tuple[list[JobPosting], list[str]]:
    errors: list[str] = []
    cities = config.get("filters", {}).get("cities", [])
    links: list[tuple[str, str, str]] = []
    seen = set()
    any_ok = False

    for url in LIST_URLS:
        try:
            r = request_with_retry(session, "GET", url, retries=3, headers=DEFAULT_HEADERS, timeout=(15, 60))
            if not r.ok:
                errors.append(f"yerelyonetimler.csb.gov.tr HTTP {r.status_code}: {url}")
                continue
            any_ok = True
            for item in _collect_links(r.content.decode("utf-8", errors="ignore")):
                if item[0] not in seen:
                    seen.add(item[0])
                    links.append(item)
        except Exception as e:
            errors.append(f"yerelyonetimler.csb.gov.tr erişim hatası ({url}): {e.__class__.__name__}")

    if not any_ok and not errors:
        errors.append("yerelyonetimler.csb.gov.tr: erişilemedi")

    postings: list[JobPosting] = []
    for url, title, date_txt in links[:100]:
        blob = title
        deadline = ""
        try:
            r = request_with_retry(session, "GET", url, retries=2, headers=DEFAULT_HEADERS, timeout=(15, 60))
            if r.ok:
                soup = make_soup(r.content.decode("utf-8", errors="ignore"))
                main = soup.find("main") or soup.find("article") or soup.body or soup
                blob = normalize_text(main.get_text(" ", strip=True))[:50000]
                m = re.search(r"son\s+başvuru[^\d]{0,40}(\d{2}[./]\d{2}[./]\d{4})", blob, re.I)
                if m:
                    deadline = m.group(1)
                if not deadline:
                    m2 = re.search(r"(\d{2}[./]\d{2}[./]\d{4})", blob)
                    if m2:
                        deadline = m2.group(1)
        except Exception as e:
            errors.append(f"yerelyonetimler detay hatası: {e.__class__.__name__}")
            blob = title

        city = detect_city(blob, cities)
        employment = detect_employment_type(" ".join([title, blob[:3000]]))
        kpss_type, min_score = extract_p94_info(blob)
        scores = extract_p94_scores(blob)
        summary = summarize_requirements(blob, cities, max_bullets=10)
        postings.append(
            JobPosting(
                source="yerelyonetimler.csb.gov.tr",
                title=title[:220],
                organization="Yerel Yönetimler / Belediye",
                city=city,
                employment_type=employment,
                kpss_type=kpss_type or "",
                min_score=min_score,
                deadline=deadline or date_txt,
                url=url,
                description=blob[:60000],
                extra={"p94_scores": scores, "summary": summary},
            )
        )
    return postings, errors
