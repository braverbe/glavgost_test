import time
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandParser

from apps.imports.sample_data import write_orders_file


class Command(BaseCommand):
    help = "Генерирует .xlsx с историей заказов для демонстрации и нагрузочной проверки импорта."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "output", type=Path, help="Куда сохранить файл, например data/orders.xlsx"
        )
        parser.add_argument("--rows", type=int, default=500_000, help="Число строк (позиций)")
        parser.add_argument(
            "--invalid-ratio",
            type=float,
            default=0.0,
            help="Доля намеренно испорченных строк, например 0.001",
        )
        parser.add_argument("--seed", type=int, default=42, help="Seed генератора")

    def handle(self, *args: Any, **options: Any) -> None:
        output: Path = options["output"]
        output.parent.mkdir(parents=True, exist_ok=True)
        started = time.monotonic()

        write_orders_file(
            output,
            rows=options["rows"],
            seed=options["seed"],
            invalid_ratio=options["invalid_ratio"],
            on_progress=lambda written: self.stdout.write(f"  записано строк: {written:,}"),
        )

        size_mb = output.stat().st_size / 1024 / 1024
        self.stdout.write(
            self.style.SUCCESS(
                f"Готово: {output} — {options['rows']:,} строк, {size_mb:.1f} МБ, "
                f"{time.monotonic() - started:.1f} с"
            )
        )
