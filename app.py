"""
app.py  Stock Intelligence Dashboard (Streamlit)
Rode com: streamlit run app.py
"""

import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from datetime import datetime, timedelta
import os

from data_fetcher import (
    fetch_all,
    get_market_data,
    get_price_history,
    get_daily_theme_digest,
    get_newsapi_healthcheck,
    get_sell_side_research_stub,
)
from ai_synthesizer import (
    summarize_news,
    compare_snapshots,
    sector_analysis,
    summarize_theme_news,
    generate_weekly_report,
    _format_large_number,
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

        st.markdown('<div class="section-header">Sell-side Research & Capital IQ</div>', unsafe_allow_html=True)
        if st.button("Load Sell-side / Capital IQ Inputs", key=f"ss_{selected_ticker}"):
            ss_data = get_sell_side_research_stub(selected_ticker, market.get("name", ""))
            st.session_state[f"ss_data_{selected_ticker}"] = ss_data

        ss_data = st.session_state.get(f"ss_data_{selected_ticker}")
        if ss_data:
            st.write("Possible bank sources:")
            st.write(", ".join(ss_data.get("banks_possible", [])))
            capiq = ss_data.get("capital_iq", {})
            st.write(f"Capital IQ credentials configured: {capiq.get('credentials_configured', False)}")
            st.write("Suggested Capital IQ fields:")
            for fld in capiq.get("suggested_fields", []):
                st.markdown(f"- {fld}")
            st.caption(
                "Integration path: map ticker -> CIQ ID, authenticate service user, then ingest consensus revisions + target prices + transcript guidance."
            )
        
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


#  LANDING (no ticker selected) 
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



