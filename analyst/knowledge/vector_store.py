from dataclasses import dataclass
from pathlib import Path

import chromadb
from chromadb.config import Settings as ChromaSettings

from ..llm import LLMClient
from .chunker import chunk_markdown


@dataclass
class RetrievedChunk:
    text: str
    source: str
    doc_title: str
    section: str
    distance: float

    @property
    def citation(self) -> str:
        return f"{self.source} — {self.section}"


class KnowledgeBase:
    def __init__(self, llm: LLMClient, persist_dir: Path, collection: str) -> None:
        self._llm = llm
        self._client = chromadb.PersistentClient(
            path=str(persist_dir),
            settings=ChromaSettings(anonymized_telemetry=False, allow_reset=True),
        )
        self._name = collection
        self._collection = self._client.get_or_create_collection(
            name=collection, metadata={"hnsw:space": "cosine"}
        )

    @property
    def is_empty(self) -> bool:
        return self._collection.count() == 0

    def ingest_directory(self, knowledge_dir: Path) -> int:
        md_files = sorted(Path(knowledge_dir).glob("*.md"))
        if not md_files:
            raise FileNotFoundError(f"No markdown in {knowledge_dir}")

        self._client.delete_collection(self._name)
        self._collection = self._client.get_or_create_collection(
            name=self._name, metadata={"hnsw:space": "cosine"}
        )

        chunks = []
        for path in md_files:
            chunks.extend(chunk_markdown(path.read_text(encoding="utf-8"), path.name))

        vectors = self._llm.embed(c.text for c in chunks)
        self._collection.add(
            ids=[c.chunk_id for c in chunks],
            documents=[c.text for c in chunks],
            embeddings=vectors,
            metadatas=[
                {"source": c.source, "doc_title": c.doc_title, "section": c.section}
                for c in chunks
            ],
        )
        return len(chunks)

    def search(self, query: str, k: int = 4) -> list[RetrievedChunk]:
        if self.is_empty:
            return []

        vec = self._llm.embed([query])[0]
        result = self._collection.query(
            query_embeddings=[vec],
            n_results=min(k, self._collection.count()),
        )

        hits = []
        docs = result.get("documents", [[]])[0]
        metas = result.get("metadatas", [[]])[0]
        dists = result.get("distances", [[]])[0]
        for doc, meta, dist in zip(docs, metas, dists):
            hits.append(
                RetrievedChunk(
                    text=doc,
                    source=meta.get("source", "unknown"),
                    doc_title=meta.get("doc_title", ""),
                    section=meta.get("section", ""),
                    distance=dist,
                )
            )
        return hits
