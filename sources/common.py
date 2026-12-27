from __future__ import annotations

import hashlib
import io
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


def tr_lower(value: str) -> str:
    """Türkçe harflere duyarlı küçük harfe çevirme (I -> ı, İ -> i)."""
    return (value or "").replace("I", "ı").replace("İ", "i").lower()


def tr_title(value: str) -> str:
    """Türkçe başlık biçimi (BÜYÜK HARF -> Başlık Hâli)."""
    words = normalize_text(value).split()
    out: list[str] = []
    for w in words:
        low = tr_lower(w)
        if not low:
            continue
        out.append(low[0].upper() + low[1:])
    return " ".join(out)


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
    """Yalnızca P94 ile aynı satırda/table satırında geçen taban/asgari puanları çıkarır.

    Diğer KPSS puan türlerine (P3, P93 vb.) ait puanları P94 sanıp dışlamamak için
    eşleşme P94 etiketine bağlı tutulur.
    """
    t = fold_tr(text or "")
    if not has_p94(t):
        return []
    lines = [ln for ln in t.splitlines() if ln.strip()]
    if len(lines) <= 1:
        # tek satıra sıkıştırılmış metin: P94'ten sonraki ilk makul puana bak
        lines = re.split(r"(?<=p94)|(?=p94)", t)

    scores: list[float] = []
    num = r"(\d{2,3}[\.,]\d{1,6}|\d{2,3})"
    patterns = [
        re.compile(r"p\s*94[^\d]{0,60}" + num + r"\b"),
        re.compile(num + r"[^\d]{0,40}p\s*94"),
        re.compile(r"p\s*94[^\n|]{0,80}?(?:taban|asgari|puan)[^\d|]{0,25}" + num + r"\b"),
    ]
    for idx, line in enumerate(lines):
        if not re.search(r"p\s*94", line):
            continue
        # Aynı satır yeterli değilse hemen sonraki 1-2 satıra bak (PDF tablo kırılımı)
        window = [line]
        if len(line) < 35 and idx + 1 < len(lines):
            window.append(line + " " + lines[idx + 1])
            if idx + 2 < len(lines):
                window.append(line + " " + lines[idx + 1] + " " + lines[idx + 2])
        for seg in window:
            for pat in patterns:
                for m in pat.finditer(seg):
                    raw = m.group(1)
                    val = parse_float_tr(raw)
                    if val is None or not (40 <= val <= 100):
                        continue
                    # yıl/kanun maddesi/yaş gibi yanlış eşleşmeleri ele
                    if any(tok in seg[max(0, m.start() - 12):m.start()] for tok in ("yıl", "kanun", "madde", "tarih")):
                        continue
                    if round(val) == val and int(val) < 50 and "." not in raw and "," not in raw:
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


def extract_docx_text(content: bytes) -> str:
    """DOCX paragraf ve tablolarını satır/sütun düzeniyle çıkarır (ek bağımlılık yok)."""
    import io
    import xml.etree.ElementTree as ET
    import zipfile

    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    ns = {"w": W[1:-1]}
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            xml_data = z.read("word/document.xml")
        root = ET.fromstring(xml_data)
    except Exception:
        return ""
    body = root.find(f"{W}body")
    if body is None:
        body = root

    def p_text(p: Any) -> str:
        return normalize_text("".join(t.text or "" for t in p.findall(".//w:t", ns)))

    lines: list[str] = []
    for child in body:
        if child.tag == f"{W}p":
            txt = p_text(child)
            if txt:
                lines.append(txt)
        elif child.tag == f"{W}tbl":
            for tr in child.findall(f"{W}tr"):
                cells = []
                for tc in tr.findall(f"{W}tc"):
                    cell_parts = [p_text(p) for p in tc.findall(f".//{W}p")]
                    cell = " ".join(x for x in cell_parts if x)
                    cells.append(cell)
                row = " | ".join(cells).strip()
                if row.replace("|", "").strip():
                    lines.append(row)
    return "\n".join(lines)


def extract_pdf_text(content: bytes, max_pages: int = 15) -> str:
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(content))
        return "\n".join((p.extract_text() or "") for p in reader.pages[:max_pages])
    except Exception:
        return ""


def extract_attachment_text(content: bytes, url: str) -> str:
    """URL uzantısına göre DOCX/PDF ek metnini çıkarır."""
    low = (url or "").lower()
    if low.endswith(".docx") or ".docx?" in low:
        return extract_docx_text(content)
    if low.endswith(".pdf") or ".pdf?" in low:
        return extract_pdf_text(content)
    return ""


def detect_employment_type(text: str) -> str:
    ft = fold_tr(text)
    if re.search(r"4\s*/\s*b", ft):
        return "4/B Sözleşmeli"
    if "sozlesmeli" in ft:
        return "Sözleşmeli"
    if "surekli isci" in ft or "isci alimi" in ft or "isci alim" in ft:
        return "Sürekli İşçi"
    if "memur" in ft or "itfaiye eri" in ft or "zabita" in ft:
        return "Memur (Kadrolu)"
    if "kadrolu" in ft:
        return "Kadrolu"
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
