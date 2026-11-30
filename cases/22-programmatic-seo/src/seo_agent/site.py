"""Sitio estático: páginas por combinación, páginas índice, enlazado interno, datos estructurados, sitemap y robots.

Todo lo visible sale de los datos (tabla, listados) o de los bloques verificados. El HTML escapa cada valor.
Las páginas débiles llevan noindex y quedan fuera del sitemap; las retiradas redirigen a su página índice
(redirect_page) y quedan en redirects.json.
"""

from __future__ import annotations

import html
import json
from datetime import UTC, datetime

from .dataset import slug


def _fmt(n) -> str:
    return f"{n:,.0f}" if isinstance(n, int) or float(n).is_integer() else f"{n:,.1f}"


def labels(cfg: dict, data: dict) -> dict:
    lab = cfg["labels"]
    plural = lab["type_plural"][data["type"]]
    return {"type_plural": plural, "type_plural_cap": plural[0].upper() + plural[1:], "operation_label": lab["operation"][data["operation"]],
            "sector": data["sector"], "sector_slug": slug(data["sector"]), "city": cfg["site"]["city"], "type": data["type"],
            "operation": data["operation"]}


def page_url(cfg: dict, ptype: dict, data: dict) -> str:
    return ptype["url"].format(**labels(cfg, data))


def hub_url(data: dict) -> str:
    return f"/{data['operation']}/{data['type']}/"


