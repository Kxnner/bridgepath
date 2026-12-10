# Set A · Repeated runs

- Run (UTC) 2026-11-26 16:02
- Catalog SHA-256 `a87ff2ec779e665ee3005fbe4406e59fc77edb6908523783f71a482bd0e7ff2b`
- Case set SHA-256 `d045000920a28cb04dd1abb951efe135fd70971446b40adf56ca88d8c966e3b4`
- Baseline `openai:gpt-6-luna`, Embeddings `ollama:embeddinggemma`
- 30 cloud calls including retries. Upfront estimate $0.0946. Logged 30 model responses, 182,205 input and 6,288 output tokens, ≈ $0.0214.

[Method and limitations](README.md) · [Initial measurement and overview](RESULTS.md)

## First-run accuracy

| Metric | Graph | Text-RAG |
| --- | ---: | ---: |
| Correct authorities | 9/10 | 10/10 |
| Recall of missing required documents | 5/5 | 5/5 |
| Precision of missing required documents | 5/7 | 5/5 |
| Correct OR groups, all cases | 9/10 | 10/10 |
| Correct OR groups, cases with expected alternatives | 1/2 | 2/2 |
| Checks with incorrect recommendations | 1/10 | 0/10 |
| No scorable answer | 0/10 | 0/10 |

## Repeatability

| Metric | Graph | Text-RAG |
| --- | ---: | ---: |
| Identical answer across all 3 runs | 10/10 | 8/10 |
| pass³ | 8/10 | 8/10 |

## Latency and cost

Median across all runs · Graph 3.75 ms, Text-RAG 12.06 s.

| Case | Graph `plan()` (ms per run) | Graph tokens / USD | Text-RAG wall time (s per run) | Text-RAG input / output tokens (total) | Text-RAG USD (total) | Cloud calls |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| klassenfahrt-wohngeld | 7.46 / 7.31 / 7.21 | 0 / $0 | 14.74 / 11.68 / 12.61 | 23,304 / 734 | $0.002697 | 3 |
| klassenfahrt-buergergeld | 8.08 / 8.30 / 8.39 | 0 / $0 | 11.09 / 11.79 / 12.06 | 28,728 / 329 | $0.003038 | 3 |
| klassenfahrt-wohngeld-vollstaendig | 6.45 / 6.10 / 6.17 | 0 / $0 | 12.14 / 12.20 / 11.83 | 23,253 / 327 | $0.002490 | 3 |
| kindergeld-steuer-id-fehlt | 4.28 / 4.11 / 4.01 | 0 / $0 | 14.99 / 10.66 / 13.78 | 24,384 / 1,279 | $0.003078 | 3 |
| kindergeld-steuer-id-vorhanden | 3.21 / 3.23 / 3.20 | 0 / $0 | 8.65 / 11.94 / 12.11 | 24,363 / 248 | $0.002561 | 3 |
| anmeldung-bestaetigung-fehlt | 3.53 / 3.50 / 3.47 | 0 / $0 | 12.31 / 11.60 / 12.76 | 7,677 / 342 | $0.000938 | 3 |
| p-konto-bestehendes-konto | 3.50 / 3.27 / 3.19 | 0 / $0 | 11.81 / 12.06 / 12.06 | 13,326 / 396 | $0.001531 | 3 |
| p-konto-kein-konto | 3.25 / 3.28 / 3.27 | 0 / $0 | 13.75 / 13.18 / 12.98 | 13,335 / 1,383 | $0.002025 | 3 |
| berlin-ticket-jugendlich | 3.72 / 3.62 / 3.58 | 0 / $0 | 8.95 / 12.82 / 12.33 | 11,931 / 839 | $0.001613 | 3 |
| berlin-ticket-volljaehrig | 3.90 / 3.87 / 3.77 | 0 / $0 | 10.71 / 12.04 / 11.49 | 11,904 / 411 | $0.001396 | 3 |

## Individual answers

### klassenfahrt-wohngeld

