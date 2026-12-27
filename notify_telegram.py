from __future__ import annotations

import os
from typing import Any

import requests

from sources.common import request_with_retry
from sources.details import build_card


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


def format_card(p: dict[str, Any], index: int = 1, cities: list[str] | None = None) -> str:
    """İlan başına kısa, sade Telegram kartı."""
    c = build_card(p, cities)
    lines = [f"📌 Yeni İlan #{index}" if index else "📌 Yeni İlan", ""]
    lines.append(f"🏛 Kurum: {c['kurum']}")
    lines.append(f"👥 Alım: {c['adet']}")
    lines.append(f"📄 Tür: {c['tur']}")
    lines.append(f"🛠 Meslek / Hizmet: {c['meslek']}")
    lines.append(f"📍 Şehir: {c['sehir']}")
    if c["sartlar"]:
        lines.append("✅ Özel şartlar: " + " • ".join(c["sartlar"][:3]))
    if c["kpss"]:
        lines.append(f"🎓 {c['kpss']}")
    if c["son_basvuru"]:
        lines.append(f"📅 Son başvuru: {c['son_basvuru']}")
    if c["link"]:
        lines.append("")
        lines.append(f"🔗 Başvuru / Detay: {c['link']}")
    return "\n".join(lines)


def build_card_messages(
    new_posts: list[dict[str, Any]],
    errors: list[str],
    stats: dict[str, Any],
    cities: list[str] | None = None,
) -> list[str]:
    """Her ilan için ayrı kısa mesaj üretir."""
    messages: list[str] = []
    if new_posts:
        if len(new_posts) > 1:
            messages.append(f"🔔 {len(new_posts)} yeni kamu ilanı")
        for i, p in enumerate(new_posts, start=1):
            messages.append(format_card(p, i, cities))
        if stats.get("deferred"):
            messages.append(f"ℹ️ {stats['deferred']} ilan sonraki çalıştırmaya bırakıldı.")
    else:
        messages.append("Bugün kriterlere uyan yeni ilan yok.")

    if errors:
        messages.append("⚠️ Bazı kaynaklara şu an ulaşılamadı. Detay: Actions logu.")
    return messages


def format_posting(p: dict[str, Any], index: int) -> str:
    """Eski tek metin biçimi (uyumluluk için)."""
    return format_card(p, index)


def build_summary_message(new_posts: list[dict[str, Any]], errors: list[str], stats: dict[str, Any]) -> str:
    """Eski arayüz (uyumluluk için)."""
    return "\n\n".join(build_card_messages(new_posts, errors, stats))
