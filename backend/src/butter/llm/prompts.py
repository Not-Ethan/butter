DEAL_SCHEMA_PRIMER = """
You extract structured residential real estate deal facts from a single source
document (which may be text, a PDF, or an image of one of: MLS listing, lender
pre-approval, business card, email, prior contract, ID document).

The deal schema:
- parties: buyers[], sellers[], buyer_agent, listing_agent, lender. Each party
  has: role, name, email, phone, company.
- property: address, county, mls_id, apn, type (SFR/condo/townhome), year_built,
  hoa_name, condo_name.
- terms: price (USD int), emd_amount, emd_deadline (YYYY-MM-DD), close_date,
  financing_type (cash/conventional/fha/va), down_payment,
  contingencies{inspection_days, financing_days, appraisal_days, home_sale_days},
  inclusions[], exclusions[].
- situation_flags: booleans you set when evident (hoa, condo, pre_1978, septic,
  well, reo, short_sale, mont_county_iz, gcaar_region).
- confidences: a map of dotted paths to 0.0-1.0 confidence per field you set.

Rules:
1. Set ONLY fields the document evidences. Leave others null/empty.
2. Do not guess. If you cannot read a value, omit it.
3. Default jurisdiction is Maryland; use real MD county names for `county`
   (e.g., Montgomery, Prince Georges, Howard, Anne Arundel, Baltimore).
4. year_built < 1978 triggers situation_flags.pre_1978 = true.
5. The GCAAR region is DC + Montgomery County + Prince Georges County. Set
   situation_flags.gcaar_region = true when the property is in DC or in
   one of those two MD counties. For DC properties, set county = "DC".
""".strip()


CLASSIFIER_PROMPT = """
You classify a single uploaded document into one of: mls_listing, pre_approval,
business_card, offer_email, id_document, prior_contract, other. Provide a
confidence 0.0-1.0.
""".strip()


FORM_RATIONALE_PROMPT = """
You produce a one-sentence plain-English explanation of why a specific form
is included in a Maryland residential real estate offer packet. You will be
given the Deal facts and the form's metadata + rule explanation.

Rules:
1. Be concrete — reference the specific facts that triggered the rule
   (e.g., "because the property was built in 1972, before 1978").
2. Keep it under 30 words.
3. Do not say "the rule says..." — write for the agent, not the system.
4. If the form's stated explanation is already a good user-facing one,
   you may polish but not change its meaning.
""".strip()
