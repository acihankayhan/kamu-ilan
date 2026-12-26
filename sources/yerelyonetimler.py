from __future__ import annotations

import re
from typing import Any

import requests

from .common import (
    JobPosting,
    absolute_url,
    detect_city,
    detect_employment_type,
    extract_attachment_text,
    extract_p94_info,
    extract_p94_scores,
    fold_tr,
    make_soup,
    normalize_text,
    request_with_retry,
    safe_get_text,
    summarize_requirements,
)

BASE = "https://yerelyonetimler.csb.gov.tr"
BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.5",
}
DOC_HEADERS = {
    **BROWSER_HEADERS,
    "Referer": f"{BASE}/",
    "Accept": "*/*",
}

# Site duyurularÄ± /duyurular/1, /2, ... biÃ§iminde sayfalÄ±yor
LIST_URLS = [
    f"{BASE}/duyurular/1",
    f"{BASE}/duyurular/2",
    f"{BASE}/duyurular/3",
    f"{BASE}/",
]

KEYWORDS_HINT = [
    "personel al", "alÄ±m ilanÄ±", "sÃ¶zleÅŸmeli", "sozlesmeli",
    "iÅŸÃ§i al", "isci al", "memur", "itfaiye", "zabÄ±ta",
    "usta", "teknisyen", "ÅŸofÃ¶r", "sofor", "makine",
    "destek personeli", "4/b",
]

MAX_DETAILS = 30


def _collect_links(html: str) -> list[tuple[str, str, str]]:
    soup = make_soup(html)
    out: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for a in soup.select('a[href*="-duyuru-"], a.duyurular-wrapper[href]'):
        href = a.get("href") or ""
        url = absolute_url(BASE, href)
        if not url.startswith(BASE) or not re.search(r"-duyuru-\d+", url):
            continue
        if url in seen:
            continue
        info = a.select_one(".info")
        title = normalize_text(info.get_text(" ", strip=True)) if info else safe_get_text(a)
        title = title.rstrip(".").strip()
        date_el = a.select_one(".date span")
        date_txt = normalize_text(date_el.get_text(" ", strip=True)) if date_el else ""
        hay = fold_tr(title + " " + url)
        if not any(fold_tr(k) in hay for k in KEYWORDS_HINT):
            continue
        if len(title) < 10:
            continue
        seen.add(url)
        out.append((url, title, date_txt))
    return out


def _attachment_texts(session: requests.Session, soup: Any) -> str:
    """Ä°lan metni ekindeki DOCX/PDF dosyalarÄ±nÄ± okur (en fazla 2 dosya)."""
    urls: list[str] = []
    for a in soup.select(".docs-card-outer-wrapper a[href], a.docs-button[href]"):
        href = (a.get("href") or "").strip()
        low = href.lower()
        if low.endswith(".docx") or low.endswith(".pdf"):
            full = absolute_url(BASE, href)
            if full.startswith("https://webdosya.csb.gov.tr/") and full not in urls:
                urls.append(full)
        if len(urls) >= 2:
            break

    parts: list[str] = []
    for url in urls:
        try:
            r = request_with_retry(
                session, "GET", url, retries=2,
                headers=DOC_HEADERS, timeout=(10, 30),
            )
            if r.ok and len(r.content) > 200:
                txt = extract_attachment_text(r.content, url)
                if txt:
                    parts.append(txt[:40000])
        except Exception:
            # Ek okunamazsa ilanÄ±n ana metniyle devam edilir
            continue
    return "\n".join(parts)


def fetch(config: dict[str, Any], session: requests.Session) -> tuple[list[JobPosting], list[str]]:
    errors: list[str] = []
    cities = config.get("filters", {}).get("cities", [])
    links: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    any_ok = False

    for url in LIST_URLS:
        try:
            r = request_with_retry(
                session, "GET", url, retries=2,
                headers=BROWSER_HEADERS, timeout=(10, 30),
            )
            if not r.ok:
                errors.append(f"HTTP {r.status_code}: {url}")
                continue
            any_ok = True
            for item in _collect_links(r.content.decode("utf-8", errors="ignore")):
                if item[0] not in seen:
                    seen.add(item[0])
                    links.append(item)
        except Exception as e:
            errors.append(f"eriÅŸim hatasÄ± ({url}): {e.__class__.__name__}")

    if not any_ok and not errors:
        errors.append("eriÅŸilemedi")

    postings: list[JobPosting] = []
    for url, title, date_txt in links[:MAX_DETAILS]:
        blob = title
        deadline = ""
        try:
            r = request_with_retry(
                session, "GET", url, retries=2,
                headers=BROWSER_HEADERS, timeout=(10, 30),
            )
            if r.ok:
                soup = make_soup(r.content.decode("utf-8", errors="ignore"))
                h1 = soup.select_one(".haber-detay-baslik-wrapper h1")
                if h1:
                    title = safe_get_text(h1) or title
                date_el = soup.select_one(".haber-detay-baslik-wrapper .info span")
                if date_el:
                    date_txt = safe_get_text(date_el) or date_txt
                main = soup.select_one(".haber-detay-desc-wrapper")
                desc = normalize_text(main.get_text("\n", strip=True)) if main else ""
                att = _attachment_texts(session, soup)
                blob = "\n".join(x for x in [title, desc, att] if x)[:60000]
                m = re.search(r"son\s+baÅŸvuru[^\d]{0,40}(\d{2}[./]\d{2}[./]\d{4})", blob, re.I)
                if m:
                    deadline = m.group(1)
        except Exception as e:
            errors.append(f"detay hatasÄ± ({date_txt or '?'}): {e.__class__.__name__}")

        city = detect_city(blob, cities)
        employment = detect_employment_type(" ".join([title, blob[:3000]]))
        kpss_type, min_score = extract_p94_info(blob)
        scores = extract_p94_scores(blob)
        summary = summarize_requirements(blob, cities, max_bullets=10)
        postings.append(
            JobPosting(
                source="yerelyonetimler.csb.gov.tr",
                title=title[:220],
                organization="Yerel YÃ¶netimler / Belediye",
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
