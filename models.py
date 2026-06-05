"""Pydantic-моделі: сирий ad з API, результат AI-екстракції, фінальний рядок, бренд.

Ці моделі — контракт між шарами. Валідація AdExtraction тут і є першим (структурним)
рівнем перевірки AI-відповіді (див. SOP.md, розділ 6).
"""
from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class HookType(str, Enum):
    question = "question"
    pain = "pain"
    social_proof = "social_proof"
    curiosity = "curiosity"
    promo = "promo"
    other = "other"


class AdFormat(str, Enum):
    image = "image"
    video = "video"
    carousel = "carousel"
    unknown = "unknown"


class ReviewStatus(str, Enum):
    auto_ok = "auto_ok"
    needs_review = "needs_review"
    human_checked = "human_checked"


class Source(str, Enum):
    meta_api = "meta_api"
    apify = "apify"
    mock = "mock"


class RawAd(BaseModel):
    """Нормалізований ad з колектора (до AI-шару)."""

    ad_id: str
    page_id: str
    page_name: str
    market: str
    snapshot_url: Optional[str] = None
    creative_body: str = ""
    link_title: Optional[str] = None
    link_caption: Optional[str] = None
    link_description: Optional[str] = None
    publisher_platforms: list[str] = Field(default_factory=list)
    delivery_start: Optional[date] = None
    delivery_stop: Optional[date] = None
    source: Source = Source.meta_api

    @property
    def days_running(self) -> int:
        if not self.delivery_start:
            return 0
        end = self.delivery_stop or date.today()
        return max((end - self.delivery_start).days, 0)

    def llm_input(self) -> str:
        """Текст, який віддаємо в LLM (тільки те, що реально є в API)."""
        parts = [
            f"BODY: {self.creative_body}",
            f"LINK_TITLE: {self.link_title or ''}",
            f"LINK_DESCRIPTION: {self.link_description or ''}",
            f"PLATFORMS: {', '.join(self.publisher_platforms) or 'unknown'}",
        ]
        return "\n".join(parts)


class AdExtraction(BaseModel):
    """Строгий результат LLM. Невалідне сюди не пройде — це структурна перевірка."""

    # «не вигадуй» забезпечує промпт; зайві поля від LLM ігноруємо, а не валимо весь результат.
    model_config = {"extra": "ignore"}

    hook: Optional[str] = None
    hook_type: HookType = HookType.other
    offer: Optional[str] = None
    cta: Optional[str] = None
    angle: Optional[str] = None
    format: AdFormat = AdFormat.unknown
    language: str = "unknown"
    audience_guess: Optional[str] = None
    confidence: float = Field(ge=0.0, le=1.0)

    @field_validator("hook", "offer", "cta", "angle", "audience_guess", mode="before")
    @classmethod
    def _empty_to_none(cls, v):
        if isinstance(v, str) and not v.strip():
            return None
        return v

    @field_validator("hook_type", mode="before")
    @classmethod
    def _coerce_hook_type(cls, v):
        # Невідому категорію від LLM зводимо до 'other', а не падаємо.
        if isinstance(v, str) and v.lower() not in HookType._value2member_map_:
            return HookType.other
        return v

    @field_validator("format", mode="before")
    @classmethod
    def _coerce_format(cls, v):
        if isinstance(v, str) and v.lower() not in AdFormat._value2member_map_:
            return AdFormat.unknown
        return v

    @field_validator("confidence", mode="before")
    @classmethod
    def _clamp_confidence(cls, v):
        try:
            return min(1.0, max(0.0, float(v)))
        except (TypeError, ValueError):
            return 0.0


class AdRecord(BaseModel):
    """Один рядок вкладки Ads (RawAd + AdExtraction + статуси)."""

    ad_id: str
    brand: str
    page_id: str
    niche: str
    market: str
    snapshot_url: Optional[str]
    format: AdFormat
    language: str
    hook: Optional[str]
    hook_type: HookType
    offer: Optional[str]
    cta: Optional[str]
    angle: Optional[str]
    audience_guess: Optional[str]
    start_date: Optional[date]
    days_running: int
    status: str
    brand_active_ads: int
    ai_confidence: float
    review_status: ReviewStatus
    source: Source
    notes: str = ""

    # Порядок колонок для Sheets/CSV.
    COLUMNS: list[str] = []

    @classmethod
    def columns(cls) -> list[str]:
        return [
            "ad_id", "brand", "page_id", "niche", "market", "snapshot_url",
            "format", "language", "hook", "hook_type", "offer", "cta", "angle",
            "audience_guess", "start_date", "days_running", "status",
            "brand_active_ads", "ai_confidence", "review_status", "source", "notes",
        ]

    def as_row(self) -> list:
        out = []
        for col in self.columns():
            val = getattr(self, col)
            if isinstance(val, Enum):
                val = val.value
            elif isinstance(val, (date, datetime)):
                val = val.isoformat()
            elif val is None:
                val = ""
            out.append(val)
        return out


class BrandAgg(BaseModel):
    """Один рядок вкладки Brands."""

    brand: str
    page_id: str
    market: str
    active_ads_count: int
    distinct_creatives: int
    max_days_running: int
    first_seen: Optional[date]
    scaling_signal: str  # ✅ | ⚠️ | —
    top_hook_types: str
    verdict: str
    qualifies: bool

    @classmethod
    def columns(cls) -> list[str]:
        return [
            "brand", "page_id", "market", "active_ads_count", "distinct_creatives",
            "max_days_running", "first_seen", "scaling_signal", "top_hook_types",
            "verdict", "qualifies",
        ]

    def as_row(self) -> list:
        out = []
        for col in self.columns():
            val = getattr(self, col)
            if isinstance(val, (date, datetime)):
                val = val.isoformat()
            elif val is None:
                val = ""
            elif isinstance(val, bool):
                val = "TRUE" if val else "FALSE"
            out.append(val)
        return out
