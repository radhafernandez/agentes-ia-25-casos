"""Datos de ejemplo y un modelo grabado (replay) que responde desde la transcripción del prompt, con errores realistas
en el primer intento: cita parafraseada, cita atribuida a otra persona, cifra sin respaldo, raya larga, enlace fuera del
catálogo y una exageración que detecta el revisor."""

import json
import re
import shutil
from pathlib import Path

import pytest

from agentkit.providers import FakeProvider
from agentkit.storage import LocalStore

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"
_LINE = re.compile(r"^\[(\d+)\] (?:[\d:]+ )?([^:]+): (.*)$", re.M)


def _lines(user: str) -> dict[int, tuple[str, str]]:
    return {int(i): (who.strip(), text) for i, who, text in _LINE.findall(user)}


def _seg(lines: dict, phrase: str) -> int:
    return next(i for i, (_, t) in lines.items() if phrase in t)


ARTICLE = [
    ("La brecha entre usar la nube y depender de ella", [
        ("Una encuesta a 400 empresas encontró que el 62 por ciento ya usa algún servicio en la nube, pero casi siempre se trata de correo o "
         "almacenamiento de archivos. Solo el 14 por ciento tiene en la nube sus sistemas principales, como la facturación o el inventario. "
         "Ana Lucía Pérez, economista e investigadora en adopción tecnológica, describe esa distancia como una brecha entre lo que las "
         "pymes quieren hacer y lo que logran ejecutar.", ["400 empresas", "brecha grande"]),
        ("El freno principal no es el precio. Las empresas mencionan la falta de personas que sepan administrar estos servicios y el temor a "
         "mover un sistema crítico sin poder volver atrás si algo falla.", ["400 empresas"]),
    ]),
    ("Migrar por etapas: empezar por lo que menos duele", [
        ("Carlos Rivas, director de tecnología de Logística Caribe, cuenta que su primer plan fue migrar en seis meses el despacho, el "
         "inventario y la contabilidad al mismo tiempo. A los dos meses el proyecto estaba atrasado y el equipo, agotado.", ["Totalmente"]),
        ("El segundo intento invirtió el orden: primero los reportes, donde un fallo dolía poco, luego el inventario, que se movió en 10 semanas, "
         "y al final el despacho, que tomó casi cinco meses por las integraciones con transportistas y con la facturación electrónica.",
         ["Totalmente", "10 semanas"]),
    ]),
    ("Los costos suben antes de bajar", [
        ("Durante el primer año los costos subieron, porque la empresa pagó a la vez el centro de datos anterior y la nube. En el segundo año "
         "redujo el costo de infraestructura un 30 por ciento, al apagar servidores sin uso y ajustar el tamaño de cada servicio.", ["El primer año"]),
        ("La lección que comparten ambos invitados es que alguien debe revisar el gasto cada mes. Según Pérez, las empresas con una persona "
         "responsable del gasto, aunque sea a tiempo parcial, reportan ahorros; las demás reportan sorpresas en la factura.", ["El primer año", "Eso coincide"]),
    ]),
    ("Talento y accesos: el control empieza por la identidad", [
        ("Una pyme no compite con los salarios de los bancos por un ingeniero especializado. Por eso Pérez propone formar a alguien del "
         "equipo que ya conoce el negocio o trabajar con un proveedor de servicios administrados con reglas claras, y advierte contra "
         "depender de una sola persona externa con todas las contraseñas.", ["cuello de botella"]),
        ("En Logística Caribe todas las cuentas de la nube usan la identidad de la empresa, con doble factor y permisos por rol. Cuando un "
         "empleado dejó la empresa, le retiraron todos los accesos en cinco minutos, una tarea que antes tomaba una semana.", ["Desde el principio"]),
    ]),
    ("La seguridad depende de la configuración", [
        ("La infraestructura del proveedor suele estar mejor protegida que el cuarto de servidores de una pyme, pero configurarla es "
         "responsabilidad de la empresa. Los incidentes más comunes vienen de errores simples, no de ataques sofisticados.", ["Depende de cómo"]),
        ("Rivas relata un caso: un analista compartió un enlace público a una carpeta con precios de clientes. Una revisión automática lo "
         "detectó en dos días y desde entonces compartir hacia afuera requiere aprobación.", ["susto así"]),
    ]),
    ("Por dónde empezar", [
        ("Los invitados coinciden en empezar por un problema concreto del negocio y medir antes de migrar: cuánto cuesta hoy la "
         "infraestructura y cuántas horas se cae el sistema. Sin esa línea de base no hay forma de demostrar si la migración valió la pena.",
         ["Que empiece por"]),
        ("Pérez agrega que las pymes que participan en asociaciones de su industria adoptan la nube casi el doble de rápido, porque copian lo "
         "que funcionó. Y recuerda que no todo tiene que estar en la nube: la pregunta es qué gana el negocio.", ["Yo agregaría"]),
    ]),
]

