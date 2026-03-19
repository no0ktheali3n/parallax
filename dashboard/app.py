"""
Parallax — Streamlit Dashboard

Pages:
  1. Opportunities    — ranked table with score gradient
  2. Heatmap          — demand vs. competition scatter
  3. Trend Explorer   — per-topic time-series + component breakdown
  4. Source Health    — live status grid for all collectors

Run with:  uv run streamlit run dashboard/app.py
"""
import os
from datetime import datetime

import httpx
import streamlit as st

API_BASE = os.environ.get("PARALLAX_API_URL", "http://localhost:8000")

st.set_page_config(
    page_title="Parallax — Market Intelligence",
    page_icon="📡",
    layout="wide",
)


# ── API helpers ────────────────────────────────────────────────────────────────

@st.cache_data(ttl=300)
def _get(path: str, params: dict | None = None) -> dict | list | None:
    try:
        resp = httpx.get(f"{API_BASE}{path}", params=params, timeout=10.0)
        resp.raise_for_status()
        return resp.json()
    except Exception:
        return None


def fetch_dashboard() -> dict | None:
    return _get("/api/v1/dashboard")


def fetch_heatmap(category: str | None = None) -> list | None:
    params = {"category": category} if category else None
    return _get("/api/v1/scores/heatmap", params)


def fetch_trends(topic_slug: str, days: int = 90, granularity: str = "day") -> dict | None:
    return _get("/api/v1/trends", {"topic_slug": topic_slug, "days": days, "granularity": granularity})


def fetch_sources() -> dict | None:
    return _get("/api/v1/sources")


def fetch_topics() -> list | None:
    return _get("/api/v1/topics", {"limit": 200})


# ── Navigation ─────────────────────────────────────────────────────────────────

page = st.sidebar.radio(
    "Navigate",
    ["🏆 Opportunities", "🗺️ Heatmap", "📈 Trend Explorer", "🔧 Source Health"],
    label_visibility="collapsed",
)

st.sidebar.divider()
st.sidebar.caption(f"API: `{API_BASE}`")
if st.sidebar.button("🔄 Refresh"):
    st.cache_data.clear()
    st.rerun()


# ── Shared: KPI banner (dashboard data) ───────────────────────────────────────

dashboard = fetch_dashboard()

if dashboard is None:
    st.warning(
        "⚠️ Could not reach the Parallax API. "
        "Start the backend with `uv run uvicorn parallax.main:app` and reload."
    )
    st.stop()

c1, c2, c3, c4 = st.columns(4)
c1.metric("Topics Tracked", dashboard.get("total_topics_tracked", 0))
c2.metric("Top Opportunities", len(dashboard.get("top_opportunities", [])))
healthy = sum(1 for s in dashboard.get("source_health", {}).values() if s.get("status") == "healthy")
c3.metric("Healthy Sources", healthy)
last_run = dashboard.get("last_scoring_run")
c4.metric("Last Score Run", last_run[:16].replace("T", " ") if last_run else "—")

st.divider()


# ══════════════════════════════════════════════════════════════════════════════
# PAGE 1 — Opportunities
# ══════════════════════════════════════════════════════════════════════════════

