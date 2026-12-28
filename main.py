# MAIN_V20261229_HOURLY_QUIET_ASCII_OK
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import requests

from sources.common import JobPosting, contains_any, detect_city, extract_p94_info, fold_tr, now_iso, summarize_requirements
from sources.details import build_card
from sources import kariyerkapisi, ilan_gov_tr, kamuilan, iskur, resmigazete, yerelyonetimler
from notify_telegram import build_card_messages, format_deadline_reminder_messages, send_message

# Emoji/T rk e karakterlerin her ortamda (Windows konsolu dahil) sorunsuz yaz lmas
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "config.json"
STATE_PATH = ROOT / "state.json"

SOURCE_MODULES = {
    "kariyerkapisi": kariyerkapisi,
    "ilan.gov.tr": ilan_gov_tr,
    "kamuilan.gov.tr": kamuilan,
    "kamuilan.sbb.gov.tr": kamuilan,
    "iskur.gov.tr": iskur,
    "resmigazete.gov.tr": resmigazete,
    "yerelyonetimler.csb.gov.tr": yerelyonetimler,
}


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, data: Any) -> None:
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def load_config() -> dict[str, Any]:
    return load_json(CONFIG_PATH, {})


def load_state() -> dict[str, Any]:
    state = load_json(STATE_PATH, {})
    if not isinstance(state, dict):
        state = {}
    state.setdefault("seen_ids", [])
    state.setdefault("last_run", None)
    state.setdefault("last_sent_count", 0)
    # normalize seen ids
    if not isinstance(state.get("seen_ids"), list):
        state["seen_ids"] = []
    return state


def is_p94_only_match(post: JobPosting, max_min_score: float) -> tuple[bool, str]:
    """Return (match, reason_if_rejected). Rule B: only P94, min_score <= max_min_score."""
    # Gather text to detect p94 when source didn't parse it
    blob = "\n".join([
        post.title or "",
        post.organization or "",
        post.city or "",
        post.employment_type or "",
        post.description or "",
        post.kpss_type or "",
        str(post.min_score or ""),
    ])
    kpss_type, min_score = extract_p94_info(blob)
    if post.kpss_type == "P94":
        kpss_type = "P94"
    if post.min_score is not None:
        min_score = post.min_score

    # Strict rule: only P94
    if kpss_type != "P94":
        return False, "P94 d\u0131\u015f\u0131/tespit edilemedi"

    # If score exists, enforce threshold
    if min_score is not None and min_score > max_min_score:
        return False, f"P94 min puan {min_score} > {max_min_score}"

    # If no explicit min score but it is clearly P94, accept (user can inspect link)
    return True, ""


def matches_filters(post: JobPosting, config: dict[str, Any]) -> tuple[bool, str]:
    filters = config.get("filters", {})
    cities = filters.get("cities", [])
    keywords = filters.get("keywords", [])
    max_min_score = float(filters.get("kpss", {}).get("max_min_score", 62.17696))

    blob = " ".join([
        post.title or "",
        post.organization or "",
        post.city or "",
        post.employment_type or "",
        post.description or "",
    ])

    # City filter
    city = post.city or detect_city(blob, cities)
    post.city = city
    if cities:
        if not city:
            # try direct contains any city
            if not contains_any(blob, cities):
                return False, "\u015fehir e\u015fle\u015fmedi"
        else:
            # normalize ok
            pass

    # Keyword filter
    if keywords and not contains_any(blob, keywords):
        return False, "anahtar kelime e\u015fle\u015fmedi"

    # KPSS P94 rule B
    ok, reason = is_p94_only_match(post, max_min_score)
    if not ok:
        return False, reason

    # ensure kpss fields set
    if post.kpss_type != "P94":
        post.kpss_type = "P94"
    return True, ""


def collect_all(config: dict[str, Any]) -> tuple[list[JobPosting], list[str], dict[str, int]]:
    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) kamu-ilan-takip/1.0"
    })
    #  ste e ba l  T rkiye   k  l  proxy (GitHub Secret: PROXY_URL)
    proxy_url = os.environ.get("PROXY_URL", "").strip()
    if proxy_url:
        session.proxies.update({"http": proxy_url, "https": proxy_url})
        print("Proxy kullan\u0131l\u0131yor (T\u00fcrkiye \u00e7\u0131k\u0131\u015f\u0131).")

    all_posts: list[JobPosting] = []
    errors: list[str] = []
    per_source: dict[str, int] = {}

    for src in config.get("sources", []):
        name = src.get("name")
        if not src.get("enabled", True):
            continue
        mod = SOURCE_MODULES.get(name)
        if not mod:
            errors.append(f"Bilinmeyen kaynak mod\u00fcl\u00fc: {name}")
            continue
        try:
            posts, src_errors = mod.fetch(config, session)
            per_source[name] = len(posts)
            all_posts.extend(posts)
            for e in src_errors:
                errors.append(f"[{name}] {e}")
        except Exception as e:
            per_source[name] = 0
            errors.append(f"[{name}] beklenmeyen hata: {e.__class__.__name__}: {e}")

    # de-dup by uid
    uniq: dict[str, JobPosting] = {}
    for p in all_posts:
        uniq[p.uid()] = p
    return list(uniq.values()), errors, per_source


