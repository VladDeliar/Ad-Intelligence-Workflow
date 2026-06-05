"""Колектор Meta Ad Library API — основне джерело (Фаза 1).

Документація: GET https://graph.facebook.com/<version>/ads_archive
Повне комерційне покриття лише для ЄС/UK (через DSA). Потрібен access_token з
верифікованого Meta-developer app. Paused-оголошення зникають миттєво — історичного
архіву немає (див. SOP.md, розділ 8).

Режим --mock читає collectors/sample_ads.json і не звертається до мережі, тож
весь пайплайн можна продемонструвати без токена й верифікації.
"""
from __future__ import annotations

import json
import time
from datetime import date, datetime
from typing import Iterable, Optional

from config import FIXTURES, settings
from models import RawAd, Source

GRAPH_URL = "https://graph.facebook.com"

# Поля, які реально віддає API для ЄС/DSA-оголошень.
_FIELDS = ",".join([
    "id", "page_id", "page_name",
    "ad_creation_time", "ad_delivery_start_time", "ad_delivery_stop_time",
    "ad_creative_bodies", "ad_creative_link_titles",
    "ad_creative_link_captions", "ad_creative_link_descriptions",
    "ad_snapshot_url", "publisher_platforms",
])


def _parse_date(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return datetime.strptime(value[:10], "%Y-%m-%d").date()
        except ValueError:
            return None


def _first(value) -> Optional[str]:
    """API повертає *_bodies/_titles як списки — беремо перший непорожній."""
    if isinstance(value, list):
        for item in value:
            if item:
                return str(item)
        return None
    return value


class MetaAdLibraryCollector:
    def __init__(self, token: Optional[str] = None, version: Optional[str] = None):
        self.token = token or settings.meta_token
        self.version = version or settings.meta_api_version

    # ── Реальний збір ──────────────────────────────────────────────
    def search(
        self,
        search_terms: Iterable[str],
        countries: Iterable[str],
        max_pages: Optional[int] = None,
    ) -> list[RawAd]:
        """Збирає активні оголошення по термінах і ринках з пагінацією."""
        if not self.token:
            raise RuntimeError(
                "META_TOKEN не заданий. Використай --mock або заповни .env."
            )
        import requests  # лазі-імпорт: mock-режим не потребує requests

        max_pages = max_pages or settings.max_pages_per_term
        search_terms = list(search_terms)
        countries = list(countries)
        out: dict[str, RawAd] = {}
        for country in countries:
            for term in search_terms:
                params = {
                    "access_token": self.token,
                    "ad_reached_countries": json.dumps([country]),
                    "ad_active_status": "ACTIVE",
                    "ad_type": "ALL",
                    "search_terms": term,
                    "fields": _FIELDS,
                    "limit": settings.meta_page_size,
                }
                url = f"{GRAPH_URL}/{self.version}/ads_archive"
                for _ in range(max_pages):
                    data = self._get_with_backoff(requests, url, params)
                    for raw in data.get("data", []):
                        ad = self._parse(raw, country)
                        if ad:
                            out[ad.ad_id] = ad  # дедуп по ad_id уже тут
                    nxt = data.get("paging", {}).get("next")
                    if not nxt:
                        break
                    url, params = nxt, None  # next містить повний URL
                print(f"  [збір] {country}/{term}: всього {len(out)} унікальних оголошень",
                      flush=True)
        return list(out.values())

    @staticmethod
    def _get_with_backoff(requests, url: str, params, retries: int = 4) -> dict:
        delay = 2.0
        resp = None
        for attempt in range(retries):
            try:
                resp = requests.get(url, params=params, timeout=30)
            except requests.exceptions.RequestException as e:
                # Мережевий збій (timeout/ConnectionError) — той самий backoff;
                # на останній спробі піднімаємо зрозумілий RuntimeError.
                if attempt == retries - 1:
                    raise RuntimeError(f"Meta API недоступний (мережа): {e}") from e
                time.sleep(delay)
                delay *= 2
                continue
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (429, 500, 502, 503):  # rate-limit / тимчасове
                time.sleep(delay)
                delay *= 2
                continue
            raise RuntimeError(MetaAdLibraryCollector._explain_error(resp))
        raise RuntimeError(MetaAdLibraryCollector._explain_error(resp))

    @staticmethod
    def _explain_error(resp) -> str:
        """Витягує зрозуміле повідомлення Meta замість голого HTTPError."""
        try:
            err = resp.json().get("error", {})
        except Exception:
            return f"Meta API HTTP {resp.status_code}: {resp.text[:300]}"
        msg = err.get("message", "")
        code = err.get("code")
        hint = ""
        if code == 10 or "permission" in msg.lower():
            hint = (
                "\n  → Схоже, верифікація особи/локації не завершена. Доступ до Ad "
                "Library дає підтвердження на https://facebook.com/ID (особа + країна). "
                "Перевір статус там; після схвалення згенеруй НОВИЙ токен."
            )
        elif code == 190:
            hint = "\n  → Токен недійсний/прострочений. Згенеруй новий у Graph API Explorer."
        elif code == 100 and "must be an array" in msg.lower():
            hint = "\n  → Формат параметра-списку; ad_reached_countries має бути JSON-масивом."
        return f"Meta API error (code {code}): {msg}{hint}"

    @staticmethod
    def _parse(raw: dict, market: str) -> Optional[RawAd]:
        ad_id = raw.get("id")
        if not ad_id:
            return None
        # ВАЖЛИВО: НЕ беремо ad_snapshot_url від Meta — він має вигляд
        # .../render_ad/?id=...&access_token=ТОКЕН і злив би токен у Google Sheet.
        # Будуємо чисте публічне посилання з ad_id — працює без токена, безпечно шарити.
        return RawAd(
            ad_id=str(ad_id),
            page_id=str(raw.get("page_id", "")),
            page_name=raw.get("page_name", "") or "",
            market=market,
            snapshot_url=f"https://www.facebook.com/ads/library/?id={ad_id}",
            creative_body=_first(raw.get("ad_creative_bodies")) or "",
            link_title=_first(raw.get("ad_creative_link_titles")),
            link_caption=_first(raw.get("ad_creative_link_captions")),
            link_description=_first(raw.get("ad_creative_link_descriptions")),
            publisher_platforms=raw.get("publisher_platforms", []) or [],
            delivery_start=_parse_date(raw.get("ad_delivery_start_time")),
            delivery_stop=_parse_date(raw.get("ad_delivery_stop_time")),
            source=Source.meta_api,
        )

    # ── Mock (offline-демо) ────────────────────────────────────────
    @staticmethod
    def load_mock() -> list[RawAd]:
        rows = json.loads(FIXTURES.read_text(encoding="utf-8"))
        ads: list[RawAd] = []
        for r in rows:
            ads.append(RawAd(
                ad_id=r["ad_id"],
                page_id=r["page_id"],
                page_name=r["page_name"],
                market=r["market"],
                snapshot_url=r.get("snapshot_url"),
                creative_body=r.get("creative_body", ""),
                link_title=r.get("link_title"),
                link_caption=r.get("link_caption"),
                link_description=r.get("link_description"),
                publisher_platforms=r.get("publisher_platforms", []),
                delivery_start=_parse_date(r.get("delivery_start")),
                delivery_stop=_parse_date(r.get("delivery_stop")),
                source=Source.mock,
            ))
        return ads
