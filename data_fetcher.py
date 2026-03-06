"""
data_fetcher.py — Módulo de coleta de dados de mercado e notícias
Fontes: yfinance (preço/métricas), NewsAPI (notícias), EDGAR (filings SEC)
"""

import yfinance as yf
import requests
import os
import re
import html
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from dotenv import load_dotenv
from urllib.parse import urlparse
from bs4 import BeautifulSoup
from bs4 import XMLParsedAsHTMLWarning
import warnings

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

load_dotenv()

NEWSAPI_KEY = os.getenv("NEWSAPI_KEY")
CAPIQ_USERNAME = os.getenv("CAPIQ_USERNAME")
CAPIQ_PASSWORD = os.getenv("CAPIQ_PASSWORD")
CAPIQ_CLIENT_ID = os.getenv("CAPIQ_CLIENT_ID")

THEME_QUERIES = {
    "AI": '"artificial intelligence" OR generative AI OR LLM OR Nvidia OR OpenAI',
    "Software": "enterprise software OR SaaS OR cloud software OR cybersecurity",
    "Industrials": "industrials OR manufacturing OR automation OR logistics OR aerospace",
    "Hardware": "semiconductors OR chips OR hardware OR foundry OR datacenter",
    "Healthcare": "healthcare OR biotech OR pharma OR medtech OR clinical trial",
    "Defense": "defense industry OR aerospace defense OR missiles OR military spending OR NATO procurement",
    "Uranium & Nuclear": "uranium OR nuclear fuel OR small modular reactor OR nuclear power plant",
    "Rare Earths & Critical Minerals": "rare earth minerals OR lithium OR cobalt OR nickel OR graphite OR critical minerals",
    "Oil & Gas": "oil prices OR OPEC OR LNG OR natural gas OR upstream energy",
    "Power & Utilities": "power grid OR utilities OR electricity demand OR transmission infrastructure",
    "Consumer Goods": "consumer staples OR packaged goods OR retail demand OR discretionary spending",
    "Financials": "banks OR insurance OR asset management OR credit markets",
    "Telecom & Media": "telecom infrastructure OR media industry OR streaming OR broadband",
    "Transportation & Logistics": "shipping OR freight rates OR airlines OR railroads OR logistics",
    "Agriculture & Fertilizers": "agriculture commodities OR crop yields OR fertilizers OR potash OR grain prices",
}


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

            # Street / management proxy fields
            "analyst_target_price": info.get("targetMeanPrice"),
            "analyst_opinions_count": info.get("numberOfAnalystOpinions"),
            "earnings_growth": info.get("earningsGrowth"),
            "revenue_growth": info.get("revenueGrowth"),
            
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

    try:
        # Growth estimates table has year-based growth expectations in some tickers.
        growth = stock.growth_estimates
        if growth is not None and hasattr(growth, "loc") and "stock" in growth.columns:
            for key in ["+1y", "+5y", "-0q"]:
                if key in growth.index:
                    val = _safe_val(growth.loc[key, "stock"])
                    if val is not None:
                        estimates[f"growth_{key.replace('+', 'plus_').replace('-', 'minus_')}"] = val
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

def get_news(
    ticker: str,
    company_name: str = "",
    days_back: int = 30,
    max_articles: int = 10,
    preferred_domains: list[str] | None = None,
) -> list[dict]:
    """
    Busca notícias recentes sobre uma empresa via NewsAPI.
    Usa o nome da empresa como query para melhores resultados.
    """
    # 0) Preferred direct source scraping first (FT/Bloomberg, etc.)
    scraped = get_news_from_preferred_sources(
        query=(company_name if company_name else ticker),
        preferred_domains=preferred_domains,
        max_articles=max_articles,
    )
    if scraped:
        return scraped[:max_articles]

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
    if preferred_domains:
        params["domains"] = ",".join(preferred_domains[:20])
    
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
        return prioritize_articles_by_sources(articles, preferred_domains or [])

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