def _head(title: str, desc: str, canonical: str, robots: str, ld: list[dict]) -> str:
    safe = [json.dumps(x, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e") for x in ld]  # ningún dato abre ni cierra etiquetas
    lds = "\n".join(f'<script type="application/ld+json">{x}</script>' for x in safe)
    return (f'<!DOCTYPE html>\n<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{html.escape(title)}</title><meta name=\"description\" content=\"{html.escape(desc)}\">"
            f'<link rel="canonical" href="{html.escape(canonical)}"><meta name="robots" content="{robots}">'
            f'<meta property="og:title" content="{html.escape(title)}"><meta property="og:type" content="website">{lds}</head>')


def _desc(text: str) -> str:
    first = text.split(". ")[0].strip().rstrip(".") + "."
    return first if len(first) <= 155 else first[:152].rsplit(" ", 1)[0] + "..."


def render_page(cfg: dict, ptype: dict, page: dict, listings: list[dict], links: list[tuple[str, str]], indexable: bool) -> str:
    d, b, lab = page["data"], page["blocks"], labels(cfg, page["data"])
    base = cfg["site"]["base_url"].rstrip("/")
    url = page_url(cfg, ptype, d)
    title, h1 = ptype["title"].format(**lab), ptype["h1"].format(**lab)
    crumbs = [("Inicio", "/"), (f"{lab['type_plural_cap']} en {lab['operation_label']}", hub_url(d)), (d["sector"], url)]
    shown = sorted(listings, key=lambda r: r["updated_at"], reverse=True)[: ptype.get("listings_shown", 12)]
    ld = [
        {"@context": "https://schema.org", "@type": "BreadcrumbList",
         "itemListElement": [{"@type": "ListItem", "position": i, "name": n, "item": base + u} for i, (n, u) in enumerate(crumbs, 1)]},
        {"@context": "https://schema.org", "@type": "ItemList", "name": h1, "numberOfItems": d["active_listings"],
         "itemListElement": [{"@type": "ListItem", "position": i, "url": f"{base}/propiedad/{r['listing_id']}/",
                              "name": f"{lab['type'].capitalize()} de {r['m2']} m2 en {d['sector']}"} for i, r in enumerate(shown, 1)]},
    ]
    per = " al mes" if d["operation"] == "alquiler" else ""
    rows = [("Propiedades activas", _fmt(d["active_listings"])), ("Precio mediano" + per, f"USD {_fmt(d['price_median_usd'])}"),
            ("Rango de precios (10 % a 90 %)" + per, f"USD {_fmt(d['price_p10_usd'])} a USD {_fmt(d['price_p90_usd'])}"),
            ("Tamaño mediano", f"{_fmt(d['m2_median'])} m2"),
            ("Precio mediano por m2" + (" al mes" if d["operation"] == "alquiler" else ""), f"USD {_fmt(d['price_per_m2_median_usd'])}")]
    if "bedrooms_median" in d:
        rows.append(("Habitaciones (mediana)", str(d["bedrooms_median"])))
    rows += [(a["name"].capitalize(), f"{a['share_pct']} %") for a in d["top_amenities"]]
    e = html.escape
    body = ['<body><nav aria-label="migas">' + " &rsaquo; ".join(f'<a href="{e(u)}">{e(n)}</a>' for n, u in crumbs) + "</nav>",
            f"<main><h1>{e(h1)}</h1><p>{e(b['intro'])}</p>",
            "<table><caption>Datos del mercado</caption>" + "".join(f"<tr><th>{e(k)}</th><td>{e(v)}</td></tr>" for k, v in rows) + "</table>",
            "<section><h2>Propiedades disponibles</h2><ul>"
            + "".join(f'<li><a href="/propiedad/{e(r["listing_id"])}/">{e(lab["type"].capitalize())} de {r["m2"]} m2'
                      + (f", {r['bedrooms']} hab." if r["bedrooms"] else "") + f" - USD {_fmt(r['price_usd'])}</a></li>" for r in shown)
            + "</ul></section>",
            f"<section><h2>Mercado en {e(d['sector'])}</h2><p>{e(b['market_summary'])}</p></section>"]
    if links:
        body.append("<section><h2>Búsquedas relacionadas</h2><ul>" + "".join(f'<li><a href="{e(u)}">{e(t)}</a></li>' for t, u in links) + "</ul></section>")
    body.append(f"<p><small>Datos del inventario actualizados al {e(d['updated_at'])}.</small></p></main></body></html>")
    return _head(title, _desc(b["intro"]), base + url, "index, follow" if indexable else "noindex, follow", ld) + "".join(body)


def render_hub(cfg: dict, op: str, ptype: str, children: list[tuple[str, str, int]]) -> str:
    lab = cfg["labels"]
    plural = lab["type_plural"][ptype]
    title = f"{plural[0].upper() + plural[1:]} en {lab['operation'][op]} en {cfg['site']['city']} por sector"
    base = cfg["site"]["base_url"].rstrip("/")
    url = f"/{op}/{ptype}/"
    ld = [{"@context": "https://schema.org", "@type": "ItemList", "name": title,
           "itemListElement": [{"@type": "ListItem", "position": i, "url": base + u, "name": n} for i, (n, u, _) in enumerate(children, 1)]}]
    items = "".join(f'<li><a href="{html.escape(u)}">{html.escape(n)}</a> ({c} propiedades)</li>' for n, u, c in children)
    return _head(title, f"{title}: {len(children)} sectores con inventario activo.", base + url, "index, follow", ld) + \
        f"<body><main><h1>{html.escape(title)}</h1><ul>{items}</ul></main></body></html>"


def render_home(cfg: dict, hubs: list[tuple[str, str, int]]) -> str:
    """Raíz del sitio programático: enlaza las páginas índice (título, URL, cantidad de sectores)."""
    base = cfg["site"]["base_url"].rstrip("/")
    title = f"Propiedades por sector en {cfg['site']['city']}"
    items = "".join(f'<li><a href="{html.escape(u)}">{html.escape(t)}</a> ({n} sectores)</li>' for t, u, n in hubs)
    return _head(title, f"{title}: venta y alquiler con datos del inventario.", base + "/", "index, follow", []) + \
        f"<body><main><h1>{html.escape(title)}</h1><ul>{items}</ul></main></body></html>"


def not_found(cfg: dict) -> str:
    return _head("Página no encontrada", "La página no existe.", cfg["site"]["base_url"].rstrip("/") + "/404.html", "noindex, follow", []) + \
        '<body><main><h1>Página no encontrada</h1><p><a href="/">Ver propiedades por sector</a></p></main></body></html>'


def redirect_page(cfg: dict, target: str) -> str:
    """Página retirada: redirección inmediata a su índice. Google trata el meta refresh de 0 segundos como redirección
    permanente; redirects.json conserva el mapa para quien prefiera 301 en el CDN (README, sección Redirecciones)."""
    url = html.escape(cfg["site"]["base_url"].rstrip("/") + target)
    return (f'<!DOCTYPE html>\n<html lang="es"><head><meta charset="utf-8"><title>Contenido trasladado</title>'
            f'<meta name="robots" content="noindex, follow"><link rel="canonical" href="{url}">'
            f'<meta http-equiv="refresh" content="0; url={url}"></head><body><p><a href="{url}">Ver propiedades disponibles</a></p></body></html>')


def sitemap(cfg: dict, entries: list[tuple[str, str]]) -> str:
    base = cfg["site"]["base_url"].rstrip("/")
    urls = "".join(f"<url><loc>{html.escape(base + u)}</loc><lastmod>{m}</lastmod></url>" for u, m in sorted(entries))
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n'


def robots(cfg: dict) -> str:
    return f"User-agent: *\nAllow: /\nSitemap: {cfg['site']['base_url'].rstrip('/')}/sitemap.xml\n"


def today() -> str:
    return datetime.now(UTC).date().isoformat()
