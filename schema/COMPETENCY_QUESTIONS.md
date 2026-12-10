# Competency questions

As of 21 November 2026. These questions test whether the schema can represent services and responsible authorities (CPSV-AP) and resolve requirements and evidence alternatives (CCCEV). Each question has a Cypher query and an automated check with an expected result. [Graph schema](SCHEMA.md)

The expectations come from preliminary research into official procedures. The catalog verification records differences found during curation. [Catalog verification](../catalog/VERIFICATION.md)

---

## Synthetic demo cases

**Case A, the Haddad family (main demo).** Recently arrived in Berlin, with two schoolchildren aged 9 and 12 and a low income.
- Goal: **help with school trip costs** through education and participation benefits (Bildung und Teilhabe, BuT).
- Holds: ID or passport, tenancy agreement, birth certificates, and proof of income.
- Version A1: The family holds a **housing benefit notice (Wohngeldbescheid)**.
- Correction A2: “Der Brief ist eigentlich vom **Jobcenter**.” The family holds a **basic income support notice (Grundsicherungsbescheid)** and withdraws the earlier housing benefit notice.
- Version A0: The family has yet to receive a benefit notice (Leistungsbescheid).

**Case B, the Kovalenko family (second demo).** The family has just moved into a sublet. The main tenant refuses to sign the housing provider confirmation (Wohnungsgeberbestätigung).
- Goals: apply for **child benefit (Kindergeld)**, secure a **school place**, and open a **bank account**.
- Holds: ID or passport and birth certificate.
- Continuation B2, one week later: residence registration (Wohnsitzanmeldung) is complete and the family has received the **tax ID letter (Steuer-ID-Brief)**.

---

## Catalog questions

| # | Question | Expected result |
|---|---|---|
| K1 | Which services lead to goal *X*? | School trip support through housing benefit (Wohngeld) or child supplement (Kinderzuschlag) at the housing benefit office (Wohngeldstelle), through basic income support (Grundsicherung) at the Jobcenter, or through a direct Jobcenter assessment without ongoing benefits. |
| K2 | Which service issues document *D*? | Registration certificate (Meldebescheinigung) ← residence registration. Tax ID letter ← tax ID allocation, automatically triggered by first registration. |
| K3 | Which services does service *S* depend on indirectly through documents? | Child supplement → child benefit → tax ID allocation → residence registration. |
| K4 | Which benefits does a notice open up? | A basic income support notice opens BuT at the Jobcenter, Berlin-Ticket S and broadcast contribution exemption (Rundfunkbeitragsbefreiung). A housing benefit notice opens BuT at the housing benefit office and Berlin-Ticket S. Broadcast contribution exemption requires a separate basis. |
| K5 | Which services exclude or take priority over others? | Basic income support that includes housing costs excludes housing benefit. The graph flags child supplement and housing benefit for priority review. The Jobcenter performs that review. |
| K6 | What source supports a requirement or an edge? | Every requirement and rule edge has at least one source with a URL and retrieval date. |
| K7 | Which authority is responsible? | Every service has at least one responsible authority (`HANDLED_BY`). |
| K8 | Which contacts can help in an emergency or with an unresolved requirement? | Emergency and crisis contacts include 112, 110, TelefonSeelsorge, and Hilfetelefon. For unresolved residence status, migration counseling (Migrationsberatung) or the Welcome Center (Willkommenszentrum) can advise. |

## Case questions

| # | Question | Expected result |
|---|---|---|
| F1 | What steps does case A1 need, in what order, and with which authority? | The housing benefit or child supplement route for BuT school trips goes to the district housing benefit office. The housing benefit notice requirement is fulfilled. Curation confirmed three outstanding items: **school trip form Schul 174, proof of child benefit, and proof of school attendance**. |
| F2 | How does the plan change after correction A2? | The recommended route switches to BuT through basic income support at the **Jobcenter**. `SUPERSEDES` preserves the link to the earlier fact. |
| F3 | Which routes are available for case A0 without a notice? | (a) Child supplement and/or housing benefit → BuT at the housing benefit office. (b) Basic income support → BuT at the Jobcenter. (c) Direct Jobcenter assessment for low-income households without ongoing benefits. The plan includes priority and exclusion guidance. The responsible authority determines eligibility. |
| F4 | Which documents are missing overall, and what uses each one? | For case A0, route (a), both child supplement **and** housing benefit use the same proof of income. |
| F5 | Which steps can **start immediately**? | In case B, the family can start residence registration and submit the confirmation later, apply for a basic payment account (Basiskonto), and seek a school place through the school coordination office (Koordinierungsstelle). Curation also confirmed that the **paper child benefit application** can start before the tax IDs are available. The plan marks this as “startbar, Nachweis wird nachgereicht”. The IDs can follow and are generally required for the decision (KG 1, § 62/63 EStG). |
| F6 | Can case B start registration without a housing provider confirmation? | Yes. The plan includes the sourced instruction “fehlende Bestätigung der Meldebehörde mitteilen, Bestätigung nachreichen” (BMG/BMGVwV). |
| F7 | What changes in continuation B2? | Registration is complete and the case has the tax ID letter. The child benefit requirement is now fulfilled and the “Nachweis wird nachgereicht” notice disappears. |
| F8 | Which unresolved requirements generate follow-up questions? | An unanswered condition such as “Wohnt das Kind in Ihrem Haushalt?” shows its question in German or English. An unresolved residence status adds a counseling contact. |
| F9 | Which sources support the plan for case A1? | Each step has a navigable graph path to at least one source. |
| F10 | What changed in the saved case after a catalog update? | The app lists added, removed, and changed steps. The update uses `MERGE` to preserve case links to retained catalog entries. |
| F11 | What case data remains after “Alles löschen”? | The app removes the store directory and a restart opens an empty case. |

## Schema checks beyond database constraints

| # | Rule |
|---|---|
| S1 | Every `Service` has at least one `HANDLED_BY` edge. |
| S2 | Every `Requirement` has at least one `EvidenceTypeList` or `Condition` and at least one `Source`. |
| S3 | Every `EvidenceTypeList` contains at least one `DocumentType`. |
| S4 | At least one `Service` achieves each `Goal`. |
| S5 | The service → document → service dependency graph has no unmarked cycles (`ACYCLIC` check). |
| S6 | The unique ID constraint covers all catalog IDs, and all catalog nodes also carry `CatalogItem`. |
