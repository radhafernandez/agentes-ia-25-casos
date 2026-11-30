"""Consultas ficticias de ejemplo en el formato de salida de cada servicio de transcripción.

  python scripts/make_samples.py
e-001  medicina familiar, salida de Amazon Transcribe (es-US, speaker labels); paciente con alergia a penicilina
e-002  pediatría, salida de Azure AI Speech con diarización; habla la madre
e-003  salida de Speech-to-Text v2 (Chirp, diarización) SIN consentimiento registrado: no debe procesarse
"""

from __future__ import annotations

import json
from pathlib import Path

SOAP = Path(__file__).resolve().parents[1] / "sample_data" / "soap"
D, P = "D", "P"
CONSENT = {"obtained": True, "method": "verbal_grabado", "recorded_by": "dr-medina", "at": ""}

E1 = [(D, 0, 6, "Buenos días, doña María. Antes de empezar, ¿me autoriza a grabar la consulta para preparar la nota?"),
      (P, 6, 9, "Sí, doctora, no hay problema."),
      (D, 9, 13, "Gracias. ¿Qué la trae hoy?"),
      (P, 13, 24, "Tengo dolor de garganta desde hace tres días y anoche tuve fiebre de 38.5."),
      (D, 24, 28, "¿Ha tenido tos o mocos?"),
      (P, 28, 33, "No, no tengo tos, solo la garganta y me duele al tragar."),
      (D, 33, 40, "Recuerde que usted es alérgica a la penicilina, ¿verdad?"),
      (P, 40, 46, "Sí, soy alérgica a la penicilina, me dio una reacción fuerte."),
      (D, 46, 60, "Le estoy tomando los signos: temperatura 38.4, presión 138 sobre 85."),
      (D, 60, 75, "Amígdalas enrojecidas con placas blancas y ganglios del cuello inflamados y dolorosos."),
      (D, 75, 90, "Esto parece una amigdalitis bacteriana. Vamos a hacer una prueba rápida de estreptococo."),
      (D, 90, 110, "Como es alérgica a la penicilina, le indico azitromicina 500 mg una vez al día por 3 días."),
      (D, 110, 120, "Para la fiebre, acetaminofén 500 mg cada 8 horas si la necesita."),
      (D, 120, 130, "Su hemoglobina glicosilada estaba en 8.4, así que en dos semanas revisamos la diabetes."),
      (D, 130, 140, "Si tiene dificultad para respirar o no puede tragar líquidos, venga a emergencias."),
      (P, 140, 143, "Muy bien, doctora, gracias.")]
E2 = [(D, 0, 5, "Buenos días. ¿Me permite grabar la consulta para la nota médica?"),
      (P, 5, 7, "Sí, claro."),
      (D, 7, 10, "¿Qué le pasa a Sofía?"),
      (P, 10, 20, "Tiene diarrea desde hace dos días, unas cinco veces al día, sin sangre."),
      (D, 20, 25, "¿Ha vomitado? ¿Está tomando líquidos?"),
      (P, 25, 32, "No ha vomitado y sí toma líquidos, pero está más decaída."),
      (D, 32, 50, "Pesa 14.2 kilos, temperatura 37.6, mucosas húmedas, abdomen blando sin dolor."),
      (D, 50, 58, "Es una gastroenteritis aguda sin deshidratación."),
      (D, 58, 75, "Le doy suero oral, 100 mililitros después de cada evacuación, y zinc 20 mg al día por 10 días."),
      (D, 75, 90, "Si ve sangre en las heces, vómitos que no paran o que no orina en 8 horas, tráigala a emergencias."),
      (P, 90, 93, "Está bien, doctora.")]
E3 = [(D, 0, 4, "Buenas tardes, cuénteme."), (P, 4, 9, "Vengo por un dolor de espalda.")]


def aws(turns):
    items, segs = [], []
    for i, (who, s, e, text) in enumerate(turns):
        ids = []
        for w in text.split()[:3]:
            items.append({"id": len(items), "type": "pronunciation", "alternatives": [{"confidence": "0.96", "content": w}],
                          "start_time": str(s), "end_time": str(e), "speaker_label": "spk_0" if who == D else "spk_1"})
            ids.append(len(items) - 1)
        segs.append({"id": i, "transcript": text, "start_time": f"{s:.3f}", "end_time": f"{e:.3f}", "speaker_label": "spk_0" if who == D else "spk_1",
                     "items": ids})
    return {"jobName": "soap-e-001", "status": "COMPLETED",
            "results": {"transcripts": [{"transcript": " ".join(t[3] for t in turns)}], "items": items, "audio_segments": segs}}


def azure(turns):
    return {"recognizedPhrases": [{"recognitionStatus": "Success", "channel": 0, "speaker": 1 if who == D else 2, "offsetInTicks": s * 10**7,
                                   "durationInTicks": (e - s) * 10**7, "nBest": [{"confidence": 0.93, "display": text}]} for who, s, e, text in turns]}


def gcp(turns):
    words = []
    for who, s, e, text in turns:
        step = (e - s) / max(1, len(text.split()))
        for j, w in enumerate(text.split()):
            words.append({"word": w, "startOffset": f"{s + j * step:.2f}s", "endOffset": f"{s + (j + 1) * step:.2f}s", "speakerLabel": "1" if who == D else "2",
                          "confidence": 0.9})
    return {"results": [{"alternatives": [{"transcript": " ".join(t[3] for t in turns), "confidence": 0.9, "words": words}], "languageCode": "es-us"}]}


def main():
    for d in ("encounters", "audio", "raw/aws", "raw/azure", "raw/gcp"):
        (SOAP / d).mkdir(parents=True, exist_ok=True)
    enc = {
        "e-001": ({"patient_id": "p-001", "practitioner_id": "dr-medina", "specialty": "medicina_familiar", "date": "2026-11-28T09:30:00-04:00",
                   "doctor_speaker": "spk_0", "consent": {**CONSENT, "at": "2026-11-28T09:30:05-04:00"}}, "aws", aws(E1)),
        "e-002": ({"patient_id": "p-004", "practitioner_id": "dr-medina", "specialty": "pediatria", "date": "2026-11-28T10:15:00-04:00",
                   "doctor_speaker": 1, "consent": {**CONSENT, "at": "2026-11-28T10:15:04-04:00"}}, "azure", azure(E2)),
        "e-003": ({"patient_id": "p-001", "practitioner_id": "dr-medina", "specialty": "medicina_familiar", "date": "2026-11-28T11:00:00-04:00",
                   "consent": {"obtained": False, "method": "verbal_grabado", "recorded_by": "", "at": ""}}, "gcp", gcp(E3)),
    }
    for eid, (meta, prov, raw) in enc.items():
        (SOAP / "encounters" / f"{eid}.json").write_text(json.dumps({**meta, "encounter_id": eid, "audio": f"{eid}.wav"}, ensure_ascii=False, indent=1), "utf-8")
        name = f"soap-{eid}.json" if prov == "aws" else f"{eid}.json"
        (SOAP / f"raw/{prov}" / name).write_text(json.dumps(raw, ensure_ascii=False, indent=1), "utf-8")
        (SOAP / "audio" / f"{eid}.wav").write_bytes(b"RIFF....WAVE")  # marcador: el audio real lo sube la app de captura
    print("listo")


if __name__ == "__main__":
    main()
