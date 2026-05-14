# Real Estate Contract Composer — Design Spec

**Status:** draft, pre-implementation
**Date:** 2026-05-13
**Beachhead market:** Maryland residential purchase offers
**Primary user:** Licensed solo agents (with transaction coordinators as a secondary persona)

## Problem

In US residential real estate, the "contract" for a property sale is a packet of standardized forms — a state-association purchase agreement plus addenda, disclosures, and contingency removals. Each form requires the same party/property/term data, plus form-specific fields. Today, agents assemble these packets in zipForms (Lone Wolf TransactionDesk), which auto-merges party/property data across a transaction's forms but still requires manual entry of:

1. **Initial transaction setup** — typing all parties, property data, lender info from disparate sources (MLS, pre-approval letters, business cards, emails).
2. **Form selection** — knowing which addenda and disclosures the situation legally requires (HOA, condo, lead paint, county-specific notices, etc.). Agents frequently miss required forms and send them after-the-fact.
3. **Deal-specific fields** — price, EMD, dates, contingency periods, financing terms that don't auto-merge.

Assembling a single residential offer takes a typical agent 30–60 minutes of keying. This product compresses that to 2–3 minutes by automating the intake-→-selection-→-fill pipeline upstream of (or alongside) zipForms.

## Target user

**Primary:** Maryland-licensed solo residential agents. Members of MAR or GCAAR (DC-metro counties), already paying for zipForms via NAR membership. Comfortable enough with software to use Notion or DocuSign without help.

**Secondary:** Transaction coordinators handling packet assembly on behalf of agents at small brokerages.

**Beachhead rationale:** Maryland chosen because the founder has a friendly brokerage pilot available. Network access in a small, gossipy market beats raw TAM. Texas (TREC forms public) and California (largest market) are post-MD expansion targets.

## Functional scope

**In scope (v1.0):**
- Multimodal intake of deal facts: pasted text, uploaded PDFs, uploaded images
- Structured extraction into a typed `Deal` record with field-level provenance
- Conflict surfacing between sources; agent review/correct UI
- Rules-based form packet selection for MD residential purchase, with LLM-generated rationale
- Deterministic field-level fill of selected forms onto blank PDFs
- Review surface for filled forms with low-confidence highlights
- Download filled packet as zip of PDFs

**Out of scope (v1.0):**
- Negotiation strategy / pricing advice (UPL-adjacent, also out of scope philosophically)
- Final review / sign-off (agent must own; liability stays with them)
- Signature collection — defer to v1.1 (DocuSign integration)
- Post-execution lifecycle: contingency tracking, broker compliance audit, closing prep
- Client-facing communication / explainers
- Voice intake (defer to v1.5)
- Cross-deal entity resolution
- zipForms automation (defer to v1.2, only if pulled by user demand)
- States other than Maryland
- Transaction types other than residential purchase offers (listing agreements, leases, commercial deferred)

## Architecture overview

```
┌──────────────────────────────────────────────────────────────┐
│                     Agent's browser                          │
│  ┌──────────────────────────────────────────────────────┐    │
│  │  Web app (Next.js)                                   │    │
│  │  - Intake (paste/upload)                             │    │
│  │  - Review filled deal                                │    │
│  │  - Review form packet                                │    │
│  │  - Download filled PDFs                              │    │
│  └────────────────────────┬─────────────────────────────┘    │
└────────────────────────────┼─────────────────────────────────┘
                             │ HTTPS (Clerk-authed)
                             ▼
┌──────────────────────────────────────────────────────────────┐
│                  Backend (Python / FastAPI)                  │
│                                                              │
│  ┌────────────────┐  ┌────────────────┐  ┌───────────────┐   │
│  │ Intake         │─►│ Form selector  │─►│ Filler        │   │
│  │ extractor      │  │ (rules + LLM)  │  │ (deterministic│   │
│  │ (Claude)       │  │                │  │  PDF fill)    │   │
│  └────────────────┘  └────────────────┘  └───────────────┘   │
│           │                  │                  │            │
│           ▼                  ▼                  ▼            │
│  ┌──────────────────────────────────────────────────────┐    │
│  │  Postgres: deals, documents, packets, form defs,     │    │
│  │            per-agent uploaded blank PDFs (encrypted) │    │
│  └──────────────────────────────────────────────────────┘    │
│  ┌──────────────────────────────────────────────────────┐    │
│  │  Object storage (R2/S3): intake docs, filled PDFs    │    │
│  └──────────────────────────────────────────────────────┘    │
└──────────────────────────────────────────────────────────────┘
```

