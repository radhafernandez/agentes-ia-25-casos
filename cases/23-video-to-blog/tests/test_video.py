import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from tests.conftest import SAMPLE, load, make_llm
from video_agent import app, article, chapters, derivatives, quotes, speakers, transcripts
from video_agent.schemas import Segment, Transcript

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import editor  # noqa: E402

VOCAB = ["Logística Caribe", "Ana Lucía Pérez", "Laura Méndez", "Carlos Rivas", "Conversaciones de Negocio"]
NAMES = {"spk_0": "Laura Méndez", "spk_1": "Carlos Rivas", "spk_2": "Ana Lucía Pérez"}


def _raw(cloud):
    p = {"aws": "raw/aws/ep48.json", "gcp": "raw/gcp/ep48/ep48.json", "azure": "raw/azure/ep48.json"}[cloud]
    return json.loads((SAMPLE / "video" / p).read_text(encoding="utf-8"))


def _t():
    return transcripts.from_aws(_raw("aws"), "ep48", vocabulary=VOCAB)


def _meta():
    return json.loads((SAMPLE / "video/inbox/ep48.json").read_text(encoding="utf-8"))


def _people():
    return {p["name"]: p for p in _meta()["speakers"]}


def _cfg():
    import yaml

    return yaml.safe_load((SAMPLE / "video/config/settings.yaml").read_text(encoding="utf-8"))


def _process(store, llm=None):
    return app.run_process({}, store, llm or make_llm())


def _ed(*args):
    return editor.main([*args, "--approver", "editora@conversaciones.example"])


# ------------------------------------------------------------------ transcripción
def test_three_clouds_normalize_to_same_transcript_with_diarization():
    ts = {c: getattr(transcripts, f"from_{c}")(_raw(c), "ep48", vocabulary=VOCAB) for c in ("aws", "gcp", "azure")}
    base = ts["aws"]
    assert len(base.segments) == 28 and {s.speaker for s in base.segments} == {"spk_0", "spk_1", "spk_2"}
    for t in ts.values():
        assert [(s.speaker, s.text) for s in t.segments] == [(s.speaker, s.text) for s in base.segments]
        assert abs(t.duration_s - base.duration_s) < 1
    no_segments = _raw("aws")
    del no_segments["results"]["audio_segments"]  # salida antigua: se arma con los ítems
    old = transcripts.from_aws(no_segments, "ep48", vocabulary=VOCAB)
    assert [s.speaker for s in old.segments] == [s.speaker for s in base.segments]
    assert old.segments[1].text == base.segments[1].text


def test_vocabulary_fixes_only_case_and_accents():
    text, fixes = transcripts.apply_vocabulary("trabaja en logistica caribe y en LOGÍSTICA CARIBEÑA; ana lucia perez opina", VOCAB)
    assert text == "trabaja en Logística Caribe y en LOGÍSTICA CARIBEÑA; Ana Lucía Pérez opina"
    assert fixes == {"Logística Caribe": 1, "Ana Lucía Pérez": 1}
    assert _t().vocabulary_fixes == {"Logística Caribe": 2, "Ana Lucía Pérez": 1}


# ------------------------------------------------------------------ hablantes
def test_speaker_mapping_requires_literal_evidence():
    t = _t()
    names = list(NAMES.values())
    good = [{"label": "spk_0", "name": "Laura Méndez", "evidence_segment": 0, "evidence_text": "Soy Laura Méndez", "kind": "self"},
            {"label": "spk_1", "name": "Carlos Rivas", "evidence_segment": 0, "evidence_text": "Le damos la bienvenida a Carlos Rivas", "kind": "introduced"}]
    bad = [{"label": "spk_2", "name": "Ana Lucía Pérez", "evidence_segment": 2, "evidence_text": "presentamos a la economista Ana Lucía Pérez", "kind": "introduced"},
           {"label": "spk_2", "name": "Ana Lucía Pérez", "evidence_segment": 2, "evidence_text": "nos acompaña Ana Lucía Pérez", "kind": "self"},
           {"label": "spk_2", "name": "María Gómez", "evidence_segment": 2, "evidence_text": "nos acompaña", "kind": "introduced"}]
    mapping, issues = speakers.verify(good + bad, t, names)
    assert mapping == {"spk_0": "Laura Méndez", "spk_1": "Carlos Rivas"}
    assert len(issues) == 3 and "no está literal" in issues[0] and "no corresponde" in issues[1] and "no es un participante" in issues[2]
    assert speakers.display("spk_2", mapping) == "Hablante 3"
    meta = {**_meta(), "speaker_map": NAMES}
    assert speakers.resolve(t, meta, None, None)[2] == "metadatos"  # producción fija el mapa: no se llama al modelo
    with pytest.raises(ValueError):
        speakers.resolve(t, {**meta, "speaker_map": {"spk_0": "Otra Persona"}}, None, None)


