"""
data_fetcher.py — Módulo de coleta de dados de mercado e notícias
Fontes: yfinance (preço/métricas), NewsAPI (notícias), EDGAR (filings SEC)
"""

import yfinance as yf
import requests
import os
from datetime import datetime, timedelta
from dotenv import load_dotenv

load_dotenv()

NEWSAPI_KEY = os.getenv("NEWSAPI_KEY")


# ─────────────────────────────────────────────
# 1. DADOS DE MERCADO (yfinance)
# ─────────────────────────────────────────────

def get_market_data(ticker: str) -> dict:
    """
    Busca dados de mercado atuais para um ticker.
    Retorna dict com preço, variação, métricas de valuation, setor, etc.
    """
    try:
        stock = yf.Ticker(ticker)
        info = stock.info

        # Preço e variação
        current_price = info.get("currentPrice") or info.get("regularMarketPrice")
        previous_close = info.get("previousClose") or info.get("regularMarketPreviousClose")
        
        price_change = None
        price_change_pct = None
        if current_price and previous_close and previous_close != 0:
            price_change = round(current_price - previous_close, 2)
            price_change_pct = round((price_change / previous_close) * 100, 2)

        # Estimates / Outlook (current year e next year)
        estimates = _get_estimates(stock)

        return {
            "ticker": ticker.upper(),
            "name": info.get("longName") or info.get("shortName", ticker),
            "sector": info.get("sector", "N/A"),
            "industry": info.get("industry", "N/A"),
            
            # Preço
            "current_price": current_price,
            "previous_close": previous_close,
            "price_change": price_change,
            "price_change_pct": price_change_pct,
            "currency": info.get("currency", "USD"),
            
            # Valuation
            "market_cap": info.get("marketCap"),
            "pe_ratio": info.get("trailingPE"),
            "forward_pe": info.get("forwardPE"),
            "ev_ebitda": info.get("enterpriseToEbitda"),
            "price_to_book": info.get("priceToBook"),
            
            # Range
            "fifty_two_week_high": info.get("fiftyTwoWeekHigh"),
            "fifty_two_week_low": info.get("fiftyTwoWeekLow"),
            "fifty_day_avg": info.get("fiftyDayAverage"),
            "two_hundred_day_avg": info.get("twoHundredDayAverage"),
            
            # Dividend
            "dividend_yield": info.get("dividendYield"),
            
            # Earnings
            "earnings_date": _get_next_earnings(stock),
            
            # Estimates
            "estimates": estimates,
            
            # Meta
            "fetched_at": datetime.now().isoformat(),
            "status": "ok"
        }
    except Exception as e:
        return {
            "ticker": ticker.upper(),
            "status": "error",
            "error": str(e),
            "fetched_at": datetime.now().isoformat()
        }


def _get_estimates(stock) -> dict:
    """Busca estimates de receita e earnings (current year / next year)."""
    estimates = {}
    try:
        # Revenue estimates
        rev = stock.revenue_estimate
        if rev is not None and not rev.empty:
            cols = rev.columns.tolist()
            if len(cols) >= 2:
                estimates["revenue_current_year"] = _safe_val(rev.loc["avg", cols[0]])
                estimates["revenue_next_year"] = _safe_val(rev.loc["avg", cols[1]])
                # Growth
                if estimates["revenue_current_year"] and estimates["revenue_next_year"]:
                    estimates["revenue_growth_pct"] = round(
                        (estimates["revenue_next_year"] / estimates["revenue_current_year"] - 1) * 100, 1
                    )
    except Exception:
        pass
    
    try:
        # EPS estimates
        eps = stock.earnings_estimate
        if eps is not None and not eps.empty:
            cols = eps.columns.tolist()
            if len(cols) >= 2:
                estimates["eps_current_year"] = _safe_val(eps.loc["avg", cols[0]])
                estimates["eps_next_year"] = _safe_val(eps.loc["avg", cols[1]])
                if estimates.get("eps_current_year") and estimates.get("eps_next_year") and estimates["eps_current_year"] != 0:
                    estimates["eps_growth_pct"] = round(
                        (estimates["eps_next_year"] / estimates["eps_current_year"] - 1) * 100, 1
                    )
    except Exception:
        pass
    
    return estimates


def _safe_val(val):
    """Converte valor para float seguro."""
    try:
        import math
        v = float(val)
        return None if math.isnan(v) else v
    except (ValueError, TypeError):
        return None


def _get_next_earnings(stock) -> str | None:
    """Retorna próxima data de earnings se disponível."""
    try:
        cal = stock.calendar
        if cal is not None:
            if isinstance(cal, dict):
                ed = cal.get("Earnings Date")
                if ed:
                    return str(ed[0]) if isinstance(ed, list) else str(ed)
            elif hasattr(cal, "iloc"):
                return str(cal.iloc[0, 0])
    except Exception:
        pass
    return None