if page == "🏆 Opportunities":
    st.title("🏆 Market Opportunities")

    opps = dashboard.get("top_opportunities", [])
    if not opps:
        st.info("No scored opportunities yet. Run a collection cycle to populate data.")
        st.stop()

    # Filters
    col_f1, col_f2, col_f3 = st.columns(3)
    categories = sorted({o.get("category") for o in opps if o.get("category")})
    growth_classes = sorted({o.get("growth_class") for o in opps if o.get("growth_class")})

    sel_cat = col_f1.selectbox("Category", ["All"] + categories)
    sel_gc = col_f2.selectbox("Growth class", ["All"] + growth_classes)
    min_conf = col_f3.slider("Min confidence", 0.0, 1.0, 0.0, 0.05)

    filtered = [
        o for o in opps
        if (sel_cat == "All" or o.get("category") == sel_cat)
        and (sel_gc == "All" or o.get("growth_class") == sel_gc)
        and o.get("confidence", 0.0) >= min_conf
    ]

    st.caption(f"Showing {len(filtered)} of {len(opps)} opportunities")

    import pandas as pd

    rows = []
    for i, opp in enumerate(filtered, 1):
        sc = opp.get("component_scores", {})
        rows.append({
            "Rank": i,
            "Topic": opp["topic_name"],
            "Slug": opp["topic_slug"],
            "Category": opp.get("category") or "—",
            "Score": round(opp["composite_score"], 1),
            "Confidence": f"{opp['confidence']:.0%}",
            "Growth": opp.get("growth_class") or "—",
            "Speed": opp.get("speed_class") or "—",
            "Sources": opp["source_count"],
            "Velocity": round(sc.get("trend_velocity", 0), 1),
            "Accel": round(sc.get("acceleration", 0), 1),
            "Sentiment": round(sc.get("sentiment_score", 0), 1),
        })

    df = pd.DataFrame(rows).set_index("Rank")
    st.dataframe(
        df.style.background_gradient(subset=["Score"], cmap="YlGn"),
        use_container_width=True,
        height=min(600, 50 + 35 * len(rows)),
    )


# ══════════════════════════════════════════════════════════════════════════════
# PAGE 2 — Heatmap
# ══════════════════════════════════════════════════════════════════════════════

elif page == "🗺️ Heatmap":
    st.title("🗺️ Demand vs. Competition Heatmap")
    st.caption("X-axis = competition inverse (higher = less crowded). Y-axis = volume significance. Size = confidence. Color = composite score.")

    import pandas as pd

    opps = dashboard.get("top_opportunities", [])
    categories = sorted({o.get("category") for o in opps if o.get("category")})
    sel_cat = st.selectbox("Filter by category", ["All"] + categories)

    points = fetch_heatmap(sel_cat if sel_cat != "All" else None)

    if not points:
        st.info("No heatmap data available yet.")
        st.stop()

    df = pd.DataFrame(points)

    try:
        import plotly.express as px

        fig = px.scatter(
            df,
            x="competition_inverse",
            y="volume_significance",
            size="confidence",
            color="composite_score",
            hover_name="topic_name",
            hover_data={"growth_class": True, "category": True,
                        "composite_score": ":.1f", "confidence": ":.2f"},
            color_continuous_scale="YlGn",
            labels={
                "competition_inverse": "Competition Inverse (higher = less crowded)",
                "volume_significance": "Volume Significance (demand)",
                "composite_score": "Composite Score",
            },
            title="Market Opportunity Heatmap",
        )
        fig.add_vrect(x0=60, x1=100, fillcolor="green", opacity=0.05,
                      annotation_text="Target Zone", annotation_position="top left")
        fig.update_layout(height=550)
        st.plotly_chart(fig, use_container_width=True)

    except ImportError:
        # Fallback: plain table if plotly not installed
        st.dataframe(df[["topic_name", "composite_score", "volume_significance",
                          "competition_inverse", "confidence", "growth_class"]],
                     use_container_width=True)

    st.dataframe(df[["topic_slug", "composite_score", "volume_significance",
                      "competition_inverse", "confidence"]].sort_values(
                          "composite_score", ascending=False),
                 use_container_width=True, height=300)


# ══════════════════════════════════════════════════════════════════════════════
# PAGE 3 — Trend Explorer
# ══════════════════════════════════════════════════════════════════════════════