# ------------------------------------------------------------------ citas
def test_quotes_are_literal_attributed_and_authorized():
    t = _t()
    rules = _cfg()["article"]
    ok, issues = quotes.check([
        {"speaker": "Carlos Rivas", "text": "si no tienes a alguien revisando la factura cada mes la nube te puede salir mas cara que lo que tenias", "segment": 11, "after_section": 2},
        {"speaker": "Carlos Rivas", "text": "La nube puede salir más cara si nadie revisa la factura cada mes.", "segment": 11, "after_section": 2},
        {"speaker": "Ana Lucía Pérez", "text": "Primero movimos lo que menos dolía si fallaba, que eran los reportes.", "segment": 7, "after_section": 1},
        {"speaker": "Carlos Rivas", "text": "Nosotros empezamos la migración hace 18 meses y todavía estamos aprendiendo...", "segment": 1, "after_section": 0},
        {"speaker": "Carlos Rivas", "text": "Totalmente de acuerdo.", "segment": 7, "after_section": 0},
    ], t, NAMES, _people(), rules)
    assert len(ok) == 1
    assert ok[0]["text"] == "Si no tienes a alguien revisando la factura cada mes, la nube te puede salir más cara que lo que tenías."  # texto de la transcripción
    assert ok[0]["start_s"] == t.segments[11].start_s and ok[0]["review"] == "no_requerida"
    joined = " | ".join(issues)
    for expected in ("no está literal", "atribución falsa", "puntos suspensivos", "palabras (entre"):
        assert expected in joined
    no_consent = {**_people(), "Carlos Rivas": {**_people()["Carlos Rivas"], "quote_consent": False}}
    assert "sin autorización" in quotes.check([{"speaker": "Carlos Rivas", "text": t.segments[1].text[:80], "segment": 1}], t, NAMES, no_consent, rules)[1][0]
    unnamed = {k: v for k, v in NAMES.items() if k != "spk_2"}
    assert "sin nombre verificado" in quotes.check([{"speaker": "Ana Lucía Pérez", "text": t.segments[3].text, "segment": 3}], t, unnamed, _people(), rules)[1][0]


def test_quote_may_span_consecutive_segments_of_same_speaker():
    segs = [Segment(idx=0, speaker="spk_0", start_s=0, end_s=40, text="Primera parte de una idea que sigue."),
            Segment(idx=1, speaker="spk_0", start_s=41, end_s=80, text="Y aquí termina la misma idea completa."),
            Segment(idx=2, speaker="spk_1", start_s=81, end_s=90, text="Otra persona responde algo distinto.")]
    t = Transcript(video_id="x", provider="aws", duration_s=90, segments=segs)
    loc = quotes.locate("idea que sigue. Y aquí termina la misma idea", t)
    assert loc and loc.segment == 0 and loc.text == "idea que sigue. Y aquí termina la misma idea"
    assert quotes.locate("termina la misma idea completa. Otra persona responde", t) is None  # cruza de hablante


# ------------------------------------------------------------------ capítulos
def test_chapters_follow_youtube_rules():
    t = _t()
    raw = [{"start_segment": 2, "title": "Inicio.", "kind": "tema"}, {"start_segment": 4, "title": "Datos", "kind": "tema"},
           {"start_segment": 5, "title": "Encuesta", "kind": "tema"}, {"start_segment": 10, "title": "Costos", "kind": "tema"},
           {"start_segment": 99, "title": "Inexistente", "kind": "tema"}]
    chs, issues = chapters.normalize(raw, t, {"min_seconds": 30, "min_count": 3, "title_max": 60})
    assert chs[0]["start_s"] == 0.0 and chs[0]["title"] == "Inicio"
    assert [c["title"] for c in chs] == ["Inicio", "Encuesta", "Costos"]  # «Datos» dura 9 s: lo reemplaza el siguiente
    assert any("inválido" in i for i in issues) and any("«Datos»" in i for i in issues)
    assert chapters.youtube(chs).splitlines()[0] == "00:00 Inicio"
    few, issues = chapters.normalize(raw[:1], t, {"min_seconds": 30, "min_count": 3, "title_max": 60})
    assert "YouTube exige al menos 3" in issues[-1]


