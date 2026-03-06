# Stock Intelligence Dashboard

AI-powered public company monitoring tool for investment teams. Built for the AI Hackathon - Challenge B.

## What It Does

For any stock on your watchlist, the dashboard:
- **Aggregates** real-time price, valuation metrics (P/E, EV/EBITDA), and estimates
- **Fetches** recent news and SEC filings (10-K, 10-Q, 8-K)
- **Generates** AI-powered intelligence briefs using Claude
- **Tracks** changes since your last review ("What Changed")
- **Analyzes** sector trends across your watchlist companies
- **Collects daily theme headlines** (AI, Software, Industrials, Hardware, Healthcare) for end-of-day briefings
- **Builds weekly reports** across companies and themes
- **Shows sell-side / Capital IQ integration slots** for broker research and consensus datasets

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
# - CAPIQ_USERNAME / CAPIQ_PASSWORD / CAPIQ_CLIENT_ID (if using Capital IQ integration)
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
5. Use "Daily Themes (EOD)" to generate thematic end-of-day inputs
6. Use "Weekly Report" to generate and export a weekly markdown report
7. Use "Data Sources" to configure prioritized websites + credentials (and Capital IQ login)

## External Connections

- **Claude API (Anthropic):** AI company summary, what-changed analysis, daily theme summary, weekly report generation.
- **NewsAPI:** primary source for daily thematic and company news.
- **Yahoo Finance (yfinance):** market data, estimates, fallback news feed.
- **SEC EDGAR:** recent filings (10-K/10-Q/8-K).
- **Capital IQ (placeholder in code):** expected for consensus revisions, broker estimates, ratings and target-price datasets.

## Capital IQ Integration Notes

Current code provides a UI/data placeholder (`get_sell_side_research_stub`) and expected fields.
To fully integrate Capital IQ, you need:

1. Service credentials and approved API access.
2. Ticker-to-CIQ-ID mapping logic.
3. Fetch jobs for consensus/revisions/transcript-guidance data.
4. Normalization layer to map CIQ fields into dashboard schema.

Most error-prone points:
- Symbol/entity mapping mismatch.
- Inconsistent refresh timing across providers (news, estimates, prices).
- Prompt quality drift if raw data is noisy or sparse.
- API quota and auth failures during end-of-day spikes.

## Credential Storage Note

The current implementation stores website and Capital IQ credentials in local SQLite for convenience.
For production/enterprise use, move credentials to an encrypted secrets manager (Vault, AWS Secrets Manager, Azure Key Vault, etc.).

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