Three primary subsystems, each independently testable. Stable data contracts at every seam: `Deal`, `Packet`, `FilledForm`.

## Subsystem 1: Intake extraction pipeline

**Input:** Any mix of pasted text, uploaded PDFs (pre-approval letters, MLS sheets, prior contracts), uploaded images (business cards, MLS screenshots, photos of handwritten notes).

**Pipeline:**

1. **Per-document classify + extract.** One Claude call per artifact, run in parallel. System prompt holds the cached `Deal` schema + few-shot examples + MD-specific extraction notes. Per-call payload is just the artifact and an extraction instruction. Output: partial `DealFacts` via tool call, with per-field confidence.
2. **Merge.** Deterministic combination of partials. LLM intervenes only for cosmetic variations (nicknames, address formatting). Real conflicts (e.g., "John Smith" vs "Jonathan Q. Smith Jr.") are not silently resolved — they're surfaced to the agent with source attribution.
3. **Review.** Agent sees the merged `Deal` as a structured form. Yellow = conflict, orange = low confidence. Provenance per field. All fields editable.
4. **Validation.** Required fields for MD residential purchase enforced; intra-field consistency checks (dates ordered, EMD reasonable %, financing matches lender presence).

**`Deal` schema (sketch):**
```
Deal {
  parties: { buyers[], sellers[], buyer_agent, listing_agent, lender }
  property: { address, county, mls_id, apn, type, year_built,
              hoa, condo, septic, well, pre_1978 }
  terms:    { price, emd_amount, emd_deadline, close_date,
              financing_type, down_payment,
              contingencies{inspection, financing, appraisal, home_sale},
              inclusions[], exclusions[] }
  situation_flags: { reo, short_sale, mont_county_iz, gcaar_region, ... }
  provenance: { per-field source_doc_id, extracted_value, agent_override }
}
```

**Key choices:**
- **Tool use + prompt caching.** Schema + examples are a cached prefix (~5–8k tokens). Per-call variable content is the artifact. Cache hit rate >90% expected after first run; keeps cost in cents per deal.
- **One call per doc, then merge.** Smaller context per call = better accuracy, parallelism, and debugging. Merge is mostly deterministic.
- **Surface conflicts, never resolve silently.** Eliminates "confidently wrong" failures.
- **Provenance everywhere.** Powers review UI, audit trail for liability, dataset for future model improvements.

## Subsystem 2: Form templates + selection

**Form template = 3 YAMLs + 1 PDF:**

| Artifact | Contents | Source |
|---|---|---|
| `form.yaml` | Name, source (MAR/GCAAR/federal/county), version, effective dates | Form ops engineer |
| `selection.yaml` | When this form is required vs. recommended (rules over `situation_flags`) | Form ops engineer |
| `field_map.yaml` | Each PDF field → Deal data path + transform | Form ops engineer |
| `blank.pdf` | The blank acroform PDF | Agent-uploaded for MAR/GCAAR (tier 3); shipped for federal/state (tiers 1–2) |

The YAMLs are versioned in the DB. Blank PDFs are stored per-account for tier-3 forms (encrypted at rest).

**Selection engine:** Rules-first, LLM-second.

