# Bank Reconciler: potrivirea plăților din bancă cu facturile, cu explicații

Primește extrasul bancar și lista facturilor neachitate, ambele în CSV. Pentru fiecare plată găsește factura sau
facturile pe care le achită și explică de ce a ales-o. Ce nu se potrivește apare separat, cu motivul. La final
generează un raport Excel pe care contabilul îl poate verifica rapid.

**Stack:** Python 3.11+ · openpyxl · pytest · GitHub Actions. Nu are alte dependențe și nu are nevoie de internet.

## Regulile, de la cea mai sigură

| # | Regula | Încredere |
|---|---|---|
| 1 | Numărul facturii apare în destinația plății, iar suma e exactă | **sigur** |
| 2 | Numărul apare, dar suma diferă (plată parțială sau mai mare) | **de verificat** |
| 3 | Același client (cod fiscal sau nume) și suma exactă a unei singure facturi | **probabil** |
| 4 | Același client, iar suma acoperă exact 2–4 facturi deschise | **probabil** |

Câteva detalii care contează în practică:

- Numărul facturii este recunoscut și scris altfel: „FAC-0102” se potrivește cu „factura nr. 102”, dar nu cu
  „plata 102 lei”.
- Numele firmelor se compară fără forma juridică și fără diacritice: „S.R.L. Delta Soft” = „DELTA SOFT SRL”.
- Codul fiscal are prioritate față de nume: un cod diferit înseamnă alt client, chiar dacă numele seamănă.
- O plată parțială lasă restul facturii deschis.
- Plățile ieșite (sume negative) sunt ignorate.
- Pentru o plată nepotrivită, raportul spune ce facturi deschise are clientul și care e cea mai apropiată ca sumă.

Potrivirea folosește reguli clare, nu un model AI. La bani, fiecare decizie trebuie să poată fi explicată și refăcută.

## Pornire

```bash
python -m venv .venv && source .venv/bin/activate   # pe Windows: .venv\Scripts\activate
pip install -e ".[dev]"
reconcile samples/extras.csv samples/facturi.csv --xlsx raport.xlsx
```

Rezultatul pentru datele de exemplu:

```text
Plăți potrivite: 5 (sigure: 2), de verificat: 4
Facturi neachitate: 2 în valoare de 3400.00 (restante: 2)

[       sigur] P1    5000.00 → FAC-0101: Destinația plății menționează FAC-0101, iar suma este exactă.
[de verificat] P2    1200.00 → FAC-0102: Destinația menționează FAC-0102, dar plata de 1200.00 este parțială (facturat 1500.00).
[       sigur] P7     800.00 → FAC-0106: Destinația plății menționează FAC-0106, iar suma este exactă.
[    probabil] P4    2750.50 → FAC-0105: S.R.L. Delta Soft are o singură factură deschisă de 2750.50: FAC-0105.
[    probabil] P3    3450.00 → FAC-0103, FAC-0104: Suma 3450.00 acoperă exact facturile FAC-0103, FAC-0104 ale aceluiași client.
[ nepotrivită] P5     900.00: Nu există facturi deschise pentru Omega Service SRL (cod fiscal 1000000000055).
```

Raportul Excel are patru foi: **Rezumat**, **Potriviri** (colorate după încredere), **Plăți nepotrivite** și
**Facturi neachitate**, cu zilele de întârziere.

## Formatul fișierelor

CSV cu `;`, `,` sau tab. Separatorul se detectează singur, iar sumele pot fi scrise ca `1 234,50` sau `1,234.50`.

| Extras | Facturi |
|---|---|
| `data`, `suma`, `platitor`, `cod_fiscal` (opțional), `destinatia` (opțional) | `numar`, `data`, `client`, `cod_fiscal` (opțional), `suma`, `scadenta` (opțional) |

Sunt acceptate și numele de coloane în engleză (`date`, `amount`, `payer`, `details`, `number`, `due` …).

## Structura

```text
src/bank_reconciler/
  data.py     citirea și validarea fișierelor CSV
  match.py    regulile de potrivire și explicațiile
  report.py   raportul Excel și cel text
  cli.py      linia de comandă
tests/        20 de teste: exemplul complet, cazuri limită, formate, erori de intrare, Excel, CLI
```

## Teste

```bash
pytest -q
ruff check src tests
```

---

**English:** Deterministic bank-to-invoice reconciliation: invoice references in payment details, client + exact
amount, and multi-invoice combinations, each match with a confidence level and a human-readable explanation.
Partial payments, legal-form-insensitive name matching, Excel report. 20 tests, CI with GitHub Actions.

Autor: **Dicusară Marius** · Licență: [MIT](LICENSE)