def get_theme_daily_news(
    theme: str,
    max_articles: int = 8,
    preferred_domains: list[str] | None = None,
) -> list[dict]:
    """
    Busca as notícias mais relevantes do dia para um tema/setor.
    """
    query = THEME_QUERIES.get(theme, theme)

    # 0) Preferred direct source scraping first (FT/Bloomberg, etc.)
    scraped = get_news_from_preferred_sources(
        query=query,
        preferred_domains=preferred_domains,
        max_articles=max_articles,
    )
    if scraped:
        return scraped[:max_articles]

    if not NEWSAPI_KEY:
        return []

    from_date = datetime.now().strftime("%Y-%m-%d")
    params = {
        "q": query,
        "from": from_date,
        "sortBy": "relevancy",
        "language": "en",
        "pageSize": max_articles,
        "apiKey": NEWSAPI_KEY,
    }
    if preferred_domains:
        params["domains"] = ",".join(preferred_domains[:20])
    try:
        resp = requests.get("https://newsapi.org/v2/everything", params=params, timeout=12)
        data = resp.json()
        if data.get("status") != "ok":
            return []
        items = []
        for art in data.get("articles", []):
            title = art.get("title", "") or ""
            url = art.get("url", "") or ""
            if not (title or url):
                continue
            items.append({
                "theme": theme,
                "title": title,
                "source": art.get("source", {}).get("name", "Unknown"),
                "published_at": (art.get("publishedAt", "") or "")[:10],
                "description": art.get("description", "") or "",
                "url": url,
            })
        return prioritize_articles_by_sources(items, preferred_domains or [])
    except Exception:
        return []


def get_daily_theme_digest(
    themes: list[str] | None = None,
    max_articles: int = 8,
    preferred_domains: list[str] | None = None,
) -> dict[str, list[dict]]:
    """
    Retorna notícias do dia por tema para o workflow de fechamento diário.
    """
    active_themes = themes or list(THEME_QUERIES.keys())
    return {
        theme: get_theme_daily_news(
            theme,
            max_articles=max_articles,
            preferred_domains=preferred_domains,
        )
        for theme in active_themes
    }


def get_newsapi_healthcheck(preferred_domains: list[str] | None = None) -> dict:
    """
    Healthcheck simples da NewsAPI para diagnóstico na UI.
    """
    if not NEWSAPI_KEY:
        return {"ok": False, "reason": "missing_api_key"}

    params = {
        "q": "markets",
        "from": datetime.now().strftime("%Y-%m-%d"),
        "sortBy": "publishedAt",
        "language": "en",
        "pageSize": 1,
        "apiKey": NEWSAPI_KEY,
    }
    if preferred_domains:
        params["domains"] = ",".join(preferred_domains[:20])

    try:
        resp = requests.get("https://newsapi.org/v2/everything", params=params, timeout=10)
        data = resp.json()
        if data.get("status") == "ok":
            return {"ok": True, "reason": "ok"}
        return {"ok": False, "reason": data.get("code", "unknown_error"), "message": data.get("message", "")}
    except Exception as e:
        return {"ok": False, "reason": "request_failed", "message": str(e)}


def get_news_from_preferred_sources(
    query: str,
    preferred_domains: list[str] | None = None,
    max_articles: int = 10,
) -> list[dict]:
    """
    Busca notícias diretamente em sites configurados (scraping best-effort).
    """
    domains = [d.strip().lower() for d in (preferred_domains or []) if d and d.strip()]
    if not domains:
        return []

    try:
        import db  # lazy import to avoid circular import on startup
        configured = db.get_news_sources(active_only=True)
        by_domain = {s.get("domain", "").strip().lower(): s for s in configured}
    except Exception:
        by_domain = {}

    collected = []
    for domain in domains:
        source_cfg = by_domain.get(domain, {})
        username = source_cfg.get("username", "")
        password = source_cfg.get("password", "")
        if domain.endswith("ft.com"):
            collected.extend(_scrape_ft(query, max_articles=max_articles, username=username, password=password))
        elif domain.endswith("bloomberg.com"):
            collected.extend(_scrape_bloomberg(query, max_articles=max_articles, username=username, password=password))

    dedup = _dedupe_news(collected)
    return prioritize_articles_by_sources(dedup, domains)[:max_articles]


