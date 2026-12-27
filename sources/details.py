# DETAILS_V20261227_ASCII_OK
""" lan detaylar ndan Telegram kart  i in k sa, yap land r lm   bilgi   kar r."""
from __future__ import annotations

import re
from typing import Any

from .common import detect_city, detect_employment_type, fold_tr, has_p94, normalize_text, tr_lower, tr_title

SPECIFIC_PROFESSIONS = [
    "makine teknisyeni", "end\u00fcstriyel kal\u0131p", "makine teknolojisi",
    "koruma ve g\u00fcvenlik g\u00f6revlisi", "g\u00fcvenlik g\u00f6revlisi",
    "b\u00fcro personeli", "b\u00fcro memuru", "destek personeli",
    "itfaiye eri", "zab\u0131ta memuru", "\u015fof\u00f6r", "s\u00fcr\u00fcc\u00fc", "teknisyen",
    "tekniker", "usta", "kaynak\u00e7\u0131", "elektrik\u00e7i", "tesisat\u00e7\u0131",
    "temizlik personeli", "a\u015f\u00e7\u0131", "bek\u00e7i", "m\u00fchendis", "mimar",
    "hem\u015fire", "\u00f6\u011fretmen", "tabip", "doktor", "avukat", "muhasebeci",
    "laborant", "ebe", "diyetisyen", "fizyoterapist", "terc\u00fcman",
    "veri haz\u0131rlama", "bilgisayar operat\u00f6r\u00fc", "\u015fef", "m\u00fcd\u00fcr",
]
GENERIC_PROFESSIONS = ["memur", "personel", "i\u015f\u00e7i"]

# Uzun adlar  nce: belediye ba kanl    -> belediye -> m d rl    ...
ORG_ENDINGS = [
    r"b\u00fcy\u00fck\u015fehir\s+belediye\s+ba\u015fkanl\u0131\u011f\u0131",
    r"belediye\s+ba\u015fkanl\u0131\u011f\u0131",
    r"genel\s+m\u00fcd\u00fcrl\u00fc\u011f\u00fc",
    r"rekt\u00f6rl\u00fc\u011f\u00fc",
    r"ba\u015fkanl\u0131\u011f\u0131",
    r"bakanl\u0131\u011f\u0131",
    r"\u00fcniversitesi",
    r"hastanesi",
    r"valili\u011fi",
    r"kaymakaml\u0131\u011f\u0131",
    r"belediyesi",
    r"m\u00fcd\u00fcrl\u00fc\u011f\u00fc",
    r"kurumu",
    r"idaresi",
    r"k\u00fclliyesi",
    r"te\u015fkilat\u0131",
]
GENERIC_ORG_WORDS = {
    "kamu kurumu", "kamu", "kurum", "belediye", "valilik", "bakanl\u0131k",
    "yerel y\u00f6netimler", "yerel y\u00f6netimler / belediye", "genel m\u00fcd\u00fcrl\u00fck",
    "sosyal g\u00fcvenlik kurumu",  # metin i\u00e7inde genel \u015fart olarak ge\u00e7er
}
ORG_NOISE = (
    "kanun", "emeklilik", "ba\u015fvuru", "\u015fart", "madde", "h\u00fck\u00fcm", "a\u015fa\u011f\u0131da",
    "aras\u0131nda", "gerekir", "yap\u0131lacakt\u0131r", "bulunmamak", "belge", "s\u0131nava",
    "s\u00f6zle\u015fme", "istihdam", "kapsam\u0131nda", "y\u00fcr\u00fcrl\u00fc\u011fe",
)

CONDITION_KEYWORDS = (
    "mezun", "lise", "orta\u00f6\u011fretim", "\u00f6n lisans", "\u00f6nlisans", "lisans",
    "ehliyet", "s\u00fcr\u00fcc\u00fc belgesi", "deneyim", "tecr\u00fcbe", "ya\u015f", "sertifika",
    "belge", "kpss", "p94", "asgari", "taban puan", "\u00f6zel \u015fart",
    "mesleki", "alan\u0131nda", "yeterlilik", "b s\u0131n\u0131f\u0131", "c s\u0131n\u0131f\u0131",
)
BOILERPLATE = (
    "t\u00fcrk vatanda\u015f\u0131", "kamu haklar\u0131ndan", "adli sicil", "ceza kanunu",
    "askerlik", "ak\u0131l hastal\u0131\u011f\u0131", "n\u00fcfus c\u00fczdan\u0131", "biyometrik",
    "noter onayl\u0131", "e-devlet", "foto\u011fraf", "belgeleri ekleyecek",
    "y\u00f6netmeli\u011fi", "maddesi", "karayollar\u0131", "ba\u015fvuru genel",
    "genel ve \u00f6zel \u015fartlar", "\u00f6zel \u015fartlar\u0131", "a\u015fa\u011f\u0131da belirtilen",
    "ilan edilen", "sonu\u00e7 belgesinin", "do\u011frulama kodlu",
    "ba\u015fvurular\u0131 kabul", "s\u0131nava \u00e7a\u011fr\u0131lan", "ba\u015fvuru tarihleri",
    "\u00f6sysm kay\u0131tlar\u0131n\u0131n", "s\u0131nava girmeye hak", "kimlik numaras\u0131",
    "yap\u0131lacakt\u0131r", "gerekmektedir", "tamamlanacakt\u0131r",
    "s\u00f6zle\u015fmesi esaslar\u0131na", "tek tarafl\u0131", "feshedil", "kariyer kap\u0131s\u0131",
    "g\u00fcvenlik soru\u015fturmas\u0131", "ihra\u00e7 edilen", "mezuniyet notu",
    "kavrama", "muhakeme", "de\u011ferlendirilir", "anayasa", "atat\u00fcrk",
    "ink\u0131l\u00e2p", "inkilap", "ba\u015far\u0131 puan\u0131",
)
CONCRETE_TOKENS = (
    "mezun", "belgesi", "belgeye", "ehliyet", "deneyim", "tecr\u00fcbe",
    "ya\u015f", "sertifika", "yeterlilik", "\u00f6\u011frenim", "program\u0131ndan",
    "b\u00f6l\u00fcm\u00fcnden", "fak\u00fcltelerin", "p94", "puan", "s\u0131n\u0131f\u0131",
)


