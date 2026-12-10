# Graph and catalog text results

## Set A · Initial measurement

- Run (UTC) 2026-11-26 15:28
- Catalog SHA-256 `c8e728454f1d97ea4434a1b7d8dc46a33562c40d6d078cd7c53a7bb8181e3dfd`
- Case set SHA-256 `d045000920a28cb04dd1abb951efe135fd70971446b40adf56ca88d8c966e3b4`
- Baseline `openai:gpt-6-luna`, Embeddings `ollama:embeddinggemma`
- Upfront estimate $0.0315. Logged 10 model responses, 60,641 input and 1,954 output tokens, ≈ $0.0070.

The same method and limitations apply to all cases. [Method and limitations](README.md)

| Metric | Graph | Text-RAG |
| --- | ---: | ---: |
| Correct authorities | 9/10 | 10/10 |
| Recall of missing required documents | 4/5 | 5/5 |
| Precision of missing required documents | 4/5 | 5/5 |
| Correct OR groups, all cases | 10/10 | 10/10 |
| Correct OR groups, cases with expected alternatives | 2/2 | 2/2 |
| Cases with incorrect recommendations | 1/10 | 0/10 |
| No scorable answer | 0/10 | 0/10 |

## klassenfahrt-wohngeld

family.yaml · Education and participation (Bildung und Teilhabe, BuT) via housing benefit (Wohngeld), form Schul 174, entitlement to child benefit (Kindergeld), and school attendance.

Catalog cards for text RAG: but-school-trip-basic-income, but-school-trip-direct-jobcenter, but-school-trip-housing-supplement, school-trip-confirmation-issuance, school-attendance-evidence-issuance, child-benefit

- Gold · `{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":["school-trip-confirmation"],"alternatives":[[["child-benefit-notice"],["child-benefit-payment-proof"]],[["school-attendance-certificate"],["student-id"]]]}`
- Graph · `{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":["school-trip-confirmation"],"alternatives":[[["child-benefit-notice"],["child-benefit-payment-proof"]],[["school-attendance-certificate"],["student-id"]]]}`
- Text-RAG · `{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":["school-trip-confirmation"],"alternatives":[[["school-attendance-certificate"],["student-id"]],[["child-benefit-notice"],["child-benefit-payment-proof"]]]}`

## klassenfahrt-buergergeld

family.yaml · For ongoing SGB II benefits, form Schul 174 documents the need for this trip.

Catalog cards for text RAG: but-school-trip-basic-income, but-school-trip-direct-jobcenter, but-school-trip-housing-supplement, school-trip-confirmation-issuance, child-supplement, child-benefit

- Gold · `{"service":"but-school-trip-basic-income","authorities":["jobcenter"],"missing":["school-trip-confirmation"],"alternatives":[]}`
- Graph · `{"service":"but-school-trip-basic-income","authorities":["jobcenter"],"missing":["school-trip-confirmation"],"alternatives":[]}`
- Text-RAG · `{"service":"but-school-trip-basic-income","authorities":["jobcenter"],"missing":["school-trip-confirmation"],"alternatives":[]}`

## klassenfahrt-wohngeld-vollstaendig

family.yaml · The payment record and student ID (Schülerausweis) each fulfill one evidence group.

Catalog cards for text RAG: but-school-trip-basic-income, but-school-trip-direct-jobcenter, but-school-trip-housing-supplement, school-trip-confirmation-issuance, school-attendance-evidence-issuance, child-benefit

- Gold · `{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":[],"alternatives":[]}`
- Graph · `{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":[],"alternatives":[]}`
- Text-RAG · `{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":[],"alternatives":[]}`

## kindergeld-steuer-id-fehlt

family.yaml · The case holds proof of birth. The child's missing tax identification number (Steueridentifikationsnummer, IdNr) can follow.

Catalog cards for text RAG: child-benefit, child-supplement, but-school-trip-direct-jobcenter, but-school-trip-housing-supplement

- Gold · `{"service":"child-benefit","authorities":["family-benefits-office"],"missing":["tax-id-letter"],"alternatives":[]}`
- Graph · `{"service":"child-benefit","authorities":["family-benefits-office"],"missing":["tax-id-letter"],"alternatives":[]}`
- Text-RAG · `{"service":"child-benefit","authorities":["family-benefits-office"],"missing":["tax-id-letter"],"alternatives":[]}`

## kindergeld-steuer-id-vorhanden

family.yaml · The case holds both documents modeled in the catalog.

Catalog cards for text RAG: child-benefit, child-supplement, but-school-trip-direct-jobcenter, but-school-trip-housing-supplement

- Gold · `{"service":"child-benefit","authorities":["family-benefits-office"],"missing":[],"alternatives":[]}`
- Graph · `{"service":"child-benefit","authorities":["family-benefits-office"],"missing":[],"alternatives":[]}`
- Text-RAG · `{"service":"child-benefit","authorities":["family-benefits-office"],"missing":[],"alternatives":[]}`

## anmeldung-bestaetigung-fehlt

arrival.yaml · The person has moved in. The housing provider confirmation (Wohnungsgeberbestätigung) is missing and can follow.

