"""
app.py  Stock Intelligence Dashboard (Streamlit)
Rode com: streamlit run app.py
"""

import streamlit as st
from streamlit.delta_generator import DeltaGenerator
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
from datetime import datetime, timedelta
import os
import re

from data_fetcher import (
    fetch_all,
    get_market_data,
    get_price_history,
    get_daily_theme_digest,
    get_newsapi_healthcheck,
    get_sell_side_research,
    get_consensus_estimates,
)
from ai_synthesizer import (
    summarize_news,
    compare_snapshots,
    sector_analysis,
    summarize_theme_news,
    generate_weekly_report,
    valuation_sanity_check,
    _format_large_number,
)
from portfolio_analyzer import (
    fetch_portfolio_price_history,
    compute_returns_df,
    compute_correlation_matrix,
    compute_portfolio_risk_metrics,
    compute_exposure,
    get_sentiment_data,
    get_options_sentiment,
)
import db

THEME_OPTIONS = [
    "AI",
    "Software",
    "Industrials",
    "Hardware",
    "Healthcare",
    "Defense",
    "Uranium & Nuclear",
    "Rare Earths & Critical Minerals",
    "Oil & Gas",
    "Power & Utilities",
    "Consumer Goods",
    "Financials",
    "Telecom & Media",
    "Transportation & Logistics",
    "Agriculture & Fertilizers",
]


# 
# PAGE CONFIG
# 