def _org_from_line(line: str) -> str:
    """Tek sat rdan kurum ad    kar r; g vde c mlelerindeki kurum adlar n  reddeder."""
    low = tr_lower(line)
    if not low or any(noise in low for noise in ORG_NOISE):
        return ""
    for ending in ORG_ENDINGS:
        m = re.search(
            r"([a-z\u00e7\u011f\u0131\u00f6\u015f\u00fc0-9][a-z\u00e7\u011f\u0131\u00f6\u015f\u00fc0-9\s\-'&/]{2,80}?\b" + ending + r")",
            low,
        )
        if not m:
            continue
        name = normalize_text(m.group(1))
        # Sat r n b y k k sm  kurum ad  de ilse (g vde c mlesi) alma
        if len(line) > 95 and len(name) < len(line) * 0.55:
            continue
        name = re.sub(
            r"\s+(ilk defa|atanmak|al\u0131m|ilan\u0131|i\u00e7in|b\u00fcnyesinde|taraf\u0131ndan|al\u0131nacakt\u0131r).*$",
            "", name,
        )
        name = re.sub(r"^(kamu kurumu|kurum|belediye)\s+", "", name)
        if len(name) >= 6 and tr_lower(name) not in GENERIC_ORG_WORDS:
            return tr_title(name)
    return ""


def extract_organization(title: str, org: str, description: str) -> str:
    """Ba l k veya ilan metninden ger ek kurum ad n    kar r."""
    # Resm  Gazete / kamuilan bi imi: "<KURUM> <N> S ZLE MEL  PERSONEL ALACAK"
    alacak_pat = re.compile(
        r"^(?:kamu kurumu\s+)?(.+?)\s+\d{1,4}\s+s[\u00f6o]zle[\u015fs]meli\s+personel\s+alacak\b",
        re.I,
    )
    for src in [title or ""] + [ln for ln in (description or "").splitlines()[:3]]:
        m = alacak_pat.search(tr_lower(src))
        if m:
            name = normalize_text(m.group(1))
            if len(name) >= 6 and "kanun" not in name:
                return tr_title(name)

    #  nce verilen kurum alan , sonra ba l k, sonra ilk sat rlar
    clean_org = normalize_text(org or "")
    if clean_org and tr_lower(clean_org) not in GENERIC_ORG_WORDS:
        # "X - PERSONEL DA RES " gibi birle ik ad  sadele tir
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
    """' | ' ile ayr lm   DOCX/PDF tablo sat rlar ndan ba l k ve h creleri okur."""
    rows = []
    for ln in (text or "").splitlines():
        if ln.count("|") >= 2:
            rows.append([normalize_text(c) for c in ln.split("|")])
    if not rows:
        return [], []
    header = rows[0]
    return header, rows[1:]


