from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, asdict
from datetime import datetime
from typing import Any, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup


@dataclass
class JobPosting:
    source: str
    title: str
    organization: str
    city: str
    employment_type: str
    kpss_type: str
    min_score: Optional[float]
    deadline: str
    url: str
    description: str = ""
    extra: dict[str, Any] | None = None

    def uid(self) -> str:
        base = "|".join(
            [
                self.source.strip().lower(),
                self.title.strip().lower(),
                self.organization.strip().lower(),
                self.city.strip().lower(),
                self.url.strip().lower(),
                self.deadline.strip().lower(),
            ]
        )
        return hashlib.sha256(base.encode("utf-8")).hexdigest()[:24]

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["id"] = self.uid()
        return d


def normalize_text(value: str) -> str:
    if not value:
        return ""
    value = value.replace("\xa0", " ")
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def fold_tr(value: str) -> str:
    # simple casefold for Turkish matching
    table = str.maketrans({
        "İ": "i",
        "I": "i",
        "ı": "i",
        "Ş": "s",
        "ş": "s",
        "Ğ": "g",
        "ğ": "g",
        "Ü": "u",
        "ü": "u",
        "Ö": "o",
        "ö": "o",
        "Ç": "c",
        "ç": "c",
    })
    return normalize_text(value).translate(table).casefold()


def parse_float_tr(value: str) -> Optional[float]:
    if value is None:
        return None
    m = re.search(r"(\d+[\.,]\d+|\d+)", str(value))
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", "."))
    except ValueError:
        return None


def clean_bbcode(value: str) -> str:
    """Kariyer Kapısı ilanMetni BBCode/HTML karışımını okunabilir metne çevirir."""
    if not value:
        return ""
    t = value.replace("<br>", "\n").replace("<br/>", "\n").replace("<br />", "\n")
    t = re.sub(r"\[\s*br\s*\]", "\n", t, flags=re.I)
    t = re.sub(r"\[/?[a-z0-9=]+[^\]]*\]", " ", t, flags=re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    return normalize_text(t)


def has_p94(text: str) -> bool:
    t = fold_tr(text)
    return bool(re.search(r"p\s*94", t)) or "p94" in t.replace(" ", "")


def extract_p94_scores(text: str) -> list[float]:
    """P94 ile ilişkili taban/asgari puanları çıkarır (tüm pozisyonlar için)."""
    t = fold_tr(text)
    if not has_p94(t):
        return []

    scores: list[float] = []
    # P94 -> sayı veya sayı -> P94, makul puan aralığı ve ondalıklı değerleri önceliklendir
    patterns = [
        r"p\s*94[^\d]{0,80}(\d{2,3}[\.,]\d{1,6}|\d{2,3})\b",
        r"(\d{2,3}[\.,]\d{1,6}|\d{2,3})[^\d]{0,80}p\s*94",
        r"(?:taban|asgari|en az|minimum)[^\d]{0,50}(\d{2,3}[\.,]\d{1,6})\b",
    ]
    for pat in patterns:
        for m in re.finditer(pat, t):
            val = parse_float_tr(m.group(1))
            if val is None or not (40 <= val <= 100):
                continue
            # yıl/yaş/kanun maddesi gibi yanlış eşleşmeleri ele
            if val in {2024, 2025, 2026, 2027, 657, 5393}:
                continue
            if round(val) == val and int(val) < 50 and "." not in m.group(1) and "," not in m.group(1):
                continue
            if val not in scores:
                scores.append(val)
    return sorted(scores)


def extract_p94_info(text: str) -> tuple[Optional[str], Optional[float]]:
    if not has_p94(text):
        return None, None
    scores = extract_p94_scores(text)
    return "P94", (min(scores) if scores else None)


def request_with_retry(session: Any, method: str, url: str, retries: int = 3, **kwargs: Any) -> Any:
    """Yurt dışı IP kısıtları / geçici timeout için tekrar denemeli istek."""
    import time

    kwargs.setdefault("timeout", (15, 45))
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            return session.request(method, url, **kwargs)
        except Exception as e:
            last_exc = e
            if attempt + 1 < retries:
                time.sleep(1.5 * (attempt + 1))
    raise last_exc if last_exc else RuntimeError("İstek başarısız")


def summarize_requirements(text: str, cities: list[str] | None = None, max_bullets: int = 10) -> list[str]:
    """İlan detay metninden özel şart / KPSS / eğitim / kontenjan / başvuru özeti çıkarır."""
    t = clean_bbcode(text)
    if not t:
        return []
    # paragraf/cümle parçalarına böl
    rough = re.split(r"\n+|(?<=[.!?])\s+(?=[A-ZÇĞİÖŞÜ0-9])|•|▪|\u2022", t)
    parts = [normalize_text(p) for p in rough if len(normalize_text(p)) >= 12]

    groups: list[tuple[str, tuple[str, ...]]] = [
        ("KPSS", ("kpss", "p94", "taban puan", "asgari puan", "puan türü", "puanı")),
        ("Eğitim", ("öğrenim", "mezun", "ortaöğretim", "lise", "bölüm", "fakülte", "meslek yüksekokulu", "diploma")),
        ("Şart", ("özel şart", "deneyim", "tecrübe", "yaş", "ehliyet", "sertifika", "belge", "askerlik", "kadın", "erkek", "engelli")),
        ("Kadro", ("kontenjan", "kadro", "pozisyon", "unvan", "alım", "istihdam")),
        ("Başvuru", ("başvuru", "e-devlet", "son başvuru", "ilk defa")),
    ]

    picked: list[str] = []
    for label, kws in groups:
        for p in parts:
            fp = fold_tr(p)
            if any(fold_tr(k) in fp for k in kws):
                # sadece özetlenebilir anlamlı satırlar
                if len(p) > 420:
                    p = p[:417].rsplit(" ", 1)[0] + "..."
                item = f"{label}: {p}"
                if item not in picked:
                    picked.append(item)
                break

    if cities:
        found = [c for c in cities if fold_tr(c) in fold_tr(t)]
        if found:
            loc = "Şehir(ler): " + ", ".join(dict.fromkeys(found))
            if loc not in picked:
                picked.insert(0, loc)

    return picked[:max_bullets]


def contains_any(text: str, keywords: list[str]) -> bool:
    ft = fold_tr(text)
    for kw in keywords:
        if fold_tr(kw) in ft:
            return True
    return False


def detect_city(text: str, cities: list[str]) -> str:
    ft = fold_tr(text)
    for city in cities:
        if fold_tr(city) in ft:
            return city
    return ""


def detect_employment_type(text: str) -> str:
    ft = fold_tr(text)
    if "sozlesmeli" in ft or "sözleşmeli" in text.lower():
        return "Sözleşmeli"
    if "kadrolu" in ft:
        return "Kadrolu"
    if "surekli isci" in ft or "sürekli işçi" in text.lower():
        return "Sürekli İşçi"
    return ""


def make_soup(html: str) -> BeautifulSoup:
    try:
        return BeautifulSoup(html, "lxml")
    except Exception:
        return BeautifulSoup(html, "html.parser")


def absolute_url(base: str, href: str) -> str:
    if not href:
        return ""
    return urljoin(base, href)


def safe_get_text(el: Any) -> str:
    if not el:
        return ""
    return normalize_text(el.get_text(" ", strip=True))


def now_iso() -> str:
    return datetime.utcnow().isoformat(timespec="seconds") + "Z"
