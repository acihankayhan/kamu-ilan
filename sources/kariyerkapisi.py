from __future__ import annotations

from typing import Any

import requests

from .common import JobPosting, detect_city, detect_employment_type, extract_p94_info, normalize_text

# Kariyer Kapısı is a SPA; the UI is backed by API endpoints.
# We try a small set of known/public endpoint patterns. If none respond, we return a clear source error.
# This module is designed to be easy to adjust if endpoint paths change.

BASE = "https://kariyerkapisi.cbiko.gov.tr"
CANDIDATE_ENDPOINTS = [
    f"{BASE}/api/ilan/search",
    f"{BASE}/api/JobPosting/Search",
    f"{BASE}/api/v1/ilan/search",
    f"{BASE}/ilanlar",  # sometimes SSR/alt route
]

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) kamu-ilan-takip/1.0",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.5",
}


def _post_json(session: requests.Session, url: str, payload: dict[str, Any]) -> Any:
    r = session.post(url, json=payload, headers=DEFAULT_HEADERS, timeout=30)
    r.raise_for_status()
    ctype = (r.headers.get("content-type") or "").lower()
    if "json" in ctype:
        return r.json()
    # some endpoints return JSON with wrong content-type
    try:
        return r.json()
    except Exception:
        return None


def _extract_items(data: Any) -> list[dict[str, Any]]:
    if data is None:
        return []
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        for key in ["data", "items", "result", "results", "records", "list", "ilanlar", "jobPostings"]:
            val = data.get(key)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
            if isinstance(val, dict):
                for k2 in ["items", "data", "results", "list"]:
                    v2 = val.get(k2)
                    if isinstance(v2, list):
                        return [x for x in v2 if isinstance(x, dict)]
    return []


def _to_posting(item: dict[str, Any], cities: list[str]) -> JobPosting | None:
    # try common field names; keep robust
    title = normalize_text(str(item.get("ilanBasligi") or item.get("title") or item.get("ad") or item.get("baslik") or ""))
    org = normalize_text(str(item.get("kurumAdi") or item.get("kurum") or item.get("organizationName") or item.get("company") or ""))
    city = normalize_text(str(item.get("il") or item.get("sehir") or item.get("city") or item.get("province") or ""))
    if not city:
        city = detect_city(" ".join([title, org, str(item.get("aciklama") or "")]), cities)
    employment = normalize_text(str(item.get("istihdamTuru") or item.get("calismaTuru") or item.get("employmentType") or ""))
    if not employment:
        employment = detect_employment_type(" ".join([title, str(item.get("aciklama") or "")]))
    url = str(item.get("ilanUrl") or item.get("url") or item.get("detailUrl") or "")
    if url and url.startswith("/"):
        url = BASE + url
    elif url and not url.startswith("http"):
        url = BASE + "/" + url.lstrip("/")
    if not url:
        # best-effort detail link when id exists
        ilan_id = item.get("id") or item.get("ilanId")
        if ilan_id:
            url = f"{BASE}/ilan/{ilan_id}"

    desc = normalize_text(str(item.get("aciklama") or item.get("description") or item.get("ozet") or ""))
    blob = " ".join([title, org, city, employment, desc, str(item)])
    kpss_type, min_score = extract_p94_info(blob)
    # also check explicit fields
    if not kpss_type:
        explicit = str(item.get("kpssTuru") or item.get("kpssType") or "")
        k2, s2 = extract_p94_info(explicit)
        if k2:
            kpss_type, min_score = k2, s2 if s2 is not None else min_score
    if min_score is None:
        for k in ["minPuan", "asgariPuan", "kpssPuan", "minimumScore", "puan"]:
            if item.get(k) is not None:
                try:
                    min_score = float(str(item.get(k)).replace(",", "."))
                    if "p94" in str(item.get("kpssTuru") or item.get("kpssType") or "").lower():
                        kpss_type = "P94"
                    break
                except Exception:
                    pass

    deadline = normalize_text(str(item.get("basvuruBitisTarihi") or item.get("sonBasvuruTarihi") or item.get("deadline") or item.get("endDate") or ""))
    if not title and not org:
        return None
    return JobPosting(
        source="kariyerkapisi",
        title=title or "(başlıksız ilan)",
        organization=org,
        city=city,
        employment_type=employment,
        kpss_type=kpss_type or "",
        min_score=min_score,
        deadline=deadline,
        url=url or BASE,
        description=desc,
        extra={"raw_id": item.get("id") or item.get("ilanId")},
    )


def fetch(config: dict[str, Any], session: requests.Session) -> tuple[list[JobPosting], list[str]]:
    errors: list[str] = []
    cities = config.get("filters", {}).get("cities", [])

    # payload guesses; harmless if ignored
    payloads = [
        {"page": 1, "pageSize": 200},
        {"Page": 1, "PageSize": 200},
        {"paging": {"pageNumber": 1, "pageSize": 200}},
        {"arananKelime": "", "sehir": "", "pageIndex": 1, "pageSize": 200},
    ]

    for endpoint in CANDIDATE_ENDPOINTS:
        for payload in payloads:
            try:
                data = _post_json(session, endpoint, payload)
            except Exception as e:
                continue
            items = _extract_items(data)
            if not items:
                # also try GET
                try:
                    r = session.get(endpoint, headers=DEFAULT_HEADERS, timeout=30)
                    if r.ok:
                        try:
                            data2 = r.json()
                            items = _extract_items(data2)
                        except Exception:
                            items = []
                except Exception:
                    pass
            if items:
                postings: list[JobPosting] = []
                for it in items:
                    p = _to_posting(it, cities)
                    if p:
                        postings.append(p)
                if postings:
                    return postings, errors

    # Fallback: try to fetch homepage and report that structured parsing failed.
    try:
        r = session.get(BASE, headers=DEFAULT_HEADERS, timeout=30)
        if r.ok:
            errors.append("Kariyer Kapısı: sayfa erişildi ancak ilan listesi API uç noktası otomatik bulunamadı (site SPA). Kaynak adaptörü güncellenmeli.")
        else:
            errors.append(f"Kariyer Kapısı: HTTP {r.status_code}")
    except Exception as e:
        errors.append(f"Kariyer Kapısı erişim hatası: {e.__class__.__name__}")
    return [], errors
