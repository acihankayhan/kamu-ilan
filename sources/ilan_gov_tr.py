from __future__ import annotations

from typing import Any
import re
# ILAN_GOV_TR_V20261229_API_V2_ASCII_OK
from __future__ import annotations

import re
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any

import requests
from bs4 import BeautifulSoup, NavigableString, Tag

from .common import (
    JobPosting,
    detect_city,
    detect_employment_type,
    extract_p94_info,
    extract_p94_scores,
    fold_tr,
    normalize_text,
    request_with_retry,
    summarize_requirements,
)

BASE = "https://www.ilan.gov.tr"
LIST_API = f"{BASE}/api/api/services/app/Ad/AdsByFilter"
DETAIL_API = f"{BASE}/api/api/services/app/AdDetail/GetAdDetail"
WARM_URLS = [
    f"{BASE}/api/AbpUserConfiguration/GetAll",
    f"{BASE}/ilan/tum-ilanlar/personel-alimi?ats=5",
]
# "ats": 5 = PERSONEL ALIMI, "txv": 8 = Kamu-Akademik Personel (sitede aktif personel kategorileri bunlar)
FILTER_KEYS = [{"ats": [5]}, {"txv": [8]}]
PAGE_SIZE = 20
MAX_SKIP = 400

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

BLOCK_TAGS = {
    "p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6",
    "table", "section", "article", "ul", "ol", "header", "footer",
}

MONTHS = {
    "ocak": 1, "subat": 2, "mart": 3, "nisan": 4, "mayis": 5,
    "haziran": 6, "temmuz": 7, "agustos": 8, "eylul": 9,
    "ekim": 10, "kasim": 11, "aralik": 12,
}
NUM_DATE_RE = r"(\d{1,2})\s*[./]\s*(\d{1,2})\s*[./]\s*(\d{4})"
MON_DATE_RE = (
    r"(\d{1,2})\s+"
    r"(ocak|subat|mart|nisan|mayis|haziran|temmuz|agustos|eylul|ekim|kasim|aralik)"
    r"\s+(\d{4})"
)


def _today_tr() -> date:
    return datetime.now(timezone(timedelta(hours=3))).date()


def html_to_text(html: str) -> str:
    """HTML icindeki tablo satirlarini '|' ile, bloklari satir sonuyla koruyarak duz metne cevirir."""
    if not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")

    def render(node: Any) -> str:
        if isinstance(node, NavigableString):
            return str(node)
        if not isinstance(node, Tag):
            return ""
        name = (node.name or "").lower()
        if name == "br":
            return "\n"
        if name in ("script", "style"):
            return ""
        if name == "tr":
            cells: list[str] = []
            for td in node.find_all(["td", "th"], recursive=False):
                t = re.sub(r"\s+", " ", render(td)).strip()
                if t:
                    cells.append(t)
            return "\n" + " | ".join(cells) + "\n"
        inner = "".join(render(ch) for ch in node.children)
        if name in BLOCK_TAGS:
            return "\n" + inner + "\n"
        return inner

    lines = [normalize_text(x) for x in render(soup).split("\n")]
    return "\n".join(ln for ln in lines if ln)


def _find_dates(low: str) -> list[tuple[int, datetime, str]]:
    """fold_tr uygulanmis metindeki tarihleri (ve varsa saatlerini) sirayla bulur."""
    res: list[tuple[int, datetime, str]] = []
    for m in re.finditer(NUM_DATE_RE, low):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            dt = datetime(y, mo, d)
        except ValueError:
            continue
        tail = low[m.end():m.end() + 35]
        tm = re.search(r"(\d{1,2})[:.](\d{2})(?!\d)", tail)
        tm_str = ""
        if tm:
            before = tail[:tm.start()]
            hh, mm = int(tm.group(1)), int(tm.group(2))
            if hh <= 23 and mm <= 59 and not re.search(r"\d{1,2}/$", before):
                tm_str = f" {hh:02d}:{mm:02d}"
        res.append((m.start(), dt, tm_str))
    for m in re.finditer(MON_DATE_RE, low):
        d, mon, y = int(m.group(1)), m.group(2), int(m.group(3))
        if mon in MONTHS:
            try:
                dt = datetime(y, MONTHS[mon], d)
            except ValueError:
                continue
            tail = low[m.end():m.end() + 40]
            tm = re.search(r"(\d{1,2})[:.](\d{2})", tail)
            tm_str = ""
            if tm and int(tm.group(1)) <= 23 and int(tm.group(2)) <= 59:
                tm_str = f" {int(tm.group(1)):02d}:{int(tm.group(2)):02d}"
            res.append((m.start(), dt, tm_str))
    res.sort(key=lambda x: x[0])
    seen: set[int] = set()
    out: list[tuple[int, datetime, str]] = []
    for item in res:
        if item[0] not in seen:
            seen.add(item[0])
            out.append(item)
    return out