family.yaml · Education and participation (Bildung und Teilhabe, BuT) via housing benefit (Wohngeld), form Schul 174, entitlement to child benefit (Kindergeld), and school attendance.

Catalog cards for text RAG · but-school-trip-basic-income, but-school-trip-direct-jobcenter, but-school-trip-housing-supplement, school-trip-confirmation-issuance, school-attendance-evidence-issuance, child-benefit

- Gold · `{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":["school-trip-confirmation"],"alternatives":[[["child-benefit-notice"],["child-benefit-payment-proof"]],[["school-attendance-certificate"],["student-id"]]]}`
- Graph 1 · `{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":["school-trip-confirmation"],"alternatives":[[["child-benefit-notice"],["child-benefit-payment-proof"]],[["school-attendance-certificate"],["student-id"]]]}`
- Graph 2 · `{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":["school-trip-confirmation"],"alternatives":[[["child-benefit-notice"],["child-benefit-payment-proof"]],[["school-attendance-certificate"],["student-id"]]]}`
- Graph 3 · `{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":["school-trip-confirmation"],"alternatives":[[["child-benefit-notice"],["child-benefit-payment-proof"]],[["school-attendance-certificate"],["student-id"]]]}`
- Text-RAG 1 · `{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":["school-trip-confirmation"],"alternatives":[[["student-id"],["school-attendance-certificate"]],[["child-benefit-payment-proof"],["child-benefit-notice"]]]}`
- Text-RAG 2 · `{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":["school-trip-confirmation"],"alternatives":[[["student-id"],["school-attendance-certificate"]],[["child-benefit-payment-proof"],["child-benefit-notice"]]]}`
- Text-RAG 3 · `{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":["school-trip-confirmation"],"alternatives":[[["student-id"],["school-attendance-certificate"]],[["child-benefit-payment-proof"],["child-benefit-notice"]]]}`

### klassenfahrt-buergergeld

family.yaml · For ongoing SGB II benefits, form Schul 174 documents the need for this trip.

Catalog cards for text RAG · but-school-trip-basic-income, but-school-trip-direct-jobcenter, but-school-trip-housing-supplement, school-trip-confirmation-issuance, child-supplement, child-benefit

- Gold · `{"service":"but-school-trip-basic-income","authorities":["jobcenter"],"missing":["school-trip-confirmation"],"alternatives":[]}`
- Graph 1 · `{"service":"but-school-trip-basic-income","authorities":["jobcenter"],"missing":["school-trip-confirmation"],"alternatives":[]}`
- Graph 2 · `{"service":"but-school-trip-basic-income","authorities":["jobcenter"],"missing":["school-trip-confirmation"],"alternatives":[]}`
- Graph 3 · `{"service":"but-school-trip-basic-income","authorities":["jobcenter"],"missing":["school-trip-confirmation"],"alternatives":[]}`
- Text-RAG 1 · `{"service":"but-school-trip-basic-income","authorities":["jobcenter"],"missing":["school-trip-confirmation"],"alternatives":[]}`
- Text-RAG 2 · `{"service":"but-school-trip-basic-income","authorities":["jobcenter"],"missing":["school-trip-confirmation"],"alternatives":[]}`
- Text-RAG 3 · `{"service":"but-school-trip-basic-income","authorities":["jobcenter"],"missing":["school-trip-confirmation"],"alternatives":[]}`

### klassenfahrt-wohngeld-vollstaendig

family.yaml · The payment record and student ID (Schülerausweis) each fulfill one evidence group.

Catalog cards for text RAG · but-school-trip-basic-income, but-school-trip-direct-jobcenter, but-school-trip-housing-supplement, school-trip-confirmation-issuance, school-attendance-evidence-issuance, child-benefit

- Gold · `{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":[],"alternatives":[]}`
- Graph 1 · `{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":[],"alternatives":[]}`
- Graph 2 · `{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":[],"alternatives":[]}`
- Graph 3 · `{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":[],"alternatives":[]}`
- Text-RAG 1 · `{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":[],"alternatives":[]}`
- Text-RAG 2 · `{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":[],"alternatives":[]}`
- Text-RAG 3 · `{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":[],"alternatives":[]}`

