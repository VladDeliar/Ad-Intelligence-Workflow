"""Дедуп (Фаза 3) + стан між запусками для діф-алертів (Фаза 4).

Три рівні дедупу:
1. Твердий — по ad_id (унікальний ключ оголошення).
2. М'який — по sha1(normalize(creative_text)): ловить ОДНАКОВУ копію, що йде під
   різними ad_id у різних плейсментах.
3. snapshot_url — додаткова страховка.

Стан попереднього запуску (ad_ids, page_ids) зберігаємо в .state/seen.json, щоб
порахувати діф «новий бренд / новий креатив / зник» для Telegram-алерту.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Iterable

from config import STATE_DIR
from models import RawAd

_WS = re.compile(r"\s+")
_PUNCT = re.compile(r"[^\w\s%-]", re.UNICODE)


def normalize_text(text: str) -> str:
    text = (text or "").lower().strip()
    text = _PUNCT.sub(" ", text)
    return _WS.sub(" ", text).strip()


def text_hash(text: str) -> str:
    return hashlib.sha1(normalize_text(text).encode("utf-8")).hexdigest()


class Deduper:
    def __init__(self, state_path: Path | None = None):
        self.state_path = state_path or (STATE_DIR / "seen.json")
        self._prev = self._load()

    def _load(self) -> dict:
        if self.state_path.exists():
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        return {"ad_ids": [], "page_ids": []}

    # ── Дедуп у межах одного запуску ───────────────────────────────
    def dedup(self, ads: Iterable[RawAd]) -> tuple[list[RawAd], int]:
        seen_ids: set[str] = set()
        seen_hashes: set[str] = set()
        seen_urls: set[str] = set()
        unique: list[RawAd] = []
        removed = 0
        for ad in ads:
            h = text_hash(ad.creative_body)
            url = ad.snapshot_url or ""
            is_dup_text = bool(ad.creative_body.strip()) and h in seen_hashes
            is_dup_url = bool(url) and url in seen_urls
            if ad.ad_id in seen_ids or is_dup_text or is_dup_url:
                removed += 1
                continue
            seen_ids.add(ad.ad_id)
            if ad.creative_body.strip():
                seen_hashes.add(h)
            if url:
                seen_urls.add(url)
            unique.append(ad)
        return unique, removed

    # ── Діф проти попереднього запуску ─────────────────────────────
    def diff(self, ads: Iterable[RawAd]) -> dict:
        ads = list(ads)
        cur_ids = {a.ad_id for a in ads}
        cur_pages = {a.page_id for a in ads}
        prev_ids = set(self._prev.get("ad_ids", []))
        prev_pages = set(self._prev.get("page_ids", []))
        new_brand_ids = cur_pages - prev_pages
        return {
            "new_ads": sorted(cur_ids - prev_ids),
            "disappeared_ads": sorted(prev_ids - cur_ids),
            "new_brands": sorted(
                {a.page_name for a in ads if a.page_id in new_brand_ids}
            ),
            "is_first_run": not prev_ids,
        }

    def save_state(self, ads: Iterable[RawAd]) -> None:
        ads = list(ads)
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "ad_ids": sorted({a.ad_id for a in ads}),
            "page_ids": sorted({a.page_id for a in ads}),
        }
        self.state_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
