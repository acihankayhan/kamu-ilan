from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import requests

from sources.common import JobPosting, contains_any, detect_city, extract_p94_info, fold_tr, now_iso, summarize_requirements
from sources import kariyerkapisi, ilan_gov_tr, kamuilan, iskur, resmigazete, yerelyonetimler
from notify_telegram import build_summary_message, send_message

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
    blob = " ".join([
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
        return False, "P94 dÄ±ÅŸÄ±/tespit edilemedi"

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
                return False, "ÅŸehir eÅŸleÅŸmedi"
        else:
            # normalize ok
            pass

    # Keyword filter
    if keywords and not contains_any(blob, keywords):
        return False, "anahtar kelime eÅŸleÅŸmedi"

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
    # Ä°steÄŸe baÄŸlÄ± TÃ¼rkiye Ã§Ä±kÄ±ÅŸlÄ± proxy (GitHub Secret: PROXY_URL)
    proxy_url = os.environ.get("PROXY_URL", "").strip()
    if proxy_url:
        session.proxies.update({"http": proxy_url, "https": proxy_url})
        print("Proxy kullanÄ±lÄ±yor (TÃ¼rkiye Ã§Ä±kÄ±ÅŸÄ±).")
        # Gecici tanilama (proxy ile cikis ve ana sayfa durumu)
        from urllib.parse import urlparse
        p = urlparse(proxy_url)
        print(f"[diag] proxy host={p.hostname} port={p.port} user={bool(p.username)} pass={bool(p.password)}")
        print("[diag] env proxy keys:", [k for k in sorted(os.environ) if "PROXY" in k.upper()])
        pr = {"http": proxy_url, "https": proxy_url}
        for name, url, hdrs in [
            ("ipify", "https://api.ipify.org", None),
            ("kamuilan", "https://kamuilan.sbb.gov.tr/", kamuilan.DEFAULT_HEADERS),
            ("kariyerkapisi", "https://api.kariyerkapisi.gov.tr/api/ilan/GetIseAlimPage", None),
        ]:
            try:
                rr = requests.get(url, proxies=pr, headers=hdrs, timeout=20) if name != "kariyerkapisi" else requests.post(
                    url, proxies=pr, headers=kariyerkapisi.DEFAULT_HEADERS,
                    json={"krM_ID": 0, "searchText": "", "il": "0", "ilanTuru": "0"}, timeout=20,
                )
                print(f"[diag] {name} {rr.status_code} server={rr.headers.get('Server')} len={len(rr.content)}")
            except Exception as e:
                print(f"[diag] {name} FAIL {type(e).__name__}")

    all_posts: list[JobPosting] = []
    errors: list[str] = []
    per_source: dict[str, int] = {}

    for src in config.get("sources", []):
        name = src.get("name")
        if not src.get("enabled", True):
            continue
        mod = SOURCE_MODULES.get(name)
        if not mod:
            errors.append(f"Bilinmeyen kaynak modÃ¼lÃ¼: {name}")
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


def select_new(posts: list[dict[str, Any]], state: dict[str, Any]) -> list[dict[str, Any]]:
    seen = set(state.get("seen_ids", []))
    new_posts = [p for p in posts if p.get("id") not in seen]
    return new_posts


def main() -> int:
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

    only_new = bool(config.get("notification", {}).get("only_new", True))
    new_posts = select_new(matched, state) if only_new else matched

    # sort: deadline/city/title for stable output
    def sort_key(x: dict[str, Any]):
        return (x.get("deadline") or "9999-99-99", fold_tr(x.get("city") or ""), fold_tr(x.get("title") or ""))
    new_posts.sort(key=sort_key)
    matched.sort(key=sort_key)

    # Detay Ã¶zetlerini ekle (Ã¶zel ÅŸartlar, KPSS, eÄŸitim, kontenjan, baÅŸvuru)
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
            note = "P94 taban puanlarÄ±: " + ", ".join(str(s) for s in scores)
            if over:
                note += f" (DÄ°KKAT: {', '.join(str(s) for s in over)} > puanÄ±nÄ±z)"
            summary.insert(0, note)
        p["summary"] = summary[:10]

    for p in matched:
        ensure_summary(p)
    for p in new_posts:
        ensure_summary(p)

    # Telegram mesaj sÄ±nÄ±rÄ± / sel baskÄ±nÄ± Ã¶nlemi: Ã§alÄ±ÅŸtÄ±rma baÅŸÄ±na en fazla 25 ilan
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

    # Build and send Telegram message
    message = build_summary_message(new_posts, errors, stats)

    dry_run = os.environ.get("DRY_RUN", "").lower() in {"1", "true", "yes"}
    send_ok = False
    send_error = None
    if dry_run:
        print("DRY_RUN=1 -> Telegram gÃ¶nderimi atlandÄ±.")
        print(message)
        send_ok = True
    else:
        try:
            send_message(message)
            send_ok = True
            print("Telegram bildirimi gÃ¶nderildi.")
        except Exception as e:
            send_error = f"{e.__class__.__name__}: {e}"
            print(f"Telegram gÃ¶nderim hatasÄ±: {send_error}", file=sys.stderr)

    # Update state only if actually sent (dry run / hata durumunda ilanlar "yeni" kalÄ±r)
    if send_ok and not dry_run and only_new:
        seen = list(dict.fromkeys((state.get("seen_ids") or []) + [p["id"] for p in new_posts]))
        # cap to avoid unbounded growth
        state["seen_ids"] = seen[-5000:]
    state["last_run"] = run_at
    state["last_sent_count"] = len(new_posts)
    state["last_stats"] = stats
    state["last_errors"] = errors[:50]
    save_json(STATE_PATH, state)

    # Exit non-zero on send failure so Actions shows failure (but state was saved safely above)
    if not send_ok:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
