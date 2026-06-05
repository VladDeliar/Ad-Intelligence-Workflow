"""Повторюваність (Фаза 4) — APScheduler.

Щотижневий рефреш: запускає пайплайн, шле Telegram-діф. Так workflow стає
«повторюваним 10–100 разів» без ручного втручання (вимога вакансії).
"""
from __future__ import annotations

import logging

from config import settings
from notify import notify
from pipeline import run_once

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("ad-intel.scheduler")


def job(mock: bool = False) -> None:
    log.info("Старт рефрешу (mock=%s)", mock)
    res = run_once(mock=mock, write=True)
    log.info(
        "Готово: брендів=%s, креативів=%s, нових=%s",
        res["brands_qualified"], res["ads_written"], len(res["diff"].get("new_ads", [])),
    )
    notify(res)


def serve(mock: bool = False) -> None:
    from apscheduler.schedulers.blocking import BlockingScheduler
    from apscheduler.triggers.interval import IntervalTrigger

    job(mock=mock)  # одразу базовий зріз при старті

    days = settings.refresh_every_days
    scheduler = BlockingScheduler(timezone=settings.timezone)
    # Інтервал береться з .env (REFRESH_EVERY_DAYS); відлік від моменту старту.
    scheduler.add_job(lambda: job(mock=mock), IntervalTrigger(days=days))
    log.info("Планувальник запущено: рефреш кожні %s дн. (%s). Ctrl+C — стоп.",
             days, settings.timezone)
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        log.info("Зупинено.")
