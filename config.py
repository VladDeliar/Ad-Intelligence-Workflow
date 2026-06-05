"""Центральна конфігурація workflow.

Усі параметри, які треба міняти при повторенні для іншої ніші/ринку, зібрані тут
(див. SOP.md, розділ 9). Значення беруться з .env, з розумними дефолтами.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

# Windows-консоль за замовчуванням cp1252 — примусово UTF-8 для будь-якого entrypoint
# (main.py, scheduler.py, notify.py), щоб не падати на кирилиці/емодзі.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    except Exception:
        pass

# .env підвантажуємо, якщо встановлено python-dotenv; інакше беремо системне оточення.
try:
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover - dotenv опційний
    pass

ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "output"
STATE_DIR = ROOT / ".state"
FIXTURES = ROOT / "collectors" / "sample_ads.json"


def _get(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


@dataclass
class BrandCriteria:
    """Що рахуємо за «активно запускає рекламу» (узгоджено в плані)."""

    min_active_ads: int = 5
    min_distinct_creatives: int = 3
    min_days_running: int = 14  # хоча б один креатив має працювати стільки днів


@dataclass
class Settings:
    # ── Ніша / ринки (міняй це при повторенні) ──
    niche: str = "skincare/serum"
    markets: tuple[str, ...] = ("GB", "DE")  # повне DSA-покриття комерції
    search_terms: tuple[str, ...] = (
        "serum",
        "skincare",
        "retinol",
        "vitamin c serum",
        "hyaluronic acid",
        "anti aging",
    )
    # Ручний seed-список page_id як альтернатива дискаверу через search_terms.
    seed_page_ids: tuple[str, ...] = ()

    criteria: BrandCriteria = field(default_factory=BrandCriteria)

    # ── AI ──
    llm_provider: str = _get("LLM_PROVIDER", "mock")  # gemini | anthropic | openai | mock
    anthropic_api_key: str = _get("ANTHROPIC_API_KEY")
    openai_api_key: str = _get("OPENAI_API_KEY")
    gemini_api_key: str = _get("GEMINI_API_KEY")
    anthropic_model: str = _get("ANTHROPIC_MODEL", "claude-haiku-4-5")
    openai_model: str = _get("OPENAI_MODEL", "gpt-4o-mini")
    gemini_model: str = _get("GEMINI_MODEL", "gemini-2.5-flash")
    confidence_threshold: float = float(_get("CONFIDENCE_THRESHOLD", "0.7") or 0.7)

    # ── Meta API ──
    meta_token: str = _get("META_TOKEN")
    meta_api_version: str = "v21.0"
    meta_page_size: int = 50  # ліміт на сторінку пагінації
    max_pages_per_term: int = int(_get("MAX_PAGES_PER_TERM", "3") or 3)  # стоп-кран збору

    # ── Обсяг (щоб не молотити тисячі оголошень) ──
    # Ціль deliverable — 40–80 креативів. Обмежуємо і збір, і к-сть AI-викликів.
    max_brands: int = int(_get("MAX_BRANDS", "20") or 20)
    max_ads_extract: int = int(_get("MAX_ADS_EXTRACT", "80") or 80)

    # ── Google Sheets ──
    google_sa_json: str = _get("GOOGLE_SA_JSON")
    google_sheet_id: str = _get("GOOGLE_SHEET_ID")

    # ── Telegram ──
    telegram_bot_token: str = _get("TELEGRAM_BOT_TOKEN")
    telegram_chat_id: str = _get("TELEGRAM_CHAT_ID")

    # ── Планувальник (--serve) ──
    refresh_every_days: int = int(_get("REFRESH_EVERY_DAYS", "7") or 7)  # інтервал рефрешу
    timezone: str = _get("TIMEZONE", "Europe/Kyiv")

    @property
    def sheets_enabled(self) -> bool:
        return bool(self.google_sa_json and self.google_sheet_id)

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.telegram_bot_token and self.telegram_chat_id)


settings = Settings()
