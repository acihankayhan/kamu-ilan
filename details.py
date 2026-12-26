"""Ä°lan detaylarÄ±ndan Telegram kartÄ± iÃ§in kÄ±sa, yapÄ±landÄ±rÄ±lmÄ±ÅŸ bilgi Ã§Ä±karÄ±r."""
from __future__ import annotations

import re
from typing import Any

from .common import detect_city, detect_employment_type, fold_tr, has_p94, normalize_text, tr_lower, tr_title

SPECIFIC_PROFESSIONS = ["""Ä°lan detaylarÄ±ndan Telegram kartÄ± iÃ§in kÄ±sa, yapÄ±landÄ±rÄ±lmÄ±ÅŸ bilgi Ã§Ä±karÄ±r."""
from __future__ import annotations

import re
from typing import Any

from .common import detect_city, detect_employment_type, fold_tr, has_p94, normalize_text, tr_lower, tr_title

SPECIFIC_PROFESSIONS = [
    "makine teknisyeni", "endÃ¼striyel kalÄ±p", "makine teknolojisi",
    "koruma ve gÃ¼venlik gÃ¶revlisi", "gÃ¼venlik gÃ¶revlisi",
    "bÃ¼ro personeli", "bÃ¼ro memuru", "destek personeli",
    "itfaiye eri", "zabÄ±ta memuru", "ÅŸofÃ¶r", "sÃ¼rÃ¼cÃ¼", "teknisyen",
    "tekniker", "usta", "kaynakÃ§Ä±", "elektrikÃ§i", "tesisatÃ§Ä±",
    "temizlik personeli", "aÅŸÃ§Ä±", "bekÃ§i", "mÃ¼hendis", "mimar",
    "hemÅŸire", "Ã¶ÄŸretmen", "tabip", "doktor", "avukat", "muhasebeci",
    "laborant", "ebe", "diyetisyen", "fizyoterapist", "tercÃ¼man",
    "veri hazÄ±rlama", "bilgisayar operatÃ¶rÃ¼", "ÅŸef", "mÃ¼dÃ¼r",
]
GENERIC_PROFESSIONS = ["memur", "personel", "iÅŸÃ§i"]

# Uzun adlar Ã¶nce: belediye baÅŸkanlÄ±ÄŸÄ± -> belediye -> mÃ¼dÃ¼rlÃ¼ÄŸÃ¼ ...
ORG_ENDINGS = [
    r"bÃ¼yÃ¼kÅŸehir\s+belediye\s+baÅŸkanlÄ±ÄŸÄ±",
    r"belediye\s+baÅŸkanlÄ±ÄŸÄ±",
    r"genel\s+mÃ¼dÃ¼rlÃ¼ÄŸÃ¼",
    r"rektÃ¶rlÃ¼ÄŸÃ¼",
    r"baÅŸkanlÄ±ÄŸÄ±",
    r"bakanlÄ±ÄŸÄ±",
    r"Ã¼niversitesi",
    r"hastanesi",
    r"valiliÄŸi",
    r"kaymakamlÄ±ÄŸÄ±",
    r"belediyesi",
    r"mÃ¼dÃ¼rlÃ¼ÄŸÃ¼",
    r"kurumu",
    r"idaresi",
    r"kÃ¼lliyesi",
    r"teÅŸkilatÄ±",
]
GENERIC_ORG_WORDS = {
    "kamu kurumu", "kamu", "kurum", "belediye", "valilik", "bakanlÄ±k",
    "yerel yÃ¶netimler", "yerel yÃ¶netimler / belediye", "genel mÃ¼dÃ¼rlÃ¼k",
    "sosyal gÃ¼venlik kurumu",  # metin iÃ§inde genel ÅŸart olarak geÃ§er
}
ORG_NOISE = (
    "kanun", "emeklilik", "baÅŸvuru", "ÅŸart", "madde", "hÃ¼kÃ¼m", "aÅŸaÄŸÄ±da",
    "arasÄ±nda", "gerekir", "yapÄ±lacaktÄ±r", "bulunmamak", "belge", "sÄ±nava",
    "sÃ¶zleÅŸme", "istihdam", "kapsamÄ±nda", "yÃ¼rÃ¼rlÃ¼ÄŸe",
)

CONDITION_KEYWORDS = (
    "mezun", "lise", "ortaÃ¶ÄŸretim", "Ã¶n lisans", "Ã¶nlisans", "lisans",
    "ehliyet", "sÃ¼rÃ¼cÃ¼ belgesi", "deneyim", "tecrÃ¼be", "yaÅŸ", "sertifika",
    "belge", "kpss", "p94", "asgari", "taban puan", "Ã¶zel ÅŸart",
    "mesleki", "alanÄ±nda", "yeterlilik", "b sÄ±nÄ±fÄ±", "c sÄ±nÄ±fÄ±",
)
BOILERPLATE = (
    "tÃ¼rk vatandaÅŸÄ±", "kamu haklarÄ±ndan", "adli sicil", "ceza kanunu",
    "askerlik", "akÄ±l hastalÄ±ÄŸÄ±", "nÃ¼fus cÃ¼zdanÄ±", "biyometrik",
    "noter onaylÄ±", "e-devlet", "fotoÄŸraf", "belgeleri ekleyecek",
    "yÃ¶netmeliÄŸi", "maddesi", "karayollarÄ±", "baÅŸvuru genel",
    "genel ve Ã¶zel ÅŸartlar", "Ã¶zel ÅŸartlarÄ±", "aÅŸaÄŸÄ±da belirtilen",
    "ilan edilen", "sonuÃ§ belgesinin", "doÄŸrulama kodlu",
    "baÅŸvurularÄ± kabul", "sÄ±nava Ã§aÄŸrÄ±lan", "baÅŸvuru tarihleri",
    "Ã¶sysm kayÄ±tlarÄ±nÄ±n", "sÄ±nava girmeye hak", "kimlik numarasÄ±",
    "yapÄ±lacaktÄ±r", "gerekmektedir", "tamamlanacaktÄ±r",
    "sÃ¶zleÅŸmesi esaslarÄ±na", "tek taraflÄ±", "feshedil", "kariyer kapÄ±sÄ±",
    "gÃ¼venlik soruÅŸturmasÄ±", "ihraÃ§ edilen", "mezuniyet notu",
    "kavrama", "muhakeme", "deÄŸerlendirilir", "anayasa", "atatÃ¼rk",
    "inkÄ±lÃ¢p", "inkilap", "baÅŸarÄ± puanÄ±",
)
CONCRETE_TOKENS = (
    "mezun", "belgesi", "belgeye", "ehliyet", "deneyim", "tecrÃ¼be",
    "yaÅŸ", "sertifika", "yeterlilik", "Ã¶ÄŸrenim", "programÄ±ndan",
    "bÃ¶lÃ¼mÃ¼nden", "fakÃ¼ltelerin", "p94", "puan", "sÄ±nÄ±fÄ±",
)


def _org_from_line(line: str) -> str:
    """Tek satÄ±rdan kurum adÄ± Ã§Ä±karÄ±r; gÃ¶vde cÃ¼mlelerindeki kurum adlarÄ±nÄ± reddeder."""
    low = tr_lower(line)
    if not low or any(noise in low for noise in ORG_NOISE):
        return ""
    for ending in ORG_ENDINGS:
        m = re.search(
            r"([a-zÃ§ÄŸÄ±Ã¶ÅŸÃ¼0-9][a-zÃ§ÄŸÄ±Ã¶ÅŸÃ¼0-9\s\-'&/]{2,80}?\b" + ending + r")",
            low,
        )
        if not m:
            continue
        name = normalize_text(m.group(1))
        # SatÄ±rÄ±n bÃ¼yÃ¼k kÄ±smÄ± kurum adÄ± deÄŸilse (gÃ¶vde cÃ¼mlesi) alma
        if len(line) > 95 and len(name) < len(line) * 0.55:
            continue
        name = re.sub(
            r"\s+(ilk defa|atanmak|alÄ±m|ilanÄ±|iÃ§in|bÃ¼nyesinde|tarafÄ±ndan|alÄ±nacaktÄ±r).*$",
            "", name,
        )
        name = re.sub(r"^(kamu kurumu|kurum|belediye)\s+", "", name)
        if len(name) >= 6 and tr_lower(name) not in GENERIC_ORG_WORDS:
            return tr_title(name)
    return ""


def extract_organization(title: str, org: str, description: str) -> str:
    """BaÅŸlÄ±k veya ilan metninden gerÃ§ek kurum adÄ±nÄ± Ã§Ä±karÄ±r."""
    # ResmÃ® Gazete / kamuilan biÃ§imi: "<KURUM> <N> SÃ–ZLEÅMELÄ° PERSONEL ALACAK"
    alacak_pat = re.compile(
        r"^(?:kamu kurumu\s+)?(.+?)\s+\d{1,4}\s+s[Ã¶o]zle[ÅŸs]meli\s+personel\s+alacak\b",
        re.I,
    )
    for src in [title or ""] + [ln for ln in (description or "").splitlines()[:3]]:
        m = alacak_pat.search(tr_lower(src))
        if m:
            name = normalize_text(m.group(1))
            if len(name) >= 6 and "kanun" not in name:
                return tr_title(name)

    # Ã–nce verilen kurum alanÄ±, sonra baÅŸlÄ±k, sonra ilk satÄ±rlar
    clean_org = normalize_text(org or "")
    if clean_org and tr_lower(clean_org) not in GENERIC_ORG_WORDS:
        # "X - PERSONEL DAÄ°RESÄ°" gibi birleÅŸik adÄ± sadeleÅŸtir
        first = clean_org.split(" - ")[0]
        if len(first) >= 6:
            return tr_title(first)
    name = _org_from_line(title or "")
    if name:
        return name
    for line in (description or "").splitlines()[:10]:
        if not line.strip() or line.count("|") >= 2:
            continue
        name = _org_from_line(line)
        if name:
            return name
    return "Belediye / Kamu Kurumu"


def _table_columns(text: str) -> tuple[list[str], list[list[str]]]:
    """' | ' ile ayrÄ±lmÄ±ÅŸ DOCX/PDF tablo satÄ±rlarÄ±ndan baÅŸlÄ±k ve hÃ¼creleri okur."""
    rows = []
    for ln in (text or "").splitlines():
        if ln.count("|") >= 2:
            rows.append([normalize_text(c) for c in ln.split("|")])
    if not rows:
        return [], []
    header = rows[0]
    return header, rows[1:]


def extract_headcount(text: str) -> str:
    """Tablo 'Kadro/Pozisyon Adedi' sÃ¼tununu toplar; yoksa metinden sayÄ± bulur."""
    header, rows = _table_columns(text)
    if header:
        count_cols = [
            i for i, h in enumerate(header)
            if re.search(r"(kadro|pozisyon|personel)\s*adedi|alÄ±nacak.*(kiÅŸi|personel)|kontenjan", fold_tr(h))
        ]
        if count_cols:
            total = 0
            values: list[int] = []
            for row in rows:
                for i in count_cols:
                    if i < len(row):
                        m = re.search(r"\b(\d{1,4})\b", row[i])
                        if m:
                            v = int(m.group(1))
                            if 1 <= v <= 500:
                                total += v
                                values.append(v)
            if values:
                if len(values) == 1:
                    return f"{total} kiÅŸi"
                return f"{total} kiÅŸi ({len(values)} kadro/pozisyon)"
        # Tabloda 'toplam' satÄ±rÄ±
        for row in rows:
            joined = fold_tr(" ".join(row))
            if "toplam" in joined:
                nums = [int(x) for x in re.findall(r"\b(\d{1,4})\b", joined) if 1 <= int(x) <= 500]
                if nums:
                    return f"{nums[-1]} kiÅŸi"

    # Kariyer KapÄ±sÄ± / ResmÃ® Gazete: "Ä°STANBUL kontenjan: 2" satÄ±rlarÄ±
    kont = re.findall(r"\bkontenjan\s*[:.\-]?\s*(\d{1,4})\b", tr_lower(text or ""))
    kont_vals = [int(x) for x in kont if 1 <= int(x) <= 500]
    if kont_vals:
        total = sum(kont_vals)
        return f"{total} kiÅŸi" if len(kont_vals) == 1 else f"{total} kiÅŸi ({len(kont_vals)} kontenjan)"

    t = tr_lower(text or "")
    patterns = [
        r"(\d{1,4})\s*(?:kiÅŸi|personel|kadro|pozisyon|memur|iÅŸÃ§i|sÃ¶zleÅŸmeli)",
        r"(?:kadro|pozisyon)\s*adedi[:\\s\\-]*(\\d{1,4})",
        r"(\d{1,4})\s*adet(?:\s+(?:kadro|pozisyon|personel))?",
        r"toplam[^\d]{0,25}(\d{1,4})\s*(?:kiÅŸi|personel|kadro|pozisyon)?",
    ]
    nums: list[int] = []
    for pat in patterns:
        for m in re.finditer(pat, t):
            try:
                v = int(m.group(1))
            except ValueError:
                continue
            if 1 <= v <= 500 and v not in {2024, 2025, 2026, 2027, 2028, 657, 5393, 2918}:
                if v not in nums:
                    nums.append(v)
    if not nums:
        return "Belirtilmedi"
    if len(nums) == 1:
        return f"{nums[0]} kiÅŸi"
    return "Tabloda: " + ", ".join(str(n) for n in nums[:5])


def extract_profession(title: str, description: str) -> str:
    """Meslek / hizmet adlarÄ±nÄ± (ÅŸofÃ¶r, teknisyen, itfaiye eri...) Ã§Ä±karÄ±r."""
    hay = tr_lower((title or "") + "\n" + (description or "")[:12000])
    found: list[str] = []
    for prof in SPECIFIC_PROFESSIONS:
        key = tr_lower(prof)
        if re.search(r"(?<![a-zÃ§ÄŸÄ±Ã¶ÅŸÃ¼])" + re.escape(key) + r"(?![a-zÃ§ÄŸÄ±Ã¶ÅŸÃ¼])", hay):
            # 'gÃ¼venlik gÃ¶revlisi' zaten 'koruma ve gÃ¼venlik gÃ¶revlisi' iÃ§inde var
            if any(key in tr_lower(x) for x in found):
                continue
            found.append(tr_title(prof))
        if len(found) >= 3:
            break
    if found:
        return ", ".join(found)
    for gen in GENERIC_PROFESSIONS:
        if tr_lower(gen) in hay:
            return tr_title(gen) + " (genel)"
    clean = normalize_text(title or "")
    return (clean[:70] + "...") if len(clean) > 70 else (clean or "Genel personel")


def _shorten(text: str, max_len: int = 90) -> str:
    p = normalize_text(text)
    if len(p) <= max_len:
        return p.rstrip(",.;:-")
    cut = p[:max_len]
    # son tam kelimede kes
    for sep in (";", ",", ".", " -"):
        idx = cut.rfind(sep)
        if idx >= 35:
            return cut[:idx].rstrip(",.;:-")
    return cut.rsplit(" ", 1)[0].rstrip(",.;:-") + "..."


def extract_conditions(text: str, max_items: int = 3, max_len: int = 90) -> list[str]:
    """Ã–zel ÅŸartlarÄ± birkaÃ§ kÄ±sa madde hÃ¢linde Ã§Ä±karÄ±r."""
    raw = (text or "").replace("\r", "")
    parts: list[str] = []
    for line in raw.splitlines():
        # tablo satÄ±rÄ±ysa 'NiteliÄŸi' hÃ¼cresini parÃ§ala, diÄŸer hÃ¼creleri atla
        if line.count("|") >= 2:
            cells = [normalize_text(c) for c in line.split("|")]
            for c in cells:
                if any(k in fold_tr(c) for k in ("mezun", "belgesi", "deneyim", "nitelik")):
                    parts.extend(re.split(r"(?<=,)\s*(?=-)|;", c))
            continue
        parts.extend(re.split(
            r"\n+|â€¢|â–ª|;|(?<=\s)(?=-\s*[A-ZÃ‡ÄÄ°Ã–ÅÃœ])|(?<=\s)(?=[a-Ã§]\)\s)|(?<=[.;])\s+(?=[a-Ã§]\))",
            line,
        ))

    preferred: list[str] = []
    normal: list[str] = []
    for part in parts:
        p = normalize_text(part)
        if len(p) < 12:
            continue
        low = tr_lower(p)
        if any(b in low for b in BOILERPLATE):
            continue
        if not any(k in low for k in CONDITION_KEYWORDS):
            continue
        if not any(k in low for k in CONCRETE_TOKENS):
            continue
        p = re.sub(r"^[\-\*\-â€“â€¢]+\s*", "", p)
        p = re.sub(r"^\d+[\.\)]\s*", "", p)
        p = re.sub(r"^[a-Ã§]\)\s*", "", p)
        item = _shorten(p, max_len)
        if len(item) < 10:
            continue
        if any(item.lower() == x.lower() for x in preferred + normal):
            continue
        if "mezun" in low or "belgesi" in low or "ehliyet" in low or "deneyim" in low:
            preferred.append(item)
        else:
            normal.append(item)
    return (preferred + normal)[:max_items]


def extract_display_city(title: str, description: str, cities: list[str] | None, current: str) -> str:
    """Filtre ÅŸehri yoksa metindeki il adÄ±nÄ± gÃ¶sterim iÃ§in Ã§Ä±karÄ±r (filtreyi deÄŸiÅŸtirmez)."""
    if current:
        return current
    hay = " ".join([title or "", (description or "")[:4000]])
    found = detect_city(hay, cities or [])
    if found:
        return found
    m = re.search(r"\b([A-ZÃ‡ÄÄ°Ã–ÅÃœ][a-zÃ§ÄŸÄ±Ã¶ÅŸÃ¼]{2,15})\s+ili\b", hay)
    if m:
        return m.group(1) + " (il)"
    m = re.search(r"\b([A-ZÃ‡ÄÄ°Ã–ÅÃœ][a-zÃ§ÄŸÄ±Ã¶ÅŸÃ¼]{2,15})\s+il[Ä±i]\s+", hay)
    if m:
        return m.group(1) + " (il)"
    m = re.search(
        r"^\s*([A-ZÃ‡ÄÄ°Ã–ÅÃœ][A-ZÃ‡ÄÄ°Ã–ÅÃœa-zÃ§ÄŸÄ±Ã¶ÅŸÃ¼\s\-]{2,28}?)\s+(?:bÃ¼yÃ¼kÅŸehir\s+)?belediye",
        title or "",
        re.I,
    )
    if m:
        return tr_title(m.group(1).replace(" Ä°LÄ°", "").strip()) + " (il)"
    return "Belirtilmedi"


MONTH_NAMES_TR = (
    "Ocak|Åubat|Mart|Nisan|MayÄ±s|Haziran|Temmuz|AÄŸustos|EylÃ¼l|Ekim|KasÄ±m|AralÄ±k"
)


def _deadline_from_text(text: str) -> str:
    m = re.search(
        r"(\d{1,2}\s+(?:" + MONTH_NAMES_TR + r")(?:\s*-\s*\d{1,2}\s+(?:" + MONTH_NAMES_TR + r"))?)",
        text or "",
        re.I,
    )
    return normalize_text(m.group(1)) if m else ""


def build_card(post: dict[str, Any], cities: list[str] | None = None) -> dict[str, Any]:
    """Telegram kartÄ± iÃ§in gerekli kÄ±sa alanlarÄ± Ã¼retir."""
    title = post.get("title") or ""
    org = post.get("organization") or ""
    desc = post.get("description") or ""
    blob = " ".join([title, org, desc])
    deadline = post.get("deadline") or _deadline_from_text(title) or _deadline_from_text(desc[:500])
    emp = detect_employment_type(" ".join([post.get("employment_type") or "", title, desc[:3000]]))
    city = extract_display_city(title, desc, cities, post.get("city") or "")
    conditions = extract_conditions(desc)
    if not conditions:
        conditions = extract_conditions(title)
    kpss = post.get("kpss_type") or ("P94" if has_p94(blob) else "")
    min_score = post.get("min_score")
    kpss_txt = (f"KPSS {kpss}" + (f" (taban {min_score})" if min_score is not None else "")) if kpss else ""
    return {
        "kurum": extract_organization(title, org, desc),
        "adet": extract_headcount(desc or blob),
        "tur": emp or "Belirtilmedi",
        "meslek": extract_profession(title, desc),
        "sehir": city,
        "sartlar": conditions,
        "kpss": kpss_txt,
        "son_basvuru": deadline,
        "link": post.get("url") or "",
        "kaynak": post.get("source") or "",
    }

    "makine teknisyeni", "endÃ¼striyel kalÄ±p", "makine teknolojisi",
    "koruma ve gÃ¼venlik gÃ¶revlisi", "gÃ¼venlik gÃ¶revlisi",
    "bÃ¼ro personeli", "bÃ¼ro memuru", "destek personeli",
    "itfaiye eri", "zabÄ±ta memuru", "ÅŸofÃ¶r", "sÃ¼rÃ¼cÃ¼", "teknisyen",
    "tekniker", "usta", "kaynakÃ§Ä±", "elektrikÃ§i", "tesisatÃ§Ä±",
    "temizlik personeli", "aÅŸÃ§Ä±", "bekÃ§i", "mÃ¼hendis", "mimar",
    "hemÅŸire", "Ã¶ÄŸretmen", "tabip", "doktor", "avukat", "muhasebeci",
    "laborant", "ebe", "diyetisyen", "fizyoterapist", "tercÃ¼man",
    "veri hazÄ±rlama", "bilgisayar operatÃ¶rÃ¼", "ÅŸef", "mÃ¼dÃ¼r",
]
GENERIC_PROFESSIONS = ["memur", "personel", "iÅŸÃ§i"]