def _is_bad_date_line(low: str) -> bool:
    bad = [
        "itibariyl", "dogumlu", "dogmus", "doganlar", "sonuc", "aciklan",
        "sinav tarihi", "sozlu sinav", "uygulamali sinav", "yazili sinav", "sinav yapil",
        "gecerlilik", "belgesinin son", "teblig", "degerlendirme tarihi", "on degerlendirme",
        "itiraz",
    ]
    return any(b in low for b in bad)


def _parse_tr_date(s: str) -> datetime | None:
    if not s:
        return None
    m = re.search(r"\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b", s)
    if m:
        try:
            return datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
    return None


def extract_deadline(text: str, pub_iso: str = "", rg_date: str = "") -> str:
    """Son basvuru tarihini 'YYYY-MM-DD' veya 'YYYY-MM-DD HH:MM' olarak dondurur."""
    lines = text.splitlines()
    folded = [fold_tr(ln) for ln in lines]
    candidates: list[tuple[int, datetime, str]] = []

    for i, (ln, low) in enumerate(zip(lines, folded)):
        if not low:
            continue
        ds = _find_dates(low)
        if ds and len(ln) <= 600 and not _is_bad_date_line(low):
            pri = 0
            if re.search(r"(?:son\s+basvuru|basvuru\s+(?:bitis|son)|ilan\s+bitis|ilana\s+son\s+basvuru)\s+tarih", low) or "son muracaat" in low:
                pri = 100
            elif ("basvur" in low or "muracaat" in low) and re.search(r"sona\s+er|son\s+gun|kadardir|kadar\b", low):
                pri = 95
            elif re.search(r"basvuru\s+tarih(?:leri|i)|basvurular.{0,50}tarihleri\s+arasi|basvuru\s+suresi|basvuru\s+baslangic", low) or ("tarihler" in low and "basvur" in low):
                pri = 75
            elif ("basvur" in low or "muracaat" in low) and len(ln) < 350 and "sinav" not in low and "belge" not in low:
                pri = 45
            if pri:
                dt, tm_s = ds[-1][1], ds[-1][2]
                if not tm_s and i + 1 < len(folded) and len(folded[i + 1]) < 250:
                    nxt = folded[i + 1]
                    if "sona er" in nxt:
                        tm = re.search(r"saat\s*(\d{1,2})[:.](\d{2})", nxt)
                        if tm and int(tm.group(1)) <= 23 and int(tm.group(2)) <= 59:
                            tm_s = f" {int(tm.group(1)):02d}:{tm.group(2)}"
                if tm_s:
                    pri += 3
                candidates.append((pri, dt, tm_s))

    # Etiket tek satirda, tarih alt satirda oldugunda (tablo hucreleri)
    for i, low in enumerate(folded[:-1]):
        if len(low) < 95 and re.search(r"(?:son\s+basvuru|basvuru\s+bitis|ilan\s+bitis|son\s+muracaat)[^0-9]{0,15}$", low):
            for j in range(i + 1, min(i + 4, len(folded))):
                ds = _find_dates(folded[j])
                if ds:
                    candidates.append((96, ds[-1][1], ds[-1][2]))
                    break

    # "yayim tarihinden itibaren N gun" seklindeki goreli sureler (yayim gunu 1. gundur)
    pub_dt = _parse_tr_date(rg_date)
    if not pub_dt and pub_iso:
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?", pub_iso)
        if m:
            try:
                hh = int(m.group(4) or 0)
                mm = int(m.group(5) or 0)
                dt_utc = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), hh, mm)
                pub_dt = (dt_utc + timedelta(hours=3)).replace(hour=0, minute=0, second=0)
            except ValueError:
                pub_dt = None
    if pub_dt:
        full_low = fold_tr(text)
        rel = re.search(r"(?:yayim|yayin)[^.\n]{0,40}itibaren\s+(\d{1,3})(?:\s*\([^)]*\))?\s*gun", full_low)
        if rel:
            days = int(rel.group(1))
            dt = pub_dt + timedelta(days=max(0, days - 1))
            pri = 60 if not any(c[0] >= 75 for c in candidates) else 10
            candidates.append((pri, dt, ""))

    if not candidates:
        return ""
    candidates.sort(key=lambda x: (-x[0], x[1]))
    dt, tm_s = candidates[0][1], candidates[0][2]
    if not tm_s:
        # Tabloda saat yazmiyorsa, ayni tarih icin "sona erecektir" denilen saati bul
        for low in folded:
            if "sona er" not in low or len(low) > 600:
                continue
            for pos, d2, t2 in _find_dates(low):
                if d2.date() == dt.date() and t2:
                    tm_s = t2
                    break
            if tm_s:
                break
    return dt.strftime("%Y-%m-%d") + tm_s


