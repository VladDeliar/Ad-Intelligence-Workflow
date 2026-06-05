"""Apify-скрейпер веб-інтерфейсу Ad Library — АЛЬТЕРНАТИВА для не-ЄС ринків (скелет).

⚠️ ОБМЕЖЕННЯ / РИЗИК:
- Скрейпінг веб-інтерфейсу Meta Ad Library суперечить ToS Meta → ризик блокування,
  непередбачувані зміни розмітки, нестабільність. Тримаємо ЛИШЕ як демонстрацію того,
  що інструмент протестовано й порівняно з офіційним API (див. Conclusions у Sheet).
- Для ринків ЄС/UK завжди надавай перевагу офіційному MetaAdLibraryCollector:
  він безкоштовний, легальний і дає повне комерційне покриття.

Щоб увімкнути по-справжньому: задати APIFY_TOKEN, обрати актор
(напр. "apify/facebook-ads-scraper"), розпарсити його вихід у RawAd так само,
як це робить meta_api._parse(). Нижче — мінімальний каркас виклику.
"""
from __future__ import annotations

import os
from typing import Iterable

from models import RawAd, Source


class ApifyAdLibraryScraper:
    def __init__(self, token: str | None = None, actor: str = "apify/facebook-ads-scraper"):
        self.token = token or os.getenv("APIFY_TOKEN", "")
        self.actor = actor

    def search(self, search_terms: Iterable[str], countries: Iterable[str]) -> list[RawAd]:
        if not self.token:
            raise RuntimeError(
                "APIFY_TOKEN не заданий. Це альтернативне джерело для не-ЄС ринків — "
                "для GB/DE використовуй офіційний MetaAdLibraryCollector."
            )
        # from apify_client import ApifyClient
        # client = ApifyClient(self.token)
        # run_input = {"searchTerms": list(search_terms), "countries": list(countries)}
        # run = client.actor(self.actor).call(run_input=run_input)
        # items = client.dataset(run["defaultDatasetId"]).iterate_items()
        # return [self._parse(it) for it in items]
        raise NotImplementedError(
            "Apify-шлях навмисно лишено скелетом (ризик ToS). "
            "Розпарсь вихід актора у RawAd за зразком meta_api._parse()."
        )

    @staticmethod
    def _parse(item: dict) -> RawAd:  # pragma: no cover - скелет
        return RawAd(
            ad_id=str(item.get("adArchiveID", "")),
            page_id=str(item.get("pageID", "")),
            page_name=item.get("pageName", ""),
            market=item.get("country", ""),
            snapshot_url=item.get("snapshotUrl"),
            creative_body=item.get("body", "") or "",
            source=Source.apify,
        )