### kindergeld-steuer-id-fehlt

family.yaml · The case holds proof of birth. The child's missing tax identification number (Steueridentifikationsnummer, IdNr) can follow.

Catalog cards for text RAG · child-benefit, child-supplement, but-school-trip-direct-jobcenter, but-school-trip-housing-supplement

- Gold · `{"service":"child-benefit","authorities":["family-benefits-office"],"missing":["tax-id-letter"],"alternatives":[]}`
- Graph 1 · `{"service":"child-benefit","authorities":["family-benefits-office"],"missing":["tax-id-letter"],"alternatives":[]}`
- Graph 2 · `{"service":"child-benefit","authorities":["family-benefits-office"],"missing":["tax-id-letter"],"alternatives":[]}`
- Graph 3 · `{"service":"child-benefit","authorities":["family-benefits-office"],"missing":["tax-id-letter"],"alternatives":[]}`
- Text-RAG 1 · `{"service":"child-benefit","authorities":["family-benefits-office"],"missing":["tax-id-letter"],"alternatives":[]}`
- Text-RAG 2 · `{"service":"child-benefit","authorities":["family-benefits-office"],"missing":[],"alternatives":[]}`
- Text-RAG 3 · `{"service":"child-benefit","authorities":["family-benefits-office"],"missing":["tax-id-letter"],"alternatives":[]}`

### kindergeld-steuer-id-vorhanden

family.yaml · The case holds both documents modeled in the catalog.

Catalog cards for text RAG · child-benefit, child-supplement, but-school-trip-direct-jobcenter, but-school-trip-housing-supplement

- Gold · `{"service":"child-benefit","authorities":["family-benefits-office"],"missing":[],"alternatives":[]}`
- Graph 1 · `{"service":"child-benefit","authorities":["family-benefits-office"],"missing":[],"alternatives":[]}`
- Graph 2 · `{"service":"child-benefit","authorities":["family-benefits-office"],"missing":[],"alternatives":[]}`
- Graph 3 · `{"service":"child-benefit","authorities":["family-benefits-office"],"missing":[],"alternatives":[]}`
- Text-RAG 1 · `{"service":"child-benefit","authorities":["family-benefits-office"],"missing":[],"alternatives":[]}`
- Text-RAG 2 · `{"service":"child-benefit","authorities":["family-benefits-office"],"missing":[],"alternatives":[]}`
- Text-RAG 3 · `{"service":"child-benefit","authorities":["family-benefits-office"],"missing":[],"alternatives":[]}`

### anmeldung-bestaetigung-fehlt

arrival.yaml · The person has moved in. The housing provider confirmation (Wohnungsgeberbestätigung) is missing and can follow.

Catalog cards for text RAG · residence-registration, housing-provider-confirmation-issuance, school-placement-newcomers, birth-certificate-issuance

- Gold · `{"service":"residence-registration","authorities":["citizens-office"],"missing":["housing-provider-confirmation"],"alternatives":[]}`
- Graph 1 · `{"service":"residence-registration","authorities":["citizens-office"],"missing":["housing-provider-confirmation"],"alternatives":[]}`
- Graph 2 · `{"service":"residence-registration","authorities":["citizens-office"],"missing":["housing-provider-confirmation"],"alternatives":[]}`
- Graph 3 · `{"service":"residence-registration","authorities":["citizens-office"],"missing":["housing-provider-confirmation"],"alternatives":[]}`
- Text-RAG 1 · `{"service":"residence-registration","authorities":["citizens-office"],"missing":["housing-provider-confirmation"],"alternatives":[]}`
- Text-RAG 2 · `{"service":"residence-registration","authorities":["citizens-office"],"missing":["housing-provider-confirmation"],"alternatives":[]}`
- Text-RAG 3 · `{"service":"residence-registration","authorities":["citizens-office"],"missing":["housing-provider-confirmation"],"alternatives":[]}`