def extract_headcount(text: str) -> str:
    """Tablo 'Kadro/Pozisyon Adedi' s tununu toplar; yoksa metinden say  bulur."""
    header, rows = _table_columns(text)
    if header:
        count_cols = [
            i for i, h in enumerate(header)
            if re.search(r"(kadro|pozisyon|personel)\s*adedi|al\u0131nacak.*(ki\u015fi|personel)|kontenjan", fold_tr(h))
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
                    return f"{total} ki\u015fi"
                return f"{total} ki\u015fi ({len(values)} kadro/pozisyon)"
        # Tabloda 'toplam' sat r
        for row in rows:
            joined = fold_tr(" ".join(row))
            if "toplam" in joined:
                nums = [int(x) for x in re.findall(r"\b(\d{1,4})\b", joined) if 1 <= int(x) <= 500]
                if nums:
                    return f"{nums[-1]} ki\u015fi"

    # Kariyer Kap s  / Resm  Gazete: " STANBUL kontenjan: 2" sat rlar
    kont = re.findall(r"\bkontenjan\s*[:.\-]?\s*(\d{1,4})\b", tr_lower(text or ""))
    kont_vals = [int(x) for x in kont if 1 <= int(x) <= 500]
    if kont_vals:
        total = sum(kont_vals)
        return f"{total} ki\u015fi" if len(kont_vals) == 1 else f"{total} ki\u015fi ({len(kont_vals)} kontenjan)"

    t = tr_lower(text or "")
    patterns = [
        r"(\d{1,4})\s*(?:ki\u015fi|personel|kadro|pozisyon|memur|i\u015f\u00e7i|s\u00f6zle\u015fmeli)",
        r"(?:kadro|pozisyon)\s*adedi[:\\s\\-]*(\\d{1,4})",
        r"(\d{1,4})\s*adet(?:\s+(?:kadro|pozisyon|personel))?",
        r"toplam[^\d]{0,25}(\d{1,4})\s*(?:ki\u015fi|personel|kadro|pozisyon)?",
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
        return f"{nums[0]} ki\u015fi"
    return "Tabloda: " + ", ".join(str(n) for n in nums[:5])


def extract_profession(title: str, description: str) -> str:
    """Meslek / hizmet adlar n  ( of r, teknisyen, itfaiye eri...)   kar r."""
    hay = tr_lower((title or "") + "\n" + (description or "")[:12000])
    found: list[str] = []
    for prof in SPECIFIC_PROFESSIONS:
        key = tr_lower(prof)
        if re.search(r"(?<![a-z\u00e7\u011f\u0131\u00f6\u015f\u00fc])" + re.escape(key) + r"(?![a-z\u00e7\u011f\u0131\u00f6\u015f\u00fc])", hay):
            # 'g venlik g revlisi' zaten 'koruma ve g venlik g revlisi' i inde var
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
    """ zel  artlar  birka  k sa madde h linde   kar r."""
    raw = (text or "").replace("\r", "")
    parts: list[str] = []
    for line in raw.splitlines():
        # tablo sat r ysa 'Niteli i' h cresini par ala, di er h creleri atla
        if line.count("|") >= 2:
            cells = [normalize_text(c) for c in line.split("|")]
            for c in cells:
                if any(k in fold_tr(c) for k in ("mezun", "belgesi", "deneyim", "nitelik")):
                    parts.extend(re.split(r"(?<=,)\s*(?=-)|;", c))
            continue
        parts.extend(re.split(
            r"\n+|\u2022|\u25aa|;|(?<=\s)(?=-\s*[A-Z\u00c7\u011e\u0130\u00d6\u015e\u00dc])|(?<=\s)(?=[a-\u00e7]\)\s)|(?<=[.;])\s+(?=[a-\u00e7]\))",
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
        p = re.sub(r"^[\-\*\-\u2013\u2022]+\s*", "", p)
        p = re.sub(r"^\d+[\.\)]\s*", "", p)
        p = re.sub(r"^[a-\u00e7]\)\s*", "", p)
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
    """Filtre  ehri yoksa metindeki il ad n  g sterim i in   kar r (filtreyi de i tirmez)."""
    if current:
        return current
    hay = " ".join([title or "", (description or "")[:4000]])
    found = detect_city(hay, cities or [])
    if found:
        return found
    m = re.search(r"\b([A-Z\u00c7\u011e\u0130\u00d6\u015e\u00dc][a-z\u00e7\u011f\u0131\u00f6\u015f\u00fc]{2,15})\s+ili\b", hay)
    if m:
        return m.group(1) + " (il)"
    m = re.search(r"\b([A-Z\u00c7\u011e\u0130\u00d6\u015e\u00dc][a-z\u00e7\u011f\u0131\u00f6\u015f\u00fc]{2,15})\s+il[\u0131i]\s+", hay)
    if m:
        return m.group(1) + " (il)"
    m = re.search(
        r"^\s*([A-Z\u00c7\u011e\u0130\u00d6\u015e\u00dc][A-Z\u00c7\u011e\u0130\u00d6\u015e\u00dca-z\u00e7\u011f\u0131\u00f6\u015f\u00fc\s\-]{2,28}?)\s+(?:b\u00fcy\u00fck\u015fehir\s+)?belediye",
        title or "",
        re.I,
    )
    if m:
        return tr_title(m.group(1).replace(" \u0130L\u0130", "").strip()) + " (il)"
    return "Belirtilmedi"


MONTH_NAMES_TR = (
    "Ocak|\u015eubat|Mart|Nisan|May\u0131s|Haziran|Temmuz|A\u011fustos|Eyl\u00fcl|Ekim|Kas\u0131m|Aral\u0131k"
)


def _deadline_from_text(text: str) -> str:
    m = re.search(
        r"(\d{1,2}\s+(?:" + MONTH_NAMES_TR + r")(?:\s*-\s*\d{1,2}\s+(?:" + MONTH_NAMES_TR + r"))?)",
        text or "",
        re.I,
    )
    return normalize_text(m.group(1)) if m else ""


def build_card(post: dict[str, Any], cities: list[str] | None = None) -> dict[str, Any]:
    """Telegram kart  i in gerekli k sa alanlar   retir."""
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
