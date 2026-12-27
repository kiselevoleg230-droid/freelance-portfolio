"""Generate fictional, deterministic e-commerce orders for the example."""
from pathlib import Path
import csv
from datetime import date
import random

ROOT = Path(__file__).resolve().parent
def generate(path: Path) -> None:
    rng = random.Random(42)
    categories = {"Дом и интерьер": (1200, 6000), "Спорт": (900, 8500),
                  "Электроника": (3500, 15500), "Книги": (250, 1400)}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["order_id", "order_date", "category", "status", "amount_rub"])
        order_id = 0
        for month, count in zip(range(7, 13), (95, 105, 117, 132, 145, 161)):
            for _ in range(count):
                order_id += 1
                category = rng.choices(list(categories), weights=[.32,.25,.23,.20], k=1)[0]
                low, high = categories[category]
                amount = rng.randrange(low, high+1, 50)
                status = rng.choices(["paid", "cancelled", "refunded"], weights=[.88,.08,.04], k=1)[0]
                writer.writerow([f"DEMO-{order_id:04}", date(2026,month,rng.randint(1,28)),
                                 category, status, amount])
if __name__ == "__main__":
    generate(ROOT / "data" / "orders.csv")