MONTHS_TR = {
    "ocak": "01", "\u015fubat": "02", "subat": "02", "mart": "03", "nisan": "04",
    "may\u0131s": "05", "mayis": "05", "haziran": "06", "temmuz": "07", "a\u011fustos": "08",
    "agustos": "08", "eyl\u00fcl": "09", "eylul": "09", "ekim": "10", "kas\u0131m": "11",
    "kasim": "11", "aral\u0131k": "12", "aralik": "12",
}
ORG_STOP = {"ve", "ile", "bir", "the", "kamu", "kurumu", "genel", "bakanl\u0131\u011f\u0131", "ba\u015fkanl\u0131\u011f\u0131"}


def _end_date_key(text: str) -> str:
    """Son ba vuru tarihini GG.AA bi iminde normalize eder."""
    t = fold_tr(text or "")
    iso = re.findall(r"(\d{4})-(\d{2})-(\d{2})", t)
    if iso:
        y, m, d = iso[-1]
        return f"{d}.{m}"
    dmy = re.findall(r"\b(\d{1,2})[./](\d{1,2})[./](\d{2,4})\b", t)
    if dmy:
        d, m, _ = dmy[-1]
        return f"{int(d):02d}.{int(m):02d}"
    dm = re.findall(r"\b(\d{1,2})\s+([a-z]+)", t)
    dates = []
    for d, mon in dm:
        if mon in MONTHS_TR and 1 <= int(d) <= 31:
            dates.append(f"{int(d):02d}.{MONTHS_TR[mon]}")
    return dates[-1] if dates else ""


def _single_count(text: str) -> str:
    m = re.fullmatch(r"\s*(\d{1,4})\s*ki\u015fi\s*", fold_tr(text or ""))
    return m.group(1) if m else ""


def _title_tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z\u00e7\u011f\u0131\u00f6\u015f\u00fc0-9]{4,}", fold_tr(text or "")) if w not in ORG_STOP}


def dedupe_cross_source(posts: list[dict[str, Any]], cities: list[str] | None = None) -> list[dict[str, Any]]:
    """Ayn  ilan  birden fazla kaynaktan gelirse tek bir kart olarak g sterir."""
    unique: list[dict[str, Any]] = []
    for p in posts:
        card = build_card(p, cities)
        city = fold_tr(card["sehir"]).replace(" (il)", "")
        date = _end_date_key(card["son_basvuru"])
        count = _single_count(card["adet"])
        org_words = [w for w in re.findall(r"[a-z\u00e7\u011f\u0131\u00f6\u015f\u00fc0-9]{3,}", fold_tr(card["kurum"])) if w not in ORG_STOP]
        org_core = " ".join(org_words[:2])
        p_tokens = _title_tokens(p.get("title") or "")
        dup = False
        for q in unique:
            qc = q["_card"]
            q_city = fold_tr(qc["sehir"]).replace(" (il)", "")
            q_date = _end_date_key(qc["son_basvuru"])
            q_count = _single_count(qc["adet"])
            if city != q_city:
                continue
            # Tarih yoksa e le tirme yapma (yanl   birle tirme riski)
            if not date or not q_date or date != q_date:
                continue
            if count and q_count and count != q_count:
                continue
            q_words = [w for w in re.findall(r"[a-z\u00e7\u011f\u0131\u00f6\u015f\u00fc0-9]{3,}", fold_tr(qc["kurum"])) if w not in ORG_STOP]
            q_org = " ".join(q_words[:2])
            if org_core == q_org or (org_core and q_org and (org_core.startswith(q_org) or q_org.startswith(org_core))):
                dup = True
                break
            q_tokens = _title_tokens(q.get("title") or "")
            if p_tokens and q_tokens:
                overlap = len(p_tokens & q_tokens) / min(len(p_tokens), len(q_tokens))
                if overlap >= 0.6:
                    dup = True
                    break
        if dup:
            continue
        p["_card"] = card
        unique.append(p)
    for p in unique:
        p.pop("_card", None)
    return unique


def select_new(posts: list[dict[str, Any]], state: dict[str, Any]) -> list[dict[str, Any]]:
    seen = set(state.get("seen_ids", []))
    new_posts = [p for p in posts if p.get("id") not in seen]
    return new_posts