# ------------------------------------------------------------------ artículo
def test_article_checks_numbers_attribution_links_and_seo():
    from tests.conftest import article_for

    t = _t()
    user = "\n".join(f"[{s.idx}] 00:00 {NAMES[s.speaker]}: {s.text}" for s in t.segments)
    a = article_for(user, 2)
    catalog = {"https://conversaciones.example/blog/costos-nube-pymes": "x", "https://conversaciones.example/blog/identidad-y-accesos": "y"}
    clean = article.check(a, t, NAMES, _people(), _cfg(), catalog)
    assert clean["issues"] == [] and len(clean["quotes"]) == 4
    bad = json.loads(json.dumps(a))
    bad["sections"][1]["paragraphs"][0]["text"] += " Ana Lucía Pérez estuvo de acuerdo."  # párrafo que solo cita a Carlos
    bad["sections"][0]["paragraphs"][1]["text"] += " Lo dijo el 85 por ciento."
    bad["internal_links"].append("https://otro.example/x")
    bad["slug"], bad["meta_description"] = "Pymes Nube", "Muy corta."
    issues = " | ".join(article.check(bad, t, NAMES, _people(), _cfg(), catalog)["issues"])
    for expected in ("menciona a Ana Lucía Pérez sin citar un segmento suyo", "cifras que no están en sus segmentos: 85", "fuera del catálogo",
                     "slug inválido", "meta descripción de 10"):
        assert expected in issues
    fixed, applied = article.autofix({**a, "title": "Pymes — nube"}, _cfg()["style"])
    assert "—" not in fixed["title"] and applied


# ------------------------------------------------------------------ flujo del agente
def test_process_end_to_end_retries_and_waits_for_guest(store):
    llm = make_llm()
    out = _process(store, llm)
    assert out["drafted"] == ["ep48: validacion_invitados"]
    d = load(store, "video/drafts/ep48.json")
    assert llm.attempts["article"] == 2 and d["issues"] == []
    first = next(c for c in llm.calls if c["schema"] == "Article")
    assert '<untrusted' in first["user"] and "source=\"transcripcion\"" in first["user"]
    second_prompt = [c for c in llm.calls if c["schema"] == "Article"][1]["user"]
    for problem in ("no está literal", "atribución falsa", "cifras que no están en sus segmentos: 40", "fuera del catálogo", "no sostenido"):
        assert problem in second_prompt
    assert d["speakers"]["mapping"] == NAMES and d["speakers"]["source"] == "modelo con evidencia verificada"
    assert [q["review"] for q in d["article"]["quotes"]] == ["no_requerida", "pendiente", "pendiente", "no_requerida"]
    assert d["youtube"].count("\n0") >= 3 and "00:00 Presentación del episodio" in d["youtube"]
    assert d["derivatives"]["linkedin"] and d["derivative_issues"] == {} and llm.attempts["der"] == 2
    packet = store.get("video/guest-review/ep48/ana-lucia-perez.md").decode()
    assert "Lo que no recomiendo es depender de una sola persona externa" in packet and "Contexto:" in packet and "Carlos Rivas" not in packet.split("##")[0]
    st = load(store, "video/state/ep48.json")
    assert st["cost"]["minutes"] == pytest.approx(7.23, abs=0.05) and st["cost"]["llm_calls"] == 8 and st["cost"]["usd_per_minute"] > 0
    assert store.get("video/audio/ep48.flac")[:4] == b"fLaC"
    assert _process(store, llm) == {"started": [], "collected": [], "drafted": [], "blocked": [], "waiting": []}  # idempotente


