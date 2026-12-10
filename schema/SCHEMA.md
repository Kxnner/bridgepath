# Graph schema v0.1

As of 21 November 2026. CPSV-AP 3.2.0 informs the service and authority model. CCCEV 2.2.0 informs the requirements and evidence model. The competency questions test how these parts work together. [Competency questions](COMPETENCY_QUESTIONS.md)

Machine-readable files are `ontology.yaml` (Neo4j Ontology Graph Specification 1.1.0) and `constraints.cypher`.

## 1. Design

Service dependencies follow from the documents they require and issue. CCCEV-style evidence lists express AND and OR. The graph query derives the order of steps from those documents.

In Relate, the repeated pattern `((s:Service)-[:HAS_REQUIREMENT]->(:Requirement)-[:ACCEPTS]->(:EvidenceTypeList)-[:INCLUDES]->(:DocumentType)<-[:ISSUES]-(n:Service)){1,4}` returns the chain child supplement (Kinderzuschlag) → child benefit (Kindergeld) → tax identification number (Steueridentifikationsnummer, IdNr) → residence registration (Wohnsitzanmeldung).

Held documents determine the route. Exclusion and priority edges carry sourced guidance. The agent stores answers to conditions as typed values.

## 2. Public catalog from Neo4j

The catalog ships as `katalog.rl`. Every catalog node also has the label **`CatalogItem`** and a unique English kebab-case **`id`**, such as `child-benefit`.

| Label | Meaning | Key properties |
|---|---|---|
| `Goal` | Plain-language goal and entry point for the agent | `name`, `nameEn`, `aliases` (list), `description`, `topic` (optional) |
| `Service` | Public service or procedural step (CPSV-AP *PublicService*) | `name` (official German name), `nameEn`, `description`, `summary`, `summaryEn`, `url`, `leikaKey` (optional), `initiatedBy` (`applicant` or `authority`, for example automatic tax ID allocation), `topic` (optional) |
| `Requirement` | Service requirement (CCCEV *Requirement*) | `description`, `descriptionEn`, `assessmentOnly` (optional BOOLEAN for requirements the authority assesses after the application can start) |
| `EvidenceTypeList` | One evidence alternative (CCCEV). **AND within a list, OR across lists.** | `description` |
| `DocumentType` | Type of evidence (CCCEV *EvidenceType*) | `name`, `nameEn`, `description` |
| `Condition` | Condition the agent asks about without requesting a document | `question`, `questionEn` |
| `Authority` | Responsible authority (CPSV-AP *PublicOrganisation*) | `name`, `nameEn`, `url`, `region` |
| `Contact` | Support, counseling, or emergency contact | `name`, `phone`, `url`, `kind` (`emergency`, `counseling`), `hours`, `crisisKinds` (optional list of relevant crisis types) |
| `Source` | Supporting evidence, such as legislation or an official web page | `title`, `url`, `publisher`, `retrievedAt` (DATE), `section` |

The loader sets `topic` to the filename stem and omits it for entries from `core.yaml`.

`summary` and `summaryEn` paraphrase the sources linked by `DESCRIBED_BY`. Files in `catalog/topics/` require both versions, each limited to 600 characters. Draft imports can omit both fields until curation. [Curation guide](../catalog/CURATION.md)

| Relationship | Meaning | Properties |
|---|---|---|
| `(:Service)-[:ACHIEVES]->(:Goal)` | Service achieves the goal | |
| `(:Service)-[:HAS_REQUIREMENT]->(:Requirement)` | All requirements for a service apply together (AND) | |
| `(:Requirement)-[:ACCEPTS]->(:EvidenceTypeList)` | Accepted evidence alternative (OR across lists) | `whenYes` (optional ID of an `ASKS` condition whose active `yes` answer enables this list) |
| `(:EvidenceTypeList)-[:INCLUDES]->(:DocumentType)` | Document belongs to the alternative | `canSubmitLater` (BOOLEAN, for example for a housing provider confirmation (Wohnungsgeberbestätigung)), `sourceId` |
| `(:Requirement)-[:ASKS]->(:Condition)` | Requirement is evaluated by asking a question | |
| `(:Service)-[:ISSUES]->(:DocumentType)` | Service issues the document, such as a notice (Bescheid) | `sourceId` |
| `(:Service)-[:HANDLED_BY]->(:Authority)` | Responsible authority | `region` |
| `(:Service)-[:EXCLUDES]->(:Service)` | Exclusion guidance | `note`, `sourceId` |
| `(:Service)-[:HAS_PRIORITY_OVER]->(:Service)` | Priority review guidance | `note`, `sourceId` |
| `(:Requirement)-[:SUPPORTED_BY]->(:Source)` | Source supporting a requirement | `quote` (required short quotation) |
| `(:Service)-[:DESCRIBED_BY]->(:Source)` | Source supporting a service | |
| `(:Requirement)-[:ADVICE_FROM]->(:Contact)` | Advice for an unresolved requirement | |

- **`Requirement` and `EvidenceTypeList` nodes** give each requirement room for sources, alternatives, and conditions.
- **`sourceId` on edges** references a `Source` when evidence supports the individual relationship. Requirements, the most frequently sourced objects, link directly to source nodes via `SUPPORTED_BY`.
- **`EXCLUDES` and `HAS_PRIORITY_OVER`** carry guidance as a `note`. The responsible authority determines eligibility.
- **Typed relationships** convey meaning through the relationship type. Edges follow reading order, for example from the issuing service to the document.
- **`Goal` nodes** give the agent an entry point with synonyms and support multilingual matching with embeddings.
- **`region`** identifies Berlin on `Authority` nodes or `HANDLED_BY` edges. The same property can represent additional regions.

