from __future__ import annotations

from typing import Any

import requests

from .common import (
    JobPosting,
    clean_bbcode,
    detect_city,
    detect_employment_type,
    extract_p94_info,
    extract_p94_scores,
    normalize_text,
    request_with_retry,
    summarize_requirements,
)

# Gerçek Kariyer Kapısı API (site JS: /js/Infrastructure...js ve /js/Index/Main...js)
BASE = "https://kariyerkapisi.gov.tr"
API = "https://api.kariyerkapisi.gov.tr/api"
DETAIL_PAGE = BASE + "/IlanDetay?i="

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) kamu-ilan-takip/1.0",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.5",
    "Referer": BASE + "/isealim",
}


def _post(session: requests.Session, path: str, payload: dict[str, Any]) -> Any:
    r = request_with_retry(
        session,
        "POST",
        API + path,
        retries=3,
        json=payload,
        headers=DEFAULT_HEADERS,
        timeout=(15, 60),
    )
    r.raise_for_status()
    if r.status_code == 204:
        return None
    return r.json()


def _extract_list(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        for key in ["searchIlan", "data", "items", "result", "results", "list"]:
            val = data.get(key)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
    return []


def fetch(config: dict[str, Any], session: requests.Session) -> tuple[list[JobPosting], list[str]]:
    errors: list[str] = []
    cities = config.get("filters", {}).get("cities", [])

    payload = {"krM_ID": 0, "searchText": "", "il": "0", "ilanTuru": "0"}
    try:
        data = _post(session, "/ilan/GetIseAlimPage", payload)
    except Exception as e:
        errors.append(f"Kariyer Kapısı API erişim hatası: {e.__class__.__name__}: {e}")
        return [], errors

    items = _extract_list(data)
    if not items:
        try:
            items = _extract_list(_post(session, "/ilan/SearchIlanPublic", payload))
        except Exception:
            pass

    if not items:
        errors.append("Kariyer Kapısı API: aktif ilan listesi boş döndü.")
        return [], errors

    postings: list[JobPosting] = []
    max_detail = 200  # tüm aktif ilanların detayını oku
    for item in items[:max_detail]:
        guid = str(item.get("guid") or "").strip()
        if not guid:
            continue
        title = normalize_text(str(item.get("ilanBaslik") or ""))
        org = normalize_text(str(item.get("kurumAdi") or ""))
        unit = normalize_text(str(item.get("birimAdi") or ""))
        ilan_turu = normalize_text(str(item.get("ilanTuru") or ""))
        deadline = normalize_text(str(item.get("bitTarih") or ""))[:16].replace("T", " ")

        description_parts = [title, org, unit, ilan_turu]
        app_link = ""

        # 1) İlanın tam metni (özel şartlar, KPSS puan türü/taban puanı, eğitim vb.)
        try:
            detail_data = _post(session, "/ilan/GetIlanPreviewPublic", {"ilanGuid": guid})
            if isinstance(detail_data, dict):
                metin = clean_bbcode(str(detail_data.get("ilanMetni") or ""))
                description_parts.append(metin[:50000])
                title = normalize_text(str(detail_data.get("ilanBaslik") or title))
                org = normalize_text(str(detail_data.get("kurumAdi") or org))
                unit = normalize_text(str(detail_data.get("birimAdi") or unit))
                deadline = normalize_text(str(detail_data.get("bitTarih") or deadline))[:16].replace("T", " ")
                ilan_turu = normalize_text(str(detail_data.get("ilanTuru") or ilan_turu))
                app_link = str(detail_data.get("basvuruLinki") or "")
                if detail_data.get("eDevletteGorunsun") == 1 and detail_data.get("eDevletServisURL"):
                    app_link = str(detail_data.get("eDevletServisURL"))
        except Exception as e:
            errors.append(f"Kariyer Kapısı detay hatası ({guid[:8]}): {e.__class__.__name__}")

        # 2) Alt ilanlar (pozisyon, şehir kontenjanı, değerlendirme aşamaları)
        try:
            alt = _post(session, "/altilan/GetAltIlanInfoByIlanIdPublic", {"ilanGuid": guid})
            if isinstance(alt, list):
                for sub in alt[:30]:
                    if not isinstance(sub, dict):
                        continue
                    description_parts.append(clean_bbcode(str(sub.get("ilanBaslik") or "")))
                    for k in sub.get("kontenjanList") or []:
                        if isinstance(k, dict) and k.get("il"):
                            description_parts.append(f"{k.get('il')} kontenjan: {k.get('kontenjan','')}")
                    for d in sub.get("degerlemeAsamaList") or []:
                        if isinstance(d, dict):
                            description_parts.append(str(d.get("asamaAdi") or ""))
        except Exception:
            pass

        blob = "\n".join(description_parts)
        city = detect_city(blob, cities)
        employment = detect_employment_type(" ".join([title, ilan_turu, blob[:2000]])) or ilan_turu
        kpss_type, min_score = extract_p94_info(blob)
        scores = extract_p94_scores(blob)
        summary = summarize_requirements(blob, cities, max_bullets=10)

        url = app_link if app_link.startswith("http") else (DETAIL_PAGE + guid)
        postings.append(
            JobPosting(
                source="kariyerkapisi",
                title=title or "(başlıksız)",
                organization=" - ".join([x for x in [org, unit] if x]),
                city=city,
                employment_type=employment,
                kpss_type=kpss_type or "",
                min_score=min_score,
                deadline=deadline,
                url=url,
                description=blob[:60000],
                extra={
                    "guid": guid,
                    "ilanTuru": ilan_turu,
                    "p94_scores": scores,
                    "summary": summary,
                },
            )
        )
    return postings, errors
