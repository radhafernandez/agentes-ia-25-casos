"""Transcripción de la consulta (un micrófono, diarización) y normalización a segmentos médico/paciente.

  aws    Amazon Transcribe en es-US con identificación de hablantes (AWS HealthScribe solo admite inglés de EE. UU.)
  gcp    Speech-to-Text v2 con Chirp y diarización
  azure  Azure AI Speech batch transcription con diarización
La app de captura indica qué etiqueta corresponde al médico (doctor_speaker) cuando el médico se identifica al iniciar;
si falta, se asume que el médico habla primero y el verificador lo marca para revisión.
"""

from __future__ import annotations

import os
import re

from .schemas import Segment


def _secs(v) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    m = re.match(r"^([\d.]+)s?$", str(v or "0"))
    return float(m.group(1)) if m else 0.0


def _map(raw_segs: list[dict], doctor: str | None) -> tuple[list[Segment], bool]:
    raw_segs = [s for s in sorted(raw_segs, key=lambda s: s["start_s"]) if s["text"].strip()]
    assumed = doctor is None
    doctor = str(doctor if doctor is not None else (raw_segs[0]["label"] if raw_segs else ""))
    segs = [Segment(idx=i, speaker="medico" if str(s["label"]) == doctor else "paciente", start_s=s["start_s"], end_s=s["end_s"],
                    text=s["text"].strip(), confidence=s.get("confidence", 1.0)) for i, s in enumerate(raw_segs)]
    return segs, assumed


def from_aws(raw: dict, doctor: str | None = None):
    items = {str(i.get("id")): i for i in raw["results"].get("items", [])}
    segs = []
    for a in raw["results"].get("audio_segments", []):
        conf = [float(items[str(i)]["alternatives"][0]["confidence"]) for i in a.get("items", [])
                if str(i) in items and items[str(i)].get("type") == "pronunciation"]
        segs.append({"label": a["speaker_label"], "start_s": _secs(a["start_time"]), "end_s": _secs(a["end_time"]), "text": a["transcript"],
                     "confidence": round(sum(conf) / len(conf), 3) if conf else 1.0})
    return _map(segs, doctor)


def from_gcp(raw: dict, doctor: str | None = None):
    """Chirp con diarización: palabras con speakerLabel; se agrupan las consecutivas del mismo hablante."""
    segs: list[dict] = []
    for r in raw.get("results", []):
        alt = (r.get("alternatives") or [{}])[0]
        for w in alt.get("words", []):
            label = w.get("speakerLabel", "1")
            if segs and segs[-1]["label"] == label:
                segs[-1]["text"] += " " + w["word"]
                segs[-1]["end_s"] = _secs(w.get("endOffset"))
                segs[-1]["_c"].append(float(w.get("confidence", alt.get("confidence", 1.0))))
            else:
                segs.append({"label": label, "start_s": _secs(w.get("startOffset")), "end_s": _secs(w.get("endOffset")), "text": w["word"],
                             "_c": [float(w.get("confidence", alt.get("confidence", 1.0)))]})
    for s in segs:
        c = s.pop("_c")
        s["confidence"] = round(sum(c) / len(c), 3)
    return _map(segs, doctor)


def from_azure(raw: dict, doctor: str | None = None):
    segs = []
    for p in raw.get("recognizedPhrases", []):
        best = (p.get("nBest") or [{}])[0]
        start = p.get("offsetInTicks", 0) / 1e7
        segs.append({"label": p.get("speaker", 1), "start_s": start, "end_s": start + p.get("durationInTicks", 0) / 1e7,
                     "text": best.get("display", ""), "confidence": float(best.get("confidence", 1.0))})
    return _map(segs, doctor)


NORMALIZERS = {"aws": from_aws, "gcp": from_gcp, "azure": from_azure}


def start_job(provider: str, audio_uri: str, job_name: str, output_uri: str) -> str:
    lang = os.environ.get("SOAP_LANGUAGE", "es-US")
    if provider == "aws":
        import boto3

        bucket, _, prefix = output_uri.removeprefix("s3://").partition("/")
        kw = {"OutputEncryptionKMSKeyId": os.environ["TRANSCRIBE_KMS_KEY_ID"]} if os.environ.get("TRANSCRIBE_KMS_KEY_ID") else {}
        boto3.client("transcribe").start_transcription_job(
            TranscriptionJobName=job_name, Media={"MediaFileUri": audio_uri}, LanguageCode=lang, OutputBucketName=bucket,
            OutputKey=f"{prefix.rstrip('/')}/{job_name}.json", Settings={"ShowSpeakerLabels": True, "MaxSpeakerLabels": 3}, **kw)
        return job_name
    if provider == "gcp":
        from google.cloud.speech_v2 import SpeechClient
        from google.cloud.speech_v2.types import cloud_speech as cs

        loc = os.environ.get("SPEECH_LOCATION", "us")
        project = os.environ.get("GOOGLE_CLOUD_PROJECT") or _gcp_project()
        client = SpeechClient(client_options={"api_endpoint": f"{loc}-speech.googleapis.com"})
        cfg = cs.RecognitionConfig(auto_decoding_config=cs.AutoDetectDecodingConfig(), language_codes=[lang],
                                   model=os.environ.get("SPEECH_MODEL", "chirp_3"),
                                   features=cs.RecognitionFeatures(diarization_config=cs.SpeakerDiarizationConfig(min_speaker_count=2, max_speaker_count=3),
                                                                   enable_word_time_offsets=True, enable_word_confidence=True,
                                                                   enable_automatic_punctuation=True))
        op = client.batch_recognize(request=cs.BatchRecognizeRequest(
            recognizer=f"projects/{project}/locations/{loc}/recognizers/_", config=cfg, files=[cs.BatchRecognizeFileMetadata(uri=audio_uri)],
            recognition_output_config=cs.RecognitionOutputConfig(gcs_output_config=cs.GcsOutputConfig(uri=output_uri))))
        return op.operation.name
    if provider == "azure":
        import httpx
        from azure.identity import DefaultAzureCredential

        from .sas import user_delegation_sas

        cred = DefaultAzureCredential()
        token = cred.get_token("https://cognitiveservices.azure.com/.default").token
        r = httpx.post(f"{os.environ['SPEECH_ENDPOINT'].rstrip('/')}/speechtotext/transcriptions:submit?api-version=2024-11-15",
                       headers={"Authorization": f"Bearer {token}"}, timeout=30,
                       json={"displayName": job_name, "locale": lang, "contentUrls": [user_delegation_sas(cred, audio_uri, write=False)],
                             "properties": {"diarization": {"enabled": True, "maxSpeakers": 3}, "wordLevelTimestampsEnabled": True,
                                            "punctuationMode": "DictatedAndAutomatic",
                                            "destinationContainerUrl": user_delegation_sas(cred, output_uri, write=True)}})
        r.raise_for_status()
        return r.json()["self"]
    raise ValueError(f"proveedor no soportado: {provider}")


def _gcp_project() -> str:
    import google.auth

    return google.auth.default()[1]
