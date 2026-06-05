"""CLI-entrypoint Competitor Ad-Intelligence Workflow.

Приклади:
    python main.py --once --mock      # офлайн-демо на sample_ads.json -> ./output
    python main.py --once             # реальний збір (потрібні META_TOKEN тощо)
    python main.py --serve            # щотижневий рефреш (APScheduler) + Telegram-діф

Деталі — у README.md та SOP.md.
"""
from __future__ import annotations

import argparse
import json
import sys

# Windows-консоль за замовчуванням cp1252 — примусово UTF-8, щоб не падати на кирилиці.
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


def _print_summary(res: dict) -> None:
    print("\n=== Ad-Intelligence: підсумок запуску ===")
    keys = [
        ("collected", "Зібрано сирих оголошень"),
        ("unique_ad_ids", "Унікальних ad_id"),
        ("brands_total", "Брендів усього"),
        ("brands_qualified", "Кваліфікованих брендів"),
        ("ads_written", "Креативів у таблиці"),
        ("soft_duplicates_removed", "Прибрано дублів (soft)"),
        ("needs_review", "У needs_review"),
        ("output", "Вивід"),
    ]
    for k, label in keys:
        print(f"  {label:.<32} {res.get(k)}")
    diff = res.get("diff", {})
    if diff:
        tag = "перший запуск" if diff.get("is_first_run") else "діф проти минулого"
        print(f"  Нові оголошення ({tag}): {len(diff.get('new_ads', []))}, "
              f"нові бренди: {len(diff.get('new_brands', []))}, "
              f"зникло: {len(diff.get('disappeared_ads', []))}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Competitor Ad-Intelligence Workflow")
    parser.add_argument("--once", action="store_true", help="один прохід пайплайну")
    parser.add_argument("--serve", action="store_true", help="планувальник (щотижневий рефреш)")
    parser.add_argument("--mock", action="store_true", help="офлайн-демо на sample_ads.json")
    parser.add_argument("--no-write", action="store_true", help="не писати у Sheets/CSV")
    parser.add_argument("--json", action="store_true", help="вивести підсумок як JSON")
    args = parser.parse_args(argv)

    if args.serve:
        from scheduler import serve
        serve(mock=args.mock)
        return 0

    if not args.once:
        parser.print_help()
        return 1

    from pipeline import run_once
    try:
        res = run_once(mock=args.mock, write=not args.no_write)
    except RuntimeError as e:
        print(f"\n[помилка] {e}", file=sys.stderr)
        return 1

    if args.json:
        printable = {k: v for k, v in res.items() if k != "conclusions"}
        print(json.dumps(printable, ensure_ascii=False, indent=2, default=str))
    else:
        _print_summary(res)
    return 0


if __name__ == "__main__":
    sys.exit(main())
