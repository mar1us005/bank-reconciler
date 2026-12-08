from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import load_workbook

from bank_reconciler import read_invoices, read_payments, reconcile
from bank_reconciler.cli import main
from bank_reconciler.data import InputError, Invoice, Payment, parse_amount
from bank_reconciler.match import company_key, mentioned
from bank_reconciler.report import to_xlsx

SAMPLES = Path(__file__).resolve().parents[1] / "samples"
TODAY = date(2026, 12, 8)


@pytest.fixture
def result():
    payments = read_payments((SAMPLES / "extras.csv").read_text(encoding="utf-8"))
    invoices = read_invoices((SAMPLES / "facturi.csv").read_text(encoding="utf-8"))
    return reconcile(payments, invoices)


def by_payment(result):
    return {m.payment.id: ([i.number for i in m.invoices], m.confidence, m.rule) for m in result.matches}


def test_sample_reconciliation(result):
    assert by_payment(result) == {
        "P1": (["FAC-0101"], "sigur", "număr în destinație"),
        "P2": (["FAC-0102"], "de verificat", "număr în destinație"),
        "P7": (["FAC-0106"], "sigur", "număr în destinație"),
        "P4": (["FAC-0105"], "probabil", "client și sumă"),
        "P3": (["FAC-0103", "FAC-0104"], "probabil", "mai multe facturi"),
    }
    assert [(p.id, "Nu există facturi deschise" in why) for p, why in result.unmatched_payments] == [("P5", True)]


def test_outgoing_payments_are_ignored(result):
    assert all(match.payment.amount > 0 for match in result.matches)
    assert "P6" not in by_payment(result) and all(p.id != "P6" for p, _ in result.unmatched_payments)


def test_partial_payment_leaves_the_rest_open(result):
    partial = next(m for m in result.matches if m.payment.id == "P2")
    assert partial.difference == Decimal("-300.00") and "parțială" in partial.explanation
    rest = {i.number: i.amount for i in result.open_invoices}
    assert rest == {"FAC-0102": Decimal("300.00"), "FAC-0107": Decimal("3100.00")}
    assert result.summary(TODAY) == {
        "plati_potrivite": 5, "sigure": 2, "de_verificat": 4, "plati_nepotrivite": 1,
        "facturi_neachitate": 2, "restante": 2, "suma_neachitata": "3400.00",
    }


def payment(amount, details="", payer="Client SRL", code="", pid="P1"):
    return Payment(pid, date(2026, 12, 1), Decimal(amount), payer, code, details)


def invoice(number, amount, client="Client SRL", code=""):
    return Invoice(number, date(2026, 11, 1), client, code, Decimal(amount))


def test_reference_beats_amount():
    invoices = [invoice("A-1001", "100.00"), invoice("A-1002", "100.00")]
    result = reconcile([payment("100.00", "plata A-1002")], invoices)
    assert [i.number for i in result.matches[0].invoices] == ["A-1002"]


def test_two_equal_invoices_pick_the_oldest_and_ask_for_review():
    older = Invoice("B-1", date(2026, 10, 1), "Client SRL", "", Decimal("50.00"))
    newer = Invoice("B-2", date(2026, 11, 1), "Client SRL", "", Decimal("50.00"))
    match = reconcile([payment("50.00")], [newer, older]).matches[0]
    assert (match.invoices[0].number, match.confidence) == ("B-1", "de verificat") and "B-2" in match.explanation


def test_fiscal_code_wins_over_a_similar_name():
    result = reconcile([payment("70.00", payer="Client SRL", code="111")], [invoice("C-1", "70.00", code="222")])
    assert result.matches == [] and result.unmatched_payments


def test_overpayment_is_flagged():
    match = reconcile([payment("150.00", "factura D-2000")], [invoice("D-2000", "100.00")]).matches[0]
    assert match.confidence == "de verificat" and match.difference == Decimal("50.00") and "mai mare" in match.explanation


def test_unmatched_payment_names_the_closest_invoice():
    _, reason = reconcile([payment("95.00")], [invoice("E-1", "100.00"), invoice("E-2", "300.00")]).unmatched_payments[0]
    assert "E-1" in reason and "-5.00" in reason


@pytest.mark.parametrize("number, details, expected", [
    ("FAC-0102", "Achitare factura nr. 102", True),
    ("FAC-0102", "plata fac 0102", True),
    ("FAC-0102", "Plata 102 lei pentru livrare", False),
    ("2026/4581", "achitam factura 4581 din 1 dec", True),
    ("2026/4581", "contul 145810", False),
])
def test_invoice_reference_detection(number, details, expected):
    assert mentioned(invoice(number, "1"), details) is expected


def test_company_names_ignore_legal_form_and_case():
    assert company_key("S.R.L. Delta Soft") == company_key("DELTA SOFT SRL") == "delta soft"


@pytest.mark.parametrize("text, expected", [("1 234,50", "1234.50"), ("1,234.50", "1234.50"), ("-15", "-15.00")])
def test_amount_formats(text, expected):
    assert str(parse_amount(text)) == expected


def test_input_errors_are_explained():
    with pytest.raises(InputError, match="coloana „suma”"):
        read_payments("data;platitor\n01.12.2026;X\n")
    with pytest.raises(InputError, match="rândul 2.*nu este recunoscută"):
        read_payments("data;suma;platitor\n31.31.2026;10;X\n")
    with pytest.raises(InputError, match="duplicate: F-1"):
        read_invoices("numar,data,client,suma\nF-1,01.12.2026,X,10\nF-1,02.12.2026,Y,20\n")


def test_excel_report(result):
    book = load_workbook(BytesIO(to_xlsx(result, TODAY)))
    assert book.sheetnames == ["Rezumat", "Potriviri", "Plăți nepotrivite", "Facturi neachitate"]
    assert book["Potriviri"].max_row == 6 and book["Plăți nepotrivite"]["A2"].value == "P5"
    late = {row[0].value: row[5].value for row in book["Facturi neachitate"].iter_rows(min_row=2)}
    assert late == {"FAC-0102": 2, "FAC-0107": 7}


def test_cli(tmp_path, capsys):
    report = tmp_path / "raport.xlsx"
    code = main([str(SAMPLES / "extras.csv"), str(SAMPLES / "facturi.csv"), "--xlsx", str(report)])
    assert code == 1 and report.exists()  # 1 = there are payments left to look at
    assert "FAC-0103, FAC-0104" in capsys.readouterr().out
    assert main([str(tmp_path / "lipsa.csv"), str(SAMPLES / "facturi.csv")]) == 2
