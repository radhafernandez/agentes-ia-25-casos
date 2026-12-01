"""Acceso a Salesforce con la identidad de cada usuario (respeta perfiles, permisos y reglas de compartición).

- Consultas como especificación estructurada (Spec), nunca SOQL escrito por el modelo: compile_soql valida objeto,
  campos (lista permitida), operadores, valores y límite, y escapa los textos.
- RestClient: API REST con el token del usuario. Actualizaciones con If-Unmodified-Since (412 si el registro cambió).
- FakeOrg: org en memoria con jerarquía de roles (cada usuario ve lo suyo y lo de su equipo) para pruebas y local.
"""

from __future__ import annotations

import copy
import re
from datetime import date, datetime, timedelta
from email.utils import format_datetime

OPS = {"=", "!=", "<", "<=", ">", ">=", "IN", "NOT IN", "LIKE"}
AGG = {"COUNT", "SUM", "AVG", "MIN", "MAX"}
_FIELD = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)?$")
_OBJ = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_LITERAL = re.compile(r"^(TODAY|YESTERDAY|TOMORROW|THIS_MONTH|LAST_MONTH|NEXT_MONTH|THIS_QUARTER|LAST_QUARTER|NEXT_QUARTER|THIS_YEAR|"
                      r"(LAST|NEXT)_N_DAYS:\d{1,3})$")
_ID = re.compile(r"^[a-zA-Z0-9]{15}([a-zA-Z0-9]{3})?$")


class SalesforceError(RuntimeError):
    pass


class AccessDenied(SalesforceError):
    """El usuario no tiene acceso al registro u objeto (perfil o compartición) o no existe."""


class Conflict(SalesforceError):
    """El registro cambió después de generar la propuesta."""


class AuthExpired(SalesforceError):
    pass


class SpecError(ValueError):
    pass


def valid_id(v: str) -> str:
    if not isinstance(v, str) or not _ID.match(v):
        raise SpecError("identificador de Salesforce inválido")
    return v


