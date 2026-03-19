"""
Parallax — Streamlit MVP Dashboard

Displays the top market opportunities ranked by composite score.
Queries the FastAPI backend at PARALLAX_API_URL (default: http://localhost:8000).

Run with:  uv run streamlit run dashboard/app.py
"""
import os
from datetime import datetime

import httpx
import streamlit as st

API_BASE = os.environ.get("PARALLAX_API_URL", "http://localhost:8000")
DASHBOARD_URL = f"{API_BASE}/api/v1/dashboard"

st.set_page_config(
    page_title="Parallax — Market Intelligence",
    page_icon="📡",
    layout="wide",
)

st.title("📡 Parallax — Market Opportunity Intelligence")
st.caption(f"Data from: `{API_BASE}`")


@st.cache_data(ttl=300)
def fetch_dashboard() -> dict | None:
    try:
        resp = httpx.get(DASHBOARD_URL, timeout=10.0)
        resp.raise_for_status()
        return resp.json()
    except Exception as exc:
        return None


# ── Fetch data ─────────────────────────────────────────────────────────────────
with st.spinner("Loading opportunities…"):
    data = fetch_dashboard()

if data is None:
    st.warning(
        "⚠️ Could not reach the Parallax API. "
        "Start the backend with `uv run python -m parallax.main` and reload."
    )
    st.stop()

# ── KPI row ────────────────────────────────────────────────────────────────────
col1, col2, col3, col4 = st.columns(4)
col1.metric("Topics Tracked", data.get("total_topics_tracked", 0))
col2.metric("Top Opportunities", len(data.get("top_opportunities", [])))

healthy_sources = sum(
    1 for s in data.get("source_health", {}).values() if s.get("status") == "healthy"
)
col3.metric("Healthy Sources", healthy_sources)

last_run = data.get("last_scoring_run")
col4.metric(
    "Last Score Run",
    last_run[:16].replace("T", " ") if last_run else "—",
)

st.divider()

# ── Opportunity table ──────────────────────────────────────────────────────────
opportunities = data.get("top_opportunities", [])

if not opportunities:
    st.info("No scored opportunities yet. Run a collection cycle to populate data.")
else:
    st.subheader(f"🏆 Top {len(opportunities)} Opportunities")

    # Build display rows
    rows = []
    for i, opp in enumerate(opportunities, start=1):
        scores = opp.get("component_scores", {})
        rows.append(
            {
                "Rank": i,
                "Topic": opp["topic_name"],
                "Slug": opp["topic_slug"],
                "Category": opp.get("category") or "—",
                "Score": round(opp["composite_score"], 1),
                "Confidence": f"{opp['confidence']:.0%}",
                "Growth": opp.get("growth_class") or "—",
                "Speed": opp.get("speed_class") or "—",
                "Sources": opp["source_count"],
                "Velocity": round(scores.get("trend_velocity", 0), 1),
                "Accel": round(scores.get("acceleration", 0), 1),
                "Sentiment": round(scores.get("sentiment_score", 0), 1),
            }
        )

    import pandas as pd

    df = pd.DataFrame(rows).set_index("Rank")

    # Colour the Score column
    st.dataframe(
        df.style.background_gradient(subset=["Score"], cmap="YlGn"),
        use_container_width=True,
        height=min(600, 50 + 35 * len(rows)),
    )

# ── Source health sidebar ──────────────────────────────────────────────────────
with st.sidebar:
    st.header("Source Health")
    source_health = data.get("source_health", {})
    if not source_health:
        st.caption("No source health data yet.")
    else:
        for source, health in source_health.items():
            status = health.get("status", "unknown")
            icon = {"healthy": "🟢", "degraded": "🟡", "down": "🔴"}.get(status, "⚪")
            st.markdown(f"{icon} **{source}** — {status}")
            if avg_ms := health.get("avg_response_ms"):
                st.caption(f"  Avg: {avg_ms:.0f} ms")
            failures = health.get("consecutive_failures", 0)
            if failures:
                st.caption(f"  ⚠️ {failures} consecutive failures")

    st.divider()
    if st.button("🔄 Refresh"):
        st.cache_data.clear()
        st.rerun()