def _deadline_date_str(deadline: str) -> str:
    m = re.match(r"(\d{4}-\d{2}-\d{2})", deadline or "")
    return m.group(1) if m else ""


def _map_city(raw: str, cities: list[str]) -> str:
    fr = fold_tr(raw)
    if not fr:
        return ""
    for c in cities:
        if fold_tr(c) == fr:
            return c
    if fr.startswith("afyon"):
        for c in cities:
            if fold_tr(c) == "afyon":
                return c
    return ""


def _cities_in_cell(cell: str, cities: list[str]) -> list[str]:
    fc = fold_tr(cell)
    if not fc or len(cell) > 45:
        return []
    found: list[str] = []
    for c in cities:
        pat = fold_tr(c)
        alts = [pat, "afyonkarahisar"] if pat == "afyon" else [pat]
        for a in alts:
            if re.search(r"(?<![a-z])" + re.escape(a) + r"(?![a-z])", fc):
                found.append(c)
                break
    return found


def _pick_city(txt: str, raw_city: str, cities: list[str]) -> str:
    """Once P94 pozisyon satirlarindaki gorev ilini, yoksa ilan verenin ilini secer."""
    mapped_raw = _map_city(raw_city, cities)
    p94_cities: list[str] = []
    for ln in txt.splitlines():
        if "|" not in ln or "p94" not in fold_tr(ln):
            continue
        for cell in ln.split("|"):
            for c in _cities_in_cell(cell.strip(), cities):
                if c not in p94_cities:
                    p94_cities.append(c)
    if p94_cities:
        if mapped_raw and mapped_raw in p94_cities:
            return mapped_raw
        return p94_cities[0]
    return mapped_raw


def _clean_url(raw_path: str, ad_id: str) -> str:
    p = (raw_path or "").replace("\xa0", " ").strip()
    if not p:
        return f"{BASE}/ilan/{ad_id}"
    p = p.split("?")[0].split("#")[0]
    p = re.sub(r"\s+", "-", p)
    p = re.sub(r"-{2,}", "-", p)
    if p.startswith("http://") or p.startswith("https://"):
        return p
    if not p.startswith("/"):
        p = "/" + p
    return BASE + p


def _rg_date_from_filters(detail: dict[str, Any]) -> str:
    for f in detail.get("adTypeFilters") or []:
        if not isinstance(f, dict):
            continue
        key = fold_tr(f.get("key") or "")
        if "yay" in key and "tarih" in key:
            return normalize_text(str(f.get("value") or ""))
    return ""


def _new_session(session: requests.Session) -> requests.Session:
    s = requests.Session()
    if session is not None:
        if getattr(session, "proxies", None):
            s.proxies.update(session.proxies)
        s.verify = getattr(session, "verify", True)
    s.headers.update({
        "User-Agent": BROWSER_UA,
        "Accept": "text/plain, */*;q=0.8",
        "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.5",
        "Origin": BASE,
        "Referer": f"{BASE}/ilan/tum-ilanlar/personel-alimi?ats=5",
        "X-Request-Origin": "IGT-UI",
        "X-Requested-With": "XMLHttpRequest",
        "Content-Type": "application/json-patch+json",
    })
    return s


def _warm_up(s: requests.Session) -> None:
    for u in WARM_URLS:
        try:
            s.get(u, timeout=(10, 25))
        except Exception:
            pass


