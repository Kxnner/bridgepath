# Scale: case stores with larger catalogs

## Shipped 26 Nov snapshot

Measured on Linux with Relate 1.2.0 on 30 November 2026.

```sh
uv run python evaluation/scale/run.py --sizes 1,10
```

| Catalog | Nodes | Edges | First catalog copy | Reopen check | Plan, demo case | Case store | Peak RSS so far |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1x | 845 | 1,494 | 81 ms | 7 ms | 6.9 ms | 0.2 MiB | 50 MiB |
| 10x | 8,441 | 14,940 | 888 ms | 51 ms | 9.0 ms | 0.6 MiB | 183 MiB |

Copy and reopen times cover catalog synchronization after opening the store. Peak RSS is the high-water mark of the shared runner process, including synthetic catalog creation and earlier sizes.

## 100x limit test

In a separate run on 30 November, the first catalog copy at 100x (84,401 nodes and 149,400 edges) attempted a single write-ahead log (WAL) record of at least 66 MiB. Relate rejected it at the 64 MiB per-commit limit. The runner printed the storage error before timing a plan for that size.

```sh
uv run python evaluation/scale/run.py --sizes 100
```

## Historical optimization run

Measured on 24 November 2026 with Relate 1.2.0 on a home server (Ryzen 5650G CPU). The synthetic catalogs are disjoint copies of the real
one, so each goal keeps its real paths and fan-out while the store grows.

| Catalog | Nodes | Edges | First catalog copy | Reopen check | Plan, demo case | Case store on disk | Peak RSS so far |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1x | 367 | 544 | 40 ms | 4 ms | 5.8 ms | 0.1 MiB | 43 MiB |
| 10x | 3,661 | 5,440 | 353 ms | 19 ms | 6.5 ms | 0.2 MiB | 96 MiB |
| 100x | 36,601 | 54,400 | 4,048 ms | 232 ms | 10.4 ms | 1.6 MiB | 573 MiB |

What changed on 24.11.2026 because of this measurement:

- **Reopen fast path.** A case store remembers the catalog content hash; reopening with the same version skips the
  full comparison (1x: 39 → 4 ms).
- **Opportunities start from held documents.** This avoids a full service scan. For the fixed demo route in disjoint
  catalog copies, plan time at 100x fell from 57 ms to about 10 ms.
- **Search is not copied per case.** One read-only search store per catalog version and embedding model is shared by
  all cases ([retrieval](../retrieval/RESULTS.md)).

Limits observed on the 24 Nov catalog:

- The **first catalog copy** loads the whole catalog into the case store and holds it in Python while diffing. At 100x this
  takes about 4 s and roughly 0.5 GB peak memory: fine for one local user, too heavy for many parallel sessions on one
  server. Next step: copy only the topic packages a case needs (with their full evidence and issuer paths), or keep the
  catalog in one shared read-only store if Relate gains cross-store queries.
- The smaller 24 Nov catalog fit within the 64 MiB WAL limit at 100x.
