"""Validate orders, aggregate paid revenue, and render a self-contained HTML report."""
from __future__ import annotations
import argparse
from collections import defaultdict
import csv
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from html import escape
import json
from pathlib import Path
import sys

FIELDS = {"order_id", "order_date", "category", "status", "amount_rub"}
STATUSES = {"paid", "cancelled", "refunded"}

@dataclass(frozen=True)
class Order:
    order_id: str
    day: date
    category: str
    status: str
    amount: int

def read_orders(path: Path) -> list[Order]:
    """Fail fast with the line number instead of silently excluding inconsistent rows."""
    orders = []
    seen = set()
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if set(reader.fieldnames or ()) != FIELDS or len(reader.fieldnames or ()) != len(FIELDS):
            raise ValueError(f"Ожидались пять столбцов: {', '.join(sorted(FIELDS))}")
        for line, row in enumerate(reader, 2):
            try:
                if None in row or any(v is None or not v.strip() for v in row.values()):
                    raise ValueError("пустое поле или неверное число столбцов")
                order_id, raw_day, cat, status, raw_amount = (row[k].strip() for k in
                    ("order_id", "order_date", "category", "status", "amount_rub"))
                if order_id in seen:
                    raise ValueError("повторный order_id")
                day = date.fromisoformat(raw_day)
                if day.isoformat() != raw_day:
                    raise ValueError("дата должна иметь формат YYYY-MM-DD")
                if status not in STATUSES:
                    raise ValueError("неизвестный статус")
                amount = int(raw_amount)
                if amount <= 0 or str(amount) != raw_amount:
                    raise ValueError("amount_rub должен быть положительным целым числом")
                orders.append(Order(order_id, day, cat, status, amount))
                seen.add(order_id)
            except ValueError as exc:
                raise ValueError(f"Строка {line}: {exc}") from exc
    if not orders:
        raise ValueError("Файл не содержит заказов")
    return orders

def money(n: int | float | Decimal) -> str:
    return f"{n:,.0f}".replace(",", " ") + " ₽"

def summarize(orders: list[Order]) -> dict:
    by_month: dict[str, int] = defaultdict(int)
    by_category: dict[str, int] = defaultdict(int)
    paid = [o for o in orders if o.status == "paid"]
    for o in orders:
        by_month[o.day.strftime("%Y-%m")] += o.amount if o.status == "paid" else 0
        by_category[o.category] += o.amount if o.status == "paid" else 0
    total = sum(o.amount for o in paid)
    months = dict(sorted(by_month.items()))
    return {
        "start": min(o.day for o in orders).isoformat(),
        "end": max(o.day for o in orders).isoformat(),
        "orders": len(orders), "paid_orders": len(paid),
        "cancelled": sum(o.status == "cancelled" for o in orders),
        "refunded": sum(o.status == "refunded" for o in orders),
        "revenue_rub": total,
        "average_order_rub": round(total / len(paid), 2) if paid else 0,
        "monthly_revenue_rub": months,
        "category_revenue_rub": dict(sorted(by_category.items(), key=lambda p:(-p[1], p[0]))),
    }

def svg_chart(values: dict[str, int], title: str, horizontal: bool = True) -> str:
    # Bar lengths share a zero origin and the maximum value is explicitly labelled.
    if not horizontal:
        raise ValueError("Only horizontal bars are supported")
    width, height, x0, plot = 780, 78 + 48*len(values), 220, 400
    max_value = max(max(values.values(), default=0), 1)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}">',
             '<rect width="100%" height="100%" rx="14" fill="#ffffff"/>',
             f'<text x="20" y="34" fill="#183449" font-family="Arial,sans-serif" font-size="21" font-weight="700">{escape(title)}</text>']
    for i, (label, amount) in enumerate(values.items()):
        y = 55 + i * 48
        bw = plot * amount / max_value
        # Clip overly long labels for layout; a full accessible label is included as title.
        short_label = label[:19] + "…" if len(label)>20 else label
        parts += [
            f'<title>{escape(label)}: {money(amount)}</title>',
            f'<text x="20" y="{y+22}" fill="#243b4d" font-family="Arial,sans-serif" font-size="15">{escape(short_label)}</text>',
            f'<rect x="{x0}" y="{y+5}" width="{plot}" height="22" rx="5" fill="#edf2f4"/>',
            f'<rect x="{x0}" y="{y+5}" width="{bw:.2f}" height="22" rx="5" fill="#087f82"/>',
            f'<text x="{x0+plot+12}" y="{y+22}" fill="#183449" font-family="Arial,sans-serif" font-size="15" font-weight="700">{money(amount)}</text>'
        ]
    parts.append('</svg>')
    return '\n'.join(parts)

