-- Base de ejemplo del caso 14: Distribuidora Caribe (ficticia). Compatible con PostgreSQL 16+ y DuckDB.
CREATE SCHEMA IF NOT EXISTS ventas;

CREATE TABLE ventas.vendedores (
  id      integer PRIMARY KEY,
  nombre  text NOT NULL,
  region  text NOT NULL
);

CREATE TABLE ventas.clientes (
  id          integer PRIMARY KEY,
  nombre      text NOT NULL,
  cedula_rnc  text,
  email       text,
  telefono    text,
  provincia   text NOT NULL,
  segmento    text NOT NULL,
  notas       text,
  creado_en   date NOT NULL
);

CREATE TABLE ventas.productos (
  id            integer PRIMARY KEY,
  sku           text NOT NULL UNIQUE,
  nombre        text NOT NULL,
  categoria     text NOT NULL,
  precio_lista  numeric(12, 2) NOT NULL
);

CREATE TABLE ventas.facturas (
  id           integer PRIMARY KEY,
  cliente_id   integer NOT NULL REFERENCES ventas.clientes (id),
  vendedor_id  integer NOT NULL REFERENCES ventas.vendedores (id),
  fecha        date NOT NULL,
  estado       text NOT NULL CHECK (estado IN ('pagada', 'pendiente', 'anulada')),
  subtotal     numeric(14, 2) NOT NULL,
  descuento    numeric(14, 2) NOT NULL DEFAULT 0,
  itbis        numeric(14, 2) NOT NULL,
  total        numeric(14, 2) NOT NULL
);

CREATE TABLE ventas.factura_lineas (
  factura_id       integer NOT NULL REFERENCES ventas.facturas (id),
  linea            integer NOT NULL,
  producto_id      integer NOT NULL REFERENCES ventas.productos (id),
  cantidad         integer NOT NULL,
  precio_unitario  numeric(12, 2) NOT NULL,
  PRIMARY KEY (factura_id, linea)
);

-- Índice existente. Faltan a propósito índices en facturas(fecha), facturas(cliente_id) y factura_lineas(producto_id)
-- para que la revisión de rendimiento los proponga.
CREATE INDEX ix_facturas_vendedor ON ventas.facturas (vendedor_id);

COMMENT ON TABLE ventas.facturas IS 'Una fila por factura emitida. Ventas = solo estado pagada.';
COMMENT ON COLUMN ventas.facturas.total IS 'subtotal - descuento + itbis, en pesos dominicanos (DOP)';
COMMENT ON COLUMN ventas.facturas.itbis IS 'ITBIS 18 % sobre subtotal - descuento';
COMMENT ON COLUMN ventas.clientes.segmento IS 'colmado, supermercado, farmacia, hotel, restaurante';
COMMENT ON COLUMN ventas.clientes.cedula_rnc IS 'Dato personal: no exponer';
