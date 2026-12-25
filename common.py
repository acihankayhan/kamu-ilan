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


def extract_p94_info(text: str) -> tuple[Optional[str], Optional[float]]:
    t = fold_tr(text)
    # Must be P94 specifically
    if "p94" not in t and "p 94" not in t and "kp ss p94" not in t:
        # sometimes written as KPSSP94
        if "kpss" in t and "94" in t and "p94" in t.replace(" ", ""):
            pass
        else:
            # still detect compact P94
            if re.search(r"\bp\s*94\b", t):
                pass
            elif "p94" in t.replace(" ", ""):
                pass
            else:
                return None, None

    # find score near p94
    patterns = [
        r"p\s*94[^\d]{0,40}(\d+[\.,]\d+|\d+)",
        r"(\d+[\.,]\d+|\d+)[^\d]{0,40}p\s*94",
        r"kpss\s*\(?\s*p\s*94\s*\)?[^\d]{0,40}(\d+[\.,]\d+|\d+)",
    ]
    for pat in patterns:
        m = re.search(pat, t)
        if m:
            return "P94", parse_float_tr(m.group(1))

    # p94 mentioned but no explicit min score
    if re.search(r"\bp\s*94\b", t) or "p94" in t.replace(" ", ""):
        return "P94", None
    return None, None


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