# Uzun adlar Ã¶nce: belediye baÅŸkanlÄ±ÄŸÄ± -> belediye -> mÃ¼dÃ¼rlÃ¼ÄŸÃ¼ ...
ORG_ENDINGS = [
    r"bÃ¼yÃ¼kÅŸehir\s+belediye\s+baÅŸkanlÄ±ÄŸÄ±",
    r"belediye\s+baÅŸkanlÄ±ÄŸÄ±",
    r"genel\s+mÃ¼dÃ¼rlÃ¼ÄŸÃ¼",
    r"rektÃ¶rlÃ¼ÄŸÃ¼",
    r"baÅŸkanlÄ±ÄŸÄ±",
    r"bakanlÄ±ÄŸÄ±",
    r"Ã¼niversitesi",
    r"hastanesi",
    r"valiliÄŸi",
    r"kaymakamlÄ±ÄŸÄ±",
    r"belediyesi",
    r"mÃ¼dÃ¼rlÃ¼ÄŸÃ¼",
    r"kurumu",
    r"idaresi",
    r"kÃ¼lliyesi",
    r"teÅŸkilatÄ±",
]
GENERIC_ORG_WORDS = {
    "kamu kurumu", "kamu", "kurum", "belediye", "valilik", "bakanlÄ±k",
    "yerel yÃ¶netimler", "yerel yÃ¶netimler / belediye", "genel mÃ¼dÃ¼rlÃ¼k",
    "sosyal gÃ¼venlik kurumu",  # metin iÃ§inde genel ÅŸart olarak geÃ§er
}
ORG_NOISE = (
    "kanun", "emeklilik", "baÅŸvuru", "ÅŸart", "madde", "hÃ¼kÃ¼m", "aÅŸaÄŸÄ±da",
    "arasÄ±nda", "gerekir", "yapÄ±lacaktÄ±r", "bulunmamak", "belge", "sÄ±nava",
    "sÃ¶zleÅŸme", "istihdam", "kapsamÄ±nda", "yÃ¼rÃ¼rlÃ¼ÄŸe",
)

