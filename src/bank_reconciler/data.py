"""Reading bank payments and open invoices from CSV files."""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation


class InputError(ValueError):
    pass


@dataclass(frozen=True)
class Payment:
    id: str
    date: date
    amount: Decimal
    payer: str
    fiscal_code: str
    details: str


@dataclass(frozen=True)
class Invoice:
    number: str
    date: date
    client: str
    fiscal_code: str
    amount: Decimal
    due: date | None = None


PAYMENT_COLUMNS = {"date": ("data", "date"), "amount": ("suma", "amount"), "payer": ("platitor", "payer"),
                   "fiscal_code": ("cod_fiscal", "fiscal_code", "idno"), "details": ("destinatia", "details", "detalii")}
INVOICE_COLUMNS = {"number": ("numar", "number"), "date": ("data", "date"), "client": ("client",),
                   "fiscal_code": ("cod_fiscal", "fiscal_code", "idno"), "amount": ("suma", "amount", "total"),
                   "due": ("scadenta", "due")}
OPTIONAL = {"fiscal_code", "details", "due"}


def plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    return "".join(c for c in text if not unicodedata.combining(c)).strip()


def parse_date(value: str) -> date:
    value = str(value or "").strip()
    for pattern in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, pattern).date()
        except ValueError:
            continue
    raise InputError(f"Data „{value}” nu este recunoscută (folosește ZZ.LL.AAAA sau AAAA-LL-ZZ).")


def parse_amount(value: str) -> Decimal:
    raw = str(value or "").strip().replace(" ", "").replace(" ", "")
    if re.search(r",\d{1,2}$", raw):
        raw = raw.replace(".", "").replace(",", ".")
    else:
        raw = raw.replace(",", "")
    try:
        return Decimal(raw).quantize(Decimal("0.01"))
    except InvalidOperation as error:
        raise InputError(f"Suma „{value}” nu este un număr.") from error


def _rows(text: str, columns: dict[str, tuple[str, ...]], kind: str) -> list[dict]:
    sample = text[:2000]
    dialect = csv.Sniffer().sniff(sample, delimiters=",;\t") if sample.strip() else csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    headers = {plain(name).replace(" ", "_"): name for name in reader.fieldnames or []}
    mapping = {}
    for field, names in columns.items():
        found = next((headers[name] for name in names if name in headers), None)
        if found is None and field not in OPTIONAL:
            raise InputError(f"Fișierul de {kind} nu are coloana „{names[0]}”.")
        mapping[field] = found
    rows = []
    for line, row in enumerate(reader, start=2):
        values = {field: (row.get(source) or "").strip() if source else "" for field, source in mapping.items()}
        if not any(values.values()):
            continue
        values["_line"] = line
        rows.append(values)
    return rows


def read_payments(text: str) -> list[Payment]:
    payments = []
    for row in _rows(text, PAYMENT_COLUMNS, "plăți"):
        try:
            amount = parse_amount(row["amount"])
            if amount <= 0:
                continue  # outgoing payments are not part of the reconciliation of receivables
            payments.append(Payment(f"P{row['_line'] - 1}", parse_date(row["date"]), amount, row["payer"],
                                    re.sub(r"\D", "", row["fiscal_code"]), row["details"]))
        except InputError as error:
            raise InputError(f"Plăți, rândul {row['_line']}: {error}") from error
    return payments


def read_invoices(text: str) -> list[Invoice]:
    invoices = []
    for row in _rows(text, INVOICE_COLUMNS, "facturi"):
        try:
            invoices.append(Invoice(row["number"], parse_date(row["date"]), row["client"], re.sub(r"\D", "", row["fiscal_code"]),
                                    parse_amount(row["amount"]), parse_date(row["due"]) if row["due"] else None))
        except InputError as error:
            raise InputError(f"Facturi, rândul {row['_line']}: {error}") from error
    numbers = [invoice.number for invoice in invoices]
    duplicates = sorted({n for n in numbers if numbers.count(n) > 1})
    if duplicates:
        raise InputError(f"Numere de factură duplicate: {', '.join(duplicates)}.")
    return invoices