elif page == "📈 Trend Explorer":
    st.title("📈 Trend Explorer")

    topics = fetch_topics()
    if not topics:
        st.info("No topics available.")
        st.stop()

    import pandas as pd

    topic_options = {t["name"]: t["slug"] for t in topics}
    selected_name = st.selectbox("Select topic", list(topic_options.keys()))
    selected_slug = topic_options[selected_name]

    col_d, col_g = st.columns(2)
    days = col_d.slider("Days of history", 7, 365, 90, 7)
    granularity = col_g.selectbox("Granularity", ["day", "week", "month"])

    trend = fetch_trends(selected_slug, days=days, granularity=granularity)

    if trend is None or not trend.get("timestamps"):
        st.info(f"No signal history for **{selected_name}** in the last {days} days.")
    else:
        timestamps = pd.to_datetime(trend["timestamps"], utc=True)
        values = trend["values"]

        # Overall trend chart
        st.subheader("Aggregate Signal Trend")
        df_main = pd.DataFrame({"date": timestamps, "value": values}).set_index("date")
        st.line_chart(df_main, use_container_width=True)

        # Per-source breakdown
        source_breakdown = trend.get("source_breakdown", {})
        if source_breakdown:
            st.subheader("By Source")
            df_sources = pd.DataFrame(
                {src: vals for src, vals in source_breakdown.items()},
                index=timestamps,
            )
            st.line_chart(df_sources, use_container_width=True)

    # Component score breakdown for this topic
    opps = dashboard.get("top_opportunities", [])
    topic_opp = next((o for o in opps if o["topic_slug"] == selected_slug), None)
    if topic_opp:
        st.subheader("Component Score Breakdown")
        sc = topic_opp.get("component_scores", {})
        if sc:
            df_comp = pd.DataFrame(
                {"Component": list(sc.keys()), "Score": list(sc.values())}
            ).set_index("Component")
            st.bar_chart(df_comp, use_container_width=True)

        col_a, col_b, col_c = st.columns(3)
        col_a.metric("Composite Score", f"{topic_opp['composite_score']:.1f}")
        col_b.metric("Confidence", f"{topic_opp['confidence']:.0%}")
        col_c.metric("Sources", topic_opp["source_count"])

        if topic_opp.get("growth_class"):
            st.markdown(
                f"**Classification:** `{topic_opp['growth_class']}` / `{topic_opp.get('speed_class', '—')}`"
            )


# ══════════════════════════════════════════════════════════════════════════════
# PAGE 4 — Source Health
# ══════════════════════════════════════════════════════════════════════════════

elif page == "🔧 Source Health":
    st.title("🔧 Source Health")

    sources = fetch_sources()
    if not sources:
        st.info("No source health data yet. Sources are recorded after the first collection run.")
        st.stop()

    import pandas as pd

    STATUS_ICON = {"healthy": "🟢", "degraded": "🟡", "down": "🔴"}

    # Summary grid
    cols = st.columns(min(4, len(sources)))
    for i, (name, health) in enumerate(sorted(sources.items())):
        icon = STATUS_ICON.get(health.get("status", "unknown"), "⚪")
        cols[i % len(cols)].metric(
            f"{icon} {name}",
            health.get("status", "unknown").upper(),
            delta=f"{health.get('avg_response_ms', 0):.0f} ms avg" if health.get("avg_response_ms") else None,
        )

    st.divider()

    # Detailed table
    rows = []
    for name, h in sorted(sources.items()):
        last_ok = h.get("last_success")
        last_fail = h.get("last_failure")
        rows.append({
            "Source": name,
            "Status": h.get("status", "unknown"),
            "Consecutive Failures": h.get("consecutive_failures", 0),
            "Avg Response (ms)": round(h.get("avg_response_ms") or 0, 1),
            "Last Success": last_ok[:16].replace("T", " ") if last_ok else "—",
            "Last Failure": last_fail[:16].replace("T", " ") if last_fail else "—",
        })

    df = pd.DataFrame(rows).set_index("Source")

    def _colour_status(val):
        colours = {"healthy": "background-color: #d4edda", "degraded": "background-color: #fff3cd", "down": "background-color: #f8d7da"}
        return colours.get(val, "")

    st.dataframe(
        df.style.applymap(_colour_status, subset=["Status"]),
        use_container_width=True,
    )

    # Last-error details
    st.subheader("Last Error Messages")
    for name, h in sorted(sources.items()):
        err = h.get("last_error")
        if err:
            with st.expander(f"⚠️ {name}"):
                st.code(err)