CONDITION_KEYWORDS = (
    "mezun", "lise", "ortaÃ¶ÄŸretim", "Ã¶n lisans", "Ã¶nlisans", "lisans",
    "ehliyet", "sÃ¼rÃ¼cÃ¼ belgesi", "deneyim", "tecrÃ¼be", "yaÅŸ", "sertifika",
    "belge", "kpss", "p94", "asgari", "taban puan", "Ã¶zel ÅŸart",
    "mesleki", "alanÄ±nda", "yeterlilik", "b sÄ±nÄ±fÄ±", "c sÄ±nÄ±fÄ±",
)
BOILERPLATE = (
    "tÃ¼rk vatandaÅŸÄ±", "kamu haklarÄ±ndan", "adli sicil", "ceza kanunu",
    "askerlik", "akÄ±l hastalÄ±ÄŸÄ±", "nÃ¼fus cÃ¼zdanÄ±", "biyometrik",
    "noter onaylÄ±", "e-devlet", "fotoÄŸraf", "belgeleri ekleyecek",
    "yÃ¶netmeliÄŸi", "maddesi", "karayollarÄ±", "baÅŸvuru genel",
    "genel ve Ã¶zel ÅŸartlar", "Ã¶zel ÅŸartlarÄ±", "aÅŸaÄŸÄ±da belirtilen",
    "ilan edilen", "sonuÃ§ belgesinin", "doÄŸrulama kodlu",
    "baÅŸvurularÄ± kabul", "sÄ±nava Ã§aÄŸrÄ±lan", "baÅŸvuru tarihleri",
    "Ã¶sysm kayÄ±tlarÄ±nÄ±n", "sÄ±nava girmeye hak", "kimlik numarasÄ±",
    "yapÄ±lacaktÄ±r", "gerekmektedir", "tamamlanacaktÄ±r",
    "sÃ¶zleÅŸmesi esaslarÄ±na", "tek taraflÄ±", "feshedil", "kariyer kapÄ±sÄ±",
    "gÃ¼venlik soruÅŸturmasÄ±", "ihraÃ§ edilen", "mezuniyet notu",
    "kavrama", "muhakeme", "deÄŸerlendirilir", "anayasa", "atatÃ¼rk",
    "inkÄ±lÃ¢p", "inkilap", "baÅŸarÄ± puanÄ±",
)
CONCRETE_TOKENS = (
    "mezun", "belgesi", "belgeye", "ehliyet", "deneyim", "tecrÃ¼be",
    "yaÅŸ", "sertifika", "yeterlilik", "Ã¶ÄŸrenim", "programÄ±ndan",
    "bÃ¶lÃ¼mÃ¼nden", "fakÃ¼ltelerin", "p94", "puan", "sÄ±nÄ±fÄ±",
)


