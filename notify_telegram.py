# NOTIFY_V20261227_CARD_ASCII_OK
from __future__ import annotations

import os
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

import requests

from sources.common import fold_tr, normalize_text, request_with_retry
from sources.details import build_card


TELEGRAM_API = "https://api.telegram.org"


def _get_credentials() -> tuple[str, str]:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN eksik (ortam de\u011fi\u015fkeni / GitHub Secret).")
    if not chat_id:
        raise RuntimeError("TELEGRAM_CHAT_ID eksik (ortam de\u011fi\u015fkeni / GitHub Secret).")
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
            raise RuntimeError(f"Telegram API hatas\u0131: HTTP {resp.status_code} - {resp.text[:300]}")
        data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(f"Telegram API hatas\u0131: {data}")
        results.append(data)
    return results


MONTHS_TR = {
    "ocak": 1, "subat": 2, "mart": 3, "nisan": 4, "mayis": 5, "haziran": 6,
    "temmuz": 7, "agustos": 8, "eylul": 9, "ekim": 10, "kasim": 11, "aralik": 12,
}


def _today_tr() -> date:
    return datetime.now(timezone(timedelta(hours=3))).date()


def _deadline_date(text: str, today: date) -> date | None:
    """Son ba vuru metninden biti  tarihini   kar r (ayl k aral kta son tarih)."""
    t = fold_tr(text or "")
    iso = re.findall(r"(\d{4})-(\d{2})-(\d{2})", t)
    if iso:
        y, m, d = (int(x) for x in iso[-1])
        try:
            return date(y, m, d)
        except ValueError:
            pass
    dmy = re.findall(r"\b(\d{1,2})[./](\d{1,2})[./](\d{2,4})\b", t)
    if dmy:
        d, m, y = (int(x) for x in dmy[-1])
        if y < 100:
            y += 2000
        try:
            return date(y, m, d)
        except ValueError:
            pass
    dm = re.findall(r"\b(\d{1,2})\s+([a-z\u00e7\u011f\u0131\u00f6\u015f\u00fc]+)", t)
    found = [(int(d), MONTHS_TR[mon]) for d, mon in dm
             if mon in MONTHS_TR and 1 <= int(d) <= 31]
    if found:
        d, m = found[-1]
        for y in (today.year, today.year + 1):
            try:
                dt = date(y, m, d)
            except ValueError:
                continue
            if dt >= today - timedelta(days=1):
                return dt
    return None


def days_left(deadline: str, today: date | None = None) -> int | None:
    """Son ba vuruya kalan g n say s  (tarih yoksa None)."""
    today = today or _today_tr()
    dt = _deadline_date(deadline, today)
    return (dt - today).days if dt else None


def _remaining_label(deadline: str, today: date | None = None) -> str:
    left = days_left(deadline, today)
    if left is None:
        return ""
    if left < 0:
        return ""
    if left == 0:
        return "Bug\u00fcn bitiyor"
    if left == 1:
        return "Son 1 g\u00fcn kald\u0131"
    return f"{left} g\u00fcn kald\u0131"


def format_deadline_reminder_messages(
    active_old_posts: list[dict[str, Any]],
    cities: list[str] | None = None,
    today: date | None = None,
) -> list[str]:
    """Aktif eski ilanlar i in yeni ilanlarla ayn  bilgi kart  (en yak  n once)."""
    today = today or _today_tr()
    rows: list[tuple[int, dict[str, Any]]] = []
    for p in active_old_posts:
        c = build_card(p, cities)
        left = days_left(c["son_basvuru"], today)
        if left is None or left < 0:
            continue
        rows.append((left, p))
    rows.sort(key=lambda x: x[0])
    return [
        format_card(p, i, cities, header=f"\u23f3 Aktif \u0130lan #{i}")
        for i, (_, p) in enumerate(rows, 1)
    ]


def format_deadline_reminder(
    active_old_posts: list[dict[str, Any]],
    cities: list[str] | None = None,
    today: date | None = None,
) -> str:
    """Eski aray z (uyumluluk i in)."""
    return "\n---\n".join(format_deadline_reminder_messages(active_old_posts, cities, today))


def format_card(
    p: dict[str, Any],
    index: int = 1,
    cities: list[str] | None = None,
    header: str | None = None,
) -> str:
    """ lan ba  na k sa, sade Telegram kart ."""
    c = build_card(p, cities)
    lines = [header or (f"\U0001f4cc Yeni \u0130lan #{index}" if index else "\U0001f4cc Yeni \u0130lan"), ""]
    lines.append(f"\U0001f3db Kurum: {c['kurum']}")
    lines.append(f"\U0001f465 Al\u0131m: {c['adet']}")
    lines.append(f"\U0001f4c4 T\u00fcr: {c['tur']}")
    lines.append(f"\U0001f6e0 Meslek / Hizmet: {c['meslek']}")
    lines.append(f"\U0001f4cd \u015eehir: {c['sehir']}")
    if c["sartlar"]:
        lines.append("\u2705 \u00d6zel \u015fartlar: " + " \u2022 ".join(c["sartlar"][:3]))
    if c["kpss"]:
        lines.append(f"\U0001f393 {c['kpss']}")
    if c["son_basvuru"]:
        label = _remaining_label(c["son_basvuru"])
        lines.append(f"\U0001f4c5 Son ba\u015fvuru: {c['son_basvuru']}" + (f" ({label})" if label else ""))
    if c["link"]:
        lines.append("")
        lines.append(f"\U0001f517 Ba\u015fvuru / Detay: {c['link']}")
    return "\n".join(lines)


def build_card_messages(
    new_posts: list[dict[str, Any]],
    errors: list[str],
    stats: dict[str, Any],
    cities: list[str] | None = None,
    active_old_posts: list[dict[str, Any]] | None = None,
) -> list[str]:
    """Her ilan i in ayr  k sa mesaj + aktif eski ilanlar n son g n listesi."""
    messages: list[str] = []
    if new_posts:
        if len(new_posts) > 1:
            messages.append(f"\U0001f514 {len(new_posts)} yeni kamu ilan\u0131")
        for i, p in enumerate(new_posts, start=1):
            messages.append(format_card(p, i, cities))
        if stats.get("deferred"):
            messages.append(f"\u2139\ufe0f {stats['deferred']} ilan sonraki \u00e7al\u0131\u015ft\u0131rmaya b\u0131rak\u0131ld\u0131.")
    else:
        messages.append("Bug\u00fcn kriterlere uyan yeni ilan yok.")

    messages.extend(format_deadline_reminder_messages(active_old_posts or [], cities))

    if errors:
        messages.append("\u26a0\ufe0f Baz\u0131 kaynaklara \u015fu an ula\u015f\u0131lamad\u0131. Detay: Actions logu.")
    return messages


def format_posting(p: dict[str, Any], index: int) -> str:
    """Eski tek metin bi imi (uyumluluk i in)."""
    return format_card(p, index)


def build_summary_message(new_posts: list[dict[str, Any]], errors: list[str], stats: dict[str, Any]) -> str:
    """Eski aray z (uyumluluk i in)."""
    return "\n\n".join(build_card_messages(new_posts, errors, stats))