- Hand-authored rules in `selection.yaml` evaluate against `Deal.situation_flags` and produce `required[]` and `recommended[]` lists.
- A small expression language for rules: boolean ops, comparisons, date math, list membership. No arbitrary code execution.
- Conflicts (e.g., MAR contract vs. GCAAR contract) resolved by `conflicts_with` declarations + property county.
- LLM does *not* remove required forms. It only generates human-readable rationale per form ("Required because property year_built = 1972, federal lead paint statute") and flags anomalies ("HOA addendum added but no HOA flag — verify").

**Filler:** Deterministic. Given `Deal` + selected `Form[]`, evaluate field maps, apply transforms and fallbacks, fill acroform fields with `pypdf`. No LLM in the fill step — same Deal + same template = byte-identical output every time. Matters for liability and testing.

**MD v1 form library scope:** ~25 forms across four tiers (must-have, situational, county/DC-metro, nice-to-have). Roughly 2 person-weeks of form ops to seed.

**Internal tooling to build alongside:**
- PDF field inspector (auto-drafts `field_map.yaml` from a blank PDF for engineer correction)
- Form test harness (fixture Deal + form → CI regression on filled PDF)
- Rules linter (dead rules, unused situation flags)

## Subsystem 3: Output

**v1.0 — PDF download.** Agent reviews packet → clicks Download → gets a zip of filled PDFs. Uses them with whatever signing tool they prefer (DocuSign, Authentisign in zipForms, etc.).

**v1.1 — DocuSign integration.** "Send for signature" button uses DocuSign API to upload filled PDFs, apply pre-configured signature templates (one-time per form), route to parties in correct order. Returns signed PDFs.

**v1.2 (optional) — zipForms browser extension.** Manifest V3 Chrome extension. Server-driven fill plans (selectors live in DB, updateable without re-shipping). Visible automation. Manual pause/resume on failure. No credential storage. Builds only if user demand justifies the ongoing fragility cost.

## Form sourcing strategy

Maryland forms split into three tiers by source:

| Tier | Examples | Ship by us? |
|---|---|---|
| **Tier 1: federal** | Lead-Based Paint Disclosure, HUD-1, Closing Disclosure | Yes |
| **Tier 2: state-issued** | MD Residential Property Disclosure (RP § 10-702), county-mandated notices (Mont County IZ) | Yes, per-form verification |
| **Tier 3: association copyrighted** | MAR Residential Contract of Sale + addenda, GCAAR Regional Sales Contract + addenda | No — agent uploads from their zipForms subscription |

**v0 + v1.0 sourcing model:** Agents upload tier-3 blanks once during onboarding. Stored per-account, encrypted, never shared. Tier-1 and tier-2 forms ship with the product.

**Licensing:** Pursuing direct MAR/GCAAR licensing is not realistic pre-traction. Defer until the product has ~hundreds of paying users to bring to the table.

## Tech stack

| Layer | Choice | Rationale |
|---|---|---|
| Frontend | Next.js (React + TS) on Vercel | Standard, good DX for upload/review UIs |
| Backend | Python + FastAPI on Fly.io or Railway | Anthropic SDK best in Python; pipeline naturally async/multi-step |
| AI | Claude Sonnet 4.6 default, Opus 4.7 for hard extractions / merge tiebreaking | Sonnet handles structured extraction well at lower cost; aggressive prompt caching for schema prefixes |
| Database | Postgres on Neon or Supabase | Boring. JSONB columns for `Deal` and `FilledForm` give schema flexibility while we iterate |
| Object storage | Cloudflare R2 | Intake docs + filled PDFs |
| Auth | Clerk | Solo agents; email/password + Google |
| PDF tooling | `pypdf` for read/fill of acroforms | TREC and most MAR forms have proper acroform fields |
| Background jobs | Inline async for v1.0 (extractions are seconds); queue (e.g., RQ) later if needed | YAGNI; the pipeline is fast enough to run synchronously per request |

**Deliberate non-choices:**
- No vector DB in v1.0. Form selection is rules + LLM, not retrieval.
- No microservices. Single FastAPI app.
- No DocuSign integration in v1.0 (defer to v1.1).
- No browser extension in v1.0 (defer to v1.2 or never).

