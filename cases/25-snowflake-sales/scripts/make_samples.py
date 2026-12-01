"""Datos de ejemplo del caso 25: empresa de bebidas con distribución nacional (ficticia).

  python scripts/make_samples.py

Genera sample_data/snow/:
  datos/*.csv        territorios, clientes, productos, ventas semanales (26 semanas), cuotas mensuales, sell-out
  seguridad/*.csv    acceso por territorio y acceso total (lo que lee la política de acceso por fila)
  usuarios.csv       usuarios de ejemplo: nombre en Snowflake, login (UPN de Entra ID) y rol
  docs/*.md          política de descuentos, catálogo y política de crédito (Cortex Search)
  config/asistente.yaml
Los datos incluyen tres clientes con caída de volumen mayor al umbral y uno con caída menor, para el resumen semanal.
"""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "sample_data" / "snow"
TODAY = date(2026, 11, 30)  # lunes; la última semana completa empieza el 23 de noviembre
WEEKS = 26
DOMAIN = "bebidas.example"

TERRITORIES = [
    ("T01", "Santo Domingo Norte", "Metro", "Sur", "ana.reyes"),
    ("T02", "Santo Domingo Este", "Metro", "Sur", "ana.reyes"),
    ("T03", "Santiago", "Norte", "Cibao", "pedro.santos"),
    ("T04", "La Vega", "Norte", "Cibao", "pedro.santos"),
    ("T05", "La Romana", "Este", "Este", "laura.mejia"),
]
SELLERS = {"T01": "jose.perez", "T02": "maria.gomez", "T03": "luis.tavarez", "T04": "carmen.diaz", "T05": "rafael.cruz"}
PRODUCTS = [
    ("P01", "TC-2L", "Tropi Cola", "Refrescos", "2 L x 8", 6.40, 4.10),
    ("P02", "TL-2L", "Tropi Limón", "Refrescos", "2 L x 8", 6.10, 3.95),
    ("P03", "AV-500", "AquaVida", "Agua", "500 ml x 24", 4.80, 2.60),
    ("P04", "FR-1L", "Frutal Naranja", "Jugos", "1 L x 12", 9.20, 6.30),
    ("P05", "MR-355", "Malta Real", "Maltas", "355 ml x 24", 11.50, 7.40),
    ("P06", "VO-250", "Voltio", "Energizantes", "250 ml x 24", 18.90, 11.20),
]
CLIENT_NAMES = {
    "T01": ["Colmado La Esquina", "Supermercado Villa Mella", "Colmado Don Pepe", "Cafetería Los Prados", "Colmado El Progreso",
            "Supermercado Norte Plaza", "Restaurante El Fogón", "Distribuidora Norte"],
    "T02": ["Colmado Los Mina", "Supermercado Megacentro", "Colmado La Fe", "Bar El Malecón", "Colmado San Isidro",
            "Supermercado Las Américas", "Pica Pollo Don Luis", "Distribuidora Oriental"],
    "T03": ["Supermercado El Cibao", "Colmado Gurabo", "Colmado Los Jardines", "Restaurante La Terraza", "Colmado Pekín",
            "Supermercado Bella Vista", "Cafetería Monumento", "Distribuidora Cibao"],
    "T04": ["Colmado Río Verde", "Supermercado La Vega Real", "Colmado Pontón", "Restaurante Santo Cerro", "Colmado Villa Rosa",
            "Supermercado Jarabacoa", "Bar La Esquina Vegana", "Distribuidora Central"],
    "T05": ["Hotel Bahía", "Colmado Villa Verde", "Supermercado La Romana", "Restaurante Casa de Campo", "Colmado Piedra Linda",
            "Supermercado Bayahíbe", "Bar El Muelle", "Distribuidora del Este"],
}
CHANNEL = {"Colmado": "colmado", "Supermercado": "supermercado", "Restaurante": "horeca", "Cafetería": "horeca", "Bar": "horeca",
           "Pica": "horeca", "Hotel": "horeca", "Distribuidora": "distribuidor"}
DROPS = {"Colmado La Esquina": 0.55, "Supermercado El Cibao": 0.62, "Hotel Bahía": 0.48, "Colmado Pontón": 0.88}  # factor de las últimas 4 semanas