def get_price_history(ticker: str, period: str = "3mo") -> "pd.DataFrame":
    """
    Retorna histórico de preços para gráficos.
    period: 1mo, 3mo, 6mo, 1y, 2y, 5y
    """
    import pandas as pd
    try:
        stock = yf.Ticker(ticker)
        hist = stock.history(period=period)
        if hist.empty:
            return pd.DataFrame()
        hist = hist.reset_index()
        hist["Date"] = hist["Date"].dt.strftime("%Y-%m-%d")
        return hist[["Date", "Open", "High", "Low", "Close", "Volume"]]
    except Exception:
        return pd.DataFrame()


# ─────────────────────────────────────────────
# 2. NOTÍCIAS (NewsAPI)
# ─────────────────────────────────────────────

def get_news(ticker: str, company_name: str = "", days_back: int = 30, max_articles: int = 10) -> list[dict]:
    """
    Busca notícias recentes sobre uma empresa via NewsAPI.
    Usa o nome da empresa como query para melhores resultados.
    """
    if not NEWSAPI_KEY:
        return _get_news_fallback(ticker, company_name, max_articles)
    
    # Monta query: nome da empresa funciona melhor que ticker
    query = company_name if company_name else ticker
    # Remove sufixos comuns (Inc., Corp., etc.)
    for suffix in [" Inc.", " Inc", " Corp.", " Corp", " Ltd.", " Ltd", " LLC", " Group", " Holdings"]:
        query = query.replace(suffix, "")
    
    from_date = (datetime.now() - timedelta(days=days_back)).strftime("%Y-%m-%d")
    
    url = "https://newsapi.org/v2/everything"
    params = {
        "q": f'"{query}"',
        "from": from_date,
        "sortBy": "relevancy",
        "language": "en",
        "pageSize": max_articles,
        "apiKey": NEWSAPI_KEY
    }
    
    try:
        resp = requests.get(url, params=params, timeout=10)
        data = resp.json()

        if data.get("status") != "ok":
            return _get_news_fallback(ticker, company_name, max_articles)

        articles = []
        for art in data.get("articles", []):
            parsed = {
                "title": art.get("title", ""),
                "source": art.get("source", {}).get("name", "Unknown"),
                "published_at": art.get("publishedAt", "")[:10],
                "description": art.get("description", ""),
                "url": art.get("url", ""),
            }
            if parsed["title"] or parsed["url"]:
                articles.append(parsed)

        if not articles:
            return _get_news_fallback(ticker, company_name, max_articles)
        return articles

    except Exception as e:
        print(f"[NewsAPI Error] {e}")
        return _get_news_fallback(ticker, company_name, max_articles)


def _get_news_fallback(ticker: str, company_name: str = "", max_articles: int = 10) -> list[dict]:
    """
    Fallback: busca notícias via yfinance (menos confiável, mas não precisa de API key).
    """
    try:
        stock = yf.Ticker(ticker)
        news = stock.news or []
        articles = []
        for item in news[:max_articles]:
            parsed = _parse_yfinance_news_item(item)
            if parsed["title"] or parsed["url"]:
                articles.append(parsed)
        return articles
    except Exception:
        return []


def _parse_yfinance_news_item(item: dict) -> dict:
    """
    Normaliza payload de news do yfinance (suporta formato antigo e novo).
    """
    content = item.get("content", {}) if isinstance(item, dict) else {}
    src = content if isinstance(content, dict) else {}

    title = item.get("title") or src.get("title") or ""

    provider = src.get("provider", {}) if isinstance(src.get("provider"), dict) else {}
    source = item.get("publisher") or provider.get("displayName") or "Unknown"

    published_at = ""
    if item.get("providerPublishTime"):
        try:
            published_at = datetime.fromtimestamp(item["providerPublishTime"]).strftime("%Y-%m-%d")
        except Exception:
            published_at = ""
    elif src.get("pubDate"):
        try:
            published_at = str(src["pubDate"])[:10]
        except Exception:
            published_at = ""

    canonical = src.get("canonicalUrl", {}) if isinstance(src.get("canonicalUrl"), dict) else {}
    click = src.get("clickThroughUrl", {}) if isinstance(src.get("clickThroughUrl"), dict) else {}
    url = item.get("link") or src.get("url") or canonical.get("url") or click.get("url") or ""

    description = item.get("summary") or src.get("summary") or src.get("description") or ""

    return {
        "title": title,
        "source": source,
        "published_at": published_at,
        "description": description,
        "url": url,
    }


# ─────────────────────────────────────────────
# 3. SEC EDGAR (Filings recentes)
# ─────────────────────────────────────────────