def _fetch_list(s: requests.Session, errors: list[str]) -> dict[str, dict[str, Any]]:
    ads: dict[str, dict[str, Any]] = {}
    any_ok = False
    last_status = 0
    for keys in FILTER_KEYS:
        skip = 0
        while skip < MAX_SKIP:
            body = {"keys": keys, "skipCount": skip, "maxResultCount": PAGE_SIZE}
            r = None
            for attempt in range(2):
                try:
                    r = request_with_retry(
                        s, "POST", LIST_API, retries=1, json=body,
                        headers={"Content-Type": "application/json-patch+json"},
                        timeout=(10, 30),
                    )
                except Exception:
                    r = None
                if r is not None and r.status_code == 200:
                    break
                last_status = r.status_code if r is not None else 0
                if r is not None and r.status_code == 403:
                    _warm_up(s)
                time.sleep(1.0)
            if r is None or r.status_code != 200:
                break
            try:
                payload = r.json()
            except Exception:
                break
            if payload.get("success") is False:
                break
            result = payload.get("result") or {}
            items = result.get("ads") or []
            num_found = result.get("numFound") or 0
            any_ok = True
            for a in items:
                if isinstance(a, dict) and a.get("id"):
                    ads[str(a["id"])] = a
            skip += PAGE_SIZE
            if not items or skip >= num_found:
                break
            time.sleep(0.05)
    if not any_ok and not ads:
        errors.append(f"ilan listesi alinamadi (HTTP {last_status}).")
    return ads


def _fetch_detail(s: requests.Session, ad_id: str) -> dict[str, Any] | None:
    try:
        r = request_with_retry(
            s, "GET", DETAIL_API, retries=1, params={"id": ad_id},
            timeout=(10, 25),
        )
        if r.status_code != 200:
            return None
        j = r.json()
        return j.get("result") if isinstance(j, dict) else None
    except Exception:
        return None


def fetch(config: dict[str, Any], session: requests.Session) -> tuple[list[JobPosting], list[str]]:
    errors: list[str] = []
    cities = config.get("filters", {}).get("cities", [])
    postings: list[JobPosting] = []

    s = _new_session(session)
    _warm_up(s)
    ads = _fetch_list(s, errors)
    if not ads:
        return postings, errors

    today_tr = _today_tr()
    detail_fail = 0

    for ad_id, a in ads.items():
        list_title = normalize_text(str(a.get("title") or ""))
        if "iptal" in fold_tr(list_title):
            continue

        d = _fetch_detail(s, ad_id)
        if not d:
            detail_fail += 1
            continue

        title = normalize_text(str(d.get("title") or list_title))
        if "iptal" in fold_tr(title):
            continue

        txt = html_to_text(d.get("content") or "")
        if "iptal edilmistir" in fold_tr("\n".join(txt.splitlines()[:6])):
            continue

        deadline = extract_deadline(txt, d.get("publishStartDate") or a.get("publishStartDate") or "", _rg_date_from_filters(d))
        dl_date = _deadline_date_str(deadline)
        if dl_date:
            try:
                if date.fromisoformat(dl_date) < today_tr:
                    continue  # son basvuru tarihi gecmis ilanlari bildirme
            except ValueError:
                pass

        org = normalize_text(str(d.get("advertiserName") or a.get("advertiserName") or ""))
        raw_city = normalize_text(str(d.get("addressCityName") or a.get("addressCityName") or ""))
        city = _pick_city(txt, raw_city, cities)
        if not city:
            city = detect_city(f"{title}\n{org}\n{txt[:3000]}", cities)

        url_path = str(d.get("urlStr") or a.get("urlStr") or f"/ilan/{ad_id}")
        url = _clean_url(url_path, ad_id)

        blob = "\n".join(x for x in (title, org, raw_city, txt) if x)
        kpss_type, min_score = extract_p94_info(blob)
        employment = detect_employment_type(" ".join([title, txt[:3000]]))
        summary = summarize_requirements(blob, cities, max_bullets=10)

        postings.append(
            JobPosting(
                source="ilan.gov.tr",
                title=title or "(basliksiz)",
                organization=org,
                city=city,
                employment_type=employment,
                kpss_type=kpss_type or "",
                min_score=min_score,
                deadline=deadline,
                url=url,
                description=blob[:60000],
                extra={
                    "ad_no": d.get("adNo") or a.get("adNo"),
                    "publish_date": d.get("publishStartDate") or a.get("publishStartDate"),
                    "p94_scores": extract_p94_scores(blob),
                    "summary": summary,
                },
            )
        )
        time.sleep(0.03)

    if detail_fail > 0 and detail_fail >= max(10, len(ads) // 3) and not postings:
        errors.append(f"detay sayfalari alinamadi ({detail_fail} hata).")
    return postings, errors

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

BASE = "https://www.ilan.gov.tr"
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) kamu-ilan-takip/1.0",
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.5",
}