def test_rights_consent_and_budget_gates(store):
    meta = load(store, "video/inbox/ep48.json")
    meta["rights"]["confirmed"] = False
    meta["speakers"][2].pop("image_consent")
    store.put("video/inbox/ep48.json", json.dumps(meta).encode())
    out = _process(store)
    st = load(store, "video/state/ep48.json")
    assert out["blocked"] == ["ep48"] and st["status"] == "bloqueado_derechos"
    assert any("derechos" in i for i in st["issues"]) and any("image_consent" in i for i in st["issues"])
    assert not store.list("video/audio/")  # no se procesa nada sin derechos

    cfg = (store.root / "video/config/settings.yaml")
    cfg.write_text(cfg.read_text(encoding="utf-8").replace("monthly_minutes: 1200", "monthly_minutes: 5"), encoding="utf-8")
    meta = json.loads((SAMPLE / "video/inbox/ep48.json").read_text(encoding="utf-8"))
    store.put("video/inbox/ep48.json", json.dumps(meta).encode())
    store.delete("video/state/ep48.json")
    _process(store)
    assert load(store, "video/state/ep48.json")["status"] == "en_espera_presupuesto"


def test_unnamed_speaker_cannot_be_quoted(store):
    meta = load(store, "video/inbox/ep48.json")
    meta["speaker_map"] = {"spk_0": "Laura Méndez", "spk_1": "Carlos Rivas"}  # Ana Lucía sin etiqueta confirmada
    store.put("video/inbox/ep48.json", json.dumps(meta).encode())
    _process(store)
    d = load(store, "video/drafts/ep48.json")
    assert load(store, "video/state/ep48.json")["status"] == "revisar"
    assert d["speakers"]["unnamed"] == ["spk_2"] and any("sin nombre verificado" in i for i in d["issues"])
    assert all(q["speaker"] != "Ana Lucía Pérez" for q in d["article"]["quotes"])


# ------------------------------------------------------------------ editor
def test_editor_functions_are_not_agent_actions_or_tools():
    funcs = {t.__name__ for t in app.TOOLS} | {f.__name__ for f in app.ACTIONS.values()}
    assert not funcs & {"run_approve", "run_guest", "run_publish", "run_redo", "run_withdraw"}
    with pytest.raises(PermissionError):
        app.run_approve({"video_id": "ep48", "approver": ""})


def test_guest_validation_frames_consent_and_approval_package(store):
    _process(store)
    with pytest.raises(ValueError):  # en validación de invitados no se aprueba
        _ed("approve", "--video", "ep48")
    assert _ed("guest", "--video", "ep48", "--speaker", "Ana Lucía Pérez", "--reject", "q3", "--evidence", "correo del 2 de diciembre") == 0
    d = load(store, "video/drafts/ep48.json")
    assert [q["id"] for q in d["article"]["quotes"]] == ["q1", "q2", "q4"] and load(store, "video/state/ep48.json")["status"] == "borrador"
    frame = d["frames"][1]["file"]
    with pytest.raises(PermissionError):  # Ana Lucía no autorizó su imagen
        _ed("approve", "--video", "ep48", "--frame", frame)
    assert _ed("approve", "--video", "ep48", "--frame", frame, "--confirm-no-people") == 0
    md = store.get("video/out/ep48/article.md").decode()
    assert "> «Si no tienes a alguien revisando la factura cada mes" in md and "?t=153" in md and "Los incidentes que estudiamos" not in md
    assert f"frames/{frame}" in md and store.get(f"video/out/ep48/frames/{frame}")[:2] == b"\xff\xd8"
    html = store.get("video/out/ep48/article.html").decode()
    assert "<blockquote>" in html and "<script" not in html
    yt = store.get("video/out/ep48/youtube.txt").decode()
    assert "Capítulos\n00:00 Presentación del episodio" in yt
    assert json.loads(store.get("video/out/ep48/social.json"))["x_thread"]
    st = load(store, "video/state/ep48.json")
    assert st["status"] == "aprobado" and load(store, "video/drafts/ep48.json")["approved_by"] == "editora@conversaciones.example"
    audits = [load(store, k)["event"] for k in store.list("video/audit/")]
    assert {"transcripcion_iniciada", "borrador", "validacion_invitado", "aprobado"} <= set(audits)


def test_redo_with_editor_note_creates_new_version(store):
    llm = make_llm()
    _process(store, llm)
    _ed("redo", "--video", "ep48", "--note", "Más énfasis en los costos")
    _process(store, llm)
    d = load(store, "video/drafts/ep48.json")
    assert d["version"] == 2 and d["editor_note"] == "Más énfasis en los costos"
    assert "Más énfasis en los costos" in [c for c in llm.calls if c["schema"] == "Article"][-1]["user"]