st.set_page_config(
    page_title="Stock Intelligence Dashboard",
    page_icon=":bar_chart:",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS
st.markdown("""
<style>
    .stApp { background-color: #0e1117; }
    .metric-card {
        background: #1a1f2e;
        border: 1px solid #2a3042;
        border-radius: 10px;
        padding: 1rem 1.2rem;
        margin-bottom: 0.5rem;
    }
    .metric-label { color: #8892a6; font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.05em; }
    .metric-value { color: #e2e6ef; font-size: 1.4rem; font-weight: 700; }
    .metric-delta-pos { color: #22c55e; font-size: 0.85rem; }
    .metric-delta-neg { color: #ef4444; font-size: 0.85rem; }
    .section-header { color: #3b82f6; font-size: 1.1rem; font-weight: 600; margin: 1.5rem 0 0.8rem; }
    .news-item { 
        background: #151921; 
        border-left: 3px solid #3b82f6; 
        padding: 0.7rem 1rem; 
        margin-bottom: 0.5rem; 
        border-radius: 0 6px 6px 0;
    }
    .news-date { color: #8892a6; font-size: 0.75rem; }
    .news-source { color: #3b82f6; font-size: 0.75rem; }
    .filing-item { background: #151921; padding: 0.5rem 0.8rem; border-radius: 6px; margin-bottom: 0.3rem; }
    .summary-box {
        background: #151921;
        border: 1px solid #2a3042;
        border-radius: 10px;
        padding: 1.2rem;
        line-height: 1.7;
    }
    div[data-testid="stSidebar"] { background-color: #0a0d12; }
</style>
""", unsafe_allow_html=True)

DEFAULT_TABLE_SOURCE = "Mixed/Internal"

# Global UI wrappers for provenance visibility:
# - add metric hover tooltip with source provenance
# - ensure every table has a Source column
_orig_metric = st.metric
_orig_dataframe = st.dataframe
_orig_dg_metric = DeltaGenerator.metric
_orig_dg_dataframe = DeltaGenerator.dataframe


def _source_help_for_label(label: str) -> str:
    l = (label or "").lower()
    # 1) Explicit provider markers first (highest priority)
    if "finviz" in l or l in {"rsi (14)", "perf week", "perf month", "perf ytd", "rel volume"}:
        return "Source: Finviz scraping (quote snapshot page)."
    if "stockanalysis" in l or "revision signal" in l:
        return "Source: StockAnalysis.com scraping."
    if "sec" in l or "filing" in l:
        return "Source: SEC EDGAR API."

    # 2) Options/sentiment blocks
    if any(k in l for k in ["put/call", "calls volume", "puts volume", "options"]):
        return "Source: Yahoo Finance options chain."
    if any(k in l for k in ["short % float", "days to cover", "inst. owned", "insider owned"]):
        return "Source: Yahoo Finance holder/short-interest fields."

    # 3) News blocks
    if "news" in l:
        return "Source: configured direct sources (FT/Bloomberg RSS/scraping), then NewsAPI (if valid), then Yahoo fallback."

    # 4) Risk/portfolio metrics are internal calculations on market data
    if any(k in l for k in ["ann. volatility", "portfolio beta", "var", "cvar", "max drawdown", "sharpe", "trading days used", "total market value", "total cost basis", "unrealized p&l", "# positions"]):
        return "Source: internal calculations over Yahoo Finance price history and portfolio inputs."

    # 5) Analyst recommendation counts from yfinance summary
    if l in {"strong buy", "buy", "hold", "sell", "strong sell"}:
        return "Source: Yahoo Finance analyst recommendations summary."

    # 6) Core market/fundamental metrics
    if any(k in l for k in ["current price", "52w", "mkt cap", "p/e", "fwd p/e", "ev/ebitda", "analyst target px", "analyst target", "analyst opinions", "earnings growth", "revenue growth", "target low", "target mean", "target median", "target high"]):
        return "Source: Yahoo Finance (yfinance)."

    return "Source: mixed/internal. Check section context and table Source column for provider-level detail."


def _ensure_help(label: str, kwargs: dict):
    if "help" not in kwargs or not kwargs.get("help"):
        kwargs["help"] = _source_help_for_label(label)


def _metric_with_info(*args, **kwargs):
    if "label" in kwargs and isinstance(kwargs["label"], str):
        label = kwargs["label"]
        _ensure_help(label, kwargs)
        if " i" not in label:
            kwargs["label"] = f"{label} i"
    elif args and isinstance(args[0], str):
        args = list(args)
        label = args[0]
        _ensure_help(label, kwargs)
        # keep visual marker the user asked for
        if " i" not in label:
            args[0] = f"{label} i"
        args = tuple(args)
    return _orig_metric(*args, **kwargs)


def _dg_metric_with_info(self, *args, **kwargs):
    if "label" in kwargs and isinstance(kwargs["label"], str):
        label = kwargs["label"]
        _ensure_help(label, kwargs)
        if " i" not in label:
            kwargs["label"] = f"{label} i"
    elif args and isinstance(args[0], str):
        args = list(args)
        label = args[0]
        _ensure_help(label, kwargs)
        if " i" not in label:
            args[0] = f"{label} i"
        args = tuple(args)
    return _orig_dg_metric(self, *args, **kwargs)


def _dataframe_with_source(data=None, *args, **kwargs):
    if isinstance(data, pd.DataFrame) and "Source" not in data.columns:
        df = data.copy()
        df["Source"] = DEFAULT_TABLE_SOURCE
        data = df
    return _orig_dataframe(data, *args, **kwargs)


def _dg_dataframe_with_source(self, data=None, *args, **kwargs):
    if isinstance(data, pd.DataFrame) and "Source" not in data.columns:
        df = data.copy()
        df["Source"] = DEFAULT_TABLE_SOURCE
        data = df
    return _orig_dg_dataframe(self, data, *args, **kwargs)


st.metric = _metric_with_info
st.dataframe = _dataframe_with_source
DeltaGenerator.metric = _dg_metric_with_info
DeltaGenerator.dataframe = _dg_dataframe_with_source


# 
# SIDEBAR  WATCHLIST
# 

with st.sidebar:
    st.markdown("## Stock Intelligence")
    st.markdown("---")
    
    # Add ticker
    st.markdown("### Watchlist")
    col1, col2 = st.columns([3, 1])
    with col1:
        new_ticker = st.text_input("Add ticker", placeholder="e.g. AAPL", label_visibility="collapsed")
    with col2:
        add_btn = st.button("Add", use_container_width=True)
    
    if add_btn and new_ticker:
        ticker_clean = new_ticker.strip().upper()
        # Verifica se ticker  vlido buscando dados rpidos
        test = get_market_data(ticker_clean)
        if test.get("status") == "ok":
            db.add_to_watchlist(ticker_clean, test.get("name", ""), test.get("sector", ""))
            st.success(f"{ticker_clean} added.")
            st.rerun()
        else:
            st.error(f"Ticker '{ticker_clean}' not found")
    
    # Show watchlist
    watchlist = db.get_watchlist()
    
    if not watchlist:
        st.info("Add tickers above to build your watchlist")
        # Default tickers para demo
        if st.button("Load demo watchlist"):
            demo_tickers = ["AAPL", "MSFT", "JPM", "UNH", "AMZN"]
            for t in demo_tickers:
                data = get_market_data(t)
                if data.get("status") == "ok":
                    db.add_to_watchlist(t, data.get("name", ""), data.get("sector", ""))
            st.rerun()
    
    selected_ticker = None
    for item in watchlist:
        col1, col2 = st.columns([4, 1])
        with col1:
            if st.button(f"**{item['ticker']}** - {item.get('company_name', '')[:20]}", 
                        key=f"select_{item['ticker']}", use_container_width=True):
                selected_ticker = item['ticker']
                st.session_state["selected_ticker"] = item['ticker']
        with col2:
            if st.button("x", key=f"remove_{item['ticker']}"):
                db.remove_from_watchlist(item['ticker'])
                st.rerun()
    
    st.markdown("---")
    
    # Sector view
    if watchlist:
        if st.button("Sector Overview", use_container_width=True):
            st.session_state["view"] = "sector"
            st.session_state.pop("selected_ticker", None)

    # Quick view all
    if watchlist:
        if st.button("Overview (all tickers)", use_container_width=True):
            st.session_state["view"] = "overview"
            st.session_state.pop("selected_ticker", None)

    if st.button("Portfolio & Risk", use_container_width=True):
        st.session_state["view"] = "portfolio"
        st.session_state.pop("selected_ticker", None)

    if st.button("Daily Themes (EOD)", use_container_width=True):
        st.session_state["view"] = "daily_themes"
        st.session_state.pop("selected_ticker", None)

    if st.button("Weekly Report", use_container_width=True):
        st.session_state["view"] = "weekly_report"
        st.session_state.pop("selected_ticker", None)

    if st.button("Data Sources", use_container_width=True):
        st.session_state["view"] = "data_sources"
        st.session_state.pop("selected_ticker", None)


# 
# MAIN CONTENT
# 

# Get selected ticker from session
if "selected_ticker" in st.session_state:
    selected_ticker = st.session_state["selected_ticker"]

view_mode = st.session_state.get("view", "single")
configured_sources = db.get_news_sources(active_only=True)
preferred_domains = [s.get("domain", "") for s in configured_sources if s.get("domain")]

# DATA SOURCES MODE
if view_mode == "data_sources" and not selected_ticker:
    st.markdown("# Data Sources & Credentials")
    st.caption("Configure preferred news websites and service credentials used by the dashboard.")

    st.markdown("## Preferred News Websites")
    with st.form("news_source_form", clear_on_submit=False):
        c1, c2 = st.columns(2)
        with c1:
            source_name = st.text_input("Source name", placeholder="Financial Times")
            domain = st.text_input("Domain", placeholder="ft.com")
            priority = st.slider("Priority (higher = stronger preference)", 1, 10, 8)
        with c2:
            src_username = st.text_input("Website login", placeholder="user@company.com")
            src_password = st.text_input("Website password", type="password")
            is_active = st.checkbox("Active", value=True)
        save_source = st.form_submit_button("Save Source")
        if save_source:
            if source_name and domain:
                db.upsert_news_source(
                    source_name=source_name,
                    domain=domain,
                    priority=priority,
                    username=src_username,
                    password=src_password,
                    is_active=is_active,
                )
                st.success("Source saved.")
                st.rerun()
            else:
                st.error("Source name and domain are required.")

    sources = db.get_news_sources(active_only=False)
    if sources:
        display_rows = []
        for s in sources:
            display_rows.append(
                {
                    "source_name": s.get("source_name"),
                    "domain": s.get("domain"),
                    "priority": s.get("priority"),
                    "is_active": bool(s.get("is_active")),
                    "username": s.get("username") or "",
                    "password_set": "yes" if s.get("password") else "no",
                }
            )
        st.dataframe(pd.DataFrame(display_rows), use_container_width=True, hide_index=True)

        del_domain = st.selectbox(
            "Remove source by domain",
            options=[""] + [s.get("domain", "") for s in sources],
            index=0,
        )
        if st.button("Delete Selected Source"):
            if del_domain:
                db.delete_news_source(del_domain)
                st.success(f"Source '{del_domain}' removed.")
                st.rerun()
    else:
        st.info("No sources configured yet.")

    st.markdown("## Capital IQ Credentials")
    capiq = db.get_app_credential("capital_iq") or {}
    with st.form("capital_iq_form", clear_on_submit=False):
        cap_user = st.text_input("Capital IQ username", value=capiq.get("username", ""))
        cap_pass = st.text_input("Capital IQ password", value=capiq.get("password", ""), type="password")
        cap_extra = st.text_input("Capital IQ client id / note", value=(capiq.get("extra_json") or ""))
        save_capiq = st.form_submit_button("Save Capital IQ Credentials")
        if save_capiq:
            db.set_app_credential(
                "capital_iq",
                username=cap_user,
                password=cap_pass,
                extra={"client_hint": cap_extra},
            )
            st.success("Capital IQ credentials saved.")
            st.rerun()

    st.warning(
        "Security note: credentials are currently stored in local SQLite (plaintext). "
        "For production, use a secrets manager or encrypted vault."
    )

# DAILY THEMES MODE
elif view_mode == "daily_themes" and not selected_ticker:
    st.markdown("# Daily Sector/Theme Briefing")
    st.caption("Use this at end-of-day (ex.: after 19:00 BRT) to collect key headlines for each theme.")

    using_direct_sources = len(preferred_domains) > 0
    if using_direct_sources:
        st.info(
            f"Direct source mode enabled ({len(preferred_domains)} source domains). "
            "The app will try scraping preferred websites first, then fallback."
        )
    else:
        api_health = get_newsapi_healthcheck(preferred_domains=preferred_domains)
        if not api_health.get("ok"):
            st.error(
                f"NewsAPI connection issue: {api_health.get('reason')} - {api_health.get('message', '')}".strip()
            )
            st.info("Set a valid NEWSAPI_KEY in .env and restart Streamlit.")

    default_themes = ["AI", "Software", "Industrials", "Hardware", "Healthcare"]
    selected_themes = st.multiselect("Themes", options=THEME_OPTIONS, default=default_themes)
    max_articles = st.slider("Max news per theme", min_value=3, max_value=15, value=8, step=1)

    if st.button("Fetch Daily Theme News", type="primary"):
        digest = get_daily_theme_digest(
            selected_themes,
            max_articles=max_articles,
            preferred_domains=preferred_domains,
        )
        st.session_state["daily_theme_digest"] = digest
        st.session_state["daily_theme_date"] = datetime.now().strftime("%Y-%m-%d")

    digest = st.session_state.get("daily_theme_digest", {})
    daily_date = st.session_state.get("daily_theme_date", datetime.now().strftime("%Y-%m-%d"))

    if digest:
        for theme in selected_themes:
            items = digest.get(theme, [])
            st.markdown(f"## {theme}")

            col_a, col_b = st.columns([1, 1])
            with col_a:
                st.metric("News Items", len(items))
            with col_b:
                if items:
                    with st.spinner(f"Summarizing {theme}..."):
                        theme_summary = summarize_theme_news(theme, items, as_of_date=daily_date)
                    st.caption("AI Summary")
                    st.write(theme_summary)
                else:
                    st.info("No relevant news found for this theme today.")

            for n in items[:max_articles]:
                st.markdown(
                    f"- [{n.get('title', 'No title')}]({n.get('url', '#')}) "
                    f"({n.get('source', 'Unknown')}  {n.get('published_at', '')})"
                )
            st.markdown("---")

        flat_items = []
        for theme, items in digest.items():
            for n in items:
                flat_items.append(
                    {
                        "date": daily_date,
                        "theme": theme,
                        "source": n.get("source", ""),
                        "title": n.get("title", ""),
                        "url": n.get("url", ""),
                    }
                )
        if flat_items:
            df = pd.DataFrame(flat_items)
            st.download_button(
                "Download Daily Theme News (CSV)",
                data=df.to_csv(index=False).encode("utf-8"),
                file_name=f"daily_theme_news_{daily_date}.csv",
                mime="text/csv",
            )

# WEEKLY REPORT MODE
elif view_mode == "weekly_report" and not selected_ticker:
    st.markdown("# Weekly Portfolio Report")
    st.caption("Generates a weekly summary across tracked companies and themes.")

    watchlist = db.get_watchlist()
    if not watchlist:
        st.info("Add at least one company to watchlist before generating weekly reports.")
    else:
        days = st.slider("Lookback window (days)", min_value=5, max_value=14, value=7, step=1)
        week_label = f"{(datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d')} to {datetime.now().strftime('%Y-%m-%d')}"

        if st.button("Generate Weekly Report", type="primary"):
            companies_payload = []
            for item in watchlist:
                ticker = item["ticker"]
                latest = db.get_latest_snapshot_for_ticker(ticker)
                snaps = db.get_snapshots_since(ticker, days=days, limit=20)
                highlights = "No snapshots in selected period."
                if snaps:
                    latest_summary = (snaps[0].get("summary") or "")[:600]
                    highlights = latest_summary or "Summary not available."

                companies_payload.append(
                    {
                        "ticker": ticker,
                        "company_name": item.get("company_name", ""),
                        "price": latest.get("price") if latest else "N/A",
                        "pe_ratio": latest.get("pe_ratio") if latest else "N/A",
                        "ev_ebitda": latest.get("ev_ebitda") if latest else "N/A",
                        "highlights": highlights,
                    }
                )

            theme_payload = get_daily_theme_digest(
                THEME_OPTIONS,
                max_articles=6,
                preferred_domains=preferred_domains,
            )
            with st.spinner("Generating weekly report with AI..."):
                weekly_text = generate_weekly_report(week_label, companies_payload, theme_payload)
            st.session_state["weekly_report_text"] = weekly_text
            st.session_state["weekly_report_label"] = week_label

        report_text = st.session_state.get("weekly_report_text")
        report_label = st.session_state.get("weekly_report_label", week_label)
        if report_text:
            st.markdown(f"### Week: {report_label}")
            st.markdown(report_text)
            st.download_button(
                "Download Weekly Report (Markdown)",
                data=report_text.encode("utf-8"),
                file_name=f"weekly_report_{datetime.now().strftime('%Y-%m-%d')}.md",
                mime="text/markdown",
            )

            reports_dir = os.path.join(os.path.dirname(__file__), "sample_data", "reports")
            os.makedirs(reports_dir, exist_ok=True)
            report_path = os.path.join(reports_dir, f"weekly_report_{datetime.now().strftime('%Y%m%d')}.md")
            with open(report_path, "w", encoding="utf-8") as f:
                f.write(report_text)
            st.caption(f"Saved local copy: {report_path}")

#  OVERVIEW MODE 
elif view_mode == "overview" and not selected_ticker:
    st.markdown("# Watchlist Overview")
    
    watchlist = db.get_watchlist()
    if not watchlist:
        st.info("Add tickers to your watchlist to see the overview.")
    else:
        # Fetch all data
        overview_data = []
        progress = st.progress(0, text="Fetching data...")
        
        for i, item in enumerate(watchlist):
            progress.progress((i + 1) / len(watchlist), text=f"Fetching {item['ticker']}...")
            data = get_market_data(item['ticker'])
            if data.get("status") == "ok":
                overview_data.append(data)
        
        progress.empty()
        
        if overview_data:
            # Summary table
            df = pd.DataFrame([{
                "Ticker": d["ticker"],
                "Company": d["name"][:25],
                "Price": f"${d.get('current_price', 0):.2f}",
                "Change %": d.get("price_change_pct", 0),
                "P/E": round(d["pe_ratio"], 1) if d.get("pe_ratio") else "N/A",
                "Fwd P/E": round(d["forward_pe"], 1) if d.get("forward_pe") else "N/A",
                "EV/EBITDA": round(d["ev_ebitda"], 1) if d.get("ev_ebitda") else "N/A",
                "Mkt Cap": _format_large_number(d.get("market_cap")),
                "Sector": d.get("sector", "N/A"),
            } for d in overview_data])
            
            st.dataframe(df, use_container_width=True, hide_index=True)
            
            st.caption(f"Last updated: {datetime.now().strftime('%Y-%m-%d %H:%M')}")


#  SECTOR MODE 
elif view_mode == "sector" and not selected_ticker:
    st.markdown("# Sector Analysis")
    
    watchlist = db.get_watchlist()
    if not watchlist:
        st.info("Add tickers to your watchlist first.")
    else:
        # Group by sector
        progress = st.progress(0, text="Fetching data...")
        all_data = []
        
        for i, item in enumerate(watchlist):
            progress.progress((i + 1) / len(watchlist), text=f"Fetching {item['ticker']}...")
            data = get_market_data(item['ticker'])
            if data.get("status") == "ok":
                all_data.append(data)
        progress.empty()
        
        # Group by sector
        sectors = {}
        for d in all_data:
            sector = d.get("sector", "Other")
            if sector not in sectors:
                sectors[sector] = []
            sectors[sector].append(d)
        
        for sector_name, companies in sectors.items():
            st.markdown(f"### {sector_name}")
            
            cols = st.columns(len(companies))
            for i, c in enumerate(companies):
                with cols[i]:
                    delta_color = "normal" if (c.get("price_change_pct") or 0) >= 0 else "inverse"
                    st.metric(
                        label=c["ticker"],
                        value=f"${c.get('current_price', 0):.2f}",
                        delta=f"{c.get('price_change_pct', 0):.2f}%"
                    )
            
            # AI sector analysis
            with st.spinner(f"Generating {sector_name} sector analysis..."):
                companies_for_ai = [{
                    "ticker": c["ticker"],
                    "name": c["name"],
                    "price_change_pct": c.get("price_change_pct"),
                    "pe_ratio": c.get("pe_ratio"),
                    "ev_ebitda": c.get("ev_ebitda"),
                } for c in companies]
                
                analysis = sector_analysis(sector_name, companies_for_ai)
                st.markdown(f'<div class="summary-box">{analysis}</div>', unsafe_allow_html=True)
            
            st.markdown("---")


#  SINGLE COMPANY VIEW 
elif selected_ticker:
    st.session_state["view"] = "single"
    
    with st.spinner(f"Loading {selected_ticker}..."):
        all_data = fetch_all(selected_ticker, preferred_domains=preferred_domains)
    
    market = all_data["market_data"]
    news = all_data["news"]
    filings = all_data["filings"]
    
    if market.get("status") != "ok":
        st.error(f"Error fetching data for {selected_ticker}: {market.get('error', 'Unknown error')}")
    else:
        #  HEADER 
        col1, col2 = st.columns([3, 1])
        with col1:
            st.markdown(f"# {market['name']}")
            st.markdown(f"**{market['ticker']}** - {market.get('sector', '')} - {market.get('industry', '')}")
        with col2:
            change_pct = market.get("price_change_pct", 0) or 0
            st.metric(
                label="Current Price",
                value=f"${market.get('current_price', 0):.2f}",
                delta=f"{change_pct:+.2f}%"
            )
        
        st.markdown("---")
        
        #  KEY METRICS 
        st.markdown('<div class="section-header">Key Metrics</div>', unsafe_allow_html=True)
        
        c1, c2, c3, c4, c5, c6 = st.columns(6)
        c1.metric("P/E (TTM)", f"{market.get('pe_ratio', 'N/A'):.1f}" if market.get('pe_ratio') else "N/A")
        c2.metric("Fwd P/E", f"{market.get('forward_pe', 'N/A'):.1f}" if market.get('forward_pe') else "N/A")
        c3.metric("EV/EBITDA", f"{market.get('ev_ebitda', 'N/A'):.1f}" if market.get('ev_ebitda') else "N/A")
        c4.metric("Mkt Cap", _format_large_number(market.get('market_cap')))
        c5.metric("52w High", f"${market.get('fifty_two_week_high', 'N/A'):.2f}" if market.get('fifty_two_week_high') else "N/A")
        c6.metric("52w Low", f"${market.get('fifty_two_week_low', 'N/A'):.2f}" if market.get('fifty_two_week_low') else "N/A")
        
        # Estimates
        est = market.get("estimates", {})
        if est:
            st.markdown('<div class="section-header">Estimates & Outlook</div>', unsafe_allow_html=True)
            e1, e2, e3, e4 = st.columns(4)
            e1.metric("Revenue (CY)", _format_large_number(est.get("revenue_current_year")))
            e2.metric("Revenue (NY)", _format_large_number(est.get("revenue_next_year")))
            e3.metric("Rev Growth", f"{est.get('revenue_growth_pct', 'N/A')}%" if est.get('revenue_growth_pct') else "N/A")
            e4.metric("EPS Growth", f"{est.get('eps_growth_pct', 'N/A')}%" if est.get('eps_growth_pct') else "N/A")

        st.markdown('<div class="section-header">Management / Street Projections</div>', unsafe_allow_html=True)
        p1, p2, p3, p4 = st.columns(4)
        p1.metric("Analyst Target Px", f"${market.get('analyst_target_price', 0):.2f}" if market.get("analyst_target_price") else "N/A")
        p2.metric("Analyst Opinions", int(market.get("analyst_opinions_count", 0)) if market.get("analyst_opinions_count") else "N/A")
        p3.metric("Earnings Growth", f"{(market.get('earnings_growth') or 0)*100:.1f}%" if market.get("earnings_growth") is not None else "N/A")
        p4.metric("Revenue Growth", f"{(market.get('revenue_growth') or 0)*100:.1f}%" if market.get("revenue_growth") is not None else "N/A")

        if est:
            fy_growth = est.get("growth_plus_1y")
            lt_growth = est.get("growth_plus_5y")
            st.caption(
                f"Consensus growth proxies: +1Y={fy_growth if fy_growth is not None else 'N/A'} | +5Y={lt_growth if lt_growth is not None else 'N/A'}"
            )
        
        # Earnings date
        if market.get("earnings_date"):
            st.info(f"Next Earnings: {market['earnings_date']}")
        
        #  PRICE CHART 
        st.markdown('<div class="section-header">Price History</div>', unsafe_allow_html=True)
        
        chart_period = st.selectbox("Period", ["1mo", "3mo", "6mo", "1y"], index=1, label_visibility="collapsed")
        hist = get_price_history(selected_ticker, chart_period)
        
        if not hist.empty:
            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=hist["Date"], y=hist["Close"],
                mode="lines",
                line=dict(color="#3b82f6", width=2),
                fill="tozeroy",
                fillcolor="rgba(59,130,246,0.08)",
                name="Close"
            ))
            fig.update_layout(
                template="plotly_dark",
                paper_bgcolor="#0e1117",
                plot_bgcolor="#0e1117",
                margin=dict(l=0, r=0, t=10, b=0),
                height=300,
                xaxis=dict(showgrid=False),
                yaxis=dict(showgrid=True, gridcolor="#1a1f2e"),
                showlegend=False,
            )
            st.plotly_chart(fig, use_container_width=True)
        
        #  AI SUMMARY 
        st.markdown('<div class="section-header">AI Intelligence Brief</div>', unsafe_allow_html=True)
        
        with st.spinner("Generating AI analysis..."):
            summary = summarize_news(selected_ticker, market["name"], news, market)

        if isinstance(summary, str) and summary.startswith("[AI Summary Error]"):
            st.error(summary)
            st.info("Check `ANTHROPIC_API_KEY` in `.env` and confirm the key is valid/active.")
        else:
            st.markdown(f'<div class="summary-box">{summary}</div>', unsafe_allow_html=True)
        
        # Save snapshot
        db.save_snapshot(selected_ticker, market, summary)
        
        #  WHAT CHANGED 
        previous = db.get_previous_snapshot(selected_ticker)
        if previous:
            st.markdown('<div class="section-header">What Changed Since Last Review</div>', unsafe_allow_html=True)
            
            current_snap = {
                "date": datetime.now().strftime("%Y-%m-%d"),
                "price": market.get("current_price"),
                "pe_ratio": market.get("pe_ratio"),
                "ev_ebitda": market.get("ev_ebitda"),
                "summary": summary[:500]
            }
            prev_snap = {
                "date": previous.get("snapshot_date", ""),
                "price": previous.get("price"),
                "pe_ratio": previous.get("pe_ratio"),
                "ev_ebitda": previous.get("ev_ebitda"),
                "summary": (previous.get("summary") or "")[:500]
            }
            
            with st.spinner("Comparing with previous review..."):
                diff = compare_snapshots(selected_ticker, market["name"], current_snap, prev_snap)

            if isinstance(diff, str) and diff.startswith("[Comparison Error]"):
                st.error(diff)
                st.info("This comparison also uses Claude, so it needs a valid `ANTHROPIC_API_KEY`.")
            else:
                st.markdown(f'<div class="summary-box">{diff}</div>', unsafe_allow_html=True)
        else:
            st.info("No previous snapshot yet. Reopen this ticker later to see 'What Changed Since Last Review'.")

        # ── VALUATION SANITY CHECK ──
        st.markdown('<div class="section-header">Valuation Sanity Check</div>', unsafe_allow_html=True)
        if st.button("Run Valuation Sanity Check", key=f"val_{selected_ticker}"):
            watchlist_all = db.get_watchlist()
            sector_peers = []
            for w_item in watchlist_all:
                if w_item["ticker"] == selected_ticker:
                    continue
                peer_data = get_market_data(w_item["ticker"])
                if peer_data.get("status") == "ok" and peer_data.get("sector") == market.get("sector"):
                    sector_peers.append(peer_data)
            snap_hist = db.get_snapshot_history(selected_ticker, limit=6)
            with st.spinner("Running valuation analysis..."):
                val_check = valuation_sanity_check(
                    selected_ticker, market["name"], market,
                    watchlist_sector_peers=sector_peers,
                    snapshot_history=snap_hist,
                )
            st.session_state[f"val_check_{selected_ticker}"] = val_check
        val_result = st.session_state.get(f"val_check_{selected_ticker}")
        if val_result:
            if val_result.startswith("[Valuation Check Error]"):
                st.error(val_result)
            else:
                st.markdown(f'<div class="summary-box">{val_result}</div>', unsafe_allow_html=True)

        st.markdown('<div class="section-header">Sell-side Research</div>', unsafe_allow_html=True)
        if st.button("Load Sell-side Research", key=f"ss_{selected_ticker}"):
            with st.spinner("Fetching analyst data..."):
                ss_data = get_sell_side_research(selected_ticker, market.get("name", ""))
            st.session_state[f"ss_data_{selected_ticker}"] = ss_data

        ss_data = st.session_state.get(f"ss_data_{selected_ticker}")
        if ss_data:
            # ── Price Targets ──
            pt = ss_data.get("price_targets", {})
            fv = ss_data.get("finviz", {})
            if pt or fv.get("target_price"):
                st.markdown("**Analyst Price Targets**")
                tc1, tc2, tc3, tc4, tc5 = st.columns(5)
                tc1.metric("Target Low", f"${pt.get('low', 'N/A')}" if pt.get("low") else "N/A")
                tc2.metric("Target Mean", f"${pt.get('mean', 'N/A')}" if pt.get("mean") else "N/A")
                tc3.metric("Target Median", f"${pt.get('median', 'N/A')}" if pt.get("median") else "N/A")
                tc4.metric("Target High", f"${pt.get('high', 'N/A')}" if pt.get("high") else "N/A")
                tc5.metric("Finviz Target", fv.get("target_price", "N/A"))

            # ── Recommendations breakdown ──
            rec = ss_data.get("recommendations_summary", {})
            if rec:
                st.markdown("**Analyst Consensus (latest period)**")
                total_recs = sum(rec.values()) or 1
                rc1, rc2, rc3, rc4, rc5 = st.columns(5)
                rc1.metric("Strong Buy", rec.get("strong_buy", 0))
                rc2.metric("Buy", rec.get("buy", 0))
                rc3.metric("Hold", rec.get("hold", 0))
                rc4.metric("Sell", rec.get("sell", 0))
                rc5.metric("Strong Sell", rec.get("strong_sell", 0))

                # Finviz recommendation score
                recom_score = fv.get("recommendation_score")
                if recom_score:
                    score_labels = {"1": "Strong Buy", "2": "Buy", "3": "Hold", "4": "Sell", "5": "Strong Sell"}
                    try:
                        label = score_labels.get(str(int(float(recom_score))), "")
                        st.caption(f"Finviz consensus score: {recom_score} ({label}) — scale 1=Strong Buy to 5=Strong Sell")
                    except Exception:
                        st.caption(f"Finviz consensus score: {recom_score}")

            # ── Finviz technical/ownership quick stats ──
            if any(fv.get(k) for k in ["rsi_14", "perf_week", "perf_month", "perf_ytd", "rel_volume"]):
                st.markdown("**Finviz Quick Stats**")
                fs1, fs2, fs3, fs4, fs5 = st.columns(5)
                fs1.metric("RSI (14)", fv.get("rsi_14", "N/A"))
                fs2.metric("Perf Week", fv.get("perf_week", "N/A"))
                fs3.metric("Perf Month", fv.get("perf_month", "N/A"))
                fs4.metric("Perf YTD", fv.get("perf_ytd", "N/A"))
                fs5.metric("Rel Volume", fv.get("rel_volume", "N/A"))

            # ── Recent upgrades / downgrades ──
            actions = ss_data.get("recent_actions", [])
            if actions:
                st.markdown("**Recent Upgrades / Downgrades**")
                df_actions = pd.DataFrame(actions)
                st.dataframe(df_actions, use_container_width=True, hide_index=True)
            else:
                st.caption("No recent analyst actions found.")

            # ── Finviz error/warning ──
            if fv.get("error"):
                st.caption(f"Finviz: {fv['error']} (rate-limited or blocked — try again later)")

        # ── Consensus EPS / Revenue Estimates ──
        st.markdown('<div class="section-header">Consensus Estimates (Capital IQ Alternative)</div>', unsafe_allow_html=True)
        if st.button("Load Consensus Estimates", key=f"ce_{selected_ticker}"):
            with st.spinner("Fetching consensus estimates from yfinance + StockAnalysis.com..."):
                ce_data = get_consensus_estimates(selected_ticker, market.get("name", ""))
            st.session_state[f"ce_data_{selected_ticker}"] = ce_data

        ce_data = st.session_state.get(f"ce_data_{selected_ticker}")
        if ce_data:
            # Revision signal badge
            rev_signal = ce_data.get("revision_signal")
            if rev_signal:
                signal_colors = {
                    "POSITIVE": "#22c55e", "NEGATIVE": "#ef4444",
                    "MIXED": "#f59e0b", "NEUTRAL": "#6b7280",
                }
                color = signal_colors.get(rev_signal, "#6b7280")
                st.markdown(
                    f'<span style="background:{color};color:#fff;padding:3px 10px;border-radius:12px;'
                    f'font-size:0.85rem;font-weight:600;">Estimate Revisions: {rev_signal}</span>',
                    unsafe_allow_html=True,
                )
                st.markdown("")

            # EPS history (actuals vs estimates)
            eps_hist = ce_data.get("yf_eps_history", [])
            if eps_hist:
                st.markdown("**EPS History — Actual vs Estimate (last 8 quarters)**")
                df_eps = pd.DataFrame(eps_hist)
                if "eps_surprise_pct" in df_eps.columns:
                    df_eps["eps_surprise_pct"] = df_eps["eps_surprise_pct"].apply(
                        lambda x: f"{x:+.2f}" if x is not None else "N/A"
                    )
                st.dataframe(df_eps, use_container_width=True, hide_index=True)

            # StockAnalysis annual estimates
            sa_annual = ce_data.get("stockanalysis_annual", [])
            if sa_annual:
                st.markdown("**Annual Estimates (StockAnalysis.com)**")
                st.dataframe(pd.DataFrame(sa_annual), use_container_width=True, hide_index=True)

            # StockAnalysis quarterly estimates
            sa_qtr = ce_data.get("stockanalysis_quarterly", [])
            if sa_qtr:
                st.markdown("**Quarterly Estimates (StockAnalysis.com)**")
                st.dataframe(pd.DataFrame(sa_qtr), use_container_width=True, hide_index=True)

            # yfinance earnings trend
            yf_trend = ce_data.get("yf_earnings_trend", [])
            if yf_trend:
                with st.expander("yfinance Earnings Trend (raw)"):
                    st.dataframe(pd.DataFrame(yf_trend), use_container_width=True, hide_index=True)

            if not eps_hist and not sa_annual and not sa_qtr:
                st.info("No estimate data available. StockAnalysis.com may have blocked the request — try again in a few minutes.")

        #  NEWS
        st.markdown('<div class="section-header">Recent News</div>', unsafe_allow_html=True)
        
        if news:
            for n in news[:8]:
                st.markdown(f"""
                <div class="news-item">
                    <span class="news-date">{n.get('published_at', '')}</span> -
                    <span class="news-source">{n.get('source', '')}</span><br>
                    <a href="{n.get('url', '#')}" target="_blank" style="color: #e2e6ef; text-decoration: none;">
                        {n.get('title', 'No title')}
                    </a>
                </div>
                """, unsafe_allow_html=True)
        else:
            st.info("No recent news found.")
        
        #  SEC FILINGS 
        if filings:
            st.markdown('<div class="section-header">Recent SEC Filings</div>', unsafe_allow_html=True)
            for f in filings:
                st.markdown(f"""
                <div class="filing-item">
                    <strong>{f['form']}</strong> - {f['date']} -
                    <a href="{f.get('url', '#')}" target="_blank" style="color: #3b82f6;">View -></a>
                    {' - ' + f['description'] if f.get('description') else ''}
                </div>
                """, unsafe_allow_html=True)