# Search URLs to try. ilan.gov.tr is a SPA (Angular) and mostly renders client-side.
# Keep best-effort static parsing, but do not treat this source as fully reliable.
SEARCH_URLS = [
    "https://www.ilan.gov.tr/ilan/kategori/9/kamu-isci-alim-ilanlari",
    "https://www.ilan.gov.tr/ilan/kategori/12/kamu-personel-alim-ilanlari",
    "https://www.ilan.gov.tr/ilan/kategori/8/kamu-akademik-personel",
    "https://www.ilan.gov.tr/ilan/arama?aranan=personel",
    "https://www.ilan.gov.tr/ilan/arama?aranan=sozlesmeli+personel",
    "https://www.ilan.gov.tr/ilan/arama?aranan=teknisyen",
]


def _parse_cards(html: str, cities: list[str]) -> list[JobPosting]:
    soup = make_soup(html)
    postings: list[JobPosting] = []
    seen = set()

    # Generic: anchors that look like ilan detail links
    for a in soup.select("a[href]"):
        href = a.get("href") or ""
        if "/ilan/" not in href:
            continue
        url = absolute_url(BASE, href)
        if not url or url in seen:
            continue
        title = safe_get_text(a)
        if len(title) < 8:
            # maybe parent card holds title
            parent = a.find_parent(["article", "li", "div"])
            title = safe_get_text(parent)[:200] if parent else title
        if len(title) < 8:
            continue
        # skip obvious category links
        if "/ilan/kategori/" in url:
            continue
        seen.add(url)

        container = a.find_parent(["article", "li", "div"]) or a
        blob = normalize_text(container.get_text(" ", strip=True))
        city = detect_city(blob, cities)
        employment = detect_employment_type(blob)
        kpss_type, min_score = extract_p94_info(blob)
        # org/deadline heuristics
        org = ""
        deadline = ""
        # try to find date-like token
        m = re.search(r"(\d{2}[./]\d{2}[./]\d{4})", blob)
        if m:
            deadline = m.group(1)
        postings.append(
            JobPosting(
                source="ilan.gov.tr",
                title=title[:200],
                organization=org,
                city=city,
                employment_type=employment,
                kpss_type=kpss_type or "",
                min_score=min_score,
                deadline=deadline,
                url=url,
                description=blob[:500],
            )
        )
    return postings


def fetch(config: dict[str, Any], session: requests.Session) -> tuple[list[JobPosting], list[str]]:
    errors: list[str] = []
    cities = config.get("filters", {}).get("cities", [])
    all_posts: list[JobPosting] = []
    seen = set()
    any_ok = False

    cfg_urls: list[str] = []
    for src in config.get("sources", []):
        if isinstance(src, dict) and src.get("name") == "ilan.gov.tr" and src.get("enabled", True):
            if src.get("url"):
                cfg_urls.append(str(src["url"]))
            for u in src.get("extra_urls") or []:
                cfg_urls.append(str(u))
    urls = cfg_urls + [u for u in SEARCH_URLS if u not in cfg_urls]

    for url in urls:
        try:
            r = request_with_retry(session, "GET", url, retries=2, headers=DEFAULT_HEADERS, timeout=(10, 30))
            if not r.ok:
                errors.append(f"ilan.gov.tr HTTP {r.status_code}: {url}")
                continue
            any_ok = True
            posts = _parse_cards(r.text, cities)
            for p in posts:
                if p.url not in seen:
                    seen.add(p.url)
                    all_posts.append(p)
        except Exception as e:
            errors.append(f"ilan.gov.tr erişim hatası ({url}): {e.__class__.__name__}")

    if not any_ok and not all_posts and not errors:
        errors.append("ilan.gov.tr: erişilemedi")
    if not all_posts:
        errors.append("ilan.gov.tr: içerik JavaScript ile yükleniyor; statik taramada ilan ayrıştırılamadı (SPA).")
    return all_posts, errors
