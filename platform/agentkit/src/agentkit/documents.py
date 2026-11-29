"""Extracción de texto por página con adaptadores por nube.

- LocalPdfExtractor: PDFs con texto (pypdf). Rápido y sin costo; no sirve para escaneados.
- TextractExtractor (AWS): OCR de PDFs escaneados con Amazon Textract (asíncrono vía S3).
- DocumentAIExtractor (GCP): procesador OCR o Layout Parser de Document AI.
- DocumentIntelligenceExtractor (Azure): modelo prebuilt-layout de Azure Document Intelligence
  (también disponible en Content Understanding).

Todas devuelven Document(doc_id, pages={n: texto}) para alimentar citas y búsqueda.
Para extracción con esquema de tipos de documento específicos, los casos usan además
Bedrock Data Automation, Document AI Custom Extractor o Content Understanding.
"""

from __future__ import annotations

import io
import time
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Document:
    doc_id: str
    pages: dict[int, str] = field(default_factory=dict)
    metadata: dict = field(default_factory=dict)

    @property
    def text(self) -> str:
        return "\n\n".join(f"[p.{n}]\n{t}" for n, t in sorted(self.pages.items()))


def corpus_of(docs: list[Document]) -> dict[str, dict[int, str]]:
    return {d.doc_id: d.pages for d in docs}


class LocalPdfExtractor:
    def extract(self, data: bytes, doc_id: str) -> Document:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        pages = {i + 1: (p.extract_text() or "").strip() for i, p in enumerate(reader.pages)}
        return Document(doc_id, pages, {"extractor": "pypdf", "page_count": len(pages)})


class TextExtractor:
    """Para .txt y .md: una 'página' por bloque separado por saltos de página o cada 3.000 caracteres."""

    def extract(self, data: bytes, doc_id: str) -> Document:
        text = data.decode("utf-8", errors="replace")
        parts = text.split("\f") if "\f" in text else [text[i : i + 3000] for i in range(0, len(text), 3000)] or [""]
        return Document(doc_id, {i + 1: p.strip() for i, p in enumerate(parts)}, {"extractor": "text"})


class TextractExtractor:
    def __init__(self, bucket: str, region: str | None = None, poll_seconds: float = 3.0):
        import boto3

        self.bucket = bucket
        self.textract = boto3.client("textract", region_name=region)
        self.poll = poll_seconds

    def extract_s3(self, key: str, doc_id: str) -> Document:
        job = self.textract.start_document_text_detection(DocumentLocation={"S3Object": {"Bucket": self.bucket, "Name": key}})
        job_id = job["JobId"]
        while True:
            res = self.textract.get_document_text_detection(JobId=job_id)
            if res["JobStatus"] in ("SUCCEEDED", "FAILED", "PARTIAL_SUCCESS"):
                break
            time.sleep(self.poll)
        if res["JobStatus"] == "FAILED":
            raise RuntimeError(f"Textract falló para {key}: {res.get('StatusMessage')}")
        pages: dict[int, list[str]] = {}
        token = None
        while True:
            kwargs = {"JobId": job_id, **({"NextToken": token} if token else {})}
            res = self.textract.get_document_text_detection(**kwargs)
            for b in res["Blocks"]:
                if b["BlockType"] == "LINE":
                    pages.setdefault(b.get("Page", 1), []).append(b["Text"])
            token = res.get("NextToken")
            if not token:
                break
        return Document(doc_id, {p: "\n".join(lines) for p, lines in pages.items()}, {"extractor": "textract"})


class DocumentAIExtractor:
    def __init__(self, project: str, location: str, processor_id: str):
        from google.cloud import documentai

        self.dai = documentai
        self.client = documentai.DocumentProcessorServiceClient(
            client_options={"api_endpoint": f"{location}-documentai.googleapis.com"}
        )
        self.name = self.client.processor_path(project, location, processor_id)

    def extract(self, data: bytes, doc_id: str, mime_type: str = "application/pdf") -> Document:
        result = self.client.process_document(
            request=self.dai.ProcessRequest(name=self.name, raw_document=self.dai.RawDocument(content=data, mime_type=mime_type))
        )
        doc = result.document
        pages = {}
        for i, page in enumerate(doc.pages):
            segments = page.layout.text_anchor.text_segments
            pages[i + 1] = "".join(doc.text[int(s.start_index) : int(s.end_index)] for s in segments)
        return Document(doc_id, pages, {"extractor": "documentai"})


class DocumentIntelligenceExtractor:
    def __init__(self, endpoint: str):
        from azure.ai.documentintelligence import DocumentIntelligenceClient
        from azure.identity import DefaultAzureCredential

        self.client = DocumentIntelligenceClient(endpoint=endpoint, credential=DefaultAzureCredential())

    def extract(self, data: bytes, doc_id: str) -> Document:
        poller = self.client.begin_analyze_document("prebuilt-layout", body=data, content_type="application/octet-stream")
        result = poller.result()
        pages = {}
        for page in result.pages:
            pages[page.page_number] = "\n".join(line.content for line in (page.lines or []))
        return Document(doc_id, pages, {"extractor": "document-intelligence"})


def extract_local(path: str | Path) -> Document:
    """Extrae un archivo local según su extensión (desarrollo y pruebas)."""
    p = Path(path)
    data = p.read_bytes()
    if p.suffix.lower() == ".pdf":
        return LocalPdfExtractor().extract(data, p.stem)
    return TextExtractor().extract(data, p.stem)


def is_scanned(doc: Document, min_chars_per_page: int = 50) -> bool:
    return sum(len(t) for t in doc.pages.values()) < min_chars_per_page * max(1, len(doc.pages))


def ocr(key: str, data: bytes, doc_id: str) -> Document | None:
    """OCR administrado según AGENT_OCR (o DD_OCR): textract | documentai | docintel. Vacío: sin OCR.

    textract lee el objeto desde el bucket (AGENT_BUCKET); documentai usa DOCAI_LOCATION y DOCAI_PROCESSOR_ID;
    docintel usa DOCINTEL_ENDPOINT. Las tres usan la identidad del runtime.
    """
    import os

    from .config import get_settings

    engine = os.getenv("AGENT_OCR") or os.getenv("DD_OCR", "")
    s = get_settings()
    if engine == "textract":
        return TextractExtractor(s.bucket, s.aws_region).extract_s3(key, doc_id)
    if engine == "documentai":
        return DocumentAIExtractor(s.gcp_project, os.getenv("DOCAI_LOCATION", "us"), os.environ["DOCAI_PROCESSOR_ID"]).extract(data, doc_id)
    if engine == "docintel":
        return DocumentIntelligenceExtractor(os.environ["DOCINTEL_ENDPOINT"]).extract(data, doc_id)
    return None


def load_any(key: str, data: bytes) -> Document:
    """PDF (con OCR si está escaneado y hay motor configurado), TXT o MD. doc_id = nombre del archivo sin extensión."""
    from pathlib import PurePosixPath

    p = PurePosixPath(key)
    if p.suffix.lower() == ".pdf":
        doc = LocalPdfExtractor().extract(data, p.stem)
        if is_scanned(doc):
            doc = ocr(key, data, p.stem) or doc
        return doc
    return TextExtractor().extract(data, p.stem)
