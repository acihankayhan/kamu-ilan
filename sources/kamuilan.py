from __future__ import annotations

from typing import Any
import io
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

BASE = "https://kamuilan.sbb.gov.tr"
LIST_URL = f"{BASE}/"
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) kamu-ilan-takip/1.0",
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.5",
    "Referer": LIST_URL,
}


def _extract_pdf_text(content: bytes) -> str:
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(content))
        parts: list[str] = []
        for page in reader.pages[:12]:
            parts.append(page.extract_text() or "")
        return normalize_text("\n".join(parts))
    except Exception:
        # best-effort fallback: pull readable strings
        try:
            text = content.decode("latin-1", errors="ignore")
            chunks = re.findall(r"\(([^)]{3,})\)", text)
            return normalize_text(" ".join(chunks))
        except Exception:
            return ""


def _parse_listing(html: str) -> list[dict[str, str]]:
    soup = make_soup(html)
    items: list[dict[str, str]] = []
    seen = set()
    for a in soup.select("a[href*='ilanDetay.aspx?kod=']"):
        href = (a.get("href") or "").strip()
        if not href:
            continue
        url = absolute_url(BASE, href)
        if url in seen:
            continue
        seen.add(url)

        org = safe_get_text(a.select_one(".black"))
        title = safe_get_text(a.select_one(".patrol"))
        date_txt = safe_get_text(a.select_one(".h5date"))
        if not title:
            # fallback: whole anchor text
            blob = normalize_text(a.get_text(" ", strip=True))
            title = blob
        if not title:
            continue
        items.append({"url": url, "organization": org, "title": title, "date": date_txt})
    return items


def fetch(config: dict[str, Any], session: requests.Session) -> tuple[list[JobPosting], list[str]]:
    errors: list[str] = []
    cities = config.get("filters", {}).get("cities", [])

    # SBB site requires a real session cookie from homepage before detail PDF.
    s = requests.Session()
    s.headers.update(DEFAULT_HEADERS)
    s.proxies.update(getattr(session, "proxies", {}) or {})

    try:
        home = request_with_retry(s, "GET", LIST_URL, retries=3, headers=DEFAULT_HEADERS, timeout=(15, 60))
        if not home.ok:
            errors.append(f"kamuilan.sbb.gov.tr HTTP {home.status_code}: ana sayfa")
            return [], errors
    except Exception as e:
        errors.append(f"kamuilan.sbb.gov.tr erişim hatası: {e.__class__.__name__}: {e}")
        return [], errors

    items = _parse_listing(home.content.decode("utf-8", errors="ignore"))
    if not items:
        errors.append("kamuilan.sbb.gov.tr: ana sayfada ilan linki bulunamadı.")
        return [], errors

    postings: list[JobPosting] = []
    for item in items[:120]:
        url = item["url"]
        title = item.get("title") or "(başlıksız)"
        org = item.get("organization") or "Kamu kurumu"
        date_txt = item.get("date") or ""
        blob = " ".join([org, title, date_txt])
        detail_text = ""

        try:
            r = request_with_retry(
                s,
                "GET",
                url,
                retries=2,
                headers={**DEFAULT_HEADERS, "Referer": LIST_URL},
                timeout=(15, 60),
            )
            content_type = (r.headers.get("Content-Type") or "").lower()
            body = r.content or b""
            if r.ok and body:
                if "pdf" in content_type or body[:4] == b"%PDF":
                    detail_text = _extract_pdf_text(body)
                else:
                    soup = make_soup(body.decode("utf-8", errors="ignore"))
                    detail_text = normalize_text((soup.body or soup).get_text(" ", strip=True))
                if detail_text:
                    blob = blob + "\n" + detail_text
        except Exception as e:
            errors.append(f"kamuilan.sbb.gov.tr detay hatası: {e.__class__.__name__}")

        city = detect_city(blob, cities)
        employment = detect_employment_type(blob)
        kpss_type, min_score = extract_p94_info(blob)
        scores = extract_p94_scores(blob)
        summary = summarize_requirements(blob, cities, max_bullets=10)

        deadline = ""
        m = re.search(r"son\s+başvuru[^\d]{0,40}(\d{2}[./]\d{2}[./]\d{4})", blob, re.I)
        if m:
            deadline = m.group(1)
        if not deadline:
            m2 = re.search(r"(\d{2}[./]\d{2}[./]\d{4})", date_txt)
            deadline = m2.group(1) if m2 else ""

        postings.append(
            JobPosting(
                source="kamuilan.sbb.gov.tr",
                title=title[:220],
                organization=org,
                city=city,
                employment_type=employment,
                kpss_type=kpss_type or "",
                min_score=min_score,
                deadline=deadline or date_txt,
                url=url,
                description=blob[:60000],
                extra={"p94_scores": scores, "summary": summary, "detail_read": bool(detail_text)},
            )
        )

    return postings, errors
