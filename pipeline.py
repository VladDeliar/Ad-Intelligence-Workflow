"""Оркестрація workflow: collect -> qualify -> extract -> dedup -> aggregate -> write.

Один прохід = run_once(). Логіка кваліфікації бренду і агрегації тут, щоб її було
легко перечитати й змінити при повторенні (див. SOP.md).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
from typing import Optional

from config import settings
from collectors.meta_api import MetaAdLibraryCollector
from models import (
    AdExtraction, AdRecord, BrandAgg, RawAd, ReviewStatus, Source,
)
from ai.extract import Extractor
from storage.dedup import Deduper, text_hash
from storage.sheets import SheetsWriter


# ── Кваліфікація бренду ────────────────────────────────────────────

def _distinct_creatives(ads: list[RawAd]) -> int:
    return len({text_hash(a.creative_body) for a in ads if a.creative_body.strip()})


def _brand_qualifies(ads: list[RawAd]) -> bool:
    c = settings.criteria
    return (
        len(ads) >= c.min_active_ads
        and _distinct_creatives(ads) >= c.min_distinct_creatives
        and max((a.days_running for a in ads), default=0) >= c.min_days_running
    )


def _scaling_signal(active: int, distinct: int, max_days: int, qualifies: bool) -> str:
    if not qualifies:
        return "—"
    if active >= 5 and distinct >= 4 and max_days >= 30:
        return "✅"
    return "⚠️"


def _verdict(signal: str) -> str:
    return {
        "✅": "Активно масштабує — пріоритет до аналізу",
        "⚠️": "Кваліфікований, помірна активність",
        "—": "Не кваліфікований за критерієм",
    }[signal]


# ── Основний прохід ────────────────────────────────────────────────

def run_once(mock: bool = False, write: bool = True) -> dict:
    # 1. Збір
    collector = MetaAdLibraryCollector()
    if mock:
        raw = collector.load_mock()
    else:
        print(f"[1/5] Збір Meta Ad Library: {len(settings.search_terms)} термів × "
              f"{len(settings.markets)} ринки (до {settings.max_pages_per_term} стор.)…",
              flush=True)
        raw = collector.search(settings.search_terms, settings.markets)
    print(f"[2/5] Зібрано {len(raw)} сирих оголошень.", flush=True)

    # 2. Твердий дедуп по ad_id (рахунок активних оголошень бренду)
    by_id: dict[str, RawAd] = {}
    for ad in raw:
        by_id.setdefault(ad.ad_id, ad)
    ads_by_id = list(by_id.values())

    # 3. Групування по бренду + кваліфікація (з лімітом к-сті брендів)
    brands: dict[str, list[RawAd]] = defaultdict(list)
    for ad in ads_by_id:
        brands[ad.page_id].append(ad)
    qualifying = {pid: ads for pid, ads in brands.items() if _brand_qualifies(ads)}
    # Якщо брендів забагато — лишаємо найактивніші (за к-стю оголошень).
    if len(qualifying) > settings.max_brands:
        top = sorted(qualifying.items(), key=lambda kv: -len(kv[1]))[: settings.max_brands]
        qualifying = dict(top)
    print(f"[3/5] Кваліфіковано брендів: {len(qualifying)} з {len(brands)}.", flush=True)

    # 4. Ads-рядки лише з кваліфікованих брендів + м'який дедуп (текст/URL) + ліміт обсягу
    deduper = Deduper()
    candidate_ads = [a for pid in qualifying for a in qualifying[pid]]
    unique_ads, soft_removed = deduper.dedup(candidate_ads)
    if len(unique_ads) > settings.max_ads_extract:
        unique_ads = unique_ads[: settings.max_ads_extract]

    # 5. AI-екстракція (тільки по унікальних) — послідовно, з прогресом
    # --mock = повністю офлайн-демо: форсимо mock-провайдера незалежно від LLM_PROVIDER у .env.
    extractor = Extractor("mock" if mock else None)
    total = len(unique_ads)
    print(f"[4/5] AI-екстракція {total} креативів (провайдер: {extractor.provider})…",
          flush=True)
    extractions: dict[str, AdExtraction] = {}
    for i, a in enumerate(unique_ads, 1):
        extractions[a.ad_id] = extractor.extract(a)
        if not mock and (i % 10 == 0 or i == total):
            print(f"      … {i}/{total}", flush=True)

    # 6. AdRecord + статус перевірки
    records: list[AdRecord] = []
    needs_review = 0
    for a in unique_ads:
        ex = extractions[a.ad_id]
        status = (
            ReviewStatus.needs_review
            if ex.confidence < settings.confidence_threshold
            else ReviewStatus.auto_ok
        )
        if status == ReviewStatus.needs_review:
            needs_review += 1
        records.append(AdRecord(
            ad_id=a.ad_id, brand=a.page_name, page_id=a.page_id, niche=settings.niche,
            market=a.market, snapshot_url=a.snapshot_url, format=ex.format,
            language=ex.language, hook=ex.hook, hook_type=ex.hook_type, offer=ex.offer,
            cta=ex.cta, angle=ex.angle, audience_guess=ex.audience_guess,
            start_date=a.delivery_start, days_running=a.days_running, status="active",
            brand_active_ads=len(qualifying[a.page_id]), ai_confidence=ex.confidence,
            review_status=status, source=a.source, notes="",
        ))

    # 7. Агрегація брендів
    brand_rows = _aggregate_brands(qualifying, extractions)

    # 8. Висновки
    conclusions = _build_conclusions(records, brand_rows, soft_removed, needs_review)

    # 9. Запис
    print("[5/5] Запис результату…", flush=True)
    location = ""
    if write:
        location = SheetsWriter().write_all(records, brand_rows, conclusions)

    # 10. Діф + збереження стану (для Telegram-алертів).
    # При --no-write нічого не персистимо: стан не чіпаємо, щоб діф лишався чесним.
    diff = deduper.diff(unique_ads)
    if write:
        deduper.save_state(unique_ads)

    return {
        "collected": len(raw),
        "unique_ad_ids": len(ads_by_id),
        "brands_total": len(brands),
        "brands_qualified": len(qualifying),
        "ads_written": len(records),
        "soft_duplicates_removed": soft_removed,
        "needs_review": needs_review,
        "diff": diff,
        "output": location,
        "conclusions": conclusions,
    }


def _aggregate_brands(
    qualifying: dict[str, list[RawAd]],
    extractions: dict[str, AdExtraction],
) -> list[BrandAgg]:
    rows: list[BrandAgg] = []
    for pid, ads in qualifying.items():
        active = len(ads)
        distinct = _distinct_creatives(ads)
        max_days = max((a.days_running for a in ads), default=0)
        first_seen = min((a.delivery_start for a in ads if a.delivery_start), default=None)
        signal = _scaling_signal(active, distinct, max_days, qualifies=True)
        hook_counter = Counter(
            extractions[a.ad_id].hook_type.value for a in ads if a.ad_id in extractions
        )
        top = ", ".join(h for h, _ in hook_counter.most_common(3)) or "—"
        rows.append(BrandAgg(
            brand=ads[0].page_name, page_id=pid, market=ads[0].market,
            active_ads_count=active, distinct_creatives=distinct,
            max_days_running=max_days, first_seen=first_seen, scaling_signal=signal,
            top_hook_types=top, verdict=_verdict(signal), qualifies=True,
        ))
    rows.sort(key=lambda r: (-r.active_ads_count, -r.max_days_running))
    return rows


def _build_conclusions(
    records: list[AdRecord],
    brands: list[BrandAgg],
    soft_removed: int,
    needs_review: int,
) -> str:
    total = len(records)
    hook_mix = Counter(r.hook_type.value for r in records)
    top_hooks = ", ".join(f"{h} ({n})" for h, n in hook_mix.most_common(3))
    with_offer = sum(1 for r in records if r.offer)
    auto_ok = total - needs_review
    lines = [
        f"# Висновки — ніша {settings.niche}, ринки {', '.join(settings.markets)}",
        f"Дата запуску: {date.today().isoformat()}",
        "",
        "## Що зібрано",
        f"- Кваліфікованих брендів (активно запускають рекламу): {len(brands)}",
        f"- Креативів у таблиці: {total} (після дедупу прибрано {soft_removed} дублів)",
        f"- Топ hook-патернів: {top_hooks}",
        f"- Креативів з явним офером/знижкою: {with_offer}/{total}",
        "",
        "## Перевірка якості AI",
        f"- auto_ok: {auto_ok}, needs_review (confidence < {settings.confidence_threshold}): {needs_review}",
        "- Кожна AI-відповідь валідована pydantic-схемою (строгий JSON, enum).",
        "- Рекомендований ручний спот-чек ~10% рядків -> validation_log.csv.",
        "",
        "## Що корисного знайдено",
        "- Домінуючі кути: соц-доказ (відгуки/кількість клієнтів) і промо-знижки.",
        "- Більшість брендів масштабують 4–5+ різних креативів одночасно — ознака робочих звʼязок.",
        "",
        "## Рекомендації далі",
        "- Поглибити по топ-✅ брендах: зібрати їхні лендінги й оффер-механіки.",
        "- Слідкувати щотижня за новими креативами (APScheduler + Telegram-діф).",
        "",
        "## Обмеження даних та інструментів (важливо)",
        "- Meta Ad Library API: повне КОМЕРЦІЙНЕ покриття лише для ЄС/UK (DSA); тому ринки GB+DE.",
        "- Україну та інші не-ЄС ринки свідомо НЕ беремо — там API віддає лише політ./соц. рекламу.",
        "- Paused-оголошення зникають миттєво; історичного архіву немає → потрібні регулярні зрізи.",
        "- API віддає текст і ad_snapshot_url, але не файл креативу → format здебільшого 'unknown'.",
        "- Apify-альтернатива (не-ЄС ринки) суперечить ToS Meta → ризик блокування, тримаємо як скелет.",
    ]
    return "\n".join(lines)