def _scrape_ft(query: str, max_articles: int = 10, username: str = "", password: str = "") -> list[dict]:
    """
    FT scraping best-effort via search page (login flow may be blocked by anti-bot).
    """
    # username/password currently not guaranteed to work via programmatic login.
    _ = (username, password)
    try:
        rss_items = _scrape_rss_feed(
            feed_url="https://www.ft.com/rss/home",
            source_name="Financial Times",
            query=query,
            max_articles=max_articles,
        )
        if rss_items:
            return rss_items

        q = requests.utils.quote(query)
        url = f"https://www.ft.com/search?q={q}"
        resp = requests.get(url, headers=_browser_headers("www.ft.com"), timeout=15)
        if resp.status_code >= 400:
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        items = []
        for a in soup.select("a[href]"):
            href = (a.get("href") or "").strip()
            text = (a.get_text(" ", strip=True) or "").strip()
            if not href or not text:
                continue
            if "/content/" not in href and "ft.com/content/" not in href:
                continue
            full_url = href if href.startswith("http") else f"https://www.ft.com{href}"
            items.append(
                {
                    "title": text,
                    "source": "Financial Times",
                    "published_at": datetime.now().strftime("%Y-%m-%d"),
                    "description": "",
                    "url": full_url,
                }
            )
            if len(items) >= max_articles:
                break
        return items
    except Exception:
        return []


def _scrape_bloomberg(query: str, max_articles: int = 10, username: str = "", password: str = "") -> list[dict]:
    """
    Bloomberg scraping best-effort via search page (login flow may be blocked by anti-bot).
    """
    _ = (username, password)
    try:
        rss_items = _scrape_rss_feed(
            feed_url="https://feeds.bloomberg.com/markets/news.rss",
            source_name="Bloomberg",
            query=query,
            max_articles=max_articles,
        )
        if rss_items:
            return rss_items

        q = requests.utils.quote(query)
        url = f"https://www.bloomberg.com/search?query={q}"
        resp = requests.get(url, headers=_browser_headers("www.bloomberg.com"), timeout=15)
        if resp.status_code >= 400:
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        items = []
        for a in soup.select("a[href]"):
            href = (a.get("href") or "").strip()
            text = (a.get_text(" ", strip=True) or "").strip()
            if not href or not text:
                continue
            if "/news/articles/" not in href:
                continue
            full_url = href if href.startswith("http") else f"https://www.bloomberg.com{href}"
            items.append(
                {
                    "title": text,
                    "source": "Bloomberg",
                    "published_at": datetime.now().strftime("%Y-%m-%d"),
                    "description": "",
                    "url": full_url,
                }
            )
            if len(items) >= max_articles:
                break
        return items
    except Exception:
        return []


def _browser_headers(host: str) -> dict:
    return {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"https://{host}/",
    }


