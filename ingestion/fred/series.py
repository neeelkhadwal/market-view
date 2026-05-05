"""FRED time-series adapter.

For every indicator in the seed catalogue whose `source` starts with `FRED:`,
fetch observations from `observation_start` (max(latest stored ts + 1 day,
configured backfill window)) to today, and upsert into
`indicator_observations`. Refresh `Indicator.latest_value` /
`Indicator.latest_value_asof` in Neo4j once per series.

FRED returns "." for missing values; we drop those rather than insert NaN."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from ingestion.base import BaseAdapter, RateLimiter, http_retry
from kg.seed import load_seeds

OBSERVATIONS_URL = "https://api.stlouisfed.org/fred/series/observations"

_LATEST_TS = """
SELECT MAX(ts)::date AS latest FROM indicator_observations WHERE indicator_id = %s
"""

_INSERT_OBS = """
INSERT INTO indicator_observations (indicator_id, ts, value, source)
VALUES (%s, %s, %s, %s)
ON CONFLICT (indicator_id, ts) DO NOTHING
"""

_UPDATE_INDICATOR_LATEST = """
MATCH (i:Indicator {id: $id})
SET i.latest_value = $value, i.latest_value_asof = $asof
"""


def _fred_series_id(source: str | None) -> str | None:
    """Extract `XXX` from `FRED:XXX`. Return None for non-FRED sources."""
    if not source or not source.startswith("FRED:"):
        return None
    return source.split(":", 1)[1].strip()


class FredAdapter(BaseAdapter):
    name = "fred"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._limiter = RateLimiter(self.settings.fred_request_per_minute / 60.0)

    def _start_date(self, indicator_id: str) -> str:
        row = self.pg.fetchone(_LATEST_TS, (indicator_id,))
        latest = row["latest"] if row else None
        if latest is None:
            return self.settings.backfill_start_indicators
        return (latest + timedelta(days=1)).isoformat()

    @http_retry()
    def _fetch_observations(self, series_id: str, observation_start: str) -> list[dict[str, Any]]:
        if not self.settings.fred_api_key:
            raise RuntimeError("FRED_API_KEY is not set; cannot call FRED")
        self._limiter.wait()
        params = {
            "series_id": series_id,
            "api_key": self.settings.fred_api_key,
            "file_type": "json",
            "observation_start": observation_start,
        }
        r = self.http.get(OBSERVATIONS_URL, params=params)
        r.raise_for_status()
        obs = r.json().get("observations", [])
        return [o for o in obs if isinstance(o, dict)]

    def run(self) -> dict[str, int]:
        if not self.settings.fred_api_key:
            self.log.warning("fred_api_key_missing", action="skipping")
            return {"series": 0, "observations": 0, "skipped_no_key": 1}

        bundle = load_seeds()
        series = [(i["id"], _fred_series_id(i.get("source"))) for i in bundle.indicators]
        series = [(iid, sid) for iid, sid in series if sid]
        self.log.info("fred_series_universe", count=len(series))

        total_obs = 0
        for indicator_id, series_id in series:
            start = self._start_date(indicator_id)
            try:
                obs = self._fetch_observations(series_id, start)
            except Exception as e:
                self.log.warning(
                    "fred_fetch_failed", indicator=indicator_id, series=series_id, error=str(e)
                )
                continue

            rows: list[tuple[str, date, float, str]] = []
            latest_value: float | None = None
            latest_asof: str | None = None
            for o in obs:
                if o.get("value") in (None, ".", ""):
                    continue
                try:
                    val = float(o["value"])
                except (TypeError, ValueError):
                    continue
                ts = datetime.strptime(o["date"], "%Y-%m-%d").date()
                rows.append((indicator_id, ts, val, f"FRED:{series_id}"))
                latest_value, latest_asof = val, o["date"]

            if rows:
                self.pg.executemany(_INSERT_OBS, rows)
                total_obs += len(rows)

            if latest_value is not None:
                with self.kg.session() as s:
                    s.run(
                        _UPDATE_INDICATOR_LATEST,
                        id=indicator_id,
                        value=latest_value,
                        asof=latest_asof,
                    )

            self.log.info(
                "fred_series_ingested",
                indicator=indicator_id,
                series=series_id,
                start=start,
                rows=len(rows),
            )

        self.log.info("fred_done", series=len(series), observations=total_obs)
        return {"series": len(series), "observations": total_obs}
