"""Повторюваність (Фаза 4) — APScheduler.

Щотижневий рефреш: запускає пайплайн, шле Telegram-діф. Так workflow стає
«повторюваним 10–100 разів» без ручного втручання (вимога вакансії).
"""
from __future__ import annotations

import logging

from notify import notify
from pipeline import run_once

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("ad-intel.scheduler")


def job(mock: bool = False) -> None:
    log.info("Старт щотижневого рефрешу (mock=%s)", mock)
    res = run_once(mock=mock, write=True)
    log.info(
        "Готово: брендів=%s, креативів=%s, нових=%s",
        res["brands_qualified"], res["ads_written"], len(res["diff"].get("new_ads", [])),
    )
    notify(res)


def serve(mock: bool = False) -> None:
    from apscheduler.schedulers.blocking import BlockingScheduler
    from apscheduler.triggers.cron import CronTrigger

    job(mock=mock)  # одразу базовий зріз при старті

    scheduler = BlockingScheduler(timezone="Europe/Kyiv")
    # Щопонеділка о 09:00.
    scheduler.add_job(lambda: job(mock=mock), CronTrigger(day_of_week="mon", hour=9, minute=0))
    log.info("Планувальник запущено: щопонеділка 09:00 Europe/Kyiv. Ctrl+C — стоп.")
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        log.info("Зупинено.")