def _org_from_line(line: str) -> str:
    """Tek satÄ±rdan kurum adÄ± Ã§Ä±karÄ±r; gÃ¶vde cÃ¼mlelerindeki kurum adlarÄ±nÄ± reddeder."""
    low = tr_lower(line)
    if not low or any(noise in low for noise in ORG_NOISE):
        return ""
    for ending in ORG_ENDINGS:
        m = re.search(
            r"([a-zÃ§ÄŸÄ±Ã¶ÅŸÃ¼0-9][a-zÃ§ÄŸÄ±Ã¶ÅŸÃ¼0-9\s\-'&/]{2,80}?\b" + ending + r")",
            low,
        )
        if not m:
            continue
        name = normalize_text(m.group(1))
        # SatÄ±rÄ±n bÃ¼yÃ¼k kÄ±smÄ± kurum adÄ± deÄŸilse (gÃ¶vde cÃ¼mlesi) alma
        if len(line) > 95 and len(name) < len(line) * 0.55:
            continue
        name = re.sub(
            r"\s+(ilk defa|atanmak|alÄ±m|ilanÄ±|iÃ§in|bÃ¼nyesinde|tarafÄ±ndan|alÄ±nacaktÄ±r).*$",
            "", name,
        )
        name = re.sub(r"^(kamu kurumu|kurum|belediye)\s+", "", name)
        if len(name) >= 6 and tr_lower(name) not in GENERIC_ORG_WORDS:
            return tr_title(name)
    return ""