# ------------------------------------------------------------------ especificación -> SOQL
def _lit(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        if _DATE.match(v) or _LITERAL.match(v):
            return v
        return "'" + v.replace("\\", "\\\\").replace("'", "\\'") + "'"
    raise SpecError(f"valor no admitido: {type(v).__name__}")


def compile_soql(spec: dict, allowed: dict[str, list[str]] | None = None, max_rows: int = 200, me: str | None = None) -> str:
    """allowed=None solo para consultas internas del código; las que arma el modelo pasan la lista permitida."""
    obj = spec.get("object", "")
    if not _OBJ.match(obj) or (allowed is not None and obj not in allowed):
        raise SpecError(f"objeto no permitido: {obj}")
    ok = set(allowed[obj]) if allowed is not None else None

    def field(f: str) -> str:
        if not _FIELD.match(f or "") or (ok is not None and f not in ok):
            raise SpecError(f"campo no permitido: {f}")
        return f

    aggs = spec.get("aggregates") or []
    group = [field(f) for f in spec.get("group_by") or []]
    select = [field(f) for f in spec.get("fields") or []]
    for a in aggs:
        if a.get("fn", "").upper() not in AGG:
            raise SpecError(f"agregación no permitida: {a.get('fn')}")
        if not re.match(r"^[a-z][a-z0-9_]{0,30}$", a.get("alias", "")):
            raise SpecError("alias inválido")
        select.append(f"{a['fn'].upper()}({field(a.get('field') or 'Id')}) {a['alias']}")
    if aggs and set(select[: len(spec.get('fields') or [])]) - set(group):
        raise SpecError("con agregaciones, los campos deben estar en group_by")
    if not select:
        raise SpecError("sin campos")
    where = []
    for w in spec.get("where") or []:
        op = str(w.get("op", "")).upper()
        if op not in OPS:
            raise SpecError(f"operador no permitido: {w.get('op')}")
        v = w.get("value")
        if v == "$me":
            if not me:
                raise SpecError("$me requiere el usuario")
            v = me
        if op in ("IN", "NOT IN"):
            if not isinstance(v, list) or not v or len(v) > 200:
                raise SpecError("IN requiere una lista de 1 a 200 valores")
            val = "(" + ", ".join(_lit(x) for x in v) + ")"
        else:
            if isinstance(v, list):
                raise SpecError("lista solo con IN")
            val = _lit(v)
        where.append(f"{field(w['field'])} {op} {val}")
    soql = f"SELECT {', '.join(select)} FROM {obj}"
    if where:
        soql += " WHERE " + " AND ".join(where)
    if group:
        soql += " GROUP BY " + ", ".join(group)
    order = []
    aliases = {a["alias"] for a in aggs}
    for o in spec.get("order_by") or []:
        f = o["field"] if o["field"] in aliases else field(o["field"])
        d = str(o.get("dir", "ASC")).upper()
        if d not in ("ASC", "DESC"):
            raise SpecError("dirección inválida")
        order.append(f"{f} {d} NULLS LAST")
    if order:
        soql += " ORDER BY " + ", ".join(order)
    limit = int(spec.get("limit") or max_rows)
    if not 1 <= limit <= max_rows:
        raise SpecError(f"límite entre 1 y {max_rows}")
    return soql + f" LIMIT {limit}"


# ------------------------------------------------------------------ API REST
def _clean(rec):
    if isinstance(rec, dict):
        return {k: _clean(v) for k, v in rec.items() if k != "attributes"}
    if isinstance(rec, list):
        return [_clean(x) for x in rec]
    return rec


def _flatten(rec: dict) -> dict:
    """Owner: {Name: x} -> Owner.Name: x (mismo formato que FakeOrg)."""
    out = {}
    for k, v in rec.items():
        if isinstance(v, dict):
            for k2, v2 in v.items():
                out[f"{k}.{k2}"] = v2
        else:
            out[k] = v
    return out


class RestClient:
    def __init__(self, instance_url: str, token: str, api_version: str = "v62.0", client=None, read_only: bool = False):
        import httpx

        if not instance_url.startswith("https://"):
            raise SalesforceError("la URL de la instancia debe ser https")
        self.base = instance_url.rstrip("/")
        self.ver = api_version
        self.read_only = read_only
        self.http = client or httpx.Client(timeout=30)
        self.headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        self.api_usage: tuple[int, int] | None = None

    def _req(self, method: str, path: str, **kw):
        url = path if path.startswith("https://") else f"{self.base}{path}"
        if not url.startswith(self.base + "/"):
            raise SalesforceError("URL fuera de la instancia")
        r = self.http.request(method, url, headers={**self.headers, **kw.pop("headers", {})}, **kw)
        if m := re.search(r"api-usage=(\d+)/(\d+)", r.headers.get("Sforce-Limit-Info", "")):
            self.api_usage = (int(m.group(1)), int(m.group(2)))
        if r.status_code == 401:
            raise AuthExpired("sesión de Salesforce vencida: vuelva a conectar su cuenta")
        if r.status_code == 412:
            raise Conflict("el registro cambió después de la propuesta")
        if r.status_code in (403, 404):
            code = (r.json()[0].get("errorCode") if r.content and r.headers.get("content-type", "").startswith("application/json") and isinstance(r.json(), list) else "")
            if code == "REQUEST_LIMIT_EXCEEDED":
                raise SalesforceError("límite diario de API de Salesforce alcanzado")
            raise AccessDenied("sin acceso al registro con su usuario de Salesforce (o no existe)")
        if r.status_code >= 400:
            detail = r.json() if r.content and r.headers.get("content-type", "").startswith("application/json") else r.text
            msg = detail[0].get("message") if isinstance(detail, list) and detail else str(detail)[:300]
            raise SalesforceError(f"Salesforce {r.status_code}: {msg}")
        return r

    def query(self, soql: str) -> list[dict]:
        out, path = [], f"/services/data/{self.ver}/query"
        r = self._req("GET", path, params={"q": soql}).json()
        out += r.get("records", [])
        while r.get("nextRecordsUrl") and len(out) < 2000:
            r = self._req("GET", r["nextRecordsUrl"]).json()
            out += r.get("records", [])
        return [_flatten(_clean(x)) for x in out]

    def select(self, spec: dict, allowed: dict | None = None, max_rows: int = 200, me: str | None = None) -> list[dict]:
        return self.query(compile_soql(spec, allowed, max_rows, me))

    def get(self, obj: str, rid: str, fields: list[str]) -> dict:
        valid_id(rid)
        return _flatten(_clean(self._req("GET", f"/services/data/{self.ver}/sobjects/{obj}/{rid}", params={"fields": ",".join(fields)}).json()))

    def update(self, obj: str, rid: str, fields: dict, if_unmodified_since: str | None = None) -> None:
        if self.read_only:
            raise PermissionError("cliente de solo lectura")
        valid_id(rid)
        h = {"Content-Type": "application/json"}
        if if_unmodified_since:
            h["If-Unmodified-Since"] = format_datetime(_parse_ts(if_unmodified_since), usegmt=True)
        self._req("PATCH", f"/services/data/{self.ver}/sobjects/{obj}/{rid}", json=fields, headers=h)

    def create(self, obj: str, fields: dict) -> str:
        if self.read_only:
            raise PermissionError("cliente de solo lectura")
        return self._req("POST", f"/services/data/{self.ver}/sobjects/{obj}", json=fields, headers={"Content-Type": "application/json"}).json()["id"]


def _parse_ts(v: str) -> datetime:
    return datetime.strptime(v.replace("Z", "+0000")[:28], "%Y-%m-%dT%H:%M:%S.%f%z")


# ------------------------------------------------------------------ org en memoria
class FakeOrg:
    """Simula la compartición por jerarquía: cada usuario ve sus registros y los de quienes le reportan.
    user_id=None es el usuario de integración de solo lectura (ve todo, no escribe)."""

    def __init__(self, data: dict, user_id: str | None):
        self.data, self.user_id = data, user_id
        self.read_only = user_id is None
        self.today = date.fromisoformat(data.get("today", date.today().isoformat()))
        self.writes: list[dict] = []
        self.api_usage = (100, 15000)

    def _visible_owners(self) -> set[str] | None:
        if self.user_id is None:
            return None
        seen, frontier = {self.user_id}, [self.user_id]
        while frontier:
            m = frontier.pop()
            for u in self.data["User"]:
                if u.get("ManagerId") == m and u["Id"] not in seen:
                    seen.add(u["Id"])
                    frontier.append(u["Id"])
        return seen

    def _visible(self, obj: str, rec: dict) -> bool:
        owners = self._visible_owners()
        if owners is None or obj == "User":
            return True
        if obj == "OpportunityContactRole":
            opp = self._by_id("Opportunity", rec["OpportunityId"])
            return bool(opp) and opp["OwnerId"] in owners
        return rec.get("OwnerId") in owners

    def _by_id(self, obj: str, rid: str) -> dict | None:
        return next((r for r in self.data.get(obj, []) if r["Id"] == rid), None)

    def _value(self, obj: str, rec: dict, f: str):
        if "." not in f:
            return rec.get(f)
        rel, sub = f.split(".", 1)
        target_obj = {"Owner": "User", "Account": "Account", "Manager": "User"}.get(rel, rel)
        target = self._by_id(target_obj, rec.get(f"{rel}Id") or "")
        return target.get(sub) if target else None

    def _range(self, lit: str) -> tuple[date, date]:
        t = self.today
        if lit == "TODAY":
            return t, t
        if m := re.match(r"^LAST_N_DAYS:(\d+)$", lit):
            return t - timedelta(days=int(m.group(1))), t
        if m := re.match(r"^NEXT_N_DAYS:(\d+)$", lit):
            return t, t + timedelta(days=int(m.group(1)))
        if lit in ("THIS_MONTH",):
            start = t.replace(day=1)
            return start, (start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        if lit in ("THIS_QUARTER", "NEXT_QUARTER"):
            q = (t.month - 1) // 3 + (1 if lit == "NEXT_QUARTER" else 0)
            y = t.year + q // 4
            q %= 4
            start = date(y, q * 3 + 1, 1)
            end = (date(y + (1 if q == 3 else 0), (q * 3 + 3) % 12 + 1, 1)) - timedelta(days=1)
            return start, end
        if lit == "THIS_YEAR":
            return date(t.year, 1, 1), date(t.year, 12, 31)
        raise SpecError(f"literal no soportado en la org de prueba: {lit}")

    def _match(self, v, op: str, target) -> bool:
        if isinstance(target, str) and _LITERAL.match(target):
            if v is None:
                return False
            d = date.fromisoformat(str(v)[:10])
            a, b = self._range(target)
            return {"=": a <= d <= b, "!=": not a <= d <= b, "<": d < a, "<=": d <= b, ">": d > b, ">=": d >= a}[op]
        if op == "IN":
            return v in target
        if op == "NOT IN":
            return v not in target
        if op == "LIKE":
            return v is not None and re.fullmatch(re.escape(target).replace("%", ".*").replace("_", "."), str(v), re.I) is not None
        if op in ("=", "!="):
            eq = (v or None) == (target or None) if target in (None, "") else v == target
            return eq if op == "=" else not eq
        if v is None:
            return False
        return {"<": v < target, "<=": v <= target, ">": v > target, ">=": v >= target}[op]

    def select(self, spec: dict, allowed: dict | None = None, max_rows: int = 200, me: str | None = None) -> list[dict]:
        compile_soql(spec, allowed, max_rows, me)  # misma validación que la API real
        obj = spec["object"]
        rows = [r for r in self.data.get(obj, []) if self._visible(obj, r)]
        for w in spec.get("where") or []:
            target = me if w["value"] == "$me" else w["value"]
            rows = [r for r in rows if self._match(self._value(obj, r, w["field"]), w["op"].upper(), target)]
        aggs = spec.get("aggregates") or []
        if aggs:
            groups: dict[tuple, list[dict]] = {}
            for r in rows:
                groups.setdefault(tuple(self._value(obj, r, f) for f in spec.get("group_by") or []), []).append(r)
            out = []
            for key, rs in groups.items():
                row = dict(zip(spec.get("group_by") or [], key, strict=True))
                for a in aggs:
                    vals = [self._value(obj, r, a.get("field") or "Id") for r in rs]
                    nums = [v for v in vals if isinstance(v, (int, float))]
                    fn = a["fn"].upper()
                    row[a["alias"]] = {"COUNT": len([v for v in vals if v is not None]), "SUM": sum(nums) if nums else None,
                                       "AVG": sum(nums) / len(nums) if nums else None, "MIN": min(nums, default=None), "MAX": max(nums, default=None)}[fn]
                out.append(row)
            rows = out
        else:
            rows = [{f: self._value(obj, r, f) for f in spec["fields"]} for r in rows]
        for o in reversed(spec.get("order_by") or []):  # nulos al final en ambos sentidos (NULLS LAST)
            f, desc = o["field"], str(o.get("dir", "ASC")).upper() == "DESC"
            vals = sorted((r for r in rows if r.get(f) is not None), key=lambda r, f=f: r[f], reverse=desc)
            rows = vals + [r for r in rows if r.get(f) is None]
        return copy.deepcopy(rows[: int(spec.get("limit") or max_rows)])

    def get(self, obj: str, rid: str, fields: list[str]) -> dict:
        valid_id(rid)
        rec = self._by_id(obj, rid)
        if not rec or not self._visible(obj, rec):
            raise AccessDenied("sin acceso al registro con su usuario de Salesforce (o no existe)")
        return {f: self._value(obj, rec, f) for f in fields}

    def update(self, obj: str, rid: str, fields: dict, if_unmodified_since: str | None = None) -> None:
        if self.read_only:
            raise PermissionError("cliente de solo lectura")
        rec = self._by_id(obj, rid)
        if not rec or not self._visible(obj, rec):
            raise AccessDenied("sin acceso al registro con su usuario de Salesforce (o no existe)")
        if if_unmodified_since and rec.get("LastModifiedDate") != if_unmodified_since:
            raise Conflict("el registro cambió después de la propuesta")
        rec.update(fields)
        rec["LastModifiedDate"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S.000+0000")
        self.writes.append({"op": "update", "object": obj, "id": rid, "fields": fields})

    def create(self, obj: str, fields: dict) -> str:
        if self.read_only:
            raise PermissionError("cliente de solo lectura")
        rid = f"00T{len(self.data.setdefault(obj, [])) + 900:012d}AAA"[:18]
        self.data[obj].append({"Id": rid, "OwnerId": self.user_id, **fields})
        self.writes.append({"op": "create", "object": obj, "id": rid, "fields": fields})
        return rid

