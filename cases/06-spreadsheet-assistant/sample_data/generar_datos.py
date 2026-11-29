"""Genera los libros de ejemplo (ficticios y reproducibles): python generar_datos.py"""

import csv
import random
from datetime import date, timedelta
from pathlib import Path

from openpyxl import Workbook

random.seed(20251)
OUT = Path(__file__).parent / "workbooks" / "inbox"
OUT.mkdir(parents=True, exist_ok=True)
PRODUCTS = {"Router Pro": ("Redes", 4200, 2900), "Switch 24p": ("Redes", 9800, 7100), "Laptop Ejecutiva": ("Equipos", 52000, 43000),
            "Monitor 27": ("Equipos", 14500, 10900), "Licencia Nube Anual": ("Software", 18000, 6200), "Soporte Premium": ("Servicios", 7500, 3100)}
REGIONS = ["Distrito Nacional", "Norte", "Este", "Sur"]
SELLERS = ["Ana Pérez", "Luis Gómez", "María Rosario", "José Núñez"]

wb = Workbook()
ws = wb.active
ws.title = "Ventas"
ws.append(["fecha", "region", "producto", "cantidad", "precio_unitario", "costo_unitario", "vendedor", "cliente_email"])
rows = []
for i in range(400):
    d = date(2025, 1, 1) + timedelta(days=random.randint(0, 364))
    p = random.choice(list(PRODUCTS))
    cat, price, cost = PRODUCTS[p]
    q = random.randint(1, 12)
    seller = random.choice(SELLERS) + (" " if i % 17 == 0 else "")
    cost_cell = f"{cost:,.2f}" if i % 9 == 0 else cost  # algunas celdas de costo como texto
    rows.append([d, random.choice(REGIONS), p, q, price, cost_cell, seller, f"cliente{i:03d}@empresa{i % 23}.com.do"])
rows += rows[:3]  # duplicados
for r in rows:
    ws.append(r)
for c in ws["A"][1:]:
    c.number_format = "yyyy-mm-dd"
ps = wb.create_sheet("Productos")
ps.append(["producto", "categoria", "precio_lista"])
for p, (cat, price, _) in PRODUCTS.items():
    ps.append([p, cat, price])
wb.save(OUT / "ventas_2025.xlsx")

with open(OUT / "gastos_2025.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["mes", "departamento", "concepto", "monto"])
    for m in range(1, 13):
        for dep in ("Ventas", "Operaciones", "TI"):
            for concepto, base in (("Nómina", 950000), ("Viajes", 85000), ("Software", 120000)):
                w.writerow([f"2025-{m:02d}", dep, concepto, round(base * random.uniform(0.85, 1.2), 2)])