def extract_organization(title: str, org: str, description: str) -> str:
    """BaÅŸlÄ±k veya ilan metninden gerÃ§ek kurum adÄ±nÄ± Ã§Ä±karÄ±r."""
    # ResmÃ® Gazete / kamuilan biÃ§imi: "<KURUM> <N> SÃ–ZLEÅMELÄ° PERSONEL ALACAK"
    alacak_pat = re.compile(
        r"^(?:kamu kurumu\s+)?(.+?)\s+\d{1,4}\s+s[Ã¶o]zle[ÅŸs]meli\s+personel\s+alacak\b",
        re.I,
    )
    for src in [title or ""] + [ln for ln in (description or "").splitlines()[:3]]:
        m = alacak_pat.search(tr_lower(src))
        if m:
            name = normalize_text(m.group(1))
            if len(name) >= 6 and "kanun" not in name:
                return tr_title(name)

    # Ã–nce verilen kurum alanÄ±, sonra baÅŸlÄ±k, sonra ilk satÄ±rlar
    clean_org = normalize_text(org or "")
    if clean_org and tr_lower(clean_org) not in GENERIC_ORG_WORDS:
        # "X - PERSONEL DAÄ°RESÄ°" gibi birleÅŸik adÄ± sadeleÅŸtir
        first = clean_org.split(" - ")[0]
        if len(first) >= 6:
            return tr_title(first)
    name = _org_from_line(title or "")
    if name:
        return name
    for line in (description or "").splitlines()[:10]:
        if not line.strip() or line.count("|") >= 2:
            continue
        name = _org_from_line(line)
        if name:
            return name
    return "Belediye / Kamu Kurumu"


