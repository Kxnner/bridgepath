"""Compare catalog retrieval for free-text user requests: full text, vectors and hybrid.

Every variant runs inside Relate on the real catalog: the BM25 full-text index the
agent uses today, a Relate vector index over local multilingual embeddings, and a
reciprocal-rank fusion of both. `--rewrite` adds the variant the agent actually uses:
the configured LLM first turns the request into German/English search words.

    uv run --group probes python evaluation/retrieval/run.py [--rewrite] [--models a,b]
"""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from time import perf_counter

import yaml
from fastembed import TextEmbedding

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from bridgepath.config import Config  # noqa: E402
from bridgepath import search as semantic  # noqa: E402
from bridgepath.store import open_case_store, update_catalog  # noqa: E402

HERE = Path(__file__).resolve().parent
LABELS = {"goal": "Goal", "document": "DocumentType", "service": "Service"}
MODELS = {
    "minilm": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    "potion": "minishlab/potion-multilingual-128M",
    "gemma": "google/embeddinggemma-300m",
    "qwen3": "Qwen/Qwen3-Embedding-0.6B-Q",
}
NODES = """
MATCH (n:CatalogItem) WHERE n:Goal OR n:DocumentType OR n:Service
RETURN n.id AS id, [l IN labels(n) WHERE l <> 'CatalogItem'][0] AS label,
       coalesce(n.name, '') + ' | ' + coalesce(n.nameEn, '') + ' | '
       + reduce(s = '', a IN coalesce(n.aliases, []) | s + a + ', ') + ' | '
       + coalesce(n.description, '') AS text
"""
REWRITE = ("Turn this request into a short search for an official Berlin help catalog: "
           "4-8 German and English keywords, nouns preferred, compound words also split. "
           "Answer with the keywords only.\nRequest: ")
K = 5
FULLTEXT = """
CREATE FULLTEXT INDEX catalog_text IF NOT EXISTS FOR (n:CatalogItem)
ON EACH [n.id, n.name, n.nameEn, n.aliases, n.question, n.questionEn, n.description]
"""


def bm25(conn, query: str, label: str) -> list[str]:
    words = " ".join(query.replace("-", " ").split())
    rows = conn.execute("""
        MATCH (n:CatalogItem) SEARCH n IN (FULLTEXT INDEX catalog_text FOR $q LIMIT 40) SCORE AS s
        WITH n, s WHERE $label IN labels(n) RETURN n.id AS id ORDER BY s DESC LIMIT $k
    """, {"q": words, "label": label, "k": K}).fetchall() if words else []
    return [row["id"] for row in rows]


def vector_search(conn, name: str, dims: int, vector: list[float], label: str) -> list[str]:
    rows = conn.execute(f"""
        MATCH (n:CatalogItem)
        SEARCH n IN (VECTOR INDEX {name} FOR vector($v, {dims}, FLOAT32) LIMIT 40) SCORE AS s
        WITH n, s WHERE $label IN labels(n) RETURN n.id AS id ORDER BY s DESC LIMIT {K}
    """, {"v": vector, "label": label}).fetchall()
    return [row["id"] for row in rows]


def fuse(*rankings: list[str]) -> list[str]:
    score = defaultdict(float)
    for ranking in rankings:
        for rank, item in enumerate(ranking):
            score[item] += 1 / (60 + rank)
    return sorted(score, key=score.get, reverse=True)[:K]


