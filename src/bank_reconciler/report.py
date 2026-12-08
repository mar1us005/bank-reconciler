"""Excel and text reports of a reconciliation."""
from __future__ import annotations

from datetime import date
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from .match import Result

FILLS = {"sigur": "DDF3E8", "probabil": "FFF4D6", "de verificat": "FBE1E1"}


def to_xlsx(result: Result, today: date | None = None) -> bytes:
    today = today or date.today()
    book = Workbook()
    summary = book.active
    summary.title = "Rezumat"
    for key, value in result.summary(today).items():
        summary.append([key.replace("_", " ").capitalize(), value])

    matches = book.create_sheet("Potriviri")
    matches.append(["Plata", "Data", "Plătitor", "Suma", "Facturi", "Încredere", "Regula", "Diferență", "Explicație"])
    for match in result.matches:
        matches.append([match.payment.id, match.payment.date, match.payment.payer, float(match.payment.amount),
                        ", ".join(invoice.number for invoice in match.invoices), match.confidence, match.rule,
                        float(match.difference), match.explanation])
        fill = PatternFill("solid", fgColor=FILLS[match.confidence])
        for cell in matches[matches.max_row]:
            cell.fill = fill

    unmatched = book.create_sheet("Plăți nepotrivite")
    unmatched.append(["Plata", "Data", "Plătitor", "Cod fiscal", "Suma", "Destinația", "Motiv"])
    for payment, reason in result.unmatched_payments:
        unmatched.append([payment.id, payment.date, payment.payer, payment.fiscal_code, float(payment.amount),
                          payment.details, reason])

    open_sheet = book.create_sheet("Facturi neachitate")
    open_sheet.append(["Număr", "Data", "Client", "Suma", "Scadența", "Zile de întârziere"])
    for invoice in result.open_invoices:
        late = (today - invoice.due).days if invoice.due and invoice.due < today else 0
        open_sheet.append([invoice.number, invoice.date, invoice.client, float(invoice.amount), invoice.due, late])

    for sheet in book.worksheets:
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for column in sheet.columns:
            width = max(len(str(cell.value or "")) for cell in column)
            sheet.column_dimensions[column[0].column_letter].width = min(max(width + 2, 10), 70)
        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                if isinstance(cell.value, date):
                    cell.number_format = "DD.MM.YYYY"
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def to_text(result: Result, today: date | None = None) -> str:
    lines = []
    s = result.summary(today)
    lines.append(f"Plăți potrivite: {s['plati_potrivite']} (sigure: {s['sigure']}), de verificat: {s['de_verificat']}")
    lines.append(f"Facturi neachitate: {s['facturi_neachitate']} în valoare de {s['suma_neachitata']} (restante: {s['restante']})")
    lines.append("")
    for match in result.matches:
        numbers = ", ".join(invoice.number for invoice in match.invoices)
        lines.append(f"[{match.confidence:>12}] {match.payment.id} {match.payment.amount:>10} → {numbers}: {match.explanation}")
    for payment, reason in result.unmatched_payments:
        lines.append(f"[{'nepotrivită':>12}] {payment.id} {payment.amount:>10}: {reason}")
    return "\n".join(lines)