def render(summary: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    m = summary
    charts = [("monthly", svg_chart(m["monthly_revenue_rub"], "Выручка по месяцам (₽)")),
              ("categories", svg_chart(m["category_revenue_rub"], "Выручка по категориям (₽)"))]
    for name, svg in charts:
        (out / f"{name}.svg").write_text(svg, encoding="utf-8")
    top, top_sales = next(iter(m["category_revenue_rub"].items()))
    top_share = top_sales / m["revenue_rub"] * 100 if m["revenue_rub"] else 0
    months = list(m["monthly_revenue_rub"].values())
    if len(months) >= 2 and months[0] > 0:
        growth = (months[-1] / months[0] - 1) * 100
        opening = f"Изменение выручки последнего месяца к первому: <b>{growth:+.1f}%</b>."
    else:
        opening = "Изменение первого и последнего месяца не рассчитано: недостаточно данных."
    insights = f"{opening} На категорию «{escape(top)}» приходится <b>{top_share:.1f}%</b> оплаченной выручки."
    status_rows = "".join(f"<tr><td>{label}</td><td>{m[key]}</td></tr>" for label,key in
                          [("Оплачено","paid_orders"),("Отменено","cancelled"),("Возвращено","refunded")])
    cards = "".join(f'<div class="tile"><span>{label}</span><strong>{value}</strong></div>' for label,value in [
        ("Выручка",money(m["revenue_rub"])),("Оплаченные заказы",m["paid_orders"]),
        ("Средний чек",money(m["average_order_rub"])),("Всего заказов",m["orders"])])
    html = f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Демо-отчёт | E-commerce</title><style>
*{{box-sizing:border-box}} body{{margin:0;background:#f0f5f6;color:#183449;font:16px/1.6 Arial,sans-serif}}
main{{max-width:980px;margin:auto;padding:28px}} header{{background:#133447;color:white;border-radius:20px;padding:32px}}
h1{{font-size:clamp(28px,5vw,44px);line-height:1.15;margin:12px 0}} .tag{{font-size:12px;letter-spacing:1px;color:#a6e7dc;text-transform:uppercase}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:16px;margin:20px 0}} .tile,section{{background:white;padding:22px;border-radius:15px}}
.tile span{{display:block;font-size:14px;color:#426274}} .tile strong{{font-size:clamp(24px,4vw,32px);line-height:1.35;display:block}}
section{{margin-top:20px}} svg{{width:100%;height:auto}} h2{{font-size:22px;margin-top:0}} table{{width:100%;border-collapse:collapse}} td{{padding:8px;border-bottom:1px solid #e5ecee}} td:last-child{{text-align:right;font-weight:bold}} footer{{color:#426274;font-size:14px;margin-top:20px}}
</style></head><body><main>
<header><div class="tag">Демо · Синтетические данные</div><h1>Продажи интернет-магазина</h1>
<p>Период: {m["start"]} — {m["end"]}</p></header>
<div class="grid">{cards}</div>
<section><h2>Главное</h2><p>{insights}</p><p>Динамика носит исключительно демонстрационный характер.</p></section>
<section>{charts[0][1]}</section><section>{charts[1][1]}</section>
<section><h2>Итоги по статусам</h2><table><thead><tr><th scope="col">Статус</th><th scope="col">Количество</th></tr></thead><tbody>{status_rows}</tbody></table>
<p>Выручка и средний чек включают только оплаченные заказы. Отменённые и полностью возвращённые заказы исключены из выручки. Это не расчёт прибыли.</p></section>
<footer>Демонстрационный проект: не является отчётом по реальному магазину. Все суммы в рублях, целые значения.</footer>
</main></body></html>"""
    (out / "report.html").write_text(html, encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(m, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="CSV с заказами")
    parser.add_argument("--out", type=Path, required=True, help="Папка для отчёта")
    args = parser.parse_args(argv)
    try:
        summary = summarize(read_orders(args.input))
        render(summary, args.out)
    except (OSError, ValueError, csv.Error) as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 2
    print(f"Отчёт: {args.out / 'report.html'}")
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