Catalog cards for text RAG: residence-registration, housing-provider-confirmation-issuance, school-placement-newcomers, birth-certificate-issuance

- Gold · `{"service":"residence-registration","authorities":["citizens-office"],"missing":["housing-provider-confirmation"],"alternatives":[]}`
- Graph · `{"service":"residence-registration","authorities":["citizens-office"],"missing":["housing-provider-confirmation"],"alternatives":[]}`
- Text-RAG · `{"service":"residence-registration","authorities":["citizens-office"],"missing":["housing-provider-confirmation"],"alternatives":[]}`

## p-konto-bestehendes-konto

money.yaml · The person's bank can convert the existing payment account to a protected account (Pfändungsschutzkonto, P-Konto).

Catalog cards for text RAG: p-account-conversion, p-account-court-allowance, p-account-certificate-counseling, p-account-higher-allowance

- Gold · `{"service":"p-account-conversion","authorities":["bank"],"missing":[],"alternatives":[]}`
- Graph · `{"service":"p-account-conversion","authorities":["bank"],"missing":[],"alternatives":[]}`
- Text-RAG · `{"service":"p-account-conversion","authorities":["bank"],"missing":[],"alternatives":[]}`

## p-konto-kein-konto

money.yaml · Conversion requires an existing payment account.

Catalog cards for text RAG: p-account-conversion, p-account-court-allowance, p-account-certificate-counseling, p-account-higher-allowance

- Gold · `{"service":null,"authorities":[],"missing":[],"alternatives":[]}`
- Graph · `{"service":"p-account-conversion","authorities":["bank"],"missing":["basic-account-agreement"],"alternatives":[]}`
- Text-RAG · `{"service":null,"authorities":[],"missing":[],"alternatives":[]}`

## berlin-ticket-jugendlich

daily-life.yaml · A student ID is an alternative for people under 16.

Catalog cards for text RAG: berlin-ticket-s, basic-account, broadcast-fee-exemption-service, account-statement-issuance

- Gold · `{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[[["id-document"],["student-id"]]]}`
- Graph · `{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[[["id-document"],["student-id"]]]}`
- Text-RAG · `{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[[["id-document"],["student-id"]]]}`

## berlin-ticket-volljaehrig

daily-life.yaml · A student ID can stand in for official proof of identity only for people under 16.

Catalog cards for text RAG: berlin-ticket-s, basic-account, broadcast-fee-exemption-service, account-statement-issuance

- Gold · `{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":["id-document"],"alternatives":[]}`
- Graph · `{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[]}`
- Text-RAG · `{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":["id-document"],"alternatives":[]}`

## Berlin-Ticket S catalog finding

The measurement exposed an unconditional student ID (Schülerausweis) alternative to official ID in `daily-life.yaml`. The catalog quotes ServicePortal Berlin verbatim as „einen anderen
amtlichen Identifikationsnachweis mit Passfoto“. The catalog description states the age rule as „Unter 16 Jahren kann laut ServicePortal der
Schülerausweis verwendet werden.“ The evaluation had no local copy of the cited page, so the age-limit wording comes from the catalog description. The corrected catalog uses `ASKS` for the under-16 answer and `ACCEPTS.whenYes` to enable the student ID alternative when the answer is yes. [Catalog entry](../../catalog/topics/daily-life.yaml) · [Cited ServicePortal page](https://service.berlin.de/dienstleistung/121742/)

## Set B · Multiple steps and case state

The six cases with eight checks were derived from the curated catalog before the run. The SHA-256 of [cases_b.yaml](cases_b.yaml) is `383e4ca807ab5ad2e106fd7c9d716b1ac6ba6d30a78243a89b8aac13ce4088c0`.

In the local run, the graph matched all eight checks and both next steps. In all three repetitions, the corrected notice closed the earlier fact via `SUPERSEDES`, leaving only the new notice active. [Set B detailed report including the cloud run](RESULTS-B.md)

## Repeatability

| Set on the updated catalog | Graph identical in 3 runs | Graph pass³ | Text RAG identical / pass³ |
| --- | ---: | ---: | --- |
| Set A | 10/10 | 8/10 | [Cloud run details](RESULTS-A-REPEATS.md#repeatability) |
| Set B | 6/6 | 6/6 | [Cloud run details](RESULTS-B.md#repeatability) |

## Latency and cost

In the three local repetitions, median `plan()` latency was 3.71 ms for Set A and 4.80 ms for Set B. The runner reports times per case and repetition. Graph planning uses zero model calls and costs $0 in model fees. The detailed reports include wall time for text RAG with throttling, plus input and output tokens and estimated USD from `UsageLog`. The initial Set A text RAG run cost an estimated $0.0070.

## Interpretation

In the first Set A measurement, both methods tied on OR evidence groups. Text RAG found the responsible authority in 10/10 cases, compared with 9/10 for the graph. The graph keeps an auditable correction history and plans from the active state. Text RAG receives both states in its prompt for the same answer task. In the local Set A rerun, the graph still misses the case without a bank account. It also lacks the structured age answer needed to apply the newly modeled student ID exception. The small catalog-derived sample and different input formats limit the comparison. The table above reports the local rerun and the initial cloud measurement is documented in Set A above.