def rewrite_all(queries: list[dict]) -> dict[str, str]:
    from bridgepath.llm import get_chat_model
    cache = HERE / "out" / "rewrites.json"
    done = json.loads(cache.read_text()) if cache.exists() else {}
    model = get_chat_model(Config.load())
    for item in queries:
        if item["text"] not in done:
            done[item["text"]] = model.invoke(REWRITE + item["text"]).text.strip()
            cache.parent.mkdir(exist_ok=True)
            cache.write_text(json.dumps(done, ensure_ascii=False, indent=1))
    return done


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rewrite", action="store_true")
    parser.add_argument("--models", default=",".join(MODELS))
    parser.add_argument("--app", action="store_true",
                        help="also measure the app's search with the embedding model from .env")
    args = parser.parse_args()
    queries = yaml.safe_load((HERE / "queries.yaml").read_text(encoding="utf-8"))
    conn = open_case_store(None)
    update_catalog(ROOT / "catalog" / "katalog.rl", conn)
    conn.execute(FULLTEXT).consume()
    nodes = [dict(row) for row in conn.execute(NODES).fetchall()]
    rewrites = rewrite_all(queries) if args.rewrite else {}

    results: dict[str, list[dict]] = {}
    rank = {"bm25": lambda q: bm25(conn, q["text"], LABELS[q["kind"]])}
    if rewrites:
        rank["bm25+llm"] = lambda q: bm25(conn, rewrites[q["text"]], LABELS[q["kind"]])
    if args.app:
        config = Config.load()
        index = semantic.open_index(semantic.ensure_index(config))
        searcher = semantic.Searcher(config)
        vectors = {q["text"]: searcher.vector(q["text"]) for q in queries}
        rank[f"app:{config.embeddings}"] = lambda q: [r["id"] for r in semantic.search(
            index, vectors[q["text"]], q["text"], LABELS[q["kind"]], K)]
    timing = {}
    for key in filter(None, args.models.split(",")):
        model = TextEmbedding(MODELS[key])
        started = perf_counter()
        vectors = list(model.passage_embed([n["text"] for n in nodes]))
        dims = len(vectors[0])
        index = f"catalog_vec_{key}"
        conn.execute(f"""UNWIND $rows AS row MATCH (n:CatalogItem {{id: row.id}})
            SET n.vec_{key} = vector(row.v, {dims}, FLOAT32)""",
                     {"rows": [{"id": n["id"], "v": v.tolist()} for n, v in zip(nodes, vectors)]}).consume()
        conn.execute(f"""CREATE VECTOR INDEX {index} FOR (n:CatalogItem) ON (n.vec_{key})
            OPTIONS {{indexConfig: {{`vector.dimensions`: {dims},
            `vector.similarity_function`: 'cosine'}}}}""").consume()
        query_vectors = {q["text"]: v.tolist() for q, v in
                         zip(queries, model.query_embed([q["text"] for q in queries]))}
        timing[key] = (perf_counter() - started) / (len(nodes) + len(queries)) * 1000

        def vec(q, key=key, index=index, dims=dims, qv=query_vectors):
            return vector_search(conn, index, dims, qv[q["text"]], LABELS[q["kind"]])
        rank[f"vector:{key}"] = vec
        rank[f"hybrid:{key}"] = lambda q, vec=vec: fuse(rank["bm25"](q), vec(q))
        if rewrites:
            rank[f"hybrid+llm:{key}"] = lambda q, vec=vec: fuse(rank["bm25+llm"](q), vec(q))

    for name, method in rank.items():
        results[name] = [{**q, "ranking": method(q)} for q in queries]
    print(f"{len(queries)} requests, {len(nodes)} searchable catalog nodes, top-{K}\n")
    print("| Method | Hit@1 | Hit@5 | German Hit@5 | Other languages Hit@5 |")
    print("| --- | ---: | ---: | ---: | ---: |")
    for name, rows in results.items():
        def share(items, n):
            return sum(r["id"] in r["ranking"][:n] for r in items) / max(len(items), 1)
        german = [r for r in rows if r["lang"] == "de"]
        other = [r for r in rows if r["lang"] != "de"]
        print(f"| {name} | {share(rows, 1):.0%} | {share(rows, K):.0%} "
              f"| {share(german, K):.0%} | {share(other, K):.0%} |")
    print("\nEmbedding time per text (CPU):", {k: f"{v:.1f} ms" for k, v in timing.items()})
    out = HERE / "out" / "results.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(results, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