def _table_columns(text: str) -> tuple[list[str], list[list[str]]]:
    """' | ' ile ayrÄ±lmÄ±ÅŸ DOCX/PDF tablo satÄ±rlarÄ±ndan baÅŸlÄ±k ve hÃ¼creleri okur."""
    rows = []
    for ln in (text or "").splitlines():
        if ln.count("|") >= 2:
            rows.append([normalize_text(c) for c in ln.split("|")])
    if not rows:
        return [], []
    header = rows[0]
    return header, rows[1:]


def extract_headcount(text: str) -> str:
    """Tablo 'Kadro/Pozisyon Adedi' sÃ¼tununu toplar; yoksa metinden sayÄ± bulur."""
    header, rows = _table_columns(text)
    if header:
        count_cols = [
            i for i, h in enumerate(header)
            if re.search(r"(kadro|pozisyon|personel)\s*adedi|alÄ±nacak.*(kiÅŸi|personel)|kontenjan", fold_tr(h))
        ]
        if count_cols:
            total = 0
            values: list[int] = []
            for row in rows:
                for i in count_cols:
                    if i < len(row):
                        m = re.search(r"\b(\d{1,4})\b", row[i])
                        if m:
                            v = int(m.group(1))
                            if 1 <= v <= 500:
                                total += v
                                values.append(v)
            if values:
                if len(values) == 1:
                    return f"{total} kiÅŸi"
                return f"{total} kiÅŸi ({len(values)} kadro/pozisyon)"
        # Tabloda 'toplam' satÄ±rÄ±
        for row in rows:
            joined = fold_tr(" ".join(row))
            if "toplam" in joined:
                nums = [int(x) for x in re.findall(r"\b(\d{1,4})\b", joined) if 1 <= int(x) <= 500]
                if nums:
                    return f"{nums[-1]} kiÅŸi"

    # Kariyer KapÄ±sÄ± / ResmÃ® Gazete: "Ä°STANBUL kontenjan: 2" satÄ±rlarÄ±
    kont = re.findall(r"\bkontenjan\s*[:.\-]?\s*(\d{1,4})\b", tr_lower(text or ""))
    kont_vals = [int(x) for x in kont if 1 <= int(x) <= 500]
    if kont_vals:
        total = sum(kont_vals)
        return f"{total} kiÅŸi" if len(kont_vals) == 1 else f"{total} kiÅŸi ({len(kont_vals)} kontenjan)"

    t = tr_lower(text or "")
    patterns = [
        r"(\d{1,4})\s*(?:kiÅŸi|personel|kadro|pozisyon|memur|iÅŸÃ§i|sÃ¶zleÅŸmeli)",
        r"(?:kadro|pozisyon)\s*adedi[:\\s\\-]*(\\d{1,4})",
        r"(\d{1,4})\s*adet(?:\s+(?:kadro|pozisyon|personel))?",
        r"toplam[^\d]{0,25}(\d{1,4})\s*(?:kiÅŸi|personel|kadro|pozisyon)?",
    ]
    nums: list[int] = []
    for pat in patterns:
        for m in re.finditer(pat, t):
            try:
                v = int(m.group(1))
            except ValueError:
                continue
            if 1 <= v <= 500 and v not in {2024, 2025, 2026, 2027, 2028, 657, 5393, 2918}:
                if v not in nums:
                    nums.append(v)
    if not nums:
        return "Belirtilmedi"
    if len(nums) == 1:
        return f"{nums[0]} kiÅŸi"
    return "Tabloda: " + ", ".join(str(n) for n in nums[:5])


