"""Acceso a los sistemas del negocio (pedidos y casos). El modelo nunca llama al backend: lo hace el código,
siempre filtrando por el cliente autenticado de la sesión.

HttpBackend: API REST propia (BACKEND_URL y BACKEND_API_KEY). StoreBackend: archivos JSON (pruebas y demostración).
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request


class Backend:
    def order(self, customer_id: str, order_id: str) -> dict | None: ...
    def cases(self, customer_id: str) -> list[dict]: ...
    def create_case(self, customer_id: str, case: dict) -> str: ...


class StoreBackend(Backend):
    def __init__(self, store, prefix: str = "support/backend/"):
        self.store, self.prefix = store, prefix

    def _load(self, name):
        try:
            return json.loads(self.store.get(self.prefix + name))
        except Exception:
            return []

    def order(self, customer_id, order_id):
        return next((o for o in self._load("orders.json") if o["order_id"] == order_id and o["customer_id"] == customer_id), None)

    def cases(self, customer_id):
        return [c for c in self._load("cases.json") if c["customer_id"] == customer_id]

    def create_case(self, customer_id, case):
        cases = self._load("cases.json")
        cid = f"CS-{len(cases) + 1001}"
        cases.append({"case_id": cid, "customer_id": customer_id, "status": "abierto", **case})
        self.store.put(self.prefix + "cases.json", json.dumps(cases, ensure_ascii=False).encode(), "application/json")
        return cid


class HttpBackend(Backend):
    """Contrato esperado: GET /customers/{c}/orders/{o}, GET /customers/{c}/cases, POST /customers/{c}/cases."""

    def __init__(self, base_url: str | None = None, api_key: str | None = None, timeout: int = 10):
        self.base = (base_url or os.environ["BACKEND_URL"]).rstrip("/")
        self.key = api_key or os.getenv("BACKEND_API_KEY", "")
        self.timeout = timeout

    def _call(self, method, path, body=None):
        req = urllib.request.Request(self.base + path, method=method, data=json.dumps(body).encode() if body else None,
                                     headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise

    def order(self, customer_id, order_id):
        q = urllib.parse.quote
        return self._call("GET", f"/customers/{q(customer_id)}/orders/{q(order_id)}")

    def cases(self, customer_id):
        return self._call("GET", f"/customers/{urllib.parse.quote(customer_id)}/cases") or []

    def create_case(self, customer_id, case):
        return self._call("POST", f"/customers/{urllib.parse.quote(customer_id)}/cases", case)["case_id"]


def get_backend(store=None) -> Backend:
    if os.getenv("BACKEND_URL"):
        return HttpBackend()
    from agentkit.storage import get_store

    return StoreBackend(store or get_store())