# ════════════════════════════════════════════
#  PORTFOLIO & RISK PAGE
# ════════════════════════════════════════════
elif view_mode == "portfolio" and not selected_ticker:
    st.markdown("# Portfolio & Risk Analysis")

    tab1, tab2, tab3, tab4, tab5 = st.tabs([
        "Holdings & P&L",
        "Risk & Correlation",
        "Sector & Geography",
        "Sentiment Signals",
        "Valuation Check",
    ])

    portfolio = db.get_portfolio()

    # ── TAB 1: HOLDINGS ──
    with tab1:
        st.markdown("### Add / Update Position")
        with st.form("add_position_form", clear_on_submit=True):
            pc1, pc2, pc3, pc4 = st.columns([2, 1, 1, 1])
            with pc1:
                pos_ticker = st.text_input("Ticker", placeholder="AAPL")
            with pc2:
                pos_shares = st.number_input("Shares", min_value=0.0001, value=100.0, step=1.0)
            with pc3:
                pos_cost = st.number_input("Avg Cost ($)", min_value=0.01, value=100.0, step=0.01)
            with pc4:
                pos_currency = st.selectbox("Currency", ["USD", "EUR", "GBP", "BRL", "JPY"])
            pos_notes = st.text_input("Notes (optional)", placeholder="Long thesis, entry reason...")
            add_pos = st.form_submit_button("Save Position", type="primary")
            if add_pos and pos_ticker:
                db.add_to_portfolio(pos_ticker.strip().upper(), pos_shares, pos_cost, pos_currency, pos_notes)
                st.success(f"{pos_ticker.upper()} saved.")
                st.rerun()

        if not portfolio:
            st.info("No positions yet. Add your first position above.")
        else:
            st.markdown("### Current Holdings")
            # Enrich with live market data
            rows = []
            total_cost_basis = 0.0
            total_market_value = 0.0
            enriched_positions = []

            prog = st.progress(0, text="Fetching live prices...")
            for i, pos in enumerate(portfolio):
                prog.progress((i + 1) / len(portfolio), text=f"Fetching {pos['ticker']}...")
                mdata = get_market_data(pos["ticker"])
                curr_price = mdata.get("current_price") or pos["avg_cost"]
                cost_basis = pos["shares"] * pos["avg_cost"]
                mkt_value = pos["shares"] * curr_price
                unreal_pnl = mkt_value - cost_basis
                pnl_pct = (unreal_pnl / cost_basis * 100) if cost_basis > 0 else 0

                total_cost_basis += cost_basis
                total_market_value += mkt_value

                enriched = {
                    **pos,
                    "company_name": mdata.get("name", pos["ticker"]),
                    "current_price": curr_price,
                    "market_value": mkt_value,
                    "cost_basis": cost_basis,
                    "unrealized_pnl": unreal_pnl,
                    "pnl_pct": pnl_pct,
                    "sector": mdata.get("sector", "N/A"),
                    "country": mdata.get("country", "N/A"),
                    "price_change_pct": mdata.get("price_change_pct"),
                }
                enriched_positions.append(enriched)
                rows.append({
                    "Ticker": pos["ticker"],
                    "Company": (mdata.get("name") or pos["ticker"])[:28],
                    "Shares": pos["shares"],
                    "Avg Cost": f"${pos['avg_cost']:.2f}",
                    "Price": f"${curr_price:.2f}",
                    "Today %": f"{mdata.get('price_change_pct', 0) or 0:+.2f}%",
                    "Market Value": f"${mkt_value:,.0f}",
                    "Cost Basis": f"${cost_basis:,.0f}",
                    "P&L": f"${unreal_pnl:,.0f}",
                    "P&L %": f"{pnl_pct:+.1f}%",
                    "Weight %": "",  # filled below
                    "Sector": mdata.get("sector", "N/A"),
                })
            prog.empty()

            # Compute weights
            for r, ep in zip(rows, enriched_positions):
                w = (ep["market_value"] / total_market_value * 100) if total_market_value > 0 else 0
                r["Weight %"] = f"{w:.1f}%"
                ep["weight"] = w / 100

            st.session_state["enriched_positions"] = enriched_positions

            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

            # Summary row
            total_pnl = total_market_value - total_cost_basis
            total_pnl_pct = (total_pnl / total_cost_basis * 100) if total_cost_basis > 0 else 0
            s1, s2, s3, s4 = st.columns(4)
            s1.metric("Total Market Value", f"${total_market_value:,.0f}")
            s2.metric("Total Cost Basis", f"${total_cost_basis:,.0f}")
            s3.metric("Total Unrealized P&L", f"${total_pnl:,.0f}", delta=f"{total_pnl_pct:+.1f}%")
            s4.metric("# Positions", len(portfolio))

            # Remove position
            st.markdown("---")
            del_ticker = st.selectbox("Remove position", [""] + [p["ticker"] for p in portfolio])
            if st.button("Remove Selected Position") and del_ticker:
                db.remove_from_portfolio(del_ticker)
                st.success(f"{del_ticker} removed.")
                st.rerun()

    # ── TAB 2: RISK & CORRELATION ──
    with tab2:
        if not portfolio:
            st.info("Add positions in the Holdings tab first.")
        else:
            tickers = [p["ticker"] for p in portfolio]
            st.markdown("### Correlation & Risk Metrics")
            st.caption("Uses 1 year of daily price history. Benchmark: S&P 500 (^GSPC).")

            if st.button("Run Risk Analysis", type="primary", key="run_risk"):
                with st.spinner("Fetching price histories & computing metrics..."):
                    price_hist = fetch_portfolio_price_history(tickers, period="1y")
                    returns = compute_returns_df(price_hist)
                    corr = compute_correlation_matrix(returns)

                    # Weights from enriched positions if available
                    enriched = st.session_state.get("enriched_positions", [])
                    if enriched:
                        weights_dict = {ep["ticker"]: ep.get("weight", 1 / len(enriched)) for ep in enriched}
                    else:
                        weights_dict = {t: 1 / len(tickers) for t in tickers}

                    risk_metrics = compute_portfolio_risk_metrics(returns, weights_dict)

                st.session_state["risk_metrics"] = risk_metrics
                st.session_state["corr_matrix"] = corr
                st.session_state["risk_computed_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")

            risk_metrics = st.session_state.get("risk_metrics")
            corr = st.session_state.get("corr_matrix")
            computed_at = st.session_state.get("risk_computed_at")

            if computed_at:
                st.caption(f"Last computed: {computed_at}")

            if risk_metrics and not risk_metrics.get("error"):
                st.markdown("#### Portfolio Risk Summary")
                r1, r2, r3, r4, r5 = st.columns(5)
                r1.metric("Ann. Volatility", f"{risk_metrics.get('portfolio_volatility_pct', 'N/A')}%")
                r2.metric("Portfolio Beta", str(risk_metrics.get("portfolio_beta", "N/A")))
                r3.metric("VaR (95%, 1d)", f"{risk_metrics.get('var_95_pct', 'N/A')}%")
                r4.metric("CVaR (95%, 1d)", f"{risk_metrics.get('cvar_95_pct', 'N/A')}%")
                r5.metric("Max Drawdown", f"{risk_metrics.get('max_drawdown_pct', 'N/A')}%")

                r6, r7 = st.columns(2)
                r6.metric("Sharpe Ratio", str(risk_metrics.get("sharpe_ratio", "N/A")))
                r7.metric("Trading Days Used", str(risk_metrics.get("num_trading_days", "N/A")))

                # Per-stock metrics table
                ind_vols = risk_metrics.get("individual_vols_pct", {})
                ind_betas = risk_metrics.get("individual_betas", {})
                ind_sharpes = risk_metrics.get("individual_sharpes", {})
                if ind_vols:
                    st.markdown("#### Per-Stock Metrics")
                    stock_rows = []
                    for t in risk_metrics.get("tickers_used", []):
                        stock_rows.append({
                            "Ticker": t,
                            "Ann. Volatility %": ind_vols.get(t, "N/A"),
                            "Beta vs S&P500": ind_betas.get(t, "N/A"),
                            "Sharpe Ratio": ind_sharpes.get(t, "N/A"),
                        })
                    st.dataframe(pd.DataFrame(stock_rows), use_container_width=True, hide_index=True)

            elif risk_metrics and risk_metrics.get("error"):
                st.warning(risk_metrics["error"])

            # Correlation heatmap
            if corr is not None and not corr.empty:
                st.markdown("#### Correlation Matrix")
                fig_corr = go.Figure(data=go.Heatmap(
                    z=corr.values,
                    x=corr.columns.tolist(),
                    y=corr.index.tolist(),
                    colorscale="RdBu",
                    zmid=0,
                    zmin=-1, zmax=1,
                    text=[[f"{v:.2f}" for v in row] for row in corr.values],
                    texttemplate="%{text}",
                    showscale=True,
                ))
                fig_corr.update_layout(
                    template="plotly_dark",
                    paper_bgcolor="#0e1117",
                    plot_bgcolor="#0e1117",
                    margin=dict(l=0, r=0, t=30, b=0),
                    height=max(300, len(corr.columns) * 60),
                )
                st.plotly_chart(fig_corr, use_container_width=True)
                st.caption("Values close to 1 = highly correlated (concentrated bet). Values close to 0 = diversified.")

    # ── TAB 3: SECTOR & GEOGRAPHY ──
    with tab3:
        enriched = st.session_state.get("enriched_positions")
        if not enriched:
            # Try to load fresh if not in session
            if portfolio:
                with st.spinner("Fetching market data for exposure charts..."):
                    temp_enriched = []
                    for pos in portfolio:
                        mdata = get_market_data(pos["ticker"])
                        curr_price = mdata.get("current_price") or pos["avg_cost"]
                        temp_enriched.append({
                            **pos,
                            "market_value": pos["shares"] * curr_price,
                            "sector": mdata.get("sector", "Unknown"),
                            "country": mdata.get("country", "Unknown"),
                        })
                enriched = temp_enriched

        if not enriched:
            st.info("Add positions to see exposure breakdowns.")
        else:
            exposure = compute_exposure(enriched)
            col_s, col_g = st.columns(2)

            with col_s:
                st.markdown("#### Sector Exposure")
                sec_data = exposure.get("sector", {})
                if sec_data:
                    fig_sec = px.pie(
                        names=list(sec_data.keys()),
                        values=list(sec_data.values()),
                        color_discrete_sequence=px.colors.qualitative.Set2,
                    )
                    fig_sec.update_traces(textposition="inside", textinfo="percent+label")
                    fig_sec.update_layout(
                        template="plotly_dark", paper_bgcolor="#0e1117",
                        showlegend=True, margin=dict(l=0, r=0, t=10, b=0), height=350,
                    )
                    st.plotly_chart(fig_sec, use_container_width=True)
                    sec_df = pd.DataFrame([{"Sector": k, "Weight %": v} for k, v in sec_data.items()])
                    st.dataframe(sec_df, use_container_width=True, hide_index=True)

            with col_g:
                st.markdown("#### Geography Exposure")
                geo_data = exposure.get("geography", {})
                if geo_data:
                    fig_geo = px.pie(
                        names=list(geo_data.keys()),
                        values=list(geo_data.values()),
                        color_discrete_sequence=px.colors.qualitative.Pastel,
                    )
                    fig_geo.update_traces(textposition="inside", textinfo="percent+label")
                    fig_geo.update_layout(
                        template="plotly_dark", paper_bgcolor="#0e1117",
                        showlegend=True, margin=dict(l=0, r=0, t=10, b=0), height=350,
                    )
                    st.plotly_chart(fig_geo, use_container_width=True)
                    geo_df = pd.DataFrame([{"Country": k, "Weight %": v} for k, v in geo_data.items()])
                    st.dataframe(geo_df, use_container_width=True, hide_index=True)

    # ── TAB 4: SENTIMENT SIGNALS ──
    with tab4:
        if not portfolio:
            st.info("Add positions to see sentiment signals.")
        else:
            if st.button("Fetch Sentiment Data", type="primary", key="fetch_sentiment"):
                sentiment_all = {}
                options_all = {}
                prog2 = st.progress(0, text="Fetching sentiment...")
                for i, pos in enumerate(portfolio):
                    prog2.progress((i + 1) / len(portfolio), text=f"Fetching {pos['ticker']} sentiment...")
                    sentiment_all[pos["ticker"]] = get_sentiment_data(pos["ticker"])
                    options_all[pos["ticker"]] = get_options_sentiment(pos["ticker"])
                prog2.empty()
                st.session_state["sentiment_data"] = sentiment_all
                st.session_state["options_data"] = options_all

            sentiment_all = st.session_state.get("sentiment_data", {})
            options_all = st.session_state.get("options_data", {})

            if not sentiment_all:
                st.caption("Click 'Fetch Sentiment Data' to load signals.")
            else:
                # Summary table
                sent_rows = []
                for pos in portfolio:
                    t = pos["ticker"]
                    s = sentiment_all.get(t, {})
                    o = options_all.get(t, {})
                    sent_rows.append({
                        "Ticker": t,
                        "Short % Float": f"{s.get('short_percent_float', 'N/A')}%" if s.get("short_percent_float") else "N/A",
                        "Days to Cover": s.get("short_ratio", "N/A"),
                        "Inst. Owned %": f"{s.get('held_pct_institutions', 'N/A')}%" if s.get("held_pct_institutions") else "N/A",
                        "Insider Owned %": f"{s.get('held_pct_insiders', 'N/A')}%" if s.get("held_pct_insiders") else "N/A",
                        "Put/Call (Vol)": o.get("put_call_ratio_volume", "N/A"),
                        "Put/Call (OI)": o.get("put_call_ratio_open_interest", "N/A"),
                    })
                st.markdown("#### Sentiment Summary")
                st.dataframe(pd.DataFrame(sent_rows), use_container_width=True, hide_index=True)
                st.caption("Put/Call > 1.0 = more puts than calls (bearish positioning). Short % > 15% = high short interest.")

                # Detailed view per ticker
                detail_ticker = st.selectbox("Drill-down: select ticker", [p["ticker"] for p in portfolio], key="sent_detail")
                if detail_ticker:
                    s = sentiment_all.get(detail_ticker, {})
                    o = options_all.get(detail_ticker, {})

                    col_i, col_ins = st.columns(2)
                    with col_i:
                        st.markdown(f"**Top Institutional Holders — {detail_ticker}**")
                        inst_holders = s.get("top_institutional_holders", [])
                        if inst_holders:
                            st.dataframe(pd.DataFrame(inst_holders), use_container_width=True, hide_index=True)
                        else:
                            st.info("No institutional holder data available.")

                    with col_ins:
                        st.markdown(f"**Recent Insider Transactions — {detail_ticker}**")
                        insider_txns = s.get("recent_insider_transactions", [])
                        if insider_txns:
                            df_ins = pd.DataFrame(insider_txns)
                            # Color buy/sell
                            st.dataframe(df_ins, use_container_width=True, hide_index=True)
                        else:
                            st.info("No insider transaction data available.")

                    if o:
                        st.markdown(f"**Options Flow — {detail_ticker}** (expiry: {o.get('expiration_used', 'N/A')})")
                        oc1, oc2, oc3, oc4 = st.columns(4)
                        oc1.metric("Put/Call Vol", o.get("put_call_ratio_volume", "N/A"))
                        oc2.metric("Put/Call OI", o.get("put_call_ratio_open_interest", "N/A"))
                        oc3.metric("Calls Volume", f"{o.get('calls_volume', 0):,}")
                        oc4.metric("Puts Volume", f"{o.get('puts_volume', 0):,}")

    # ── TAB 5: VALUATION CHECK ──
    with tab5:
        if not portfolio:
            st.info("Add positions to run valuation checks.")
        else:
            st.markdown("### Valuation Sanity Check — Portfolio")
            st.caption("Compares each position's multiples vs sector peers in your watchlist and its own snapshot history.")

            val_ticker = st.selectbox("Select ticker to analyse", [p["ticker"] for p in portfolio], key="val_port_ticker")
            if st.button("Run Valuation Check", type="primary", key="run_val_port"):
                mdata = get_market_data(val_ticker)
                watchlist_all = db.get_watchlist()
                sector_peers = []
                for w_item in watchlist_all:
                    if w_item["ticker"] == val_ticker:
                        continue
                    peer_data = get_market_data(w_item["ticker"])
                    if peer_data.get("status") == "ok" and peer_data.get("sector") == mdata.get("sector"):
                        sector_peers.append(peer_data)
                snap_hist = db.get_snapshot_history(val_ticker, limit=6)
                with st.spinner(f"Running valuation analysis for {val_ticker}..."):
                    val_result = valuation_sanity_check(
                        val_ticker, mdata.get("name", val_ticker), mdata,
                        watchlist_sector_peers=sector_peers,
                        snapshot_history=snap_hist,
                    )
                st.session_state[f"val_port_{val_ticker}"] = val_result

            val_result = st.session_state.get(f"val_port_{val_ticker}")
            if val_result:
                if val_result.startswith("[Valuation Check Error]"):
                    st.error(val_result)
                else:
                    # Show quick metrics alongside
                    mdata = get_market_data(val_ticker)
                    vm1, vm2, vm3, vm4 = st.columns(4)
                    vm1.metric("P/E (TTM)", f"{mdata.get('pe_ratio', 'N/A'):.1f}" if mdata.get("pe_ratio") else "N/A")
                    vm2.metric("Fwd P/E", f"{mdata.get('forward_pe', 'N/A'):.1f}" if mdata.get("forward_pe") else "N/A")
                    vm3.metric("EV/EBITDA", f"{mdata.get('ev_ebitda', 'N/A'):.1f}" if mdata.get("ev_ebitda") else "N/A")
                    vm4.metric("Analyst Target", f"${mdata.get('analyst_target_price', 0):.2f}" if mdata.get("analyst_target_price") else "N/A")
                    st.markdown(f'<div class="summary-box">{val_result}</div>', unsafe_allow_html=True)

            # Batch valuation table for all positions
            st.markdown("---")
            st.markdown("#### Quick Valuation Table — All Positions")
            if st.button("Fetch Metrics for All Positions", key="all_val_metrics"):
                val_rows = []
                vprog = st.progress(0, text="Fetching valuation metrics...")
                for i, pos in enumerate(portfolio):
                    vprog.progress((i + 1) / len(portfolio), text=f"Fetching {pos['ticker']}...")
                    md = get_market_data(pos["ticker"])
                    curr = md.get("current_price") or 0
                    tgt = md.get("analyst_target_price") or 0
                    upside = f"{((tgt - curr) / curr * 100):.1f}%" if curr and tgt else "N/A"
                    h52 = md.get("fifty_two_week_high") or 0
                    pct_h = f"{((curr - h52) / h52 * 100):.1f}%" if h52 else "N/A"
                    val_rows.append({
                        "Ticker": pos["ticker"],
                        "P/E": round(md.get("pe_ratio"), 1) if md.get("pe_ratio") else "N/A",
                        "Fwd P/E": round(md.get("forward_pe"), 1) if md.get("forward_pe") else "N/A",
                        "EV/EBITDA": round(md.get("ev_ebitda"), 1) if md.get("ev_ebitda") else "N/A",
                        "P/B": round(md.get("price_to_book"), 1) if md.get("price_to_book") else "N/A",
                        "Analyst Target": f"${tgt:.2f}" if tgt else "N/A",
                        "Upside to Target": upside,
                        "% from 52w High": pct_h,
                        "Sector": md.get("sector", "N/A"),
                    })
                vprog.empty()
                st.session_state["val_table"] = val_rows

            val_table = st.session_state.get("val_table")
            if val_table:
                st.dataframe(pd.DataFrame(val_table), use_container_width=True, hide_index=True)


# ════════════════════════════════════════════
#  LANDING (no ticker selected)
# ════════════════════════════════════════════
else:
    st.markdown("# Stock Intelligence Dashboard")
    st.markdown("### AI-powered company monitoring for investment teams")
    st.markdown("---")
    
    st.markdown("""
    **How to use:**
    1. **Add tickers** to your watchlist using the sidebar
    2. **Click a ticker** to see its full intelligence brief
    3. **View sector analysis** to see cross-company trends
    
    Each company view includes: real-time price & metrics, AI-generated news summary, 
    SEC filings, price charts, and change detection from your last review.
    """)
    
    st.markdown("---")
    
    # Quick add
    st.markdown("#### Quick Start - Enter a ticker:")
    quick_ticker = st.text_input("Ticker", placeholder="e.g. AAPL, MSFT, GOOGL", label_visibility="collapsed")
    if quick_ticker:
        st.session_state["selected_ticker"] = quick_ticker.strip().upper()
        data = get_market_data(quick_ticker.strip().upper())
        if data.get("status") == "ok":
            db.add_to_watchlist(quick_ticker.strip().upper(), data.get("name", ""), data.get("sector", ""))
        st.rerun()



