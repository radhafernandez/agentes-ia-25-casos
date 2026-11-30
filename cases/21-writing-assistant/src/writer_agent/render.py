"""Borrador en Word con comentarios del verificador, HTML para el CMS y lectura del Word editado."""

from __future__ import annotations

import html
import io
import re

from docx import Document

_MARK = re.compile(r"\s*\[S\d+\]")


def _blocks(md: str):
    for raw in md.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        if m := re.match(r"^(#{1,3})\s+(.*)$", line):
            yield "h", len(m.group(1)), m.group(2)
        elif m := re.match(r"^\s*[-*]\s+(.*)$", line):
            yield "li", 0, m.group(1)
        else:
            yield "p", 0, line.strip()


def docx_with_comments(title: str, md: str, findings: list[dict], passages: dict, author: str = "Verificador (IA)") -> bytes:
    """Cada hallazgo se ancla al párrafo que contiene su fragmento; las marcas [S#] quedan como notas de fuente."""
    doc = Document()
    doc.add_heading(title, level=0)
    pending = list(findings)
    for kind, level, text in _blocks(md):
        if kind == "h":
            p = doc.add_heading(_MARK.sub("", text), level=min(level, 3))
        else:
            p = doc.add_paragraph(style="List Bullet" if kind == "li" else None)
            p.add_run(text)
        plain = text.lower()
        for f in list(pending):
            ex = (f.get("excerpt") or "").lower()
            if ex and (ex[:60] in plain or ex in plain):
                doc.add_comment(p.runs, text=f"[{f['severity']}] {f['message']}", author=author, initials="IA")
                pending.remove(f)
    doc.add_heading("Fuentes", level=2)  # todo lo que sigue no vuelve al texto cuando el editor sube el Word
    if pending:
        p = doc.add_paragraph("Hallazgos generales del verificador")
        doc.add_comment(p.runs, text="\n".join(f"[{f['severity']}] {f['rule']}: {f['message']}" for f in pending), author=author, initials="IA")
    for sid, ps in passages.items():
        doc.add_paragraph(f"[{sid}] {ps['doc_id']}, párrafo {ps['para']}: {ps['text']}", style="List Bullet")
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def to_html(title: str, md: str, disclosure: str = "") -> str:
    parts = [f"<h1>{html.escape(title)}</h1>"]
    in_list = False
    for kind, level, text in _blocks(_MARK.sub("", md)):
        if kind == "li" and not in_list:
            parts.append("<ul>")
            in_list = True
        if kind != "li" and in_list:
            parts.append("</ul>")
            in_list = False
        esc = html.escape(text)
        parts.append(f"<h{level + 1}>{esc}</h{level + 1}>" if kind == "h" else f"<li>{esc}</li>" if kind == "li" else f"<p>{esc}</p>")
    if in_list:
        parts.append("</ul>")
    if disclosure:
        parts.append(f"<p><em>{html.escape(disclosure)}</em></p>")
    return "\n".join(parts)


def markdown_from_docx(data: bytes) -> tuple[str, str]:
    """Lee el Word editado por el editor: título (primer encabezado) y cuerpo en Markdown, sin la sección de fuentes."""
    doc = Document(io.BytesIO(data))
    title, lines = "", []
    for p in doc.paragraphs:
        text = p.text.strip()
        if not text:
            continue
        style = (p.style.name or "").lower()
        if style == "title" and not title:
            title = text
            continue
        if style.startswith("heading"):
            if text.lower() == "fuentes":
                break
            lines.append(f"{'#' * (int(style[-1]) if style[-1].isdigit() else 2)} {text}")
        elif "list" in style:
            lines.append(f"- {text}")
        else:
            lines.append(text)
    return title, "\n\n".join(lines)
