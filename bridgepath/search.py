"""Semantic catalog search in a shared, read-only Relate store.

One search store exists per catalog version and embedding model. It is built once
(in batches, then moved into place atomically) and only read afterwards, so case
stores stay small and many cases share one index. The embedding model is chosen
in .env like the chat model and can be local (Ollama) or a cloud provider.
"""

import re
from hashlib import sha256
from pathlib import Path
from shutil import rmtree
from uuid import uuid4

import relate
from langchain.embeddings import init_embeddings
from langchain_core.embeddings import Embeddings

from bridgepath.config import Config
from bridgepath.llm import ollama_url

LABELS = ("Goal", "DocumentType", "Service", "Condition")
FORMAT = 3  # bump when the search store layout changes
BATCH = 256
NODES = """
MATCH (n:CatalogItem) WHERE any(label IN labels(n) WHERE label IN $labels)
RETURN n.id AS id, [label IN labels(n) WHERE label IN $labels][0] AS label,
       coalesce(n.name, n.question) AS name, coalesce(n.nameEn, n.questionEn) AS nameEn,
       coalesce(n.aliases, []) AS aliases, coalesce(n.description, '') AS description,
       left(coalesce(n.summary, n.description, ''), 160) AS about
ORDER BY id
"""


def get_embeddings(config: Config) -> Embeddings:
    options = {}
    if config.embeddings.startswith("ollama:"):
        options["base_url"] = ollama_url()
        options["client_kwargs"] = {"trust_env": False, "timeout": config.model_timeout}
    return init_embeddings(config.embeddings, **options)


def _prefix(config: Config, kind: str) -> str:
    return config.env.get(f"BRIDGEPATH_EMBEDDINGS_{kind}_PREFIX") or ""


def index_path(config: Config) -> Path:
    """One store per catalog file, embedding model, input prefixes and store format."""
    key = "\0".join([str(FORMAT), config.embeddings, _prefix(config, "QUERY"),
                     _prefix(config, "DOCUMENT")]).encode()
    digest = sha256(config.catalog.read_bytes() + key).hexdigest()[:16]
    model = re.sub(r"[^A-Za-z0-9]+", "-", config.embeddings).strip("-")
    return config.search_dir / f"{model}-{digest}"


def ensure_index(config: Config) -> Path:
    """Return the search store for this catalog and model, building it if missing."""
    path = index_path(config)
    if (path / "manifest.json").is_file():
        return path
    with relate.connect(str(config.catalog), read_only=True) as catalog:
        items = [dict(row) for row in catalog.execute(NODES, {"labels": list(LABELS)}).fetchall()]
    texts = [_prefix(config, "DOCUMENT") + " | ".join(filter(None, [
        item["name"], item["nameEn"], ", ".join(item["aliases"]), item["description"]]))
        for item in items]
    embedder = get_embeddings(config)
    vectors = [v for start in range(0, len(texts), BATCH)
               for v in embedder.embed_documents(texts[start:start + BATCH])]
    dims = len(vectors[0])
    building = path.with_name(f"{path.name}.building-{uuid4().hex}")
    building.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        with relate.connect(str(building)) as store:
            for start in range(0, len(items), BATCH):
                store.execute(f"""
                    UNWIND $rows AS row CREATE (n:SearchItem {{
                        id: row.id, label: row.label, name: row.name, nameEn: row.nameEn,
                        about: row.about, text: row.text,
                        vec: vector(row.vec, {dims}, FLOAT32)}})
                """, {"rows": [{**item, "text": text, "vec": vector} for item, text, vector in zip(
                    items[start:start + BATCH], texts[start:start + BATCH],
                    vectors[start:start + BATCH])]}).consume()
            store.execute(f"""
                CREATE VECTOR INDEX search_vec FOR (n:SearchItem) ON (n.vec) WITH [n.label]
                OPTIONS {{indexConfig: {{`vector.dimensions`: {dims},
                         `vector.similarity_function`: 'cosine'}}}}
            """).consume()
            store.execute("CREATE FULLTEXT INDEX search_text FOR (n:SearchItem) ON EACH [n.text]").consume()
        if (path / "manifest.json").is_file():
            rmtree(building)
        else:
            building.rename(path)
    except BaseException:
        rmtree(building, ignore_errors=True)
        raise
    return path


def open_index(path: Path) -> relate.Connection:
    """Open on the thread that will use and close the connection."""
    return relate.connect(str(path), read_only=True)


class Searcher:
    """Embeds a request and ranks catalog items of one label in the search store."""

    def __init__(self, config: Config) -> None:
        self.embedder = get_embeddings(config)
        self.prefix = _prefix(config, "QUERY")

    def vector(self, query: str) -> list[float]:
        return self.embedder.embed_query(self.prefix + query)

    async def avector(self, query: str) -> list[float]:
        return await self.embedder.aembed_query(self.prefix + query)


def search(conn: relate.Connection, vector: list[float] | None, query: str, label: str,
           limit: int) -> list[dict]:
    """Combine semantic and text hits, or search text alone if no vector is available."""
    found = []
    if vector is not None:
        found = [dict(row) for row in conn.execute(f"""
            MATCH (n:SearchItem)
            SEARCH n IN (VECTOR INDEX search_vec FOR vector($vec, {len(vector)}, FLOAT32)
                         WHERE n.label = $label LIMIT {int(limit)}) SCORE AS score
            RETURN n.id AS id, n.name AS name, n.nameEn AS nameEn, n.about AS about
            ORDER BY score DESC
        """, {"vec": vector, "label": label}).fetchall()]
    words = " ".join(re.split(r"[-_\s]+", query.strip()))
    if words:
        seen = {item["id"] for item in found}
        rows = conn.execute("""
            MATCH (n:SearchItem)
            SEARCH n IN (FULLTEXT INDEX search_text FOR $words LIMIT 20) SCORE AS score
            WITH n, score WHERE n.label = $label
            RETURN n.id AS id, n.name AS name, n.nameEn AS nameEn, n.about AS about
            ORDER BY score DESC LIMIT $limit
        """, {"words": words, "label": label, "limit": limit if vector is None else 2})
        found.extend(dict(row) for row in rows.fetchall() if row["id"] not in seen)
    return found