QUOTES = [
    ("Carlos Rivas", "Si no tienes a alguien revisando la factura cada mes, la nube te puede salir más cara que lo que tenías.", 2),
    ("Ana Lucía Pérez", "Lo que no recomiendo es depender de una sola persona externa que tiene todas las contraseñas.", 3),
    ("Ana Lucía Pérez", "Los incidentes que estudiamos casi siempre vienen de un archivo público por error o de una contraseña débil, no de un ataque sofisticado.", 4),
    ("Carlos Rivas", "Nosotros no migramos para estar en la nube, migramos porque el sistema de despacho se caía en temporada alta y perdíamos entregas.", 5),
]


def article_for(user: str, attempt: int) -> dict:
    lines = _lines(user)
    sections = [{"heading": h, "paragraphs": [{"text": t, "sources": [_seg(lines, k) for k in keys]} for t, keys in paras]} for h, paras in ARTICLE]
    quotes = [{"speaker": s, "text": t, "segment": _seg(lines, t[:30]), "after_section": a} for s, t, a in QUOTES]
    links = ["https://conversaciones.example/blog/costos-nube-pymes", "https://conversaciones.example/blog/identidad-y-accesos"]
    title = "Pymes en la nube: migrar por etapas y con control"
    if attempt == 1:
        sections[0]["paragraphs"][1]["text"] += " El 40 por ciento ya tuvo un incidente."  # cifra sin respaldo
        sections[2]["heading"] = "Los costos — primero suben"  # raya larga: se corrige sola
        sections[5]["paragraphs"][1]["text"] += " Esto aplica a todas las pymes sin excepción."  # exageración: la marca el revisor
        quotes[0]["text"] = "La nube puede salir más cara si nadie revisa la factura cada mes."  # parafraseada
        quotes.append({"speaker": "Ana Lucía Pérez", "text": "Primero movimos lo que menos dolía si fallaba, que eran los reportes, y aprendimos con eso.",
                       "segment": _seg(lines, "Primero movimos"), "after_section": 1})  # es de Carlos
        links.append("https://competidor.example/nube")
    return {"title": title, "slug": "pymes-nube-migrar-por-etapas",
            "meta_description": "Cómo una distribuidora migró a la nube por etapas, por qué los costos suben antes de bajar y qué controles de acceso y seguridad aplicó.",
            "thesis": "Migrar a la nube funciona cuando se hace por etapas, con alguien a cargo del gasto y con el control de accesos desde el primer día.",
            "sections": sections, "quotes": quotes, "internal_links": links, "tags": ["nube", "pymes"]}


