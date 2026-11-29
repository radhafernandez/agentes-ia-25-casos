"""Búsqueda sobre el corpus con interfaz común.

- BM25Index: índice léxico en memoria, sin dependencias. Sirve en desarrollo, pruebas y
  corpus pequeños (un data room de un deal). Siempre devuelve doc_id y página para citar.
- BedrockKnowledgeBaseSearch (AWS): Retrieve de Bedrock Knowledge Bases.
- VertexSearch (GCP): Vertex AI Search (Discovery Engine).
- AzureAISearch (Azure): Azure AI Search con consulta híbrida.

En producción, los filtros de seguridad (deal, usuario, rol) se aplican en el índice
gestionado; nunca se filtran resultados después de recuperarlos.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from .documents import Document

_TOKEN = re.compile(r"[\wáéíóúñü]+", re.I)
_STOP = set(["de", "la", "el", "los", "las", "y", "o", "en", "a", "que", "por", "para", "con", "del", "un", "una", "se", "su", "al", "es", "lo", "como", "más", "the", "of", "and", "to", "in", "for", "on", "is", "are"])


def tokenize(text: str) -> list[str]:
    return [t for t in (w.lower() for w in _TOKEN.findall(text)) if t not in _STOP and len(t) > 1]


@dataclass
class Hit:
    doc_id: str
    page: int
    text: str
    score: float


class BM25Index:
    def __init__(self, docs: list[Document], k1: float = 1.5, b: float = 0.75):
        self.units = [(d.doc_id, n, t) for d in docs for n, t in d.pages.items() if t.strip()]
        self.tokens = [tokenize(t) for _, _, t in self.units]
        self.k1, self.b = k1, b
        self.avgdl = sum(map(len, self.tokens)) / max(len(self.tokens), 1)
        df = Counter(w for toks in self.tokens for w in set(toks))
        n = len(self.tokens)
        self.idf = {w: math.log(1 + (n - f + 0.5) / (f + 0.5)) for w, f in df.items()}
        self.tf = [Counter(t) for t in self.tokens]

    def search(self, query: str, k: int = 5) -> list[Hit]:
        q = tokenize(query)
        scores = []
        for i, tf in enumerate(self.tf):
            dl = len(self.tokens[i])
            s = 0.0
            for w in q:
                if w in tf:
                    s += self.idf[w] * tf[w] * (self.k1 + 1) / (tf[w] + self.k1 * (1 - self.b + self.b * dl / (self.avgdl or 1)))
            if s > 0:
                scores.append((s, i))
        scores.sort(reverse=True)
        return [Hit(self.units[i][0], self.units[i][1], self.units[i][2], s) for s, i in scores[:k]]


class BedrockKnowledgeBaseSearch:
    def __init__(self, knowledge_base_id: str, region: str | None = None):
        import boto3

        self.kb_id = knowledge_base_id
        self.client = boto3.client("bedrock-agent-runtime", region_name=region)

    def search(self, query: str, k: int = 5, filter: dict | None = None) -> list[Hit]:
        cfg = {"vectorSearchConfiguration": {"numberOfResults": k, "overrideSearchType": "HYBRID"}}
        if filter:
            cfg["vectorSearchConfiguration"]["filter"] = filter
        res = self.client.retrieve(knowledgeBaseId=self.kb_id, retrievalQuery={"text": query}, retrievalConfiguration=cfg)
        hits = []
        for r in res["retrievalResults"]:
            meta = r.get("metadata", {})
            hits.append(
                Hit(
                    doc_id=str(meta.get("doc_id") or r.get("location", {}).get("s3Location", {}).get("uri", "")),
                    page=int(float(meta.get("x-amz-bedrock-kb-document-page-number", 1))),
                    text=r["content"]["text"],
                    score=float(r.get("score", 0)),
                )
            )
        return hits


class VertexSearch:
    def __init__(self, project: str, location: str, engine_id: str):
        from google.cloud import discoveryengine_v1 as de

        self.de = de
        self.client = de.SearchServiceClient()
        self.serving_config = (
            f"projects/{project}/locations/{location}/collections/default_collection/engines/{engine_id}/servingConfigs/default_config"
        )

    def search(self, query: str, k: int = 5, filter: str | None = None) -> list[Hit]:
        req = self.de.SearchRequest(
            serving_config=self.serving_config,
            query=query,
            page_size=k,
            filter=filter or "",
            content_search_spec=self.de.SearchRequest.ContentSearchSpec(
                extractive_content_spec=self.de.SearchRequest.ContentSearchSpec.ExtractiveContentSpec(max_extractive_segment_count=1)
            ),
        )
        hits = []
        for r in self.client.search(req).results:
            data = r.document.derived_struct_data
            segs = data.get("extractive_segments", []) if data else []
            text = segs[0].get("content", "") if segs else ""
            page = int(segs[0].get("pageNumber", 1)) if segs else 1
            hits.append(Hit(r.document.id, page, text, 0.0))
        return hits


class AzureAISearch:
    def __init__(self, endpoint: str, index_name: str):
        from azure.identity import DefaultAzureCredential
        from azure.search.documents import SearchClient

        self.client = SearchClient(endpoint, index_name, DefaultAzureCredential())

    def search(self, query: str, k: int = 5, filter: str | None = None) -> list[Hit]:
        results = self.client.search(search_text=query, top=k, filter=filter, query_type="semantic", semantic_configuration_name="default")
        return [Hit(r["doc_id"], int(r.get("page", 1)), r["content"], float(r["@search.score"])) for r in results]
