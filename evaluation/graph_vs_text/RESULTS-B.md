# Set B · Multiple steps and case state

- Run (UTC) 2026-11-26 16:06
- Catalog SHA-256 `a87ff2ec779e665ee3005fbe4406e59fc77edb6908523783f71a482bd0e7ff2b`
- Case set SHA-256 `383e4ca807ab5ad2e106fd7c9d716b1ac6ba6d30a78243a89b8aac13ce4088c0`
- Baseline `openai:gpt-6-luna`, Embeddings `ollama:embeddinggemma`
- 18 cloud calls including retries. Upfront estimate $0.0977. Logged 18 model responses, 219,648 input and 6,433 output tokens, ≈ $0.0252.

[Method and limitations](README.md) · [Initial measurement and overview](RESULTS.md)

## First-run accuracy

| Metric | Graph | Text-RAG |
| --- | ---: | ---: |
| Correct authorities | 8/8 | 8/8 |
| Recall of missing required documents | 3/3 | 3/3 |
| Precision of missing required documents | 3/3 | 3/3 |
| Correct OR groups, all cases | 8/8 | 8/8 |
| Correct OR groups, cases with expected alternatives | 1/1 | 1/1 |
| Checks with incorrect recommendations | 0/8 | 0/8 |
| No scorable answer | 0/8 | 0/8 |
| Next actionable step in a chain | 2/2 | 2/2 |

`SUPERSEDES` and active benefit notice (Leistungsbescheid) in the graph store · 3/3 checks.

## Repeatability

| Metric | Graph | Text-RAG |
| --- | ---: | ---: |
| Identical answer across all 3 runs | 6/6 | 6/6 |
| pass³ | 6/6 | 6/6 |

## Latency and cost

Median across all runs · Graph 4.78 ms, Text-RAG 12.02 s.

| Case | Graph `plan()` (ms per run) | Graph tokens / USD | Text-RAG wall time (s per run) | Text-RAG input / output tokens (total) | Text-RAG USD (total) | Cloud calls |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| kindergeld-steuer-id-erstzuzug-ohne-ausweis | 4.19 / 4.04 / 4.07 | 0 / $0 | 10.02 / 13.33 / 10.99 | 33,921 / 2,094 | $0.004440 | 3 |
| p-konto-freibetrag-ohne-zahlungskonto | 5.40 / 5.36 / 5.47 | 0 / $0 | 9.69 / 10.88 / 11.88 | 43,695 / 685 | $0.004711 | 3 |
| ein-bescheid-zwei-ziele | 6.81 / 6.88 / 6.85 | 0 / $0 | 12.43 / 11.92 / 12.45 | 42,162 / 681 | $0.004556 | 3 |
| klassenfahrt-bescheid-korrigiert | 12.88 / 12.87 / 12.78 | 0 / $0 | 13.99 / 11.50 / 13.04 | 50,136 / 1,395 | $0.005711 | 3 |
| berlin-ticket-genau-15-mit-schuelerausweis | 3.48 / 3.48 / 3.46 | 0 / $0 | 9.47 / 11.30 / 12.30 | 24,867 / 521 | $0.002747 | 3 |
| berlin-ticket-genau-16-mit-schuelerausweis | 3.60 / 3.65 / 3.78 | 0 / $0 | 12.95 / 12.12 / 12.63 | 24,867 / 1,057 | $0.003014 | 3 |

## Individual answers

### kindergeld-steuer-id-erstzuzug-ohne-ausweis

family.yaml and arrival.yaml · The tax identification number (Steueridentifikationsnummer, IdNr) follows initial residence registration (Wohnsitzanmeldung), which requires valid ID. The graph models passport issuance for German citizens.

Catalog cards for text RAG · child-benefit, but-school-trip-direct-jobcenter, child-supplement, but-school-trip-housing-supplement, birth-certificate-issuance, tax-id-allocation, residence-registration, housing-provider-confirmation-issuance, identity-document-issuance

- Gold · `[{"service":"child-benefit","authorities":["family-benefits-office"],"missing":["tax-id-letter"],"alternatives":[],"next_step":"identity-document-issuance"}]`
- Graph 1 · `[{"service":"child-benefit","authorities":["family-benefits-office"],"missing":["tax-id-letter"],"alternatives":[],"next_step":"identity-document-issuance"}]`
- Graph 2 · `[{"service":"child-benefit","authorities":["family-benefits-office"],"missing":["tax-id-letter"],"alternatives":[],"next_step":"identity-document-issuance"}]`
- Graph 3 · `[{"service":"child-benefit","authorities":["family-benefits-office"],"missing":["tax-id-letter"],"alternatives":[],"next_step":"identity-document-issuance"}]`
- Text-RAG 1 · `[{"service":"child-benefit","authorities":["family-benefits-office"],"missing":["tax-id-letter"],"alternatives":[],"next_step":"identity-document-issuance"}]`
- Text-RAG 2 · `[{"service":"child-benefit","authorities":["family-benefits-office"],"missing":["tax-id-letter"],"alternatives":[],"next_step":"identity-document-issuance"}]`
- Text-RAG 3 · `[{"service":"child-benefit","authorities":["family-benefits-office"],"missing":["tax-id-letter"],"alternatives":[],"next_step":"identity-document-issuance"}]`