def test_publish_to_wordpress_as_pending_with_frames(store, monkeypatch):
    _process(store)
    _ed("guest", "--video", "ep48", "--speaker", "Ana Lucía Pérez")
    d = load(store, "video/drafts/ep48.json")
    _ed("approve", "--video", "ep48", "--frame", d["frames"][0]["file"], "--confirm-no-people")
    monkeypatch.setenv("WP_CREDENTIALS", json.dumps({"url": "https://blog.conversaciones.example", "user": "editor", "app_password": "x y z"}))
    seen = []

    def handler(req: httpx.Request):
        seen.append((req.method, req.url.path, req.headers.get("content-type", "")))
        if req.url.path.endswith("/media"):
            return httpx.Response(201, json={"id": 77, "source_url": "https://blog.conversaciones.example/wp-content/f.jpg"})
        if "/media/" in req.url.path:
            return httpx.Response(200, json={"id": 77})
        body = json.loads(req.content)
        assert body["status"] == "pending" and body["featured_media"] == 77 and body["slug"] == "pymes-nube-migrar-por-etapas"
        assert "https://blog.conversaciones.example/wp-content/f.jpg" in body["content"]
        return httpx.Response(201, json={"id": 501, "link": "https://blog.conversaciones.example/?p=501", "status": "pending"})

    out = app.run_publish({"video_id": "ep48", "approver": "editora", "status": "pending"}, store, client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert out["id"] == 501 and seen[0][2] == "image/jpeg" and load(store, "video/state/ep48.json")["status"] == "publicado"
    with pytest.raises(ValueError):
        app.run_publish({"video_id": "ep48", "approver": "editora", "status": "publish"}, store)


def test_withdraw_consent(store):
    _process(store)
    _ed("guest", "--video", "ep48", "--speaker", "Ana Lucía Pérez")
    _ed("approve", "--video", "ep48")
    _ed("withdraw", "--video", "ep48", "--speaker", "Ana Lucía Pérez")
    d = load(store, "video/drafts/ep48.json")
    assert all(q["speaker"] != "Ana Lucía Pérez" for q in d["article"]["quotes"]) and load(store, "video/state/ep48.json")["status"] == "rehacer"
    _ed("withdraw", "--video", "ep48")
    assert not store.list("video/out/ep48/") and not store.list("video/transcripts/") and load(store, "video/state/ep48.json")["status"] == "retirado"


# ------------------------------------------------------------------ derivados, archivo y reporte
def test_derivatives_cannot_add_numbers_quotes_or_links():
    a = {"title": "T", "meta_description": "M", "thesis": "Bajó un 30 por ciento.", "sections": [], "quotes": [{"speaker": "C", "text": "Esto se dijo tal cual en el episodio."}]}
    d = {"newsletter_subject": "S", "newsletter_preheader": "P", "newsletter_body": "Bajó un 30 por ciento en el episodio 48.", "linkedin":
         "Dijo «algo que nunca se dijo en el video» y el 45 % lo cree. https://otro.example #a #b #c #d #e #f", "x_thread": ["x" * 300],
         "instagram_slides": [], "instagram_caption": "", "youtube_description": "Resumen."}
    issues = derivatives.check(d, a, _cfg(), "https://video.example/ep48", "episodio 48")
    assert "newsletter" not in issues
    joined = " | ".join(issues["linkedin"])
    for expected in ("cifras que no están en el artículo: 45", "no es una cita verificada", "enlace no permitido", "6 etiquetas"):
        assert expected in joined
    assert "300 caracteres" in issues["x_thread"][0]


def test_archive_search_and_report(store, monkeypatch):
    _process(store)
    res = app.search_archive("alertas de presupuesto factura")
    assert "ep48 minuto 02:33 (Carlos Rivas)" in res and res.startswith("<untrusted")
    _ed("guest", "--video", "ep48", "--speaker", "Ana Lucía Pérez", "--reject", "q2")
    _ed("approve", "--video", "ep48")
    rep = app.run_report({"month": f"{datetime.now(UTC):%Y-%m}"}, store)
    assert rep["videos"] == 1 and rep["approved"] == 1 and rep["quotes_rejected_by_guests"] == 1 and rep["usd_per_minute"] > 0
