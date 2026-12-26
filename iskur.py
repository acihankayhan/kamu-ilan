from __future__ import annotations

from typing import Any
import re

import requests

from .common import JobPosting, absolute_url, detect_city, detect_employment_type, extract_p94_info, make_soup, normalize_text, request_with_retry, safe_get_text

# ISKUR's classic page is ASP.NET and may require viewstate for real search.
# We do a best-effort fetch of the public listing page and extract visible postings/links.
# If blocked/empty, we report clearly so the adapter can be hardened later.

BASE = "https://esube.iskur.gov.tr"
LIST_URL = f"{BASE}/Istihdam/AcikIsIlanAra.aspx"
ALT_URLS = [
    "https://www.iskur.gov.tr/",
    "https://esube.iskur.gov.tr/",
]
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) kamu-ilan-takip/1.0",
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.5",
}


def _parse(html: str, cities: list[str]) -> list[JobPosting]:
    soup = make_soup(html)
    posts: list[JobPosting] = []
    seen = set()

    # rows/cards
    candidates = soup.select("tr, .ilan, .list-group-item, article, div")
    for el in candidates:
        text = normalize_text(el.get_text(" ", strip=True))
        if len(text) < 30:
            continue
        # must look like a posting
        if not any(k in text.lower() for k in ["ilan", "personel", "işçi", "isci", "teknisyen", "şoför", "sofor", "memur"]):
            continue
        # find link
        a = el.find("a", href=True)
        url = absolute_url(BASE, a.get("href")) if a else LIST_URL
        if url in seen:
            continue
        title = safe_get_text(a) if a else ""
        if len(title) < 5:
            # derive title from text
            title = text[:140]
        if len(title) < 5:
            continue
        seen.add(url)
        city = detect_city(text, cities)
        employment = detect_employment_type(text)
        kpss_type, min_score = extract_p94_info(text)
        m = re.search(r"(\d{2}[./]\d{2}[./]\d{4})", text)
        deadline = m.group(1) if m else ""
        posts.append(
            JobPosting(
                source="iskur.gov.tr",
                title=title[:200],
                organization="İŞKUR / İşveren",
                city=city,
                employment_type=employment,
                kpss_type=kpss_type or "",
                min_score=min_score,
                deadline=deadline,
                url=url,
                description=text[:500],
            )
        )
        if len(posts) >= 200:
            break
    return posts


def fetch(config: dict[str, Any], session: requests.Session) -> tuple[list[JobPosting], list[str]]:
    errors: list[str] = []
    cities = config.get("filters", {}).get("cities", [])
    try:
        r = request_with_retry(session, "GET", LIST_URL, retries=2, headers=DEFAULT_HEADERS, timeout=(10, 30))
        if r.ok:
            posts = _parse(r.text, cities)
            # The page often needs interactive search; return what we can.
            if not posts:
                errors.append("İŞKUR: ilan sayfası erişildi ama statik ayrıştırmada ilan bulunamadı (sayfa dinamik/ASP.NET). Adaptör iyileştirme gerekebilir.")
            return posts, errors
        else:
            errors.append(f"İŞKUR HTTP {r.status_code}: {LIST_URL}")
    except Exception as e:
        errors.append(f"İŞKUR erişim hatası: {e.__class__.__name__}")
    # try alternates
    for url in ALT_URLS:
        try:
            r = request_with_retry(session, "GET", url, retries=2, headers=DEFAULT_HEADERS, timeout=(10, 30))
            if r.ok:
                errors.append("İŞKUR: ana sayfa erişildi, ancak açık iş ilanı listesi bu çalıştırmada ayrıştırılamadı.")
                return [], errors
        except Exception:
            pass
    return [], errors
