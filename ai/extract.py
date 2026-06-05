"""AI-шар екстракції (Фаза 2).

Один креатив -> строгий JSON -> pydantic-валідація (AdExtraction). Це перший рівень
перевірки AI: невалідна відповідь не потрапляє в таблицю. При збої — один «repair»-
ретрай; якщо й він не вдався — повертаємо запасну екстракцію з confidence=0.0, яка
гарантовано піде в needs_review.

Провайдери: gemini | anthropic | openai | mock. Mock — детермінований евристичний
екстрактор, щоб увесь пайплайн працював без ключів і без витрат.
"""
from __future__ import annotations

import json
import re
from typing import Optional

from config import settings
from models import AdExtraction, AdFormat, HookType, RawAd
from ai.prompts import REPAIR_SUFFIX, SYSTEM_PROMPT, build_user_prompt


def _strip_json(text: str) -> str:
    """Прибирає markdown-огорожу й шукає перший JSON-обʼєкт у відповіді."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?", "", text).strip()
    text = re.sub(r"```$", "", text).strip()
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end != -1:
        return text[start : end + 1]
    return text


def _validate(payload: str) -> Optional[AdExtraction]:
    try:
        data = json.loads(_strip_json(payload))
        return AdExtraction.model_validate(data)
    except Exception:
        return None


class Extractor:
    def __init__(self, provider: Optional[str] = None):
        self.provider = (provider or settings.llm_provider).lower()

    def extract(self, ad: RawAd) -> AdExtraction:
        if self.provider == "mock":
            return _mock_extract(ad)

        user_prompt = build_user_prompt(ad.llm_input())
        raw = self._call(user_prompt)
        result = _validate(raw)
        if result is not None:
            return result
        # один repair-ретрай
        raw = self._call(user_prompt + REPAIR_SUFFIX)
        result = _validate(raw)
        if result is not None:
            return result
        # повний провал -> запасна екстракція, гарантовано needs_review
        return AdExtraction(confidence=0.0)

    def _call(self, user_prompt: str) -> str:
        if self.provider == "gemini":
            return self._call_gemini(user_prompt)
        if self.provider == "anthropic":
            return self._call_anthropic(user_prompt)
        if self.provider == "openai":
            return self._call_openai(user_prompt)
        raise ValueError(f"Невідомий LLM_PROVIDER: {self.provider}")

    def _call_gemini(self, user_prompt: str) -> str:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=settings.gemini_api_key)
        cfg = dict(
            system_instruction=SYSTEM_PROMPT,
            response_mime_type="application/json",  # просимо чистий JSON
            max_output_tokens=2048,  # запас, щоб JSON не обрізало
            temperature=0.0,
        )
        # Gemini 2.5/3.x палять бюджет на «thinking» → JSON рветься.
        # Для простої екстракції thinking не потрібен — вимикаємо, якщо модель підтримує.
        try:
            cfg["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
        except Exception:
            pass
        resp = client.models.generate_content(
            model=settings.gemini_model,
            contents=user_prompt,
            config=types.GenerateContentConfig(**cfg),
        )
        return resp.text or ""

    def _call_anthropic(self, user_prompt: str) -> str:
        from anthropic import Anthropic

        client = Anthropic(api_key=settings.anthropic_api_key)
        msg = client.messages.create(
            model=settings.anthropic_model,
            max_tokens=512,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_prompt}],
        )
        return msg.content[0].text

    def _call_openai(self, user_prompt: str) -> str:
        from openai import OpenAI

        client = OpenAI(api_key=settings.openai_api_key)
        resp = client.chat.completions.create(
            model=settings.openai_model,
            max_tokens=512,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
        )
        return resp.choices[0].message.content or ""


# ── Mock-екстрактор (детермінований, без LLM) ──────────────────────────

_PROMO = re.compile(r"(-?\d{1,3}\s?%|save\s+\d+%?|spare\s+\d+%?|free shipping|gratis versand|"
                    r"money[- ]back|risk[- ]free|bundle|set\b|subscribe|gratis|sichern)", re.I)
_CTA = re.compile(r"(shop now|learn more|order (?:now|risk-free)?|discover(?: it)?|subscribe|"
                  r"see (?:the )?\w+|jetzt entdecken|mehr erfahren|jetzt bestellen|"
                  r"jetzt sichern|finde es)", re.I)
_DE_HINTS = ("und", "für", "haut", "jetzt", "mehr", "gratis", "kundinnen", "wochen",
             "müde", "fahle", "schluss", "spare", "reine", "deine", "dich", "dir")


def _detect_hook_type(text: str) -> HookType:
    t = text.lower()
    if "?" in text:
        return HookType.question
    if re.search(r"(review|customers?|trusted|loved|reviewers|empfohlen|vertrauen|"
                 r"zufriedene|getestet|five[- ]star|sterne|92%|50,?000|30\.000|12,?000|5,?000)", t):
        return HookType.social_proof
    if _PROMO.search(text):
        return HookType.promo
    if re.search(r"(tired|dull|trockener|unreinheiten|müde|fahle|stop working|schluss mit)", t):
        return HookType.pain
    if re.search(r"(why|discover|missing|finde|wie viel|deserve)", t):
        return HookType.curiosity
    return HookType.other


def _detect_language(text: str) -> str:
    t = text.lower()
    hits = sum(1 for w in _DE_HINTS if w in t)
    return "de" if hits >= 2 else "en"


def _first_sentence(text: str) -> Optional[str]:
    text = text.strip()
    if not text:
        return None
    m = re.split(r"(?<=[.!?])\s", text, maxsplit=1)
    hook = m[0].strip()
    return hook[:140] or None


def _mock_extract(ad: RawAd) -> AdExtraction:
    body = (ad.creative_body or "").strip()
    if not body:
        # порожній/беззмістовний креатив -> низький confidence -> needs_review
        return AdExtraction(
            hook=None, hook_type=HookType.other, format=AdFormat.unknown,
            language=_detect_language(ad.link_title or ""), confidence=0.2,
        )

    offer_m = _PROMO.search(body)
    cta_m = _CTA.search(body)
    n_fields = sum(bool(x) for x in (offer_m, cta_m))
    confidence = round(min(0.95, 0.6 + 0.12 * n_fields + min(len(body), 120) / 600), 2)

    return AdExtraction(
        hook=_first_sentence(body),
        hook_type=_detect_hook_type(body),
        offer=offer_m.group(0).strip() if offer_m else None,
        cta=cta_m.group(0).strip().title() if cta_m else None,
        angle=None,
        format=AdFormat.unknown,  # API не віддає файл креативу (див. SOP розділ 8)
        language=_detect_language(body),
        audience_guess=None,
        confidence=confidence,
    )
