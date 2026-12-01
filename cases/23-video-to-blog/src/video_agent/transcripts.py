"""Transcripción con diarización y normalización a un formato común (schemas.Transcript).

  aws    Amazon Transcribe: StartTranscriptionJob con ShowSpeakerLabels; salida en video/raw/aws/<id>.json del bucket
  gcp    Speech-to-Text v2 BatchRecognize con Chirp 3 y diarización; salida en video/raw/gcp/<id>/
  azure  Azure AI Speech batch transcription (REST 2024-11-15) con diarización; el resultado se descarga con la API
  sample salida grabada (sample_data): para pruebas y el ciclo local

El vocabulario (nombres de la serie, invitados y productos) corrige solo mayúsculas y tildes de coincidencias exactas
("logistica caribe" -> "Logística Caribe"). No hay corrección aproximada: la transcripción es la fuente de las citas.
"""

from __future__ import annotations

import os
import re
import unicodedata

from .schemas import Segment, Transcript

MAX_SEGMENT_S = 45.0


def _secs(v) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    m = re.match(r"^([\d.]+)s?$", str(v or "0"))
    return float(m.group(1)) if m else 0.0


def _merge(segs: list[dict]) -> list[dict]:
    """Une fragmentos consecutivos del mismo hablante (pausas cortas) sin pasar de 45 segundos por segmento."""
    out: list[dict] = []
    for s in sorted(segs, key=lambda x: x["start_s"]):
        if not s["text"].strip():
            continue
        if out and out[-1]["speaker"] == s["speaker"] and s["start_s"] - out[-1]["end_s"] < 1.0 and s["end_s"] - out[-1]["start_s"] <= MAX_SEGMENT_S:
            out[-1]["text"] = f"{out[-1]['text'].rstrip()} {s['text'].strip()}"
            out[-1]["end_s"] = s["end_s"]
        else:
            out.append({**s, "text": s["text"].strip()})
    return out


def _finish(video_id: str, provider: str, segs: list[dict], language: str, vocabulary: list[str]) -> Transcript:
    fixes: dict[str, int] = {}
    merged = _merge(segs)
    out = []
    for i, s in enumerate(merged):
        text, f = apply_vocabulary(s["text"], vocabulary)
        for k, v in f.items():
            fixes[k] = fixes.get(k, 0) + v
        out.append(Segment(idx=i, speaker=s["speaker"], start_s=round(s["start_s"], 2), end_s=round(s["end_s"], 2), text=text))
    return Transcript(video_id=video_id, provider=provider, language=language, duration_s=max((s.end_s for s in out), default=0.0),
                      segments=out, vocabulary_fixes=fixes)


def from_aws(raw: dict, video_id: str, language: str = "es-US", vocabulary: list[str] | None = None) -> Transcript:
    res = raw["results"]
    segs = [{"speaker": a.get("speaker_label", "spk_0"), "start_s": _secs(a["start_time"]), "end_s": _secs(a["end_time"]), "text": a["transcript"]}
            for a in res.get("audio_segments", [])]
    if not segs:  # salida sin audio_segments: se arma con los ítems y su speaker_label
        cur = None
        for it in res.get("items", []):
            w = it["alternatives"][0]["content"]
            if it["type"] == "punctuation":
                if cur:
                    cur["text"] += w
                continue
            spk = it.get("speaker_label", "spk_0")
            if not cur or cur["speaker"] != spk:
                cur = {"speaker": spk, "start_s": _secs(it["start_time"]), "end_s": _secs(it["end_time"]), "text": w}
                segs.append(cur)
            else:
                cur["text"] += " " + w
                cur["end_s"] = _secs(it["end_time"])
    return _finish(video_id, "aws", segs, language, vocabulary or [])


