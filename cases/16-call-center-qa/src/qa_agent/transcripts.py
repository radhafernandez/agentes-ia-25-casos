"""Transcripción por lotes y normalización a un formato común (Transcript).

Grabaciones estéreo: canal 0 = agente, canal 1 = cliente (configurable con QA_AGENT_CHANNEL).
  aws    Amazon Transcribe Call Analytics (ChannelDefinitions AGENT/CUSTOMER, redacción de PII en la salida)
  gcp    Speech-to-Text v2 BatchRecognize con Chirp, reconocimiento por canal
  azure  Azure AI Speech batch transcription (REST v3.2), canales 0 y 1
Los metadatos de la interacción (agente, equipo, canal) vienen del CCaaS en un .json junto al audio.
"""

from __future__ import annotations

import os
import re

from .schemas import Segment, Transcript


def _speaker(channel: int | str) -> str:
    agent = int(os.environ.get("QA_AGENT_CHANNEL", "0"))
    return "agente" if int(channel) == agent else "cliente"


def _secs(v) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    m = re.match(r"^([\d.]+)s$", str(v or "0s"))
    return float(m.group(1)) if m else 0.0


def _finish(meta: dict, segs: list[dict]) -> Transcript:
    segs = sorted(segs, key=lambda s: (s["start_s"], s["speaker"]))
    out = [Segment(idx=i, **s) for i, s in enumerate(segs) if s["text"].strip()]
    out = [s.model_copy(update={"idx": i}) for i, s in enumerate(out)]
    return Transcript(interaction_id=meta["interaction_id"], channel=meta.get("channel", "voz"), agent_id=meta["agent_id"],
                      team=meta.get("team", ""), started_at=meta.get("started_at", ""),
                      duration_s=max((s.end_s for s in out), default=0.0), language=meta.get("language", "es"), segments=out)


def from_aws_call_analytics(raw: dict, meta: dict) -> Transcript:
    role = {"AGENT": "agente", "CUSTOMER": "cliente"}
    segs = []
    for t in raw.get("Transcript", []):
        conf = [i.get("Confidence", 1.0) for i in t.get("Items", []) if i.get("Type", "pronunciation") == "pronunciation"]
        segs.append({"speaker": role.get(t["ParticipantRole"], "cliente"), "start_s": t["BeginOffsetMillis"] / 1000,
                     "end_s": t["EndOffsetMillis"] / 1000, "text": t["Content"], "confidence": round(sum(conf) / len(conf), 3) if conf else 1.0})
    return _finish(meta, segs)


def from_gcp_batch(raw: dict, meta: dict) -> Transcript:
    segs, prev_end = [], {}
    for r in raw.get("results", []):
        alt = (r.get("alternatives") or [{}])[0]
        if not alt.get("transcript"):
            continue
        ch = r.get("channelTag", 1) - 1  # channelTag empieza en 1
        words = alt.get("words") or []
        end = _secs(r.get("resultEndOffset"))
        start = _secs(words[0].get("startOffset")) if words else prev_end.get(ch, 0.0)
        prev_end[ch] = end
        segs.append({"speaker": _speaker(ch), "start_s": start, "end_s": end, "text": alt["transcript"].strip(),
                     "confidence": float(alt.get("confidence", 1.0))})
    return _finish(meta, segs)


def from_azure_batch(raw: dict, meta: dict) -> Transcript:
    segs = []
    for p in raw.get("recognizedPhrases", []):
        best = (p.get("nBest") or [{}])[0]
        start = p.get("offsetInTicks", 0) / 1e7
        segs.append({"speaker": _speaker(p.get("channel", 0)), "start_s": start, "end_s": start + p.get("durationInTicks", 0) / 1e7,
                     "text": best.get("display", ""), "confidence": float(best.get("confidence", 1.0))})
    return _finish(meta, segs)


def from_chat(raw: dict) -> Transcript:
    """Chat o WhatsApp exportado del CCaaS: mensajes con rol (agent|customer) y segundos desde el inicio."""
    segs = [{"speaker": "agente" if m["role"] in ("agent", "agente") else "cliente", "start_s": float(m.get("t", 0)),
             "end_s": float(m.get("t", 0)), "text": m["text"]} for m in raw["messages"]]
    return _finish(raw, segs)


NORMALIZERS = {"aws": from_aws_call_analytics, "gcp": from_gcp_batch, "azure": from_azure_batch}