def _dedupe_news(items: list[dict]) -> list[dict]:
    seen = set()
    out = []
    for it in items:
        key = ((it.get("url") or "").strip().lower(), (it.get("title") or "").strip().lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(it)
    return out


def _scrape_rss_feed(feed_url: str, source_name: str, query: str, max_articles: int = 10) -> list[dict]:
    """
    Parse RSS oficial e filtra por palavras-chave do tema/empresa.
    """
    try:
        resp = requests.get(feed_url, headers=_browser_headers(urlparse(feed_url).netloc), timeout=15)
        if resp.status_code >= 400:
            return []
        parsed_items = _parse_rss_items(resp.text)
        all_items = []
        filtered_items = []
        tokens = _query_tokens(query)

        for row in parsed_items:
            title = row.get("title", "")
            desc = row.get("description", "")
            link = _normalize_url(row.get("link", ""))
            pub = row.get("published_at", "")

            if not (title and link):
                continue

            item = {
                "title": title,
                "source": source_name,
                "published_at": (pub or "")[:16],
                "description": desc,
                "url": link,
            }
            all_items.append(item)

            full_text = f"{title} {desc}".lower()
            if not tokens or any(tok in full_text for tok in tokens):
                filtered_items.append(item)

            if len(all_items) >= max_articles * 3:
                break

        if filtered_items:
            return filtered_items[:max_articles]
        return all_items[:max_articles]
    except Exception:
        return []


def _query_tokens(query: str) -> list[str]:
    q = (query or "").lower()
    # remove operators and very short tokens
    raw = (
        q.replace('"', " ")
        .replace("(", " ")
        .replace(")", " ")
        .replace("or", " ")
        .replace("and", " ")
        .split()
    )
    stop = {"the", "for", "with", "from", "that", "this", "market", "markets"}
    tokens = [t.strip() for t in raw if len(t.strip()) >= 3 and t.strip() not in stop]
    # avoid too-aggressive filtering
    return tokens[:12]


def _normalize_url(url: str) -> str:
    u = html.unescape((url or "").strip())
    if not u:
        return ""
    if not u.startswith("http://") and not u.startswith("https://"):
        return ""
    return u


def _parse_rss_items(xml_text: str) -> list[dict]:
    """
    Robust RSS parsing using ElementTree. Some feeds put article URL in <link/> tail text.
    """
    out = []
    try:
        root = ET.fromstring(xml_text)
    except Exception:
        return out

    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        desc = (item.findtext("description") or "").strip()
        pub = (item.findtext("pubDate") or item.findtext("pubdate") or "").strip()

        link_elem = item.find("link")
        link = ""
        if link_elem is not None:
            link = (link_elem.text or "").strip()
            if not link:
                link = (link_elem.tail or "").strip()
        if not link:
            raw = ET.tostring(item, encoding="unicode")
            url_match = re.search(r"https?://[^\\s<>\"]+", raw or "")
            link = url_match.group(0) if url_match else ""

        out.append(
            {
                "title": html.unescape(title),
                "description": html.unescape(desc),
                "published_at": pub,
                "link": html.unescape(link),
            }
        )
    return out


def get_sell_side_research_stub(ticker: str, company_name: str = "") -> dict:
    """
    Placeholder para integração de research sell-side e Capital IQ.
    """
    available_banks = [
        "J.P. Morgan",
        "Morgan Stanley",
        "Goldman Sachs",
        "Bank of America",
        "UBS",
        "Citi",
        "BTG Pactual",
        "Itaú BBA",
        "Bradesco BBI",
    ]
    has_capiq_credentials = bool(CAPIQ_USERNAME and CAPIQ_PASSWORD and CAPIQ_CLIENT_ID)

    return {
        "ticker": ticker.upper(),
        "company_name": company_name or ticker.upper(),
        "status": "integration_needed",
        "banks_possible": available_banks,
        "capital_iq": {
            "credentials_configured": has_capiq_credentials,
            "next_step": (
                "Conectar API/SDK do S&P Capital IQ Pro com credenciais de serviço e mapeamento por ticker/CIQ ID."
            ),
            "suggested_fields": [
                "Consensus EPS (NTM / NTM+1)",
                "Consensus Revenue (FY+1 / FY+2)",
                "Target Price and Rating Distribution",
                "Estimate Revisions (7d/30d/90d)",
                "Transcript Highlights / Guidance Quotes",
            ],
        },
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

def fetch_all(ticker: str, preferred_domains: list[str] | None = None) -> dict:
    """
    Busca TODOS os dados de um ticker de uma vez.
    Retorna dict consolidado com market_data, news e filings.
    """
    market = get_market_data(ticker)
    company_name = market.get("name", ticker)
    
    return {
        "market_data": market,
        "news": get_news(ticker, company_name, preferred_domains=preferred_domains),
        "filings": get_recent_filings(ticker),
    }


def prioritize_articles_by_sources(articles: list[dict], preferred_domains: list[str]) -> list[dict]:
    """Ordena notícias priorizando domínios preferidos."""
    if not preferred_domains:
        return articles

    normalized = [d.strip().lower() for d in preferred_domains if d and d.strip()]
    domain_rank = {d: i for i, d in enumerate(normalized)}

    def _rank(item: dict):
        domain = extract_domain(item.get("url", ""))
        best = len(normalized) + 1
        for d, idx in domain_rank.items():
            if domain == d or domain.endswith("." + d):
                best = min(best, idx)
        # Source preferred first, then keep original order-ish by date desc
        date_key = item.get("published_at", "") or ""
        return (best, date_key)

    return sorted(articles, key=_rank)


def extract_domain(url: str) -> str:
    """Extrai domínio de URL."""
    try:
        return (urlparse(url).netloc or "").lower().replace("www.", "")
    except Exception:
        return ""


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
