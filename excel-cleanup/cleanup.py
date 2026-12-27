"""Small, auditable sales spreadsheet cleanup CLI."""
from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
import sys
import unicodedata

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

FIELDS = ("order_id", "date", "category", "quantity", "unit_price")
ALIASES = {
    "order id": "order_id", "номер заказа": "order_id",
    "дата": "date", "категория": "category",
    "количество": "quantity", "цена": "unit_price",
}
MONEY = Decimal("0.01")
MAX_QUANTITY = 1_000_000
MAX_PRICE = Decimal("1000000000")

def normalized(value):
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).split())

def parse_columns(header):
    cols = [ALIASES.get(normalized(h).lower(), normalized(h).lower()) for h in header]
    missing = set(FIELDS) - set(cols)
    if missing:
        raise ValueError(f"Missing columns: {', '.join(sorted(missing))}")
    if len(set(cols)) != len(cols):
        raise ValueError("Duplicate column names after normalization")
    return [cols.index(f) for f in FIELDS]

def read_rows(path, sheet=None):
    if path.suffix.lower() == ".csv":
        if sheet:
            raise ValueError("--sheet only applies to XLSX")
        with path.open(encoding="utf-8-sig", newline="") as handle:
            sample = handle.read(4096)
            handle.seek(0)
            try:
                delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t").delimiter
            except csv.Error:
                delimiter = ","
            rows = csv.reader(handle, delimiter=delimiter, strict=True)
            indices = parse_columns(next(rows, []))
            for line, row in enumerate(rows, 2):
                yield line, [row[i] if i < len(row) else None for i in indices], False
    elif path.suffix.lower() == ".xlsx":
        book = load_workbook(path, read_only=True, data_only=False)
        try:
            if sheet and sheet not in book.sheetnames:
                raise ValueError(f"Worksheet not found: {sheet}")
            ws = book[sheet] if sheet else book.active
            rows = iter(ws.rows)
            indices = parse_columns([cell.value for cell in next(rows, [])])
            for line, row in enumerate(rows, 2):
                selected = [row[i] if i < len(row) else None for i in indices]
                yield line, [cell.value if cell else None for cell in selected], any(
                    cell is not None and cell.data_type in ("f", "e") for cell in selected)
        finally:
            book.close()
    else:
        raise ValueError("Supported formats: .csv and .xlsx")

def parse_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = normalized(value)
    for pattern in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            pass
    raise ValueError("invalid_date")

def number(value, reason):
    try:
        # Spaces and decimal comma supported, no currency or grouping punctuation.
        cleaned = normalized(value).replace(" ", "").replace(",", ".")
        if not re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?", cleaned):
            raise ValueError(reason)
        result = Decimal(cleaned)
        if not result.is_finite():
            raise ValueError(reason)
        return result
    except InvalidOperation as exc:
        raise ValueError(reason) from exc

def convert(values):
    order_id, raw_date, category, raw_quantity, raw_price = values
    order_id = normalized(order_id).upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,63}", order_id):
        raise ValueError("invalid_order_id")
    when = parse_date(raw_date)
    category = normalized(category).casefold()
    if not category or len(category) > 100 or category.startswith(("=", "+", "-", "@")):
        raise ValueError("invalid_category")
    quantity = number(raw_quantity, "invalid_quantity")
    if not 0 < quantity <= MAX_QUANTITY or quantity != quantity.to_integral_value():
        raise ValueError("invalid_quantity")
    price = number(raw_price, "invalid_price")
    if not 0 <= price <= MAX_PRICE or price != price.quantize(MONEY):
        raise ValueError("invalid_price")
    return (order_id, when, category, int(quantity), price.quantize(MONEY))

def clean(rows):
    accepted, rejected, seen = [], [], {}
    for line, raw, has_formula in rows:
        try:
            if has_formula:
                raise ValueError("formula_or_error")
            record = convert(raw)
            if record[0] in seen:
                raise ValueError("duplicate" if record == seen[record[0]] else "conflicting_duplicate")
            seen[record[0]] = record
            accepted.append(record)
        except ValueError as exc:
            rejected.append((line, str(exc), *raw))
    return accepted, rejected

def summary_rows(accepted):
    totals = defaultdict(lambda: [0, 0, Decimal("0")])
    for _, _, category, quantity, price in accepted:
        totals[category][0] += 1
        totals[category][1] += quantity
        totals[category][2] += quantity * price
    return [(category, *totals[category]) for category in sorted(totals)]

def add_sheet(book, title, header, rows, money_columns=(), date_columns=()):
    ws = book.create_sheet(title)
    ws.append(list(header))
    for row in rows:
        ws.append(list(row))
        # Never turn untrusted string fields into executable Excel formulas.
        for cell, value in zip(ws[ws.max_row], row):
            if isinstance(value, str):
                cell.data_type = "s"
    for cell in ws[1]:
        cell.font = Font(color="FFFFFF", bold=True)
        cell.fill = PatternFill("solid", fgColor="19344C")
        cell.alignment = Alignment(vertical="center")
    ws.row_dimensions[1].height = 23
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    for col in money_columns:
        for cell in list(ws.columns)[col-1][1:]:
            cell.number_format = '#,##0.00'
    for col in date_columns:
        for cell in list(ws.columns)[col-1][1:]:
            cell.number_format = "yyyy-mm-dd"
    for col in ws.columns:
        longest = max(len(str(cell.value or "")) for cell in col)
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(45, max(14, longest+3))
    return ws

def save_report(output, accepted, rejected):
    book = Workbook()
    book.remove(book.active)
    add_sheet(book, "cleaned", (*FIELDS, "revenue"),
              [(*r, r[3] * r[4]) for r in accepted], (5,6), (2,))
    summary = summary_rows(accepted)
    add_sheet(book, "summary", ("category", "orders", "units", "revenue"), summary, (4,))
    add_sheet(book, "rejected", ("source_row", "reason", *FIELDS), rejected)
    reasons = Counter(r[1] for r in rejected)
    add_sheet(book, "audit", ("metric", "value"), [
        ("rows_read", len(accepted)+len(rejected)),
        ("rows_accepted", len(accepted)), ("rows_rejected", len(rejected)),
        *[(f"rejected:{k}", v) for k,v in sorted(reasons.items())],
    ])
    book.save(output)

def main(argv=None):
    p = argparse.ArgumentParser(description="Clean a sales CSV/XLSX and export an auditable Excel report")
    p.add_argument("input", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--sheet", help="XLSX worksheet name (default: active sheet)")
    p.add_argument("--overwrite", action="store_true", help="Replace an existing output file")
    args = p.parse_args(argv)
    try:
        if args.output.suffix.lower() != ".xlsx":
            raise ValueError("Output must have .xlsx extension")
        if args.input.resolve() == args.output.resolve():
            raise ValueError("Input and output must be different files")
        if args.output.exists() and not args.overwrite:
            raise ValueError("Output already exists; use --overwrite")
        accepted, rejected = clean(read_rows(args.input, args.sheet))
        save_report(args.output, accepted, rejected)
    except (OSError, ValueError, csv.Error, UnicodeError) as exc:
        p.exit(2, f"Error: {exc}\n")
    print(f"Accepted: {len(accepted)}; rejected: {len(rejected)}; report: {args.output}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