def extract_profession(title: str, description: str) -> str:
    """Meslek / hizmet adlarÄ±nÄ± (ÅŸofÃ¶r, teknisyen, itfaiye eri...) Ã§Ä±karÄ±r."""
    hay = tr_lower((title or "") + "\n" + (description or "")[:12000])
    found: list[str] = []
    for prof in SPECIFIC_PROFESSIONS:
        key = tr_lower(prof)
        if re.search(r"(?<![a-zÃ§ÄŸÄ±Ã¶ÅŸÃ¼])" + re.escape(key) + r"(?![a-zÃ§ÄŸÄ±Ã¶ÅŸÃ¼])", hay):
            # 'gÃ¼venlik gÃ¶revlisi' zaten 'koruma ve gÃ¼venlik gÃ¶revlisi' iÃ§inde var
            if any(key in tr_lower(x) for x in found):
                continue
            found.append(tr_title(prof))
        if len(found) >= 3:
            break
    if found:
        return ", ".join(found)
    for gen in GENERIC_PROFESSIONS:
        if tr_lower(gen) in hay:
            return tr_title(gen) + " (genel)"
    clean = normalize_text(title or "")
    return (clean[:70] + "...") if len(clean) > 70 else (clean or "Genel personel")


def _shorten(text: str, max_len: int = 90) -> str:
    p = normalize_text(text)
    if len(p) <= max_len:
        return p.rstrip(",.;:-")
    cut = p[:max_len]
    # son tam kelimede kes
    for sep in (";", ",", ".", " -"):
        idx = cut.rfind(sep)
        if idx >= 35:
            return cut[:idx].rstrip(",.;:-")
    return cut.rsplit(" ", 1)[0].rstrip(",.;:-") + "..."


