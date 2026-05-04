// =============================================================
// Stock KG — node + edge type reference (commentary only)
// Source: Stock_KG_Schema_and_LLM_Integration §19
// This file is documentation; constraints live in constraints.cypher.
// =============================================================

// =================================================
// NODES
// =================================================

// (:Company {
//   cik, ticker, isin, name, exchange, country, currency,
//   founded:DATE, ipo_date:DATE, fiscal_year_end,
//   status,                  // ACTIVE | DELISTED | ACQUIRED | BANKRUPT | PRIVATE
//   market_cap_usd, shares_outstanding, last_updated:DATETIME
// })

// (:Sector {
//   gics_code,               // PK
//   name,
//   level                    // SECTOR | INDUSTRY_GROUP | INDUSTRY | SUB_INDUSTRY
// })

// (:Indicator {
//   id,                      // PK
//   name,
//   category,                // MACRO | POLICY | GEOPOLITICAL | INDUSTRY |
//                            // NARRATIVE | TECHNICAL | FLOW | EXOGENOUS
//   subcategory, unit, frequency, source,
//   observability,           // DIRECT | DERIVED | INFERRED
//   reversibility,           // REVERSIBLE | STICKY | IRREVERSIBLE
//   sign_stable:BOOL,
//   current_value:FLOAT, current_value_date:DATE,
//   prior_value:FLOAT, ts_db_handle
// })

// (:FinancialItem {
//   company_cik, ticker, item_code, item_name,
//   fiscal_period, period_start:DATE, period_end:DATE, reported_date:DATE,
//   value:FLOAT, currency, is_restated:BOOL
// })

// (:Event {
//   id,                      // PK
//   subtype,                 // EARNINGS_RELEASE | GUIDANCE_UPDATE |
//                            // MA_ANNOUNCEMENT | REGULATORY_ACTION |
//                            // EXECUTIVE_CHANGE | PRODUCT_LAUNCH |
//                            // LITIGATION | MACRO_RELEASE |
//                            // NEWS_GENERIC | GEOPOLITICAL | NATURAL
//   occurred_at:DATETIME, reported_at:DATETIME,
//   source, source_url, headline, summary,
//   surprise, market_impact_inferred, confidence:FLOAT
// })

// (:Person   {id, full_name, date_of_birth:DATE, nationality})
// (:Product  {id, name, category, released:DATE, status})
// (:Regime   {id, name, category, active:BOOL, started:DATE, ended:DATE})
// (:Document {id, type, form, filed:DATE, accession, url})
// (:Segment  {company_cik, name})
// (:CausalMechanism {name})
// (:Listing  {ticker, exchange})
// (:Index    {ticker, name})
// (:InfluenceLink {id, sign:INT, magnitude:FLOAT, ...})  // reified influence

// =================================================
// EDGE TYPES
// =================================================

// --- Categorical / structural ---
//   [:BELONGS_TO]            Company → Sector
//   [:CHILD_OF]              Sector  → Sector
//   [:SECONDARY_EXPOSURE]    Company → Sector  {revenue_share, year}
//   [:HAS_LISTING]           Company → Listing
//   [:HAS_SEGMENT]           Company → Segment
//   [:INCLUDED_IN]           Company → Index   {weight, added, removed}
//   [:OWNS_SUBSIDIARY]       Company → Company
//   [:HOLDS_ROLE]            Person  → Company {role, start_date, end_date}
//   [:PRODUCES]              Company → Product
//   [:FORMERLY_KNOWN_AS]     Company → CompanyAlias
//   [:REPORTS]               Segment → FinancialItem

// --- Inter-company ---
//   [:SUPPLIED_BY]           Company → Company {relationship_type, criticality,
//                                               revenue_share_of_supplier, since,
//                                               source, confidence}
//   [:HAS_CUSTOMER]          Company → Company {revenue_share, year, ...}
//   [:COMPETES_WITH]         Company|Product → Company|Product {market, intensity,
//                                               market_share_subject, market_share_object}
//   [:PARTNERS_WITH]         Company → Company
//   [:LICENSES_FROM]         Company → Company
//   [:JV_WITH]               Company → Company

// --- Causal-influence ---
//   [:INFLUENCES]            Indicator → Indicator | Company | Sector
//                            {sign, magnitude, lag_days_median, lag_days_p10,
//                             lag_days_p90, mechanism, mechanism_text,
//                             regime_magnitudes:MAP, confidence,
//                             calibration_window, last_calibrated}
//   [:DIRECTLY_AFFECTS]      Event → Company | Sector  {magnitude, lag_days}
//   [:AMPLIFIES]             Regime → InfluenceLink    {magnitude}
//   [:INHIBITS]              Regime → InfluenceLink    {magnitude}
//   [:CO_ACTIVE_WITH]        Regime → Regime

// --- Temporal / event-link ---
//   [:UPDATES]               Event → Indicator
//   [:CITES]                 Event → Indicator
//   [:INVOLVES]              Event → Company | Person | Product   {role}
//   [:TRIGGERED]             Event → Event
//   [:RESOLVED_BY]           Event → Event
//   [:VIA_MECHANISM]         Event → CausalMechanism
//   [:PRECEDED_BY]           Event → Event

// --- Provenance ---
//   [:SOURCED_FROM]          any   → Document
//   [:REPORTED_IN]           Event → Document
//   [:DERIVED_FROM]          Indicator → Indicator
//   [:RESTATES]              FinancialItem → FinancialItem  {restated_date,
//                                                            restatement_reason}