## Testing strategy

- **Per-doc extraction accuracy**: a labeled corpus of real MD intake artifacts (pre-approvals, MLS sheets, business cards, etc.) with expected `DealFacts` output. Run as CI eval, track precision/recall per field over model versions.
- **Merge step**: snapshot tests — given partials X and Y, expect deal Z (with surfaced conflicts).
- **Selection engine**: rules linter (dead rules, unused flags) + a per-form test deck (fixture Deals → expected required/recommended lists). Dedicated test suite for MD/GCAAR county routing.
- **Filler**: golden-file tests — fixture Deal + form template → expected filled PDF bytes (PDF normalized to ignore metadata/timestamps). Catches regressions when schemas or transforms change.
- **End-to-end**: a handful of full intake → packet scenarios using fixture artifacts, asserting on final field values.
- No live LLM in unit tests; mock Claude responses against recorded fixtures.

## Security and PII

The product handles sensitive PII (party names, contact info, SSN-adjacent financial details on pre-approvals, property addresses, deal terms). Posture:

- **Encryption at rest** for all user-uploaded artifacts and per-agent blank PDFs (R2 SSE; Postgres column-level for sensitive fields)
- **Encryption in transit** (TLS everywhere)
- **Per-agent data isolation** — Postgres row-level security tied to Clerk user ID; storage objects prefixed by agent ID with signed-URL access only
- **PII minimization in logs and prompts**: never log full document contents; never include client SSNs in any prompt (extraction rejects them as a category)
- **Retention**: raw intake artifacts retained 90 days then auto-deleted; filled PDFs retained until agent deletes the deal
- **No training on user data** — Anthropic API calls are not used for model training; spec this in user-facing privacy policy

A formal SOC 2 / state-level data protection compliance posture is out of scope for v0/v1.0. Acknowledged as a v2+ concern once we have brokerage-level customers.

## Phased roadmap

| Phase | Capability | Audience | Source |
|---|---|---|---|
| **v0** | Full intake → selection → PDF fill pipeline; agent-uploaded blanks for tier-3 | Private beta (~10–50 friendly agents, recruited via the brokerage pilot relationship) | Manual onboarding per agent |
| **v1.0** | Same product, public signup | GA, solo MD agents | Self-serve onboarding incl. form upload wizard |
| **v1.1** | DocuSign API integration | Same | Adds end-to-end signing loop |
| **v1.2** | (Optional) zipForms extension | Same | Only if user demand justifies fragility |
| **v2** | CA + TX expansion; voice intake; counter-offer iteration | Same | New form libraries, new selection rules |

## Risks and open questions

| Risk | Mitigation |
|---|---|
| MAR/GCAAR copyright pushback before traction | Stay in agent-upload model; never distribute blanks at scale until licensed; reach out to MAR informally early to gauge posture |
| Form revisions break field maps | Version templates; test harness flags regressions before users see them; budget for ongoing form-ops work |
| LLM extraction errors on edge-case docs | Conflict UI + per-field confidence + agent review surface; never auto-finalize |
| zipForms UI changes (if/when we build extension) | Server-driven selectors; smoke tests; manual pause/resume fallback |
| GCAAR routing edge cases (Mont/PG/DC counties) | Dedicated selection-rule test suite for county routing |
| E&O coverage gaps for users | Stay close to MAR forms (agent-uploaded blanks ≈ same forms agent would use in zipForms); never custom-draft |
| Agent doesn't bother uploading blank PDFs | Onboarding flow walks through it once; pre-seed tier-1/2 so they get immediate value before tier-3 setup |

## Out of scope (explicit list)

- Listing agreements, lease agreements, commercial contracts
- States other than Maryland
- Post-execution lifecycle (contingency tracking, compliance audit, closing prep)
- Negotiation/strategy advice
- Client communication / explainer surfaces
- KYC / identity verification on uploaded IDs
- Cross-deal entity resolution
- Voice intake
- Mobile-native apps (web responsive only)
