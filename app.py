"""
app.py — Stock Intelligence Dashboard (Streamlit)
Rode com: streamlit run app.py
"""

import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from datetime import datetime

from data_fetcher import fetch_all, get_market_data, get_price_history
from ai_synthesizer import summarize_news, compare_snapshots, sector_analysis, _format_large_number
import db


# ─────────────────────────────────────────────
# PAGE CONFIG
# ─────────────────────────────────────────────

st.set_page_config(
    page_title="Stock Intelligence Dashboard",
    page_icon="📊",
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


# ─────────────────────────────────────────────
# SIDEBAR — WATCHLIST
# ─────────────────────────────────────────────

with st.sidebar:
    st.markdown("## 📊 Stock Intelligence")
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
        # Verifica se ticker é válido buscando dados rápidos
        test = get_market_data(ticker_clean)
        if test.get("status") == "ok":
            db.add_to_watchlist(ticker_clean, test.get("name", ""), test.get("sector", ""))
            st.success(f"✅ {ticker_clean} added!")
            st.rerun()
        else:
            st.error(f"❌ Ticker '{ticker_clean}' not found")
    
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
            if st.button(f"**{item['ticker']}** — {item.get('company_name', '')[:20]}", 
                        key=f"select_{item['ticker']}", use_container_width=True):
                selected_ticker = item['ticker']
                st.session_state["selected_ticker"] = item['ticker']
        with col2:
            if st.button("✕", key=f"remove_{item['ticker']}"):
                db.remove_from_watchlist(item['ticker'])
                st.rerun()
    
    st.markdown("---")
    
    # Sector view
    if watchlist:
        if st.button("📊 Sector Overview", use_container_width=True):
            st.session_state["view"] = "sector"
            st.session_state.pop("selected_ticker", None)

    # Quick view all
    if watchlist:
        if st.button("📋 Overview (all tickers)", use_container_width=True):
            st.session_state["view"] = "overview"
            st.session_state.pop("selected_ticker", None)


# ─────────────────────────────────────────────
# MAIN CONTENT
# ─────────────────────────────────────────────

# Get selected ticker from session
if "selected_ticker" in st.session_state:
    selected_ticker = st.session_state["selected_ticker"]

view_mode = st.session_state.get("view", "single")

# ─── OVERVIEW MODE ───
if view_mode == "overview" and not selected_ticker:
    st.markdown("# 📋 Watchlist Overview")
    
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


# ─── SECTOR MODE ───
elif view_mode == "sector" and not selected_ticker:
    st.markdown("# 📊 Sector Analysis")
    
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


# ─── SINGLE COMPANY VIEW ───
elif selected_ticker:
    st.session_state["view"] = "single"
    
    with st.spinner(f"Loading {selected_ticker}..."):
        all_data = fetch_all(selected_ticker)
    
    market = all_data["market_data"]
    news = all_data["news"]
    filings = all_data["filings"]
    
    if market.get("status") != "ok":
        st.error(f"Error fetching data for {selected_ticker}: {market.get('error', 'Unknown error')}")
    else:
        # ─── HEADER ───
        col1, col2 = st.columns([3, 1])
        with col1:
            st.markdown(f"# {market['name']}")
            st.markdown(f"**{market['ticker']}** · {market.get('sector', '')} · {market.get('industry', '')}")
        with col2:
            change_pct = market.get("price_change_pct", 0) or 0
            st.metric(
                label="Current Price",
                value=f"${market.get('current_price', 0):.2f}",
                delta=f"{change_pct:+.2f}%"
            )
        
        st.markdown("---")
        
        # ─── KEY METRICS ───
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
        
        # Earnings date
        if market.get("earnings_date"):
            st.info(f"📅 Next Earnings: {market['earnings_date']}")
        
        # ─── PRICE CHART ───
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
        
        # ─── AI SUMMARY ───
        st.markdown('<div class="section-header">🤖 AI Intelligence Brief</div>', unsafe_allow_html=True)
        
        with st.spinner("Generating AI analysis..."):
            summary = summarize_news(selected_ticker, market["name"], news, market)

        if isinstance(summary, str) and summary.startswith("[AI Summary Error]"):
            st.error(summary)
            st.info("Check `ANTHROPIC_API_KEY` in `.env` and confirm the key is valid/active.")
        else:
            st.markdown(f'<div class="summary-box">{summary}</div>', unsafe_allow_html=True)
        
        # Save snapshot
        db.save_snapshot(selected_ticker, market, summary)
        
        # ─── WHAT CHANGED ───
        previous = db.get_previous_snapshot(selected_ticker)
        if previous:
            st.markdown('<div class="section-header">🔄 What Changed Since Last Review</div>', unsafe_allow_html=True)
            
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
        
        # ─── NEWS ───
        st.markdown('<div class="section-header">📰 Recent News</div>', unsafe_allow_html=True)
        
        if news:
            for n in news[:8]:
                st.markdown(f"""
                <div class="news-item">
                    <span class="news-date">{n.get('published_at', '')}</span> · 
                    <span class="news-source">{n.get('source', '')}</span><br>
                    <a href="{n.get('url', '#')}" target="_blank" style="color: #e2e6ef; text-decoration: none;">
                        {n.get('title', 'No title')}
                    </a>
                </div>
                """, unsafe_allow_html=True)
        else:
            st.info("No recent news found.")
        
        # ─── SEC FILINGS ───
        if filings:
            st.markdown('<div class="section-header">📄 Recent SEC Filings</div>', unsafe_allow_html=True)
            for f in filings:
                st.markdown(f"""
                <div class="filing-item">
                    <strong>{f['form']}</strong> · {f['date']} · 
                    <a href="{f.get('url', '#')}" target="_blank" style="color: #3b82f6;">View →</a>
                    {' · ' + f['description'] if f.get('description') else ''}
                </div>
                """, unsafe_allow_html=True)


# ─── LANDING (no ticker selected) ───
else:
    st.markdown("# 📊 Stock Intelligence Dashboard")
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
    st.markdown("#### Quick Start — Enter a ticker:")
    quick_ticker = st.text_input("Ticker", placeholder="e.g. AAPL, MSFT, GOOGL", label_visibility="collapsed")
    if quick_ticker:
        st.session_state["selected_ticker"] = quick_ticker.strip().upper()
        data = get_market_data(quick_ticker.strip().upper())
        if data.get("status") == "ok":
            db.add_to_watchlist(quick_ticker.strip().upper(), data.get("name", ""), data.get("sector", ""))
        st.rerun()
