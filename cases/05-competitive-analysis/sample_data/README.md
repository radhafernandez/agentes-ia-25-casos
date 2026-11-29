# Datos de ejemplo (ficticios)

- `config/watchlist.yaml`: dos competidores ficticios (Banco Horizonte, directo; NovaPay Inc., indirecto con ticker NOVA).
- `config/positioning.md`: posicionamiento propio de un banco ficticio, fuente única de "cómo ganamos".
- `web/fixtures/v1` y `v2`: dos versiones de las páginas y del RSS para simular una semana de cambios (subida de tasa de ahorro, exoneración de cargo anual, nuevo producto, alianza, nombramiento con una línea de inyección de instrucciones, rebaja del plan Pro de NovaPay).
- `web/fixtures/index.json` apunta a v1. Para simular cambios en un despliegue con `WEB_SOURCE=store`: ejecute `scan`, copie `index-v2.json` sobre `index.json` y ejecute `scan` de nuevo.
- `edgar/`: espejo mínimo para el benchmark XBRL de NOVA (`EDGAR_SOURCE=store`).
