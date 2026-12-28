"""Generate fictional monthly store performance; one row per month/category/channel."""
import calendar, json, random
from pathlib import Path
random.seed(37)
rows=[]
categories=[("Электроника",1.20,6400,.23),("Дом и сад",1.00,3900,.34),("Одежда",.86,3200,.40),("Спорт",.66,4300,.32)]
channels=[("Сайт",1.10),("Маркетплейсы",1.48),("Розница",.77)]
season=[.74,.81,.95,1.03,.96,1.10,1.01,1.08,1.15,1.28,1.63,1.90]
for y in [2025,2026]:
 for mo in range(1,13):
  for cat,scale,price,margin in categories:
   for ch,cf in channels:
    trend=1 + .016*(mo-1) + .13*(y-2025)
    orders=round(80*scale*cf*season[mo-1]*trend*random.uniform(.91,1.09))
    rev=orders*round(price*random.uniform(.91,1.09))
    profit=round(rev*margin*random.uniform(.94,1.04))
    rows.append({"period":str(y),"month":f"{y}-{mo:02d}-01","category":cat,"channel":ch,"orders":orders,"revenue":rev,"grossProfit":profit})
snapshot={"surface":"dashboard","title":"Продажи интернет-магазина","status":"fixture","generatedAt":"2026-12-28T00:00:00Z","buildStatus":"creating",
"filters":[{"id":"period","label":"Период","field":"period","defaultValue":"2026"},{"id":"category","label":"Категория","field":"category","defaultValue":"all"},{"id":"channel","label":"Канал","field":"channel","defaultValue":"all"}],
"queries":{"store_sales":{"rows":rows,"source":{"label":"Синтетические данные: демонстрационные продажи","filters":["2025–2026 гг.; 12 месяцев × 4 категории × 3 канала"],"metricDefinitions":[{"label":"Выручка","definition":"Сумма условных оплаченных продаж, ₽."},{"label":"Заказы","definition":"Количество условных оплаченных заказов."},{"label":"Валовая прибыль","definition":"Выручка за вычетом условной себестоимости. Операционные расходы не учитываются."},{"label":"Средний чек","definition":"Выручка, делённая на число оплаченных заказов. ₽."},{"label":"Валовая маржа","definition":"Валовая прибыль / выручка."}],"evidenceFlow":[{"title":"Генерация","detail":"Условная модель продаж, фиксированный seed 37. Реальных клиентов, операций и источников нет."}]},"methods":{"language":"python","code":"См. generate_data.py. Одна строка = месяц × категория × канал."}}}}
path=Path(__file__).parent/"snapshot.json"
path.write_text(json.dumps(snapshot,ensure_ascii=False,indent=2),encoding="utf-8")