def extract_conditions(text: str, max_items: int = 3, max_len: int = 90) -> list[str]:
    """Ã–zel ÅŸartlarÄ± birkaÃ§ kÄ±sa madde hÃ¢linde Ã§Ä±karÄ±r."""
    raw = (text or "").replace("\r", "")
    parts: list[str] = []
    for line in raw.splitlines():
        # tablo satÄ±rÄ±ysa 'NiteliÄŸi' hÃ¼cresini parÃ§ala, diÄŸer hÃ¼creleri atla
        if line.count("|") >= 2:
            cells = [normalize_text(c) for c in line.split("|")]
            for c in cells:
                if any(k in fold_tr(c) for k in ("mezun", "belgesi", "deneyim", "nitelik")):
                    parts.extend(re.split(r"(?<=,)\s*(?=-)|;", c))
            continue
        parts.extend(re.split(
            r"\n+|â€¢|â–ª|;|(?<=\s)(?=-\s*[A-ZÃ‡ÄÄ°Ã–ÅÃœ])|(?<=\s)(?=[a-Ã§]\)\s)|(?<=[.;])\s+(?=[a-Ã§]\))",
            line,
        ))

    preferred: list[str] = []
    normal: list[str] = []
    for part in parts:
        p = normalize_text(part)
        if len(p) < 12:
            continue
        low = tr_lower(p)
        if any(b in low for b in BOILERPLATE):
            continue
        if not any(k in low for k in CONDITION_KEYWORDS):
            continue
        if not any(k in low for k in CONCRETE_TOKENS):
            continue
        p = re.sub(r"^[\-\*\-â€“â€¢]+\s*", "", p)
        p = re.sub(r"^\d+[\.\)]\s*", "", p)
        p = re.sub(r"^[a-Ã§]\)\s*", "", p)
        item = _shorten(p, max_len)
        if len(item) < 10:
            continue
        if any(item.lower() == x.lower() for x in preferred + normal):
            continue
        if "mezun" in low or "belgesi" in low or "ehliyet" in low or "deneyim" in low:
            preferred.append(item)
        else:
            normal.append(item)
    return (preferred + normal)[:max_items]


def extract_display_city(title: str, description: str, cities: list[str] | None, current: str) -> str:
    """Filtre ÅŸehri yoksa metindeki il adÄ±nÄ± gÃ¶sterim iÃ§in Ã§Ä±karÄ±r (filtreyi deÄŸiÅŸtirmez)."""
    if current:
        return current
    hay = " ".join([title or "", (description or "")[:4000]])
    found = detect_city(hay, cities or [])
    if found:
        return found
    m = re.search(r"\b([A-ZÃ‡ÄÄ°Ã–ÅÃœ][a-zÃ§ÄŸÄ±Ã¶ÅŸÃ¼]{2,15})\s+ili\b", hay)
    if m:
        return m.group(1) + " (il)"
    m = re.search(r"\b([A-ZÃ‡ÄÄ°Ã–ÅÃœ][a-zÃ§ÄŸÄ±Ã¶ÅŸÃ¼]{2,15})\s+il[Ä±i]\s+", hay)
    if m:
        return m.group(1) + " (il)"
    m = re.search(
        r"^\s*([A-ZÃ‡ÄÄ°Ã–ÅÃœ][A-ZÃ‡ÄÄ°Ã–ÅÃœa-zÃ§ÄŸÄ±Ã¶ÅŸÃ¼\s\-]{2,28}?)\s+(?:bÃ¼yÃ¼kÅŸehir\s+)?belediye",
        title or "",
        re.I,
    )
    if m:
        return tr_title(m.group(1).replace(" Ä°LÄ°", "").strip()) + " (il)"
    return "Belirtilmedi"


MONTH_NAMES_TR = (
    "Ocak|Åubat|Mart|Nisan|MayÄ±s|Haziran|Temmuz|AÄŸustos|EylÃ¼l|Ekim|KasÄ±m|AralÄ±k"
)


def _deadline_from_text(text: str) -> str:
    m = re.search(
        r"(\d{1,2}\s+(?:" + MONTH_NAMES_TR + r")(?:\s*-\s*\d{1,2}\s+(?:" + MONTH_NAMES_TR + r"))?)",
        text or "",
        re.I,
    )
    return normalize_text(m.group(1)) if m else ""


def build_card(post: dict[str, Any], cities: list[str] | None = None) -> dict[str, Any]:
    """Telegram kartÄ± iÃ§in gerekli kÄ±sa alanlarÄ± Ã¼retir."""
    title = post.get("title") or ""
    org = post.get("organization") or ""
    desc = post.get("description") or ""
    blob = " ".join([title, org, desc])
    deadline = post.get("deadline") or _deadline_from_text(title) or _deadline_from_text(desc[:500])
    emp = detect_employment_type(" ".join([post.get("employment_type") or "", title, desc[:3000]]))
    city = extract_display_city(title, desc, cities, post.get("city") or "")
    conditions = extract_conditions(desc)
    if not conditions:
        conditions = extract_conditions(title)
    kpss = post.get("kpss_type") or ("P94" if has_p94(blob) else "")
    min_score = post.get("min_score")
    kpss_txt = (f"KPSS {kpss}" + (f" (taban {min_score})" if min_score is not None else "")) if kpss else ""
    return {
        "kurum": extract_organization(title, org, desc),
        "adet": extract_headcount(desc or blob),
        "tur": emp or "Belirtilmedi",
        "meslek": extract_profession(title, desc),
        "sehir": city,
        "sartlar": conditions,
        "kpss": kpss_txt,
        "son_basvuru": deadline,
        "link": post.get("url") or "",
        "kaynak": post.get("source") or "",
    }
