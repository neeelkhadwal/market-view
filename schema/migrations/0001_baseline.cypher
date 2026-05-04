// Migration 0001 — baseline schema.
// Applies the constraints + indexes defined in schema/constraints.cypher.
// Migrations are tracked in the (:_SchemaVersion) singleton node.

// Apply constraints
:source schema/constraints.cypher

// Record migration
MERGE (v:_SchemaVersion {id: "market-view"})
ON CREATE SET v.version = 1, v.applied_at = datetime()
ON MATCH  SET v.version = CASE WHEN v.version < 1 THEN 1 ELSE v.version END,
              v.applied_at = CASE WHEN v.version < 1 THEN datetime() ELSE v.applied_at END;