def main() -> int:
    run_mode = os.environ.get("RUN_MODE", "both").strip().lower()
    if run_mode not in {"both", "new", "reminder"}:
        run_mode = "both"
    config = load_config()
    state = load_state()

    all_posts, errors, per_source = collect_all(config)

    matched: list[dict[str, Any]] = []
    rejected_reasons: dict[str, int] = {}
    for p in all_posts:
        ok, reason = matches_filters(p, config)
        if ok:
            matched.append(p.to_dict())
        else:
            rejected_reasons[reason] = rejected_reasons.get(reason, 0) + 1

    # Ayn  ilan birden fazla kaynakta varsa tek mesaj g nder
    matched = dedupe_cross_source(matched, config.get("filters", {}).get("cities", []))

    only_new = bool(config.get("notification", {}).get("only_new", True))
    seen_ids = set(state.get("seen_ids", []))
    # Daha  nce g nderilmi  ama ba vurusu h l  a  k ilanlar (son g n hat rlatmas )
    active_old_posts = [p for p in matched if p.get("id") in seen_ids] if only_new else []
    new_posts = select_new(matched, state) if only_new else matched

    if run_mode == "new":
        active_old_posts = []
    elif run_mode == "reminder":
        new_posts = []

    # sort: deadline/city/title for stable output
    def sort_key(x: dict[str, Any]):
        return (x.get("deadline") or "9999-99-99", fold_tr(x.get("city") or ""), fold_tr(x.get("title") or ""))
    new_posts.sort(key=sort_key)
    matched.sort(key=sort_key)

    # Detay  zetlerini ekle ( zel  artlar, KPSS, e itim, kontenjan, ba vuru)
    cities = config.get("filters", {}).get("cities", [])
    def ensure_summary(p: dict[str, Any]) -> None:
        extra = p.get("extra") or {}
        summary = list(p.get("summary") or extra.get("summary") or [])
        if not summary:
            summary = summarize_requirements(p.get("description") or "", cities)
        scores = extra.get("p94_scores") or []
        if len(scores) > 1:
            limit = config.get("filters", {}).get("kpss", {}).get("max_min_score", 62.17696)
            over = [s for s in scores if s > limit]
            note = "P94 taban puanlar\u0131: " + ", ".join(str(s) for s in scores)
            if over:
                note += f" (D\u0130KKAT: {', '.join(str(s) for s in over)} > puan\u0131n\u0131z)"
            summary.insert(0, note)
        p["summary"] = summary[:10]

    for p in matched:
        ensure_summary(p)
    for p in new_posts:
        ensure_summary(p)

    # Telegram mesaj s n r  / sel bask n   nlemi:  al  t rma ba  na en fazla 25 ilan
    deferred = 0
    if len(new_posts) > 25:
        deferred = len(new_posts) - 25
        new_posts = new_posts[:25]

    run_at = now_iso()
    stats = {
        "run_at": run_at,
        "total_found": len(all_posts),
        "matched": len(matched),
        "new": len(new_posts),
        "deferred": deferred,
        "per_source": per_source,
    }

    # Console log (useful for Actions logs)
    print(json.dumps({"stats": stats, "rejected_reasons": rejected_reasons, "error_count": len(errors)}, ensure_ascii=False))

    # Her ilan i in k sa Telegram kart  + aktif eski ilanlar n son g n listesi
    if run_mode == "reminder":
        messages = format_deadline_reminder_messages(active_old_posts, cities)
        if errors:
            messages.append("\u26a0\ufe0f Baz\u0131 kaynaklara \u015fu an ula\u015f\u0131lamad\u0131. Detay: Actions logu.")
    elif run_mode == "new":
        # Saatlik taramada yalnizca yeni ilan varsa mesaj gonder
        messages = build_card_messages(new_posts, [], stats, cities, []) if new_posts else []
    else:
        messages = build_card_messages(new_posts, errors, stats, cities, active_old_posts)

    dry_run = os.environ.get("DRY_RUN", "").lower() in {"1", "true", "yes"}
    send_ok = len(messages) == 0
    sent_ids: list[str] = []
    if dry_run:
        print("DRY_RUN=1 -> Telegram g\u00f6nderimi atland\u0131.")
        for msg in messages:
            print(msg)
            print("---")
        send_ok = True
    else:
        import time

        # Mesaj s ras : ba l k (varsa), ilan kartlar , son notlar
        header_count = 1 if len(new_posts) > 1 else 0
        for idx, msg in enumerate(messages):
            try:
                if idx:
                    time.sleep(0.4)
                send_message(msg)
                if header_count <= idx < header_count + len(new_posts):
                    sent_ids.append(new_posts[idx - header_count]["id"])
                send_ok = True
            except Exception as e:
                print(f"Telegram g\u00f6nderim hatas\u0131 (mesaj {idx + 1}): {e}", file=sys.stderr)
        print(f"Telegram bildirimi g\u00f6nderildi ({len(sent_ids)}/{len(new_posts)} ilan).")

    # Yaln zca ger ekten g nderilen ilanlar "g r ld " say l r (tekrar g nderim olmaz)
    if run_mode != "reminder":
        if not dry_run and only_new and sent_ids:
            seen = list(dict.fromkeys((state.get("seen_ids") or []) + sent_ids))
            state["seen_ids"] = seen[-5000:]
        state["last_run"] = run_at
        state["last_sent_count"] = len(sent_ids)
        state["last_stats"] = stats
        state["last_errors"] = errors[:50]
        save_json(STATE_PATH, state)

    # Bir mesaj bile ba ar s z olduysa Actions'ta hata g r ns n
    if not send_ok or (not dry_run and len(sent_ids) < len(new_posts)):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