# ------------------------------------------------------------------ inicio de trabajos (requieren credenciales de nube)
def start_job(provider: str, audio_uri: str, job_name: str, output_uri: str) -> str:
    lang = os.environ.get("QA_LANGUAGE", "es-US")
    if provider == "aws":
        import boto3

        kw = {"OutputEncryptionKMSKeyId": os.environ["TRANSCRIBE_KMS_KEY_ID"]} if os.environ.get("TRANSCRIBE_KMS_KEY_ID") else {}
        boto3.client("transcribe").start_call_analytics_job(
            CallAnalyticsJobName=job_name, Media={"MediaFileUri": audio_uri}, OutputLocation=output_uri,
            DataAccessRoleArn=os.environ["TRANSCRIBE_ROLE_ARN"],
            ChannelDefinitions=[{"ChannelId": 0, "ParticipantRole": "AGENT"}, {"ChannelId": 1, "ParticipantRole": "CUSTOMER"}],
            Settings={"LanguageOptions": [lang], "ContentRedaction": {"RedactionType": "PII", "RedactionOutput": "redacted"}}, **kw,
        )
        return job_name
    if provider == "gcp":
        from google.cloud.speech_v2 import SpeechClient
        from google.cloud.speech_v2.types import cloud_speech as cs

        loc = os.environ.get("SPEECH_LOCATION", "us")
        client = SpeechClient(client_options={"api_endpoint": f"{loc}-speech.googleapis.com"})
        cfg = cs.RecognitionConfig(auto_decoding_config=cs.AutoDetectDecodingConfig(), language_codes=[lang],
                                   model=os.environ.get("SPEECH_MODEL", "chirp_3"),
                                   features=cs.RecognitionFeatures(multi_channel_mode=cs.RecognitionFeatures.MultiChannelMode.SEPARATE_RECOGNITION_PER_CHANNEL,
                                                                   enable_word_time_offsets=True, enable_automatic_punctuation=True))
        op = client.batch_recognize(request=cs.BatchRecognizeRequest(
            recognizer=f"projects/{_gcp_project()}/locations/{loc}/recognizers/_", config=cfg,
            files=[cs.BatchRecognizeFileMetadata(uri=audio_uri)],
            recognition_output_config=cs.RecognitionOutputConfig(gcs_output_config=cs.GcsOutputConfig(uri=output_uri))))
        return op.operation.name
    if provider == "azure":
        import httpx
        from azure.identity import DefaultAzureCredential

        cred = DefaultAzureCredential()
        audio_uri, output_uri = _azure_sas(cred, audio_uri, write=False), _azure_sas(cred, output_uri, write=True)
        token = cred.get_token("https://cognitiveservices.azure.com/.default").token
        r = httpx.post(f"{os.environ['SPEECH_ENDPOINT'].rstrip('/')}/speechtotext/transcriptions:submit?api-version=2024-11-15",
                       headers={"Authorization": f"Bearer {token}"}, timeout=30,
                       json={"displayName": job_name, "locale": lang, "contentUrls": [audio_uri],
                             "properties": {"channels": [0, 1], "wordLevelTimestampsEnabled": True, "punctuationMode": "DictatedAndAutomatic",
                                            "destinationContainerUrl": output_uri}})
        r.raise_for_status()
        return r.json()["self"]
    raise ValueError(f"proveedor no soportado: {provider}")


def _azure_sas(cred, url: str, write: bool) -> str:
    """SAS de delegación de usuario (firmada con la identidad del agente, sin llaves de cuenta), válida 6 horas."""
    from datetime import UTC, datetime, timedelta
    from urllib.parse import urlparse

    from azure.storage.blob import BlobSasPermissions, BlobServiceClient, ContainerSasPermissions, generate_blob_sas, generate_container_sas

    if "?" in url:
        return url
    u = urlparse(url)
    account = u.netloc.split(".")[0]
    container, _, blob = u.path.lstrip("/").partition("/")
    now = datetime.now(UTC)
    key = BlobServiceClient(f"https://{u.netloc}", credential=cred).get_user_delegation_key(now - timedelta(minutes=5), now + timedelta(hours=6))
    if write or not blob:
        sas = generate_container_sas(account, container, user_delegation_key=key, expiry=now + timedelta(hours=6),
                                     permission=ContainerSasPermissions(write=True, create=True, list=True, read=True))
    else:
        sas = generate_blob_sas(account, container, blob, user_delegation_key=key, expiry=now + timedelta(hours=6), permission=BlobSasPermissions(read=True))
    return f"{url}?{sas}"


def _gcp_project() -> str:
    if os.environ.get("GOOGLE_CLOUD_PROJECT"):
        return os.environ["GOOGLE_CLOUD_PROJECT"]
    import google.auth

    return google.auth.default()[1]