def from_gcp(raw: dict, video_id: str, language: str = "es-US", vocabulary: list[str] | None = None) -> Transcript:
    segs: list[dict] = []
    for r in raw.get("results", []):
        alt = (r.get("alternatives") or [{}])[0]
        cur = None
        for w in alt.get("words", []):
            spk = f"spk_{int(w.get('speakerLabel', '1')) - 1}"
            if not cur or cur["speaker"] != spk:
                cur = {"speaker": spk, "start_s": _secs(w.get("startOffset")), "end_s": _secs(w.get("endOffset")), "text": w["word"]}
                segs.append(cur)
            else:
                cur["text"] += " " + w["word"]
                cur["end_s"] = _secs(w.get("endOffset"))
    return _finish(video_id, "gcp", segs, language, vocabulary or [])


def from_azure(raw: dict, video_id: str, language: str = "es-US", vocabulary: list[str] | None = None) -> Transcript:
    segs = []
    for p in raw.get("recognizedPhrases", []):
        if p.get("recognitionStatus", "Success") != "Success":
            continue
        start = p.get("offsetInTicks", 0) / 1e7
        segs.append({"speaker": f"spk_{int(p.get('speaker', 1)) - 1}", "start_s": start, "end_s": start + p.get("durationInTicks", 0) / 1e7,
                     "text": (p.get("nBest") or [{}])[0].get("display", "")})
    return _finish(video_id, "azure", segs, language, vocabulary or [])


NORMALIZERS = {"aws": from_aws, "gcp": from_gcp, "azure": from_azure, "sample": from_aws}


# ------------------------------------------------------------------ vocabulario
def _fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def apply_vocabulary(text: str, terms: list[str]) -> tuple[str, dict[str, int]]:
    """Reemplaza coincidencias exactas salvo mayúsculas y tildes por la forma canónica del término."""
    fixes: dict[str, int] = {}
    folded = _fold(text)
    for term in sorted(set(terms), key=len, reverse=True):
        ft = _fold(term)
        if not ft.strip():
            continue
        spans = [m.span() for m in re.finditer(rf"(?<!\w){re.escape(ft)}(?!\w)", folded)]
        changed = 0
        for a, b in reversed(spans):
            if text[a:b] != term:
                text = text[:a] + term + text[b:]
                changed += 1
        if changed:
            fixes[term] = changed
        folded = _fold(text)
    return text, fixes


# ------------------------------------------------------------------ trabajos en la nube
def start_job(provider: str, audio_uri: str, video_id: str, output_uri: str, speakers: int, language: str, phrases: list[str]) -> str:
    """Inicia la transcripción y devuelve el identificador del trabajo (nombre, operación o URL)."""
    if provider == "aws":
        import boto3

        bucket, key = output_uri.removeprefix("s3://").split("/", 1)
        settings = {"ShowSpeakerLabels": True, "MaxSpeakerLabels": max(2, min(speakers, 10))}
        if os.environ.get("TRANSCRIBE_VOCABULARY"):
            settings["VocabularyName"] = os.environ["TRANSCRIBE_VOCABULARY"]
        kw = {"OutputEncryptionKMSKeyId": os.environ["TRANSCRIBE_KMS_KEY_ID"]} if os.environ.get("TRANSCRIBE_KMS_KEY_ID") else {}
        name = f"video-{video_id}-{os.urandom(3).hex()}"
        boto3.client("transcribe").start_transcription_job(
            TranscriptionJobName=name, Media={"MediaFileUri": audio_uri}, MediaFormat="flac", LanguageCode=language,
            OutputBucketName=bucket, OutputKey=key, Settings=settings, **kw)
        return name
    if provider == "gcp":
        from google.cloud.speech_v2 import SpeechClient
        from google.cloud.speech_v2.types import cloud_speech as cs

        loc = os.environ.get("SPEECH_LOCATION", "us")
        client = SpeechClient(client_options={"api_endpoint": f"{loc}-speech.googleapis.com"})
        adaptation = cs.SpeechAdaptation(phrase_sets=[cs.SpeechAdaptation.AdaptationPhraseSet(
            inline_phrase_set=cs.PhraseSet(phrases=[cs.PhraseSet.Phrase(value=p, boost=10) for p in phrases[:500]]))]) if phrases else None
        cfg = cs.RecognitionConfig(
            auto_decoding_config=cs.AutoDetectDecodingConfig(), language_codes=[language], model=os.environ.get("SPEECH_MODEL", "chirp_3"),
            features=cs.RecognitionFeatures(enable_word_time_offsets=True, enable_automatic_punctuation=True,
                                            diarization_config=cs.SpeakerDiarizationConfig(min_speaker_count=1, max_speaker_count=max(2, speakers))),
            adaptation=adaptation)
        op = client.batch_recognize(request=cs.BatchRecognizeRequest(
            recognizer=f"projects/{_gcp_project()}/locations/{loc}/recognizers/_", config=cfg, files=[cs.BatchRecognizeFileMetadata(uri=audio_uri)],
            recognition_output_config=cs.RecognitionOutputConfig(gcs_output_config=cs.GcsOutputConfig(uri=output_uri))))
        return op.operation.name
    if provider == "azure":
        import httpx
        from azure.identity import DefaultAzureCredential

        cred = DefaultAzureCredential()
        token = cred.get_token("https://cognitiveservices.azure.com/.default").token
        r = httpx.post(f"{os.environ['SPEECH_ENDPOINT'].rstrip('/')}/speechtotext/transcriptions:submit?api-version=2024-11-15",
                       headers={"Authorization": f"Bearer {token}"}, timeout=30,
                       json={"displayName": f"video-{video_id}", "locale": language, "contentUrls": [azure_read_sas(cred, audio_uri)],
                             "properties": {"diarization": {"enabled": True, "maxSpeakers": max(2, min(speakers, 35))},
                                            "wordLevelTimestampsEnabled": True, "punctuationMode": "DictatedAndAutomatic",
                                            "timeToLiveHours": 48}})
        r.raise_for_status()
        return r.json()["self"]
    raise ValueError(f"proveedor no soportado: {provider}")


