"""Matching payments to invoices, from the most certain rule to the least certain, with an explanation for each decision.

Order of rules:
1. the invoice number is written in the payment details and the amount is equal          -> "sigur"
2. the invoice number is in the details but the amount differs (partial or overpayment)  -> "de verificat"
3. same client (fiscal code or name) and exactly the amount of one open invoice          -> "probabil"
4. same client and the amount of 2-4 open invoices together                              -> "probabil"
Everything left is reported with the reason it could not be matched.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher
from itertools import combinations

from .data import Invoice, Payment, plain

LEGAL_FORMS = re.compile(r"\b(s\.?r\.?l\.?|s\.?a\.?|i\.?i\.?|i\.?c\.?s\.?|ltd|llc)\b")


@dataclass
class Match:
    payment: Payment
    invoices: list[Invoice]
    confidence: str  # "sigur", "probabil" or "de verificat"
    rule: str
    explanation: str
    difference: Decimal = Decimal("0.00")


@dataclass
class Result:
    matches: list[Match] = field(default_factory=list)
    unmatched_payments: list[tuple[Payment, str]] = field(default_factory=list)
    open_invoices: list[Invoice] = field(default_factory=list)

    def summary(self, today: date | None = None) -> dict:
        today = today or date.today()
        return {
            "plati_potrivite": len(self.matches),
            "sigure": sum(1 for m in self.matches if m.confidence == "sigur"),
            "de_verificat": sum(1 for m in self.matches if m.confidence != "sigur") + len(self.unmatched_payments),
            "plati_nepotrivite": len(self.unmatched_payments),
            "facturi_neachitate": len(self.open_invoices),
            "restante": sum(1 for i in self.open_invoices if i.due and i.due < today),
            "suma_neachitata": str(sum((i.amount for i in self.open_invoices), Decimal("0.00"))),
        }


def company_key(name: str) -> str:
    text = LEGAL_FORMS.sub(" ", plain(name))
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def same_client(payment: Payment, invoice: Invoice) -> bool:
    if payment.fiscal_code and invoice.fiscal_code:
        return payment.fiscal_code == invoice.fiscal_code
    a, b = company_key(payment.payer), company_key(invoice.client)
    return bool(a and b) and (a == b or SequenceMatcher(None, a, b).ratio() >= 0.85)


def mentioned(invoice: Invoice, details: str) -> bool:
    """The invoice number appears in the payment details as a whole token, ignoring spaces and leading zeros."""
    number = re.sub(r"\s+", "", invoice.number).lower()
    groups = re.findall(r"\d+", number)
    digits = groups[-1].lstrip("0") if groups else ""  # the sequence part: "FAC-0102" -> "102", "2026/4581" -> "4581"
    text = plain(details).replace(" ", "")
    if number and number in text:
        return True
    if not digits:
        return False
    if len(digits) >= 4:
        return re.search(rf"(?<!\d)0*{digits}(?!\d)", plain(details)) is not None
    # Short numbers count only right after a word such as "nr", "factura" or "fac", to avoid matching amounts.
    return re.search(rf"(?:nr|fac\w*|inv\w*)[\s.:#-]*0*{digits}(?!\d)", plain(details)) is not None


def reconcile(payments: list[Payment], invoices: list[Invoice]) -> Result:
    open_invoices = sorted(invoices, key=lambda invoice: (invoice.date, invoice.number))
    result = Result()
    pending = sorted(payments, key=lambda payment: (payment.date, payment.id))

    def take(payment: Payment, chosen: list[Invoice], confidence: str, rule: str, explanation: str) -> None:
        total = sum((invoice.amount for invoice in chosen), Decimal("0.00"))
        result.matches.append(Match(payment, chosen, confidence, rule, explanation, payment.amount - total))
        for invoice in chosen:
            open_invoices.remove(invoice)
        if len(chosen) == 1 and payment.amount < total:
            # A partial payment leaves the rest of the invoice open.
            open_invoices.append(replace(chosen[0], amount=total - payment.amount))
            open_invoices.sort(key=lambda invoice: (invoice.date, invoice.number))

    for rule in (_by_reference, _by_amount, _by_combination):
        still = []
        for payment in pending:
            found = rule(payment, open_invoices)
            if found:
                take(payment, *found)
            else:
                still.append(payment)
        pending = still

    for payment in pending:
        result.unmatched_payments.append((payment, _why_not(payment, open_invoices)))
    result.open_invoices = open_invoices
    return result


def _by_reference(payment: Payment, invoices: list[Invoice]):
    named = [invoice for invoice in invoices if mentioned(invoice, payment.details)]
    if not named:
        return None
    total = sum((invoice.amount for invoice in named), Decimal("0.00"))
    numbers = ", ".join(invoice.number for invoice in named)
    if total == payment.amount:
        return named, "sigur", "număr în destinație", f"Destinația plății menționează {numbers}, iar suma este exactă."
    kind = "parțială" if payment.amount < total else "mai mare decât factura"
    return named, "de verificat", "număr în destinație", (
        f"Destinația menționează {numbers}, dar plata de {payment.amount} este {kind} (facturat {total}).")


def _by_amount(payment: Payment, invoices: list[Invoice]):
    candidates = [i for i in invoices if same_client(payment, i) and i.amount == payment.amount]
    if len(candidates) == 1:
        invoice = candidates[0]
        return [invoice], "probabil", "client și sumă", (
            f"{payment.payer} are o singură factură deschisă de {invoice.amount}: {invoice.number}.")
    if len(candidates) > 1:
        oldest = candidates[0]
        others = ", ".join(i.number for i in candidates[1:])
        return [oldest], "de verificat", "client și sumă", (
            f"{payment.payer} are {len(candidates)} facturi de {payment.amount}; am ales cea mai veche ({oldest.number}). "
            f"Celelalte: {others}.")
    return None


def _by_combination(payment: Payment, invoices: list[Invoice], largest: int = 4):
    own = [invoice for invoice in invoices if same_client(payment, invoice)][:12]
    for size in range(2, min(largest, len(own)) + 1):
        for group in combinations(own, size):
            if sum((invoice.amount for invoice in group), Decimal("0.00")) == payment.amount:
                numbers = ", ".join(invoice.number for invoice in group)
                return list(group), "probabil", "mai multe facturi", (
                    f"Suma {payment.amount} acoperă exact facturile {numbers} ale aceluiași client.")
    return None


def _why_not(payment: Payment, invoices: list[Invoice]) -> str:
    own = [invoice for invoice in invoices if same_client(payment, invoice)]
    if not own:
        return f"Nu există facturi deschise pentru {payment.payer or 'plătitor'}" + (
            f" (cod fiscal {payment.fiscal_code})." if payment.fiscal_code else ".")
    closest = min(own, key=lambda invoice: abs(invoice.amount - payment.amount))
    listing = ", ".join(f"{i.number} ({i.amount})" for i in own[:5])
    return (f"Suma {payment.amount} nu corespunde facturilor deschise ale clientului: {listing}. "
            f"Cea mai apropiată: {closest.number}, diferență {payment.amount - closest.amount}.")
