"""Genera los datos de ejemplo del caso 23 (deterministas).

Episodio ficticio de un pódcast en video: "Conversaciones de Negocio", episodio 48, "Pymes en la nube sin perder el
control". Tres hablantes, diarización con etiquetas spk_0, spk_1 y spk_2, como las entrega el servicio de transcripción.

  sample_data/video/inbox/ep48.json            metadatos, derechos y autorizaciones de los invitados
  sample_data/video/raw/aws/ep48.json          salida de Amazon Transcribe (audio_segments con speaker_label)
  sample_data/video/raw/gcp/ep48/ep48.json     salida de Speech-to-Text v2 (palabras con speakerLabel)
  sample_data/video/raw/azure/ep48.json        salida de Azure AI Speech batch (recognizedPhrases con speaker)
  sample_data/video/config/settings.yaml       guía de estilo, SEO, canales, citas, costos y presupuesto
  sample_data/video/config/links.csv           catálogo de enlaces internos permitidos

El video de prueba (barras de color y un tono, misma duración que la transcripción) lo genera media.synthetic_video
cuando se necesita (pruebas, make local-cycle); no se guarda en el repositorio.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "sample_data" / "video"

# (etiqueta de diarización, texto como lo transcribe el servicio: sin tildes en algunos nombres, números en cifras)
LINES = [
    ("spk_0", "Hola, bienvenidos a Conversaciones de Negocio. Soy Laura Méndez y en este episodio hablamos de cómo una pyme puede mover sus sistemas a la nube sin perder el control de sus datos ni de sus costos."),
    ("spk_0", "Hoy me acompañan dos invitados. Le damos la bienvenida a Carlos Rivas, director de tecnología de logistica caribe, una empresa de distribución con operaciones en tres provincias."),
    ("spk_1", "Gracias, Laura. Un gusto estar aquí. Nosotros empezamos la migración hace 18 meses y todavía estamos aprendiendo, así que vengo a contar lo bueno y también los errores."),
    ("spk_0", "Y también nos acompaña ana lucia perez, economista e investigadora en adopción tecnológica de pequeñas y medianas empresas."),
    ("spk_2", "Muchas gracias por la invitación. Me interesa mucho este tema porque los datos muestran una brecha grande entre lo que las pymes quieren hacer y lo que realmente logran ejecutar."),
    ("spk_0", "Empecemos por ahí, Ana Lucía. ¿Qué dicen los datos sobre la adopción de la nube en las pymes de la región?"),
    ("spk_2", "En la encuesta que hicimos el año pasado con 400 empresas, el 62 por ciento dijo que ya usa algún servicio en la nube, pero casi siempre es correo o almacenamiento de archivos. Solo el 14 por ciento tiene sus sistemas principales, como facturación o inventario, en la nube."),
    ("spk_2", "La razón principal que mencionan no es el costo. Es la falta de personas que sepan administrar esos servicios. Tienen miedo de mover algo crítico y no poder volver atrás."),
    ("spk_0", "Carlos, ¿ese miedo lo vivieron ustedes?"),
    ("spk_1", "Totalmente. Nuestro primer error fue querer mover todo de una vez. Hicimos un plan de seis meses para migrar el sistema de despacho, el inventario y la contabilidad al mismo tiempo, y a los dos meses estábamos atrasados y con el equipo agotado."),
    ("spk_1", "Lo que funcionó fue cambiar el orden. Primero movimos lo que menos dolía si fallaba, que eran los reportes, y aprendimos con eso. Después el inventario y al final el despacho, que es el corazón de la operación."),
    ("spk_0", "¿Y cuánto les tomó ese segundo intento?"),
    ("spk_1", "El inventario lo movimos en 10 semanas. El despacho nos tomó casi cinco meses porque tuvimos que integrarlo con los transportistas y con la facturación electrónica."),
    ("spk_0", "Hablemos de costos, que es lo que más preocupa a los dueños de empresa. ¿Bajaron o subieron?"),
    ("spk_1", "El primer año subieron. Eso nadie te lo cuenta. Pagamos el centro de datos viejo y la nube al mismo tiempo durante varios meses. Ya en el segundo año redujimos el costo de infraestructura un 30 por ciento, pero porque apagamos servidores que nadie usaba y ajustamos el tamaño de todo."),
    ("spk_1", "Si no tienes a alguien revisando la factura cada mes, la nube te puede salir más cara que lo que tenías. Nosotros pusimos alertas de presupuesto desde el primer día y eso nos salvó más de una vez."),
    ("spk_2", "Eso coincide con lo que vemos. Las empresas que tienen una persona responsable del gasto en la nube, aunque sea a tiempo parcial, reportan ahorros. Las que no la tienen reportan sorpresas en la factura."),
    ("spk_0", "Ana Lucía, ¿qué papel juega el talento en todo esto?"),
    ("spk_2", "Es el cuello de botella. Una pyme no puede competir con los salarios de los bancos por un ingeniero especializado. Por eso recomiendo dos caminos: formar a alguien del equipo actual que ya conoce el negocio, o trabajar con un proveedor de servicios administrados con reglas claras."),
    ("spk_2", "Lo que no recomiendo es depender de una sola persona externa que tiene todas las contraseñas. Lo he visto muchas veces y cuando esa persona se va, la empresa queda sin acceso a sus propios sistemas."),
    ("spk_0", "Eso es fuerte. Carlos, ¿cómo manejaron ustedes los accesos?"),
    ("spk_1", "Desde el principio decidimos que todas las cuentas de la nube se manejan con la identidad de la empresa, con doble factor y con permisos por rol. Nadie entra con una cuenta personal y el proveedor que nos ayuda tiene acceso limitado y con fecha de vencimiento."),
    ("spk_1", "Al principio el equipo se quejaba porque era más trabajo, pero el día que un empleado se fue de la empresa le quitamos todos los accesos en cinco minutos. Antes eso nos tomaba una semana y nunca estábamos seguros de haberlo hecho completo."),
    ("spk_0", "Pasemos a la seguridad. ¿La nube es más segura o menos segura para una pyme?"),
    ("spk_2", "Depende de cómo se configure. La infraestructura del proveedor suele estar mejor protegida que el cuarto de servidores de una pyme, pero la configuración es responsabilidad de la empresa. Los incidentes que estudiamos casi siempre vienen de un archivo público por error o de una contraseña débil, no de un ataque sofisticado."),
    ("spk_1", "Nosotros tuvimos un susto así. Un analista compartió un enlace público a una carpeta con precios de clientes. Lo detectamos en dos días gracias a una revisión automática, pero pudo haber sido grave. Desde ahí, compartir hacia afuera requiere aprobación."),
    ("spk_0", "¿Qué le dirían a una pyme que está empezando hoy?"),
    ("spk_1", "Que empiece por un problema concreto del negocio y no por la tecnología. Nosotros no migramos para estar en la nube, migramos porque el sistema de despacho se caía en temporada alta y perdíamos entregas."),
    ("spk_1", "Y que mida antes de empezar. Si no sabes cuánto te cuesta hoy tu infraestructura y cuántas horas se cae tu sistema, no vas a poder demostrar si la migración valió la pena."),
    ("spk_2", "Yo agregaría que pidan ayuda a otras empresas del sector. En nuestra investigación, las pymes que participan en asociaciones o grupos de su industria adoptan la nube casi el doble de rápido, porque copian lo que ya funcionó y evitan los errores de otros."),
    ("spk_2", "Y que no se dejen llevar por la idea de que todo tiene que estar en la nube. Hay procesos que funcionan bien como están. La pregunta es qué gana el negocio, no qué está de moda."),
    ("spk_0", "Antes de cerrar, ¿qué viene para logistica caribe?"),
    ("spk_1", "Estamos probando un modelo de pronóstico de demanda con los datos de despacho de los últimos tres años. Todavía es un piloto, pero ya nos ayudó a planificar mejor la flota en diciembre."),
    ("spk_0", "Y tú, Ana Lucía, ¿en qué estás trabajando?"),
    ("spk_2", "Vamos a repetir la encuesta este año con más empresas del interior del país, porque casi todos los datos que tenemos son de la capital y sospecho que la realidad fuera de la capital es muy distinta."),
    ("spk_0", "Muchas gracias a los dos. Esto fue Conversaciones de Negocio. Si les gustó el episodio, compártanlo con alguien que esté pensando en mover su empresa a la nube. Nos vemos la próxima semana."),
]

METADATA = {
    "video_id": "ep48",
    "title": "Pymes en la nube sin perder el control",
    "series": "Conversaciones de Negocio",
    "episode": 48,
    "published_url": "https://video.conversaciones.example/ep48",
    "language": "es-US",
    "video_file": "ep48.mp4",
    "rights": {"owner": "Conversaciones Media, S.R.L.", "confirmed": True, "confirmed_by": "produccion@conversaciones.example",
               "evidence": "contratos/ep48-autorizaciones.pdf"},
    "speakers": [
        {"name": "Laura Méndez", "role": "presentadora", "quote_consent": True, "image_consent": True, "quote_review": False},
        {"name": "Carlos Rivas", "role": "invitado", "title": "Director de tecnología, Logística Caribe",
         "quote_consent": True, "image_consent": True, "quote_review": False},
        {"name": "Ana Lucía Pérez", "role": "invitada", "title": "Economista e investigadora en adopción tecnológica",
         "quote_consent": True, "image_consent": False, "quote_review": True, "contact": "ana.perez@investigacion.example"},
    ],
    "vocabulary": ["Logística Caribe", "Conversaciones de Negocio"],
    "keywords": ["migración a la nube pymes", "costos de la nube", "seguridad en la nube"],
}

SETTINGS = """# Caso 23: configuración editorial. La aprueba el editor; los cambios quedan en el historial del bucket.
style:                       # revisor compartido con el caso 21 (agentkit.style)
  banned_chars:
    - {char: "—", name: "raya larga", fix: ", "}
  ban_emojis: true
  max_sentence_words: 40
  address: usted
  forbidden_terms:
    "sin duda": "afirmación vacía"
    "revolucionario": "superlativo de marketing"
  preferred_terms:
    "cloud": "nube"
