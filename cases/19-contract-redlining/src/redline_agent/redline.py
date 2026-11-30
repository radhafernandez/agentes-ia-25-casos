"""Cambios controlados reales (w:ins / w:del) y comentarios sobre el .docx original, preservando formato.

- Edición quirúrgica: se compara palabra por palabra el fragmento original con el propuesto y solo se marcan como
  eliminadas o insertadas las palabras que cambian; el resto queda intacto. El redline es legible.
- Los runs se dividen en los límites exactos de cada cambio y cada fragmento conserva su formato (w:rPr).
- Cada cambio lleva un comentario con la justificación y la posición del playbook.
- Las cláusulas faltantes se agregan al final como párrafos insertados (cambio controlado) con comentario.
- Se activa el control de cambios del documento para que las ediciones posteriores del abogado también queden marcadas.
Rechazar todos los cambios devuelve exactamente el texto original; aceptarlos aplica las propuestas.
"""

from __future__ import annotations

import copy
import io
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from difflib import SequenceMatcher

from docx import Document
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from docx.text.run import Run

XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


@dataclass
class Edit:
    paragraph: int
    start: int
    end: int
    replacement: str
    comment: str
    change_id: str


@dataclass
class Insertion:
    heading: str
    text: str
    comment: str
    change_id: str


class _Ids:
    def __init__(self, start: int = 9000):
        self.n = start

    def next(self) -> str:
        self.n += 1
        return str(self.n)


def _direct_runs(p) -> list:
    return [c for c in p if c.tag == qn("w:r")]


def _run_text(r) -> str:
    return "".join(t.text or "" for t in r.iter(qn("w:t")))


def paragraph_text(p) -> str:
    """Texto visible actual (runs directos), el mismo que ve el analizador."""
    return "".join(_run_text(r) for r in _direct_runs(p))


def _set_text(r, text: str) -> None:
    ts = list(r.iter(qn("w:t")))
    for t in ts[1:]:
        t.getparent().remove(t)
    if not ts:
        t = r.makeelement(qn("w:t"), {})
        r.append(t)
        ts = [t]
    ts[0].text = text
    ts[0].set(XML_SPACE, "preserve")


def _split_at(p, offset: int) -> None:
    """Garantiza un límite de run en la posición offset del texto del párrafo."""
    pos = 0
    for r in _direct_runs(p):
        text = _run_text(r)
        if pos < offset < pos + len(text):
            cut = offset - pos
            right = copy.deepcopy(r)
            _set_text(r, text[:cut])
            _set_text(right, text[cut:])
            r.addnext(right)
            return
        pos += len(text)


def _runs_in(p, start: int, end: int) -> list:
    out, pos = [], 0
    for r in _direct_runs(p):
        n = len(_run_text(r))
        if pos >= start and pos + n <= end and n:
            out.append(r)
        pos += n
    return out


def _mark(tag: str, ids: _Ids, author: str, date: str):
    el = Document().element.makeelement(qn(tag), {})
    el.set(qn("w:id"), ids.next())
    el.set(qn("w:author"), author)
    el.set(qn("w:date"), date)
    return el


def _delete(p, start: int, end: int, ids, author, date):
    runs = _runs_in(p, start, end)
    if not runs:
        return None
    d = _mark("w:del", ids, author, date)
    runs[0].addprevious(d)
    for r in runs:
        for t in r.iter(qn("w:t")):
            t.tag = qn("w:delText")
            t.set(XML_SPACE, "preserve")
        d.append(r)
    return d


def _insert_after(anchor, template_run, text: str, ids, author, date, p=None, position: int | None = None):
    ins = _mark("w:ins", ids, author, date)
    r = copy.deepcopy(template_run) if template_run is not None else ins.makeelement(qn("w:r"), {})
    for t in list(r.iter(qn("w:t"))) + list(r.iter(qn("w:delText"))):
        t.getparent().remove(t)
    t = r.makeelement(qn("w:t"), {})
    t.text = text
    t.set(XML_SPACE, "preserve")
    r.append(t)
    ins.append(r)
    if anchor is not None:
        anchor.addnext(ins)
    else:
        runs = _direct_runs(p)
        target = None
        pos = 0
        for rr in runs:
            if pos == position:
                target = rr
                break
            pos += len(_run_text(rr))
        if target is not None:
            target.addprevious(ins)
        else:
            p.append(ins)
    return ins


def _tokens(s: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in re.finditer(r"\S+\s*", s)]


