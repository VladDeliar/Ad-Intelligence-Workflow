"""Smoke-тести mock-пайплайну: детермінованість і ключова логіка.

Усе офлайн — `run_once(mock=True)` форсить mock-колектор і mock-LLM, тож тести
не залежать від .env, мережі чи ключів. Запуск: `pytest -q`.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Корінь проєкту в sys.path, щоб імпортувати модулі при запуску з будь-де.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline import run_once
from storage.dedup import Deduper
from models import RawAd, Source


def test_mock_pipeline_baseline():
    """Детермінований mock-прогін дає очікувані числа (захист від регресу)."""
    res = run_once(mock=True, write=False)
    assert res["brands_qualified"] == 5
    assert res["ads_written"] == 24
    assert res["soft_duplicates_removed"] == 2
    assert res["needs_review"] >= 1
    # дедуп по ad_id ніколи не збільшує кількість
    assert res["unique_ad_ids"] <= res["collected"]
    # у таблицю йдуть лише креативи кваліфікованих брендів
    assert res["ads_written"] <= res["unique_ad_ids"]


def test_mock_pipeline_is_deterministic():
    """Два прогони підряд дають ідентичний результат."""
    a = run_once(mock=True, write=False)
    b = run_once(mock=True, write=False)
    for key in ("collected", "brands_qualified", "ads_written", "needs_review"):
        assert a[key] == b[key]


def _ad(ad_id: str, body: str) -> RawAd:
    return RawAd(
        ad_id=ad_id, page_id="p1", page_name="Brand", market="GB",
        creative_body=body, source=Source.mock,
    )


def test_soft_dedup_collapses_identical_text():
    """Однаковий текст під різними ad_id → лишається один (text-hash збіг)."""
    ads = [_ad("a1", "Glow serum, 20% off today"), _ad("a2", "Glow serum, 20% off today")]
    unique, removed = Deduper().dedup(ads)
    assert len(unique) == 1
    assert removed == 1


def test_soft_dedup_keeps_distinct_text():
    """Різні тексти не зливаються."""
    ads = [_ad("a1", "Glow serum"), _ad("a2", "Retinol night cream")]
    unique, removed = Deduper().dedup(ads)
    assert len(unique) == 2
    assert removed == 0