## 3. Private on-device case

| Label | Meaning | Properties |
|---|---|---|
| `Case` | One case, such as a household | `caseId`, `createdAt`, `language` |
| `Answer` | Correctable answer to a condition | `answerId`, `value` (`yes`, `no`, `unknown`), `recordedAt`, `closedAt` (set when superseded) |
| `Fact` | Versioned document fact | `factId`, `kind` (`holds`), `documentTypeId`, `value` (Boolean), `recordedAt`, `closedAt` (absent while current) |

| Relationship | Meaning | Properties |
|---|---|---|
| `(:Case)-[:HAS_GOAL]->(:Goal)` | Case goal | `since` |
| `(:Case)-[:HOLDS]->(:DocumentType)` | Document is available | `since`, `recordedAt` |
| `(:Case)-[:STARTED]->(:Service)` | Application started and pending | `at` |
| `(:Case)-[:COMPLETED]->(:Service)` | Completed step | `at` |
| `(:Case)-[:GAVE]->(:Answer)-[:ANSWERS]->(:Condition)` | Answer to a condition | |
| `(:Answer)-[:SUPERSEDES]->(:Answer)` | Correction using Relate's agent memory pattern | |
| `(:Case)-[:HAS_FACT]->(:Fact)` | Entry in the case's document history | |
| `(:Fact)-[:SUPERSEDES]->(:Fact)` | Newer finding replaces an earlier one | |

- **Document history.** Recording a document writes a positive fact. Removing it writes a negative fact. The correction “Der Brief ist vom Jobcenter” replaces the housing benefit (Wohngeld) fact with a basic income support (Grundsicherung) fact. Superseded facts get `closedAt` and the new fact links to them via `SUPERSEDES`. History and current `HOLDS` edges change atomically. In older stores, the existing `HOLDS` entry is backfilled as a fact before its first replacement.
- **Case and catalog.** Case nodes have their own labels. `HAS_GOAL`, `HOLDS`, `STARTED`, `COMPLETED`, and `ANSWERS` connect the case and catalog.
- **Catalog update.** `MERGE` on `id` preserves case edges, as verified by the tests.
- **Deletion.** The app removes the entire case store directory.

### Catalog updates and additional opportunities (22 November 2026)

- **Inactive catalog nodes.** When an update drops a catalog ID referenced by a case (`HOLDS`, `HAS_GOAL`, `STARTED`, `COMPLETED`, or `ANSWERS`), the updater sets `inactive: true` and plans filter out the node. If the ID returns, the updater reactivates it. The updater deletes dropped nodes with no case references.
- **Opportunities.** The plan also lists services outside the goal for which the case holds a complete evidence list, along with a source. These are additional routes to explore. The authorities decide eligibility.

## 4. Cypher planning logic

1. **Entry point.** `(:Case {caseId})-[:HAS_GOAL]->(g:Goal)<-[:ACHIEVES]-(s:Service)`.
2. **Fulfillment.** A requirement is `fulfilled` when `HOLDS` covers every document in **one** enabled evidence list or the case has answered a standalone condition with `yes`. A `yes` on a `whenYes` condition only enables its evidence list. The listed documents still determine evidence status. Other requirement statuses are `can_submit_later`, `open_question` and `missing`.
3. **Missing evidence.** The query follows `ISSUES` to the services that provide missing documents, repeating the quantified pattern up to eight hops between services.
4. **Order and status.** Services deeper in the chain come first. A step is `startable` if all blocking requirements are fulfilled or can be submitted later. An active `no` on a standalone, blocking condition makes a step `blocked`. A blocked root step or a held document that triggers `EXCLUDES` prevents the route from taking rank 0. The plan retains the route and its preparation steps.
5. **Follow-up questions.** Unanswered conditions on a route become questions for the user.
6. **Guidance.** `EXCLUDES` and `HAS_PRIORITY_OVER` edges between planned services appear as sourced guidance.
7. **Evidence.** Each step includes a path to its sources.

Paths are directed, typed, and bounded. Indexed IDs provide the entry point.

## 5. Constraints and indexes (`constraints.cypher`)

- `CatalogItem.id` is unique. Each catalog label also has a unique `id` for indexed lookups.
- `Case.caseId`, `Answer.answerId`, and `Fact.factId` are unique.
- The app builds a separate, shared read-only Relate search store in `data/search/` per catalog version and embedding configuration. Its `SearchItem` nodes use a full-text BM25 index on `text` and a cosine vector index on `vec` with `label` for filtering. Viewer mode skips this store. [Search implementation](../bridgepath/search.py)

## 6. Open points

- Curators use the sources to decide how finely to split a `Service`, for example by the authority responsible for a route to education and participation benefits (Bildung und Teilhabe, BuT).
- Version 0.1 records documents per case. Multiple children and person-specific documents, such as tax IDs, share that case-level model.
- Answers and document facts track what the case knew through `recordedAt` and `closedAt`. Version 0.1 tracks the catalog with a version stamp.