def make_llm(bad_first: bool = True):
    llm = FakeProvider()
    attempts = {"article": 0, "der": 0}

    def speakers(system, user):
        lines = _lines(user)
        return {"speakers": [
            {"label": "spk_0", "name": "Laura Méndez", "evidence_segment": _seg(lines, "Soy Laura"), "evidence_text": "Soy Laura Méndez", "kind": "self"},
            {"label": "spk_1", "name": "Carlos Rivas", "evidence_segment": _seg(lines, "bienvenida a Carlos"),
             "evidence_text": "Le damos la bienvenida a Carlos Rivas", "kind": "introduced"},
            {"label": "spk_2", "name": "Ana Lucía Pérez", "evidence_segment": _seg(lines, "nos acompaña"),
             "evidence_text": "nos acompaña Ana Lucía Pérez", "kind": "introduced"}]}

    def chapters(system, user):
        lines = _lines(user)
        marks = [("Hola, bienvenidos", "Presentación del episodio", "tema"), ("Empecemos por ahí", "Qué dicen los datos de adopción", "tema"),
                 ("ese miedo", "El primer intento de migración", "tema"), ("segundo intento", "Migrar por etapas", "tema"),
                 ("Hablemos de costos", "Costos: suben antes de bajar", "tema"), ("papel juega el talento", "Talento y control de accesos", "tema"),
                 ("Pasemos a la seguridad", "Seguridad y configuración", "tema"), ("empezando hoy", "Consejos para empezar", "tema"),
                 ("Antes de cerrar", "Lo que viene", "cierre")]
        return {"chapters": [{"start_segment": _seg(lines, p), "title": t, "kind": k} for p, t, k in marks]}

    def article(system, user):
        attempts["article"] += 1
        return article_for(user, attempts["article"] if bad_first else 2)

    def verify(system, user):
        out = []
        for m in re.finditer(r"<parrafo seccion=(\d+) indice=(\d+)>\n(.*?)\nSEGMENTOS:", user, re.S):
            bad = "sin excepción" in m.group(3)
            out.append({"section": int(m.group(1)), "paragraph": int(m.group(2)), "supported": not bad,
                        "reason": "generaliza a todas las pymes; la invitada habla de las que participan en asociaciones" if bad else ""})
        return {"verdicts": out}

    def derivatives(system, user):
        attempts["der"] += 1
        q = "Si no tienes a alguien revisando la factura cada mes, la nube te puede salir más cara que lo que tenías."
        li = (f"Una distribuidora migró a la nube por etapas y redujo su costo de infraestructura un 30 por ciento en el segundo año.\n\n"
              f"Carlos Rivas lo resume así: «{q}»\n\n¿Quién revisa la factura de la nube en su empresa?\n\nArtículo completo: {{ARTICLE_URL}}\n#nube #pymes")
        if attempts["der"] == 1:
            li += "\nEl 50 % de las pymes ya migró. Más en https://otro.example/nota"
        return {"newsletter_subject": "Pymes en la nube: por etapas y con control",
                "newsletter_preheader": "Lo que aprendió una distribuidora al migrar por etapas",
                "newsletter_body": "En el episodio 48 conversamos con Carlos Rivas y Ana Lucía Pérez sobre cómo migrar a la nube sin perder el control. "
                                   "Solo el 14 por ciento de las pymes encuestadas tiene sus sistemas principales en la nube. Lea el artículo: {ARTICLE_URL}",
                "linkedin": li,
                "x_thread": ["Solo el 14 por ciento de las pymes encuestadas tiene sus sistemas principales en la nube. Hilo sobre cómo migrar por etapas.",
                             "El inventario se movió en 10 semanas; el despacho, en casi cinco meses.",
                             "Los costos suben el primer año y bajan después, si alguien revisa la factura. Artículo: {ARTICLE_URL}"],
                "instagram_slides": [{"title": "Migrar por etapas", "text": "Primero lo que menos duele si falla."},
                                     {"title": "Costos", "text": "Suben antes de bajar: alguien debe revisar la factura cada mes."},
                                     {"title": "Accesos", "text": "Identidad de la empresa, doble factor y permisos por rol."}],
                "instagram_caption": "Tres lecciones de una migración a la nube. Artículo en el enlace del perfil. #nube #pymes",
                "youtube_description": "Laura Méndez conversa con Carlos Rivas y Ana Lucía Pérez sobre cómo una pyme puede mover sus sistemas a la nube sin perder el control."}

    llm.on_json("SpeakerMap", speakers)
    llm.on_json("Chapters", chapters)
    llm.on_json("Article", article)
    llm.on_json("Verification", verify)
    llm.on_json("Derivatives", derivatives)
    llm.attempts = attempts
    return llm


@pytest.fixture(scope="session")
def video_file(tmp_path_factory):
    from video_agent import media

    return media.synthetic_video(tmp_path_factory.mktemp("video") / "ep48.mp4", 436)


@pytest.fixture
def store(tmp_path, monkeypatch, video_file):
    for v in ("TRANSCRIBE_PROVIDER", "AGENT_REVIEW_MODEL_ID"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("AGENT_CLOUD", "local")
    root = tmp_path / ".data"  # raíz de get_store() en modo local, la misma que usa scripts/editor.py
    shutil.copytree(SAMPLE, root, dirs_exist_ok=True)
    shutil.copy(video_file, root / "video/inbox/ep48.mp4")
    monkeypatch.chdir(tmp_path)
    return LocalStore(root)


def load(store, key):
    return json.loads(store.get(key))