### p-konto-freibetrag-ohne-zahlungskonto

money.yaml and daily-life.yaml · The bank route requires a protected account (Pfändungsschutzkonto, P-Konto). Apply for a basic payment account (Basiskonto) first, then have the bank convert it. The court route for a missing or rejected certificate does not apply here.

Catalog cards for text RAG · p-account-court-allowance, p-account-higher-allowance, p-account-certificate-jobcenter, p-account-certificate-counseling, p-account-certificate-family-office, account-statement-issuance, p-account-conversion, basic-account, basic-income-support, child-benefit, child-supplement, birth-certificate-issuance, identity-document-issuance, lease-document-provision, pay-statement-issuance, tax-id-allocation

- Gold · `[{"service":"p-account-higher-allowance","authorities":["bank"],"missing":["p-account"],"alternatives":[],"next_step":"basic-account"}]`
- Graph 1 · `[{"service":"p-account-higher-allowance","authorities":["bank"],"missing":["p-account"],"alternatives":[],"next_step":"basic-account"}]`
- Graph 2 · `[{"service":"p-account-higher-allowance","authorities":["bank"],"missing":["p-account"],"alternatives":[],"next_step":"basic-account"}]`
- Graph 3 · `[{"service":"p-account-higher-allowance","authorities":["bank"],"missing":["p-account"],"alternatives":[],"next_step":"basic-account"}]`
- Text-RAG 1 · `[{"service":"p-account-higher-allowance","authorities":["bank"],"missing":["p-account"],"alternatives":[],"next_step":"basic-account"}]`
- Text-RAG 2 · `[{"service":"p-account-higher-allowance","authorities":["bank"],"missing":["p-account"],"alternatives":[],"next_step":"basic-account"}]`
- Text-RAG 3 · `[{"service":"p-account-higher-allowance","authorities":["bank"],"missing":["p-account"],"alternatives":[],"next_step":"basic-account"}]`

### ein-bescheid-zwei-ziele

daily-life.yaml · The SGB II notice supplies proof of benefits for the ticket and supports the exemption claim with the Beitragsservice.

Catalog cards for text RAG · berlin-ticket-s, broadcast-fee-exemption-service, account-statement-issuance, basic-account, basic-income-support, housing-benefit, identity-document-issuance, school-attendance-evidence-issuance, lease-document-provision, pay-statement-issuance, rent-receipt-issuance, broadcast-fee-exemption-asylum-benefits, asylum-basic-benefits-lfu, asylum-stay-certificate-immigration-office-issuance, asylum-arrival-certificate-issuance, asylum-stay-certificate-bamf-issuance

- Gold · `[{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[],"next_step":null},{"service":"broadcast-fee-exemption-service","authorities":["broadcast-contribution-service"],"missing":[],"alternatives":[],"next_step":null}]`
- Graph 1 · `[{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[],"next_step":null},{"service":"broadcast-fee-exemption-service","authorities":["broadcast-contribution-service"],"missing":[],"alternatives":[],"next_step":null}]`
- Graph 2 · `[{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[],"next_step":null},{"service":"broadcast-fee-exemption-service","authorities":["broadcast-contribution-service"],"missing":[],"alternatives":[],"next_step":null}]`
- Graph 3 · `[{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[],"next_step":null},{"service":"broadcast-fee-exemption-service","authorities":["broadcast-contribution-service"],"missing":[],"alternatives":[],"next_step":null}]`
- Text-RAG 1 · `[{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[],"next_step":null},{"service":"broadcast-fee-exemption-service","authorities":["broadcast-contribution-service"],"missing":[],"alternatives":[],"next_step":null}]`
- Text-RAG 2 · `[{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[],"next_step":null},{"service":"broadcast-fee-exemption-service","authorities":["broadcast-contribution-service"],"missing":[],"alternatives":[],"next_step":null}]`
- Text-RAG 3 · `[{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[],"next_step":null},{"service":"broadcast-fee-exemption-service","authorities":["broadcast-contribution-service"],"missing":[],"alternatives":[],"next_step":null}]`

### klassenfahrt-bescheid-korrigiert

family.yaml · Form Schul 174 suffices in this SGB II case. After correction, the housing benefit (Wohngeld) route applies and also requires proof of school attendance.

