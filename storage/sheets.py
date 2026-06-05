"""Запис результату (Фаза 3).

Якщо задані GOOGLE_SA_JSON + GOOGLE_SHEET_ID — пишемо в Google Sheets (вкладки
Ads / Brands / Conclusions / SOP) через gspread, батч-апдейтом (не построково,
щоб не впертись у ліміти API).

Якщо креденшелів нема — fallback у CSV в ./output, щоб демо працювало офлайн і
результат можна було перевірити «свіжими очима».
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Optional

from config import OUTPUT_DIR, settings
from models import AdRecord, BrandAgg


class SheetsWriter:
    def __init__(self):
        self.enabled = settings.sheets_enabled

    # ── Публічне API ───────────────────────────────────────────────
    def write_all(
        self,
        ads: list[AdRecord],
        brands: list[BrandAgg],
        conclusions: str,
        sop: str = "",
    ) -> str:
        if self.enabled:
            return self._write_sheets(ads, brands, conclusions, sop)
        return self._write_csv(ads, brands, conclusions, sop)

    # ── Google Sheets ──────────────────────────────────────────────
    def _client(self):
        import gspread
        from google.oauth2.service_account import Credentials

        scopes = ["https://www.googleapis.com/auth/spreadsheets"]
        creds = Credentials.from_service_account_file(
            settings.google_sa_json, scopes=scopes
        )
        return gspread.authorize(creds)

    def _write_sheets(self, ads, brands, conclusions, sop) -> str:
        gc = self._client()
        sh = gc.open_by_key(settings.google_sheet_id)

        self._fill_tab(sh, "Ads", [AdRecord.columns()] + [a.as_row() for a in ads])
        self._fill_tab(sh, "Brands", [BrandAgg.columns()] + [b.as_row() for b in brands])
        self._fill_tab(sh, "Conclusions", [[line] for line in conclusions.splitlines()])
        if sop:
            self._fill_tab(sh, "SOP", [[line] for line in sop.splitlines()])
        return f"https://docs.google.com/spreadsheets/d/{settings.google_sheet_id}"

    @staticmethod
    def _fill_tab(sh, title: str, rows: list[list]):
        try:
            ws = sh.worksheet(title)
            ws.clear()
        except Exception:
            ws = sh.add_worksheet(title=title, rows=max(len(rows) + 10, 20), cols=30)
        if rows:
            ws.update(rows, value_input_option="RAW")
            if title in ("Ads", "Brands"):
                ws.freeze(rows=1)

    # ── CSV fallback ───────────────────────────────────────────────
    def _write_csv(self, ads, brands, conclusions, sop) -> str:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        self._csv(OUTPUT_DIR / "ads.csv", AdRecord.columns(), [a.as_row() for a in ads])
        self._csv(OUTPUT_DIR / "brands.csv", BrandAgg.columns(), [b.as_row() for b in brands])
        (OUTPUT_DIR / "conclusions.txt").write_text(conclusions, encoding="utf-8")
        if sop:
            (OUTPUT_DIR / "sop.txt").write_text(sop, encoding="utf-8")
        return str(OUTPUT_DIR)

    @staticmethod
    def _csv(path: Path, header: list[str], rows: list[list]):
        with path.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(rows)
