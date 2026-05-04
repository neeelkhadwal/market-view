# market-view

A queryable property graph of the equity universe + an LLM orchestration layer that answers multi-hop, explainable financial questions with citations.

> **Status:** Phase 0 — skeleton. See [docs/](docs/) for the architecture and ADRs.

Hosted demo (after Phase 4): [neeelkhadwal.github.io/market-view](https://neeelkhadwal.github.io/market-view/)

## What it does (when finished)

- Stores companies, sectors, indicators, financial statement items, events, people, products, and macro regimes as a property graph (Neo4j).
- Connects them via 5 edge families: structural, inter-company, causal-influence (regime-conditioned), event-link, and provenance.
- Answers questions like "why is NVDA down today?" or "what's my Hormuz exposure?" through 6 templated reasoning patterns over the graph, composed into natural language by an LLM, with every claim citing a source document.

## What it deliberately is not

- Not a price forecaster.
- Not a trading system.
- Not an unconstrained chatbot — the LLM is restricted to a finite set of tested patterns.

## Quickstart (local)

```bash
# 1. Bring up the local stack (Neo4j + Postgres+Timescale+pgvector + MinIO)
docker compose up -d

# 2. Install Python deps
uv sync                          # or: pip install -e ".[dev]"

# 3. Apply schema constraints
python -m kg.bootstrap

# 4. Run tests
pytest

# 5. Start the API
uvicorn api.main:app --reload
# → http://localhost:8000/health
```

See [docs/quickstart.md](docs/quickstart.md) for the hosted-free-tier setup (Neo4j AuraDB Free + Supabase + Cloudflare R2 + Hugging Face Spaces + GitHub Pages).

## Architecture

[docs/architecture.md](docs/architecture.md) — full diagram + free-tier deployment plan.

[docs/adr/0001-architecture-baseline.md](docs/adr/0001-architecture-baseline.md) — the architecture decisions for v0.

## Repo layout

| Path | Purpose |
|---|---|
| `schema/` | Cypher constraints + node listing + migrations + seed YAML |
| `ingestion/` | Source-specific workers (EDGAR, FRED, Treasury, news), each runnable as a GitHub Actions cron |
| `kg/` | Neo4j client, repositories per entity type, the 6 templated query patterns |
| `orchestrator/` | The 6-stage pipeline (intent → params → query → enrich → compose → verify) |
| `llm/` | Provider-pluggable client, versioned prompts |
| `api/` | FastAPI surface (`/ask`, `/query/{pattern}`, `/health`) |
| `eval/` | Benchmark + adversarial question sets, runner, metrics |
| `ui/` | Next.js UI (static export → GitHub Pages) |
| `docs/` | MkDocs site → published to GitHub Pages |

## License

[Apache-2.0](LICENSE).