article:
  min_words: 450
  max_words: 1400
  min_sections: 3
  max_sections: 7
  min_quotes: 3
  max_quotes: 6
  quote_min_words: 8
  quote_max_words: 60
seo:
  title_max: 60
  meta_min: 120
  meta_max: 160
  max_internal_links: 4
chapters:
  min_seconds: 30            # 60 o más para episodios de una hora
  min_count: 3
  title_max: 60
frames:
  max_candidates: 6
  width: 1280
channels:
  newsletter: {subject_max: 70, body_max_words: 250}
  linkedin: {max_chars: 2200, max_hashtags: 5}
  x_thread: {max_posts: 6, post_max_chars: 280}
  instagram: {max_slides: 8, slide_max_chars: 180, caption_max_chars: 1500, max_hashtags: 8}
  youtube: {description_max_chars: 4500}
costs:                       # estimación por minuto procesado; el costo real sale de la facturación de la nube
  transcription_usd_per_min: {aws: 0.024, gcp: 0.016, azure: 0.017, sample: 0.0}
  llm_usd_per_1k_chars: 0.004
budget:
  max_video_minutes: 180
  monthly_minutes: 1200
"""

LINKS = """url,title,keywords
https://conversaciones.example/blog/costos-nube-pymes,Cómo controlar los costos de la nube en una pyme,costos;factura;presupuesto;ahorro
https://conversaciones.example/blog/identidad-y-accesos,Identidad y accesos: el primer control de seguridad,accesos;contraseñas;doble factor;identidad
https://conversaciones.example/blog/servicios-administrados,Cuándo contratar servicios administrados,proveedor;talento;servicios administrados
https://conversaciones.example/blog/facturacion-electronica,Facturación electrónica para distribuidores,facturación electrónica;despacho
https://conversaciones.example/episodios/ep41,Episodio 41: datos para decidir,datos;medir;indicadores
"""


def _segments() -> list[dict]:
    t, out = 1.2, []
    for i, (spk, text) in enumerate(LINES):
        words = len(text.split())
        dur = round(words / 2.6, 2)  # unas 156 palabras por minuto
        out.append({"speaker": spk, "start_s": round(t, 2), "end_s": round(t + dur, 2), "text": text})
        t += dur + (0.6 if i + 1 < len(LINES) and LINES[i + 1][0] != spk else 0.3)
    return out


def _words(seg: dict) -> list[tuple[str, float, float]]:
    toks = seg["text"].split()
    step = (seg["end_s"] - seg["start_s"]) / len(toks)
    return [(w, round(seg["start_s"] + i * step, 3), round(seg["start_s"] + (i + 1) * step, 3)) for i, w in enumerate(toks)]


def aws(segs: list[dict]) -> dict:
    items, audio = [], []
    for n, s in enumerate(segs):
        ids = []
        for w, a, b in _words(s):
            core = re.sub(r"[.,;:¿?¡!]", "", w)
            items.append({"id": len(items), "type": "pronunciation", "start_time": f"{a:.3f}", "end_time": f"{b:.3f}",
                          "alternatives": [{"confidence": "0.97", "content": core}], "speaker_label": s["speaker"]})
            ids.append(items[-1]["id"])
            if core != w:
                items.append({"id": len(items), "type": "punctuation", "alternatives": [{"confidence": "0.0", "content": w[-1]}],
                              "speaker_label": s["speaker"]})
        audio.append({"id": n, "transcript": s["text"], "start_time": f"{s['start_s']:.3f}", "end_time": f"{s['end_s']:.3f}",
                      "speaker_label": s["speaker"], "items": ids})
    return {"jobName": "video-ep48", "accountId": "111122223333", "status": "COMPLETED",
            "results": {"transcripts": [{"transcript": " ".join(s["text"] for s in segs)}],
                        "speaker_labels": {"channel_label": "ch_0", "speakers": 3, "segments": []}, "items": items, "audio_segments": audio}}


def gcp(segs: list[dict]) -> dict:
    results = []
    for s in segs:
        words = [{"word": w, "startOffset": f"{a:.3f}s", "endOffset": f"{b:.3f}s", "speakerLabel": str(int(s["speaker"][-1]) + 1)}
                 for w, a, b in _words(s)]
        results.append({"alternatives": [{"transcript": s["text"], "confidence": 0.93, "words": words}],
                        "resultEndOffset": f"{s['end_s']:.3f}s", "languageCode": "es-us"})
    return {"results": results, "metadata": {"totalBilledDuration": f"{int(segs[-1]['end_s']) + 1}s"}}


def azure(segs: list[dict]) -> dict:
    phrases = [{"recognitionStatus": "Success", "channel": 0, "speaker": int(s["speaker"][-1]) + 1, "offsetInTicks": int(s["start_s"] * 1e7),
                "durationInTicks": int((s["end_s"] - s["start_s"]) * 1e7), "nBest": [{"confidence": 0.94, "display": s["text"]}]} for s in segs]
    return {"source": "ep48.flac", "durationInTicks": int(segs[-1]["end_s"] * 1e7), "recognizedPhrases": phrases}


def main() -> None:
    segs = _segments()
    files = {
        "inbox/ep48.json": json.dumps(METADATA, ensure_ascii=False, indent=2),
        "raw/aws/ep48.json": json.dumps(aws(segs), ensure_ascii=False),
        "raw/gcp/ep48/ep48.json": json.dumps(gcp(segs), ensure_ascii=False),
        "raw/azure/ep48.json": json.dumps(azure(segs), ensure_ascii=False),
        "config/settings.yaml": SETTINGS,
        "config/links.csv": LINKS,
    }
    for rel, content in files.items():
        p = ROOT / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    print(f"{len(segs)} segmentos, {segs[-1]['end_s'] / 60:.1f} minutos, {sum(len(s['text'].split()) for s in segs)} palabras")


if __name__ == "__main__":
    main()
