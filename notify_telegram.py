from __future__ import annotations

import os
from typing import Any

import requests

from sources.common import request_with_retry


TELEGRAM_API = "https://api.telegram.org"


def _get_credentials() -> tuple[str, str]:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN eksik (ortam değişkeni / GitHub Secret).")
    if not chat_id:
        raise RuntimeError("TELEGRAM_CHAT_ID eksik (ortam değişkeni / GitHub Secret).")
    return token, chat_id


def _chunk(text: str, limit: int = 3800) -> list[str]:
    # Telegram message limit is 4096 chars; keep margin.
    if len(text) <= limit:
        return [text]
    parts: list[str] = []
    current = ""
    for line in text.split("\n"):
        candidate = (current + "\n" + line) if current else line
        if len(candidate) > limit:
            if current:
                parts.append(current)
            if len(line) > limit:
                for i in range(0, len(line), limit):
                    parts.append(line[i : i + limit])
                current = ""
            else:
                current = line
        else:
            current = candidate
    if current:
        parts.append(current)
    return parts


def send_message(text: str, disable_preview: bool = True) -> list[dict[str, Any]]:
    token, chat_id = _get_credentials()
    url = f"{TELEGRAM_API}/bot{token}/sendMessage"
    results = []
    for part in _chunk(text):
        resp = request_with_retry(
            requests.Session(),
            "POST",
            url,
            json={
                "chat_id": chat_id,
                "text": part,
                "disable_web_page_preview": disable_preview,
            },
        )
        if not resp.ok:
            raise RuntimeError(f"Telegram API hatası: HTTP {resp.status_code} - {resp.text[:300]}")
        data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(f"Telegram API hatası: {data}")
        results.append(data)
    return results


def format_posting(p: dict[str, Any], index: int) -> str:
    title = p.get("title") or "(başlıksız)"
    org = p.get("organization") or "-"
    city = p.get("city") or "-"
    emp = p.get("employment_type") or "-"
    kpss = p.get("kpss_type") or "P94"
    min_score = p.get("min_score")
    score_txt = f"{min_score}" if min_score is not None else "belirtilmemiş"
    deadline = p.get("deadline") or "-"
    url = p.get("url") or "-"
    source = p.get("source") or "-"
    lines = [
        f"{index}. {title}",
        f"   Kurum: {org}",
        f"   Şehir: {city} | Tür: {emp}",
        f"   KPSS: {kpss} | Min puan: {score_txt}",
        f"   Son başvuru: {deadline}",
        f"   Kaynak: {source}",
        f"   Link: {url}",
    ]
    summary = p.get("summary") or []
    if summary:
        lines.append("   Detay özeti (özel şartlar):")
        for item in summary[:8]:
            lines.append(f"    • {item}")
    return "\n".join(lines)


def build_summary_message(new_posts: list[dict[str, Any]], errors: list[str], stats: dict[str, Any]) -> str:
    header = (
        "Kamu ilan taraması (P94, yeni ilanlar)\n"
        f"Tarih (UTC): {stats.get('run_at','-')}\n"
        f"Toplam bulunan: {stats.get('total_found',0)} | Filtreye uyan: {stats.get('matched',0)} | Yeni: {len(new_posts)}\n"
        + (f"({stats.get('deferred',0)} ilan sonraki çalıştırmaya bırakıldı)\n" if stats.get('deferred') else "")
    )
    lines = [header]
    if new_posts:
        lines.append("Uygun yeni ilanlar:")
        for i, p in enumerate(new_posts, start=1):
            lines.append(format_posting(p, i))
    else:
        lines.append("Bugün kriterlere uyan yeni ilan yok.")

    if errors:
        lines.append("")
        lines.append("Kaynak notları/hatalar:")
        for e in errors[:10]:
            lines.append(f"- {e[:300]}")
        if len(errors) > 10:
            lines.append(f"- (+{len(errors)-10} hata daha)")
    return "\n".join(lines)