def _write(path: Path, header: list[str], rows: list[list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def main() -> None:
    rnd = random.Random(25)
    last_week = TODAY - timedelta(days=7)
    weeks = [last_week - timedelta(weeks=i) for i in range(WEEKS)][::-1]
    _write(OUT / "datos/territorios.csv", ["territorio_id", "nombre", "zona", "region", "supervisor_login"],
           [[t, n, z, r, f"{s}@{DOMAIN}"] for t, n, z, r, s in TERRITORIES])
    _write(OUT / "datos/productos.csv", ["producto_id", "sku", "marca", "categoria", "presentacion", "precio_caja", "costo_caja"],
           [list(p) for p in PRODUCTS])
    clients, ventas, sellout = [], [], []
    cid = 0
    for t, *_ in TERRITORIES:
        for name in CLIENT_NAMES[t]:
            cid += 1
            channel = CHANNEL[name.split()[0]]
            clients.append([f"C{cid:03d}", name, channel, t, f"{SELLERS[t]}@{DOMAIN}", f"809-555-{1000 + cid:04d}"])
            scale = {"colmado": 1.0, "supermercado": 4.0, "horeca": 1.6, "distribuidor": 9.0}[channel]
            for wk in weeks:
                factor = DROPS.get(name, 1.0) if wk > last_week - timedelta(weeks=4) else 1.0
                for pid, _, _, _, _, price, cost in PRODUCTS:
                    base = {"P01": 22, "P02": 14, "P03": 18, "P04": 7, "P05": 9, "P06": 4}[pid]
                    cajas = max(0, round(base * scale * factor * rnd.uniform(0.9, 1.1)))
                    if cajas == 0:
                        continue
                    descuento = 0.05 if channel in ("supermercado", "distribuidor") else 0.0
                    ventas.append([f"V{len(ventas) + 1:06d}", wk.isoformat(), f"C{cid:03d}", pid, t, cajas,
                                   round(cajas * price * (1 - descuento), 2), round(cajas * cost, 2)])
                    if channel == "distribuidor":
                        sellout.append([wk.isoformat(), f"C{cid:03d}", pid, t, round(cajas * rnd.uniform(0.85, 1.0)), rnd.randint(60, 95)])
    _write(OUT / "datos/clientes.csv", ["cliente_id", "nombre", "canal", "territorio_id", "vendedor_login", "telefono"], clients)
    _write(OUT / "datos/ventas.csv", ["venta_id", "fecha", "cliente_id", "producto_id", "territorio_id", "cajas", "venta_neta", "costo"], ventas)
    _write(OUT / "datos/sell_out.csv", ["semana", "distribuidor_id", "producto_id", "territorio_id", "cajas_sell_out", "puntos_venta_activos"], sellout)
    quotas = []
    for month in sorted({date(w.year, w.month, 1) for w in weeks}):
        for t, *_ in TERRITORIES:
            sold = sum(v[5] for v in ventas if v[4] == t and v[1].startswith(month.strftime("%Y-%m")))
            target = {"T02": 1.30, "T05": 1.12}.get(t, 0.97)  # T02 y T05 quedan bajo la cuota en noviembre
            quotas.append([month.isoformat(), t, f"{SELLERS[t]}@{DOMAIN}", max(100, int(round(sold * target, -1)))])
    _write(OUT / "datos/cuotas.csv", ["mes", "territorio_id", "vendedor_login", "cuota_cajas"], quotas)

    users = [["GVENTAS", f"gerente.ventas@{DOMAIN}", "VENTAS_SUPERVISOR"], ["BIANALISTA", f"bi.analista@{DOMAIN}", "VENTAS_BI"]]
    access = []
    for t, _, _, _, sup in TERRITORIES:
        seller = SELLERS[t]
        users.append([seller.replace(".", "").upper(), f"{seller}@{DOMAIN}", "VENTAS_VENDEDOR"])
        access.append([seller.replace(".", "").upper(), t])
        access.append([sup.replace(".", "").upper(), t])
    for sup in sorted({s for *_, s in TERRITORIES}):
        users.append([sup.replace(".", "").upper(), f"{sup}@{DOMAIN}", "VENTAS_SUPERVISOR"])
    _write(OUT / "usuarios.csv", ["user_name", "login_name", "default_role"], users)
    _write(OUT / "seguridad/acceso_territorio.csv", ["user_name", "territorio_id"], access)
    _write(OUT / "seguridad/acceso_total.csv", ["user_name", "motivo"],
           [["GVENTAS", "gerente nacional de ventas"], ["BIANALISTA", "equipo de BI"], ["SVC_ASISTENTE_VENTAS", "resumen semanal y uso (servicio)"]])

    (OUT / "docs").mkdir(parents=True, exist_ok=True)
    (OUT / "docs/politica_descuentos.md").write_text("""# Política comercial de descuentos 2026

## Alcance
Aplica a todas las ventas a clientes de los canales colmado, supermercado, horeca y distribuidor.

## Descuentos por canal
- Supermercados y distribuidores tienen un descuento base de 5 % sobre el precio de lista por caja.
- Colmados y horeca compran a precio de lista.

## Descuentos adicionales
- Un vendedor puede otorgar hasta 3 % adicional en pedidos de 200 cajas o más, sin aprobación.
- Entre 3 % y 8 % adicional requiere aprobación del supervisor de zona.
- Más de 8 % adicional requiere aprobación del gerente nacional de ventas y de finanzas.
- Las promociones de lanzamiento (por ejemplo, Voltio en el canal horeca) tienen su propio presupuesto y no se suman a los descuentos adicionales.

## Recuperación de clientes
Para un cliente con caída de volumen mayor a 20 % en cuatro semanas, el supervisor puede aprobar hasta 5 % adicional durante cuatro semanas, una vez por trimestre.
""", encoding="utf-8")
    (OUT / "docs/catalogo_2026.md").write_text("\n".join(
        ["# Catálogo de productos 2026", ""] +
        [f"## {m} ({sku})\n- Categoría: {c}\n- Presentación: {pr}\n- Precio de lista por caja: USD {p:.2f}\n" for _, sku, m, c, pr, p, _ in PRODUCTS] +
        ["## Notas", "- Voltio se vende solo a mayores de 18 años; no se exhibe junto a jugos infantiles."]), encoding="utf-8")
    (OUT / "docs/politica_credito.md").write_text("""# Política de crédito a clientes

- Colmados: pago contra entrega o crédito a 7 días con historial de 6 meses.
- Supermercados y horeca: crédito a 30 días con línea aprobada por finanzas.
- Distribuidores: crédito a 45 días; límite revisado cada trimestre.
- Un cliente con facturas vencidas a más de 30 días queda en pago contra entrega hasta regularizar.
""", encoding="utf-8")

    (OUT / "config").mkdir(parents=True, exist_ok=True)
    (OUT / "config/asistente.yaml").write_text("""# Configuración del asistente (sube a snow/config/asistente.yaml)
snowflake:
  database: VENTAS_IA
  agent: VENTAS_IA.APP.ASISTENTE_VENTAS
  semantic_view: VENTAS_IA.SEMANTICA.VENTAS
  warehouse: WH_ASISTENTE_VENTAS
  role_scope: session:role-any         # alcance del recurso de Snowflake en Entra ID
preguntas:
  max_chars: 1000
  # Las cifras de la respuesta deben estar en los resultados de Cortex Analyst o en los documentos citados
  verificar_cifras: true
resumen_semanal:
  semanas: 4                   # compara las últimas 4 semanas completas con las 4 anteriores
  caida_pct: 20                # umbral de caída de cajas para listar un cliente
  min_cajas_anterior: 50       # ignora clientes muy pequeños
acciones:
  ttl_horas: 24
  # Canales de Teams a los que un usuario puede compartir una respuesta (con confirmación). Las URL de los flujos de
  # Workflows viven en el secreto teams-webhooks del gateway, con estas mismas claves.
  canales: [ventas-metro, ventas-norte, ventas-este, gerencia-comercial]
""", encoding="utf-8")
    print(f"{len(clients)} clientes, {len(ventas)} filas de ventas, {len(sellout)} de sell-out, {len(quotas)} cuotas -> {OUT}")


if __name__ == "__main__":
    main()