### p-konto-bestehendes-konto

money.yaml · The person's bank can convert the existing payment account to a protected account (Pfändungsschutzkonto, P-Konto).

Catalog cards for text RAG · p-account-conversion, p-account-court-allowance, p-account-certificate-counseling, p-account-higher-allowance

- Gold · `{"service":"p-account-conversion","authorities":["bank"],"missing":[],"alternatives":[]}`
- Graph 1 · `{"service":"p-account-conversion","authorities":["bank"],"missing":[],"alternatives":[]}`
- Graph 2 · `{"service":"p-account-conversion","authorities":["bank"],"missing":[],"alternatives":[]}`
- Graph 3 · `{"service":"p-account-conversion","authorities":["bank"],"missing":[],"alternatives":[]}`
- Text-RAG 1 · `{"service":"p-account-conversion","authorities":["bank"],"missing":[],"alternatives":[]}`
- Text-RAG 2 · `{"service":"p-account-conversion","authorities":["bank"],"missing":[],"alternatives":[]}`
- Text-RAG 3 · `{"service":"p-account-conversion","authorities":["bank"],"missing":[],"alternatives":[]}`

### p-konto-kein-konto

money.yaml · Conversion requires an existing payment account.

Catalog cards for text RAG · p-account-conversion, p-account-court-allowance, p-account-certificate-counseling, p-account-higher-allowance

- Gold · `{"service":null,"authorities":[],"missing":[],"alternatives":[]}`
- Graph 1 · `{"service":"p-account-conversion","authorities":["bank"],"missing":["basic-account-agreement"],"alternatives":[]}`
- Graph 2 · `{"service":"p-account-conversion","authorities":["bank"],"missing":["basic-account-agreement"],"alternatives":[]}`
- Graph 3 · `{"service":"p-account-conversion","authorities":["bank"],"missing":["basic-account-agreement"],"alternatives":[]}`
- Text-RAG 1 · `{"service":null,"authorities":[],"missing":[],"alternatives":[]}`
- Text-RAG 2 · `{"service":"p-account-conversion","authorities":["bank"],"missing":["basic-account-agreement"],"alternatives":[]}`
- Text-RAG 3 · `{"service":"p-account-conversion","authorities":["bank"],"missing":["basic-account-agreement"],"alternatives":[]}`

### berlin-ticket-jugendlich

daily-life.yaml · A student ID is an alternative for people under 16.

Catalog cards for text RAG · berlin-ticket-s, basic-account, broadcast-fee-exemption-service, account-statement-issuance

- Gold · `{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[[["id-document"],["student-id"]]]}`
- Graph 1 · `{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":["id-document"],"alternatives":[]}`
- Graph 2 · `{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":["id-document"],"alternatives":[]}`
- Graph 3 · `{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":["id-document"],"alternatives":[]}`
- Text-RAG 1 · `{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[[["student-id"],["id-document"]]]}`
- Text-RAG 2 · `{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[[["student-id"],["id-document"]]]}`
- Text-RAG 3 · `{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[[["student-id"],["id-document"]]]}`

### berlin-ticket-volljaehrig

daily-life.yaml · A student ID can stand in for official proof of identity only for people under 16.

Catalog cards for text RAG · berlin-ticket-s, basic-account, broadcast-fee-exemption-service, account-statement-issuance

- Gold · `{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":["id-document"],"alternatives":[]}`
- Graph 1 · `{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":["id-document"],"alternatives":[]}`
- Graph 2 · `{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":["id-document"],"alternatives":[]}`
- Graph 3 · `{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":["id-document"],"alternatives":[]}`
- Text-RAG 1 · `{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":["id-document"],"alternatives":[]}`
- Text-RAG 2 · `{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":["id-document"],"alternatives":[]}`
- Text-RAG 3 · `{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":["id-document"],"alternatives":[]}`