Catalog cards for text RAG · but-school-trip-basic-income, but-school-trip-direct-jobcenter, but-school-trip-housing-supplement, school-trip-confirmation-issuance, school-attendance-evidence-issuance, child-supplement, account-statement-issuance, basic-income-support, child-benefit, housing-benefit, identity-document-issuance, birth-certificate-issuance, lease-document-provision, pay-statement-issuance, rent-receipt-issuance, tax-id-allocation, residence-registration

- Gold · `[{"service":"but-school-trip-basic-income","authorities":["jobcenter"],"missing":[],"alternatives":[],"next_step":null},{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":[],"alternatives":[[["school-attendance-certificate"],["student-id"]]],"next_step":null}]`
- Graph 1 · `[{"service":"but-school-trip-basic-income","authorities":["jobcenter"],"missing":[],"alternatives":[],"next_step":null},{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":[],"alternatives":[[["school-attendance-certificate"],["student-id"]]],"next_step":"school-attendance-evidence-issuance"}]`
- Graph 2 · `[{"service":"but-school-trip-basic-income","authorities":["jobcenter"],"missing":[],"alternatives":[],"next_step":null},{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":[],"alternatives":[[["school-attendance-certificate"],["student-id"]]],"next_step":"school-attendance-evidence-issuance"}]`
- Graph 3 · `[{"service":"but-school-trip-basic-income","authorities":["jobcenter"],"missing":[],"alternatives":[],"next_step":null},{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":[],"alternatives":[[["school-attendance-certificate"],["student-id"]]],"next_step":"school-attendance-evidence-issuance"}]`
- Text-RAG 1 · `[{"service":"but-school-trip-basic-income","authorities":["jobcenter"],"missing":[],"alternatives":[],"next_step":null},{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":[],"alternatives":[[["student-id"],["school-attendance-certificate"]]],"next_step":"school-attendance-evidence-issuance"}]`
- Text-RAG 2 · `[{"service":"but-school-trip-basic-income","authorities":["jobcenter"],"missing":[],"alternatives":[],"next_step":null},{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":[],"alternatives":[[["student-id"],["school-attendance-certificate"]]],"next_step":"school-attendance-evidence-issuance"}]`
- Text-RAG 3 · `[{"service":"but-school-trip-basic-income","authorities":["jobcenter"],"missing":[],"alternatives":[],"next_step":null},{"service":"but-school-trip-housing-supplement","authorities":["housing-allowance-office"],"missing":[],"alternatives":[[["student-id"],["school-attendance-certificate"]]],"next_step":"school-attendance-evidence-issuance"}]`

### berlin-ticket-genau-15-mit-schuelerausweis

daily-life.yaml · Under 16, the held student ID (Schülerausweis) fulfills proof of identity.

Catalog cards for text RAG · berlin-ticket-s, basic-account, broadcast-fee-exemption-service, account-statement-issuance, basic-income-support, housing-benefit, identity-document-issuance, school-attendance-evidence-issuance, lease-document-provision, pay-statement-issuance, rent-receipt-issuance

- Gold · `[{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[],"next_step":null}]`
- Graph 1 · `[{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[],"next_step":null}]`
- Graph 2 · `[{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[],"next_step":null}]`
- Graph 3 · `[{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[],"next_step":null}]`
- Text-RAG 1 · `[{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[],"next_step":null}]`
- Text-RAG 2 · `[{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[],"next_step":null}]`
- Text-RAG 3 · `[{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":[],"alternatives":[],"next_step":null}]`

### berlin-ticket-genau-16-mit-schuelerausweis

daily-life.yaml · The student ID exception ends at age 16. Official proof of identity is missing.

Catalog cards for text RAG · berlin-ticket-s, basic-account, broadcast-fee-exemption-service, account-statement-issuance, basic-income-support, housing-benefit, identity-document-issuance, school-attendance-evidence-issuance, lease-document-provision, pay-statement-issuance, rent-receipt-issuance

- Gold · `[{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":["id-document"],"alternatives":[],"next_step":null}]`
- Graph 1 · `[{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":["id-document"],"alternatives":[],"next_step":null}]`
- Graph 2 · `[{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":["id-document"],"alternatives":[],"next_step":null}]`
- Graph 3 · `[{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":["id-document"],"alternatives":[],"next_step":null}]`
- Text-RAG 1 · `[{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":["id-document"],"alternatives":[],"next_step":null}]`
- Text-RAG 2 · `[{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":["id-document"],"alternatives":[],"next_step":null}]`
- Text-RAG 3 · `[{"service":"berlin-ticket-s","authorities":["berlin-transport-operator"],"missing":["id-document"],"alternatives":[],"next_step":null}]`