def _apply_word_diff(p, start: int, original: str, new: str, ids, author, date) -> None:
    ot, nt = _tokens(original), _tokens(new)
    ow = [original[a:b] for a, b in ot]
    nw = [new[a:b] for a, b in nt]
    ops = [op for op in SequenceMatcher(None, ow, nw, autojunk=False).get_opcodes() if op[0] != "equal"]
    for tag, i1, i2, j1, j2 in reversed(ops):  # de derecha a izquierda: los offsets de la izquierda no cambian
        a = start + (ot[i1][0] if i1 < len(ot) else len(original))
        b = start + (ot[i2 - 1][1] if i2 > i1 else (ot[i1][0] if i1 < len(ot) else len(original)))
        new_text = "".join(nw[j1:j2])
        if tag in ("replace", "delete"):
            _split_at(p, a)
            _split_at(p, b)
            template = _runs_in(p, a, b)[0] if _runs_in(p, a, b) else None
            d = _delete(p, a, b, ids, author, date)
            if tag == "replace" and new_text:
                _insert_after(d, template, new_text, ids, author, date)
        else:  # insert
            _split_at(p, a)
            runs = _direct_runs(p)
            template = runs[0] if runs else None
            pos, prev = 0, None
            for r in runs:
                n = len(_run_text(r))
                if pos + n <= a:
                    prev = r
                pos += n
            if prev is not None:
                _insert_after(prev, prev, new_text, ids, author, date)
            else:
                _insert_after(None, template, new_text, ids, author, date, p=p, position=0)


def apply(docx_bytes: bytes, edits: list[Edit], insertions: list[Insertion], author: str) -> bytes:
    doc = Document(io.BytesIO(docx_bytes))
    paras = doc.paragraphs
    ids = _Ids()
    date = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    initials = "".join(w[0] for w in author.split()[:3]).upper() or "IA"
    by_para: dict[int, list[Edit]] = {}
    for e in edits:
        by_para.setdefault(e.paragraph, []).append(e)
    for pi, es in by_para.items():
        p = paras[pi]._p
        for e in sorted(es, key=lambda x: x.start, reverse=True):
            text = paragraph_text(p)
            original = text[e.start:e.end]
            _split_at(p, e.start)
            _split_at(p, e.end)
            span = [Run(r, paras[pi]) for r in _runs_in(p, e.start, e.end)]
            if span:
                doc.add_comment(span, text=f"[{e.change_id}] {e.comment}", author=author, initials=initials)
            _apply_word_diff(p, e.start, original, e.replacement, ids, author, date)
    body = doc.element.body
    sect = body.find(qn("w:sectPr"))
    for ins in insertions:
        for text, bold in ((ins.heading, True), (ins.text, False)):
            new_p = body.makeelement(qn("w:p"), {})
            if sect is not None:
                sect.addprevious(new_p)
            else:
                body.append(new_p)
            # marca de párrafo insertado, para que al rechazar desaparezca también el salto de párrafo
            ppr = new_p.makeelement(qn("w:pPr"), {})
            rpr = ppr.makeelement(qn("w:rPr"), {})
            rpr.append(_mark("w:ins", ids, author, date))
            ppr.append(rpr)
            new_p.append(ppr)
            run = new_p.makeelement(qn("w:r"), {})
            if bold:
                r_pr = run.makeelement(qn("w:rPr"), {})
                r_pr.append(run.makeelement(qn("w:b"), {}))
                run.append(r_pr)
            ins_el = _insert_after(None, run, text, ids, author, date, p=new_p, position=0)
            if bold:
                doc.add_comment([Run(ins_el.find(qn("w:r")), Paragraph(new_p, doc))], text=f"[{ins.change_id}] {ins.comment}", author=author,
                                initials=initials)
    settings = doc.settings.element
    if settings.find(qn("w:trackRevisions")) is None:
        settings.insert(0, settings.makeelement(qn("w:trackRevisions"), {}))
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def resolved_text(docx_bytes: bytes, accept: bool) -> list[str]:
    """Texto de cada párrafo si se aceptan (accept=True) o rechazan todos los cambios. Sirve para pruebas y para el registro."""
    doc = Document(io.BytesIO(docx_bytes))
    out = []
    for p in doc.element.body.iter(qn("w:p")):
        ppr_ins = p.find(f"{qn('w:pPr')}/{qn('w:rPr')}/{qn('w:ins')}") is not None
        if ppr_ins and not accept:
            continue
        parts = []
        for el in p.iter():
            if el.tag == qn("w:t"):
                inside_ins = any(a.tag == qn("w:ins") for a in el.iterancestors())
                if not inside_ins or accept:
                    parts.append(el.text or "")
            elif el.tag == qn("w:delText") and not accept:
                parts.append(el.text or "")
        out.append("".join(parts))
    return out


def count_changes(docx_bytes: bytes) -> dict:
    doc = Document(io.BytesIO(docx_bytes))
    body = doc.element.body
    return {"ins": len(list(body.iter(qn("w:ins")))), "del": len(list(body.iter(qn("w:del")))),
            "comments": len(list(doc.comments)) if hasattr(doc, "comments") else 0}