def get_recent_filings(ticker: str, max_filings: int = 5) -> list[dict]:
    """
    Busca filings recentes no SEC EDGAR para um ticker.
    Retorna tipo de filing, data e link.
    """
    headers = {"User-Agent": "StockDashboard hackathon@example.com"}
    
    try:
        # Busca CIK pelo ticker
        url = f"https://efts.sec.gov/LATEST/search-index?q=%22{ticker}%22&dateRange=custom&startdt=2024-01-01&forms=10-K,10-Q,8-K"
        
        # Método direto: usa a API de full-text search do EDGAR
        search_url = "https://efts.sec.gov/LATEST/search-index"
        params = {
            "q": f'"{ticker}"',
            "forms": "10-K,10-Q,8-K",
            "dateRange": "custom",
            "startdt": (datetime.now() - timedelta(days=180)).strftime("%Y-%m-%d"),
        }
        
        # Abordagem alternativa via company tickers JSON
        tickers_url = "https://www.sec.gov/files/company_tickers.json"
        resp = requests.get(tickers_url, headers=headers, timeout=10)
        tickers_data = resp.json()
        
        cik = None
        for entry in tickers_data.values():
            if entry.get("ticker", "").upper() == ticker.upper():
                cik = str(entry["cik_str"]).zfill(10)
                break
        
        if not cik:
            return []
        
        # Busca filings via EDGAR API
        filings_url = f"https://data.sec.gov/submissions/CIK{cik}.json"
        resp = requests.get(filings_url, headers=headers, timeout=10)
        data = resp.json()
        
        recent = data.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        dates = recent.get("filingDate", [])
        accessions = recent.get("accessionNumber", [])
        descriptions = recent.get("primaryDocDescription", [])
        
        filings = []
        target_forms = {"10-K", "10-Q", "8-K", "10-K/A", "10-Q/A"}
        
        for i in range(len(forms)):
            if forms[i] in target_forms:
                acc_clean = accessions[i].replace("-", "")
                filings.append({
                    "form": forms[i],
                    "date": dates[i],
                    "description": descriptions[i] if i < len(descriptions) else "",
                    "url": f"https://www.sec.gov/Archives/edgar/data/{cik.lstrip('0')}/{acc_clean}/{accessions[i]}-index.htm"
                })
                if len(filings) >= max_filings:
                    break
        
        return filings
    
    except Exception as e:
        print(f"[EDGAR Error] {e}")
        return []


# ─────────────────────────────────────────────
# 4. FUNÇÃO AGREGADORA
# ─────────────────────────────────────────────

def fetch_all(ticker: str) -> dict:
    """
    Busca TODOS os dados de um ticker de uma vez.
    Retorna dict consolidado com market_data, news e filings.
    """
    market = get_market_data(ticker)
    company_name = market.get("name", ticker)
    
    return {
        "market_data": market,
        "news": get_news(ticker, company_name),
        "filings": get_recent_filings(ticker),
    }


# ─────────────────────────────────────────────
# TEST (rode: python data_fetcher.py)
# ─────────────────────────────────────────────

if __name__ == "__main__":
    import json
    
    test_ticker = "AAPL"
    print(f"\n{'='*60}")
    print(f"  Testing data_fetcher.py — {test_ticker}")
    print(f"{'='*60}\n")
    
    # Market data
    print("📊 Market Data:")
    data = get_market_data(test_ticker)
    if data.get("status") == "error":
        print(f"   ⚠️  Error: {data.get('error', 'Unknown')}")
        print(f"   (Make sure you have internet access and yfinance is working)")
    else:
        print(f"   {data['name']} ({data['ticker']})")
        print(f"   Price: ${data.get('current_price', 'N/A')} ({data.get('price_change_pct', 'N/A')}%)")
        print(f"   P/E: {data.get('pe_ratio', 'N/A')} | EV/EBITDA: {data.get('ev_ebitda', 'N/A')}")
        print(f"   Sector: {data.get('sector', 'N/A')}")
        print(f"   Estimates: {json.dumps(data.get('estimates', {}), indent=2)}")
    
    # News
    print(f"\n📰 News (últimas):")
    news = get_news(test_ticker, data.get("name", ""))
    if news:
        for n in news[:3]:
            print(f"   [{n['published_at']}] {n['title'][:80]}...")
            print(f"   → {n['source']}")
    else:
        print("   No news found (check NewsAPI key in .env)")
    
    # Filings
    print(f"\n📄 SEC Filings:")
    filings = get_recent_filings(test_ticker)
    if filings:
        for f in filings[:3]:
            print(f"   [{f['date']}] {f['form']} - {f.get('description', '')[:60]}")
    else:
        print("   No filings found (check internet access)")
    
    print(f"\n✅ Done! Found {len(news)} news articles, {len(filings)} filings.")
