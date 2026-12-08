"""Command line: reconcile extras.csv facturi.csv --xlsx raport.xlsx"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .data import InputError, read_invoices, read_payments
from .match import reconcile
from .report import to_text, to_xlsx


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Potrivește plățile din extrasul bancar cu facturile emise.")
    parser.add_argument("payments", type=Path, help="extrasul bancar, CSV")
    parser.add_argument("invoices", type=Path, help="facturile neachitate, CSV")
    parser.add_argument("--xlsx", type=Path, help="salvează raportul în Excel")
    args = parser.parse_args(argv)
    try:
        payments = read_payments(args.payments.read_text(encoding="utf-8-sig"))
        invoices = read_invoices(args.invoices.read_text(encoding="utf-8-sig"))
    except (OSError, InputError) as error:
        print(f"Eroare: {error}", file=sys.stderr)
        return 2
    result = reconcile(payments, invoices)
    print(to_text(result))
    if args.xlsx:
        args.xlsx.write_bytes(to_xlsx(result))
        print(f"\nRaport salvat: {args.xlsx}")
    return 0 if not result.unmatched_payments else 1


if __name__ == "__main__":
    raise SystemExit(main())
