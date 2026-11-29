# Datos de ejemplo (ficticios)

- `edgar/`: espejo mínimo de EDGAR para el emisor ficticio ACME Industrial Corp. (CIK 9999001) con la misma estructura de sec.gov y data.sec.gov: `company_tickers.json`, `submissions/`, `companyfacts/` (hechos XBRL) y `archives/` (10-K 2025 y 2024, 10-Q del tercer trimestre de 2025). El MD&A del 10-K 2025 incluye una línea de inyección de instrucciones para probar las defensas.
- `statements/inbox/cementos-norte-2025.txt`: estados financieros de un emisor local ficticio sin XBRL, en miles de RD$.
- `coverage/universe.csv`: universo para el lote programado.

Para usarlos sin internet: `EDGAR_SOURCE=store`. En producción, `EDGAR_SOURCE=sec` con `SEC_USER_AGENT` definido.
