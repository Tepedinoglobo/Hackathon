# Stock Intelligence Dashboard

AI-powered public company monitoring tool for investment teams. Built for the AI Hackathon - Challenge B.

## What It Does

For any stock on your watchlist, the dashboard:
- **Aggregates** real-time price, valuation metrics (P/E, EV/EBITDA), and estimates
- **Fetches** recent news and SEC filings (10-K, 10-Q, 8-K)
- **Generates** AI-powered intelligence briefs using Claude
- **Tracks** changes since your last review ("What Changed")
- **Analyzes** sector trends across your watchlist companies

**Time saved:** Company prep from ~45 min -> <10 min per company.

## Quick Setup

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure API keys
```bash
cp .env.example .env
# Edit .env and add your keys:
# - ANTHROPIC_API_KEY (from hackathon budget)
# - NEWSAPI_KEY (free at https://newsapi.org)
```

### 3. Run the dashboard
```bash
streamlit run app.py
```

The dashboard opens at `http://localhost:8501`.

## Usage

1. Add tickers via the sidebar (e.g., AAPL, MSFT, JPM)
2. Click a ticker to see its full intelligence brief
3. Use "Sector Overview" for cross-company analysis
4. Use "Overview" for a quick comparison table

## Tech Stack

- **Frontend:** Streamlit
- **Market Data:** yfinance
- **News:** NewsAPI (with yfinance fallback)
- **SEC Filings:** EDGAR API
- **AI:** Claude API (Sonnet) for summarization & analysis
- **Storage:** SQLite for snapshots & watchlist

## Project Structure

```
|-- app.py              <- Streamlit dashboard (main entry)
|-- data_fetcher.py     <- Market data, news, SEC filings
|-- ai_synthesizer.py   <- Claude API integration
|-- db.py               <- SQLite persistence
|-- requirements.txt
|-- .env.example
`-- README.md
```