def azure_result(job_url: str) -> dict | None:
    """None mientras corre; el JSON de la transcripción al terminar; error si falló."""
    import httpx
    from azure.identity import DefaultAzureCredential

    if not job_url.startswith(os.environ["SPEECH_ENDPOINT"].rstrip("/")):
        raise ValueError("URL de trabajo fuera del recurso de Speech configurado")
    token = DefaultAzureCredential().get_token("https://cognitiveservices.azure.com/.default").token
    h = {"Authorization": f"Bearer {token}"}
    job = httpx.get(job_url, headers=h, timeout=30).json()
    if job["status"] in ("NotStarted", "Running"):
        return None
    if job["status"] != "Succeeded":
        raise RuntimeError(f"transcripción fallida: {job.get('properties', {}).get('error', job['status'])}")
    files = httpx.get(job["links"]["files"], headers=h, timeout=30).json()["values"]
    url = next(f["links"]["contentUrl"] for f in files if f["kind"] == "Transcription")
    return httpx.get(url, timeout=120).json()  # URL firmada por el servicio, de corta duración


def aws_status(job_name: str) -> str:
    import boto3

    return boto3.client("transcribe").get_transcription_job(TranscriptionJobName=job_name)["TranscriptionJob"]["TranscriptionJobStatus"]


def azure_read_sas(cred, url: str) -> str:
    """SAS de delegación de usuario de solo lectura (firmada con la identidad del agente, sin llaves), válida 6 horas."""
    from datetime import UTC, datetime, timedelta
    from urllib.parse import urlparse

    from azure.storage.blob import BlobSasPermissions, BlobServiceClient, generate_blob_sas

    u = urlparse(url)
    account = u.netloc.split(".")[0]
    container, _, blob = u.path.lstrip("/").partition("/")
    now = datetime.now(UTC)
    key = BlobServiceClient(f"https://{u.netloc}", credential=cred).get_user_delegation_key(now - timedelta(minutes=5), now + timedelta(hours=6))
    sas = generate_blob_sas(account, container, blob, user_delegation_key=key, expiry=now + timedelta(hours=6), permission=BlobSasPermissions(read=True))
    return f"{url}?{sas}"


def _gcp_project() -> str:
    if os.environ.get("GOOGLE_CLOUD_PROJECT"):
        return os.environ["GOOGLE_CLOUD_PROJECT"]
    import google.auth

    return google.auth.default()[1]
