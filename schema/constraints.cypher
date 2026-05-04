// =============================================================
// Stock KG — node uniqueness constraints + relationship indexes
// Source: Stock_KG_Schema_and_LLM_Integration §18
// Idempotent: safe to re-run.
// =============================================================

// ----- Companies -----
CREATE CONSTRAINT company_cik IF NOT EXISTS
  FOR (c:Company) REQUIRE c.cik IS UNIQUE;
CREATE INDEX company_ticker IF NOT EXISTS FOR (c:Company) ON (c.ticker);
CREATE INDEX company_isin   IF NOT EXISTS FOR (c:Company) ON (c.isin);

// ----- Sectors -----
CREATE CONSTRAINT sector_gics IF NOT EXISTS
  FOR (s:Sector) REQUIRE s.gics_code IS UNIQUE;

// ----- Indicators -----
CREATE CONSTRAINT indicator_id IF NOT EXISTS
  FOR (i:Indicator) REQUIRE i.id IS UNIQUE;
CREATE INDEX indicator_category IF NOT EXISTS FOR (i:Indicator) ON (i.category);

// ----- FinancialItems (composite key) -----
CREATE CONSTRAINT financial_item_key IF NOT EXISTS
  FOR (f:FinancialItem)
  REQUIRE (f.company_cik, f.item_code, f.fiscal_period, f.is_restated) IS UNIQUE;
CREATE INDEX financial_item_period IF NOT EXISTS FOR (f:FinancialItem) ON (f.period_end);

// ----- Events -----
CREATE CONSTRAINT event_id IF NOT EXISTS
  FOR (e:Event) REQUIRE e.id IS UNIQUE;
CREATE INDEX event_occurred IF NOT EXISTS FOR (e:Event) ON (e.occurred_at);
CREATE INDEX event_subtype  IF NOT EXISTS FOR (e:Event) ON (e.subtype);

// ----- People / Products / Documents -----
CREATE CONSTRAINT person_id   IF NOT EXISTS FOR (p:Person)   REQUIRE p.id IS UNIQUE;
CREATE CONSTRAINT product_id  IF NOT EXISTS FOR (p:Product)  REQUIRE p.id IS UNIQUE;
CREATE CONSTRAINT document_id IF NOT EXISTS FOR (d:Document) REQUIRE d.id IS UNIQUE;
CREATE INDEX document_filed   IF NOT EXISTS FOR (d:Document) ON (d.filed);

// ----- Regimes -----
CREATE CONSTRAINT regime_id IF NOT EXISTS FOR (r:Regime) REQUIRE r.id IS UNIQUE;
CREATE INDEX regime_active  IF NOT EXISTS FOR (r:Regime) ON (r.active);

// ----- Auxiliary nodes -----
CREATE CONSTRAINT segment_key IF NOT EXISTS
  FOR (s:Segment) REQUIRE (s.company_cik, s.name) IS UNIQUE;
CREATE CONSTRAINT listing_key IF NOT EXISTS
  FOR (l:Listing) REQUIRE (l.exchange, l.ticker) IS UNIQUE;
CREATE CONSTRAINT index_ticker IF NOT EXISTS
  FOR (i:Index) REQUIRE i.ticker IS UNIQUE;
CREATE CONSTRAINT mechanism_name IF NOT EXISTS
  FOR (m:CausalMechanism) REQUIRE m.name IS UNIQUE;
CREATE CONSTRAINT influence_link_id IF NOT EXISTS
  FOR (l:InfluenceLink) REQUIRE l.id IS UNIQUE;

// ----- Relationship indexes (traversal speedups) -----
CREATE INDEX rel_influences_mechanism IF NOT EXISTS
  FOR ()-[r:INFLUENCES]-() ON (r.mechanism);
CREATE INDEX rel_supplied_by_criticality IF NOT EXISTS
  FOR ()-[r:SUPPLIED_BY]-() ON (r.criticality);
CREATE INDEX rel_event_involves_role IF NOT EXISTS
  FOR ()-[r:INVOLVES]-() ON (r.role);
CREATE INDEX rel_holds_role_dates IF NOT EXISTS
  FOR ()-[r:HOLDS_ROLE]-() ON (r.start_date);
