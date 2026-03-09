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

            # Geography (for portfolio exposure)
            "country": info.get("country", "N/A"),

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


def get_sell_side_research(ticker: str, company_name: str = "") -> dict:
    """
    Real sell-side research data via:
    1. yfinance: analyst price targets, upgrades/downgrades, recommendations summary
    2. Finviz scraping: supplementary analyst rating, RSI, performance
    No API key required.
    """
    result = {
        "ticker": ticker.upper(),
        "company_name": company_name or ticker.upper(),
        "price_targets": {},
        "recommendations_summary": {},
        "recent_actions": [],
        "finviz": {},
    }

    try:
        stock = yf.Ticker(ticker)

        # ── 1. Analyst price targets ──
        try:
            pt = stock.analyst_price_targets
            if pt and isinstance(pt, dict):
                result["price_targets"] = {
                    k: round(float(v), 2)
                    for k, v in pt.items()
                    if v is not None and _safe_val(v) is not None
                }
        except Exception:
            pass

        # ── 2. Recommendations summary (buy/hold/sell counts) ──
        try:
            rec = stock.recommendations_summary
            if rec is not None and not rec.empty:
                latest = rec.iloc[0]
                result["recommendations_summary"] = {
                    "strong_buy": int(float(latest.get("strongBuy", 0) or 0)),
                    "buy": int(float(latest.get("buy", 0) or 0)),
                    "hold": int(float(latest.get("hold", 0) or 0)),
                    "sell": int(float(latest.get("sell", 0) or 0)),
                    "strong_sell": int(float(latest.get("strongSell", 0) or 0)),
                }
        except Exception:
            pass

        # ── 3. Recent upgrades / downgrades ──
        try:
            updown = stock.upgrades_downgrades
            if updown is not None and not updown.empty:
                for date_idx, row in updown.head(15).iterrows():
                    result["recent_actions"].append({
                        "date": str(date_idx)[:10],
                        "firm": str(row.get("Firm", "") or ""),
                        "from_grade": str(row.get("FromGrade", "") or ""),
                        "to_grade": str(row.get("ToGrade", "") or ""),
                        "action": str(row.get("Action", "") or ""),
                    })
        except Exception:
            pass

    except Exception:
        pass

    # ── 4. Finviz scrape (supplementary) ──
    result["finviz"] = _scrape_finviz(ticker)

    return result


def _scrape_finviz(ticker: str) -> dict:
    """
    Scrape analyst data from Finviz: target price, analyst rating score,
    RSI, relative volume, and performance stats.
    Finviz Recom scale: 1.0 = Strong Buy ... 5.0 = Strong Sell.
    """
    url = f"https://finviz.com/quote.ashx?t={ticker.upper()}&p=d"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://finviz.com/",
    }
    try:
        resp = requests.get(url, headers=headers, timeout=15)
        if resp.status_code != 200:
            return {"error": f"HTTP {resp.status_code}"}

        soup = BeautifulSoup(resp.text, "html.parser")

        # Finviz snapshot table: alternating label / value <td> cells
        data: dict[str, str] = {}
        for row in soup.select("tr"):
            cells = row.find_all("td")
            for i in range(0, len(cells) - 1, 2):
                lbl = cells[i].get_text(strip=True)
                val = cells[i + 1].get_text(strip=True)
                if lbl:
                    data[lbl] = val

        # Scrape recent analyst news headlines from Finviz
        news_items = []
        for a in soup.select("a.tab-link-news")[:8]:
            news_items.append(a.get_text(strip=True))

        return {
            "target_price": data.get("Target Price"),
            "recommendation_score": data.get("Recom"),  # 1=StrongBuy ... 5=StrongSell
            "rsi_14": data.get("RSI (14)"),
            "short_float": data.get("Short Float"),
            "inst_own": data.get("Inst Own"),
            "insider_own": data.get("Insider Own"),
            "earnings_date": data.get("Earnings"),
            "avg_volume": data.get("Avg Volume"),
            "rel_volume": data.get("Rel Volume"),
            "perf_week": data.get("Perf Week"),
            "perf_month": data.get("Perf Month"),
            "perf_ytd": data.get("Perf YTD"),
            "analyst_headlines": news_items,
        }
    except Exception as e:
        return {"error": str(e)}


# ─────────────────────────────────────────────
# 3. STOCKANALYSIS.COM — Estimates & Revisions
# ─────────────────────────────────────────────

def scrape_stockanalysis_estimates(ticker: str) -> dict:
    """
    Scrapes consensus EPS and Revenue estimates from StockAnalysis.com.
    Returns forward estimates for current and next fiscal year/quarter.
    No API key required.
    """
    result = {
        "ticker": ticker.upper(),
        "annual_estimates": [],   # list of {year, eps_est, rev_est}
        "quarterly_estimates": [], # list of {quarter, eps_est, rev_est}
        "source": "StockAnalysis.com",
        "error": None,
    }

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
        "Referer": "https://stockanalysis.com/",
    }

    try:
        url = f"https://stockanalysis.com/stocks/{ticker.lower()}/forecast/"
        resp = requests.get(url, headers=headers, timeout=15)
        if resp.status_code != 200:
            result["error"] = f"HTTP {resp.status_code}"
            return result

        soup = BeautifulSoup(resp.text, "html.parser")

        # Find tables with annual and quarterly estimates
        tables = soup.find_all("table")
        for table in tables:
            headers_row = table.find("tr")
            if not headers_row:
                continue
            col_headers = [th.get_text(strip=True) for th in headers_row.find_all(["th", "td"])]
            if not col_headers:
                continue

            # Identify if this is annual or quarterly table
            is_quarterly = any("Q" in h and len(h) <= 8 for h in col_headers[1:])
            is_annual = any(h.isdigit() and len(h) == 4 for h in col_headers[1:])

            rows = table.find_all("tr")[1:]  # skip header
            for row in rows:
                cells = [td.get_text(strip=True) for td in row.find_all(["td", "th"])]
                if len(cells) < 2:
                    continue
                label = cells[0].lower()

                if "eps" in label or "earnings per share" in label:
                    for i, header in enumerate(col_headers[1:], 1):
                        if i < len(cells) and cells[i] not in ("-", ""):
                            entry = {"period": header, "eps_est": cells[i]}
                            if is_quarterly:
                                # Find or create matching quarterly entry
                                match = next((e for e in result["quarterly_estimates"] if e.get("period") == header), None)
                                if match:
                                    match["eps_est"] = cells[i]
                                else:
                                    result["quarterly_estimates"].append(entry)
                            elif is_annual:
                                match = next((e for e in result["annual_estimates"] if e.get("period") == header), None)
                                if match:
                                    match["eps_est"] = cells[i]
                                else:
                                    result["annual_estimates"].append(entry)

                elif "revenue" in label:
                    for i, header in enumerate(col_headers[1:], 1):
                        if i < len(cells) and cells[i] not in ("-", ""):
                            if is_quarterly:
                                match = next((e for e in result["quarterly_estimates"] if e.get("period") == header), None)
                                if match:
                                    match["rev_est"] = cells[i]
                                else:
                                    result["quarterly_estimates"].append({"period": header, "rev_est": cells[i]})
                            elif is_annual:
                                match = next((e for e in result["annual_estimates"] if e.get("period") == header), None)
                                if match:
                                    match["rev_est"] = cells[i]
                                else:
                                    result["annual_estimates"].append({"period": header, "rev_est": cells[i]})

    except Exception as e:
        result["error"] = str(e)

    return result


def scrape_stockanalysis_revisions(ticker: str) -> dict:
    """
    Scrapes analyst estimate revisions (upgrades/downgrades of EPS estimates)
    from StockAnalysis.com. Returns revision trend signal.
    """
    result = {
        "ticker": ticker.upper(),
        "eps_revisions": [],   # list of {period, direction, count}
        "revision_signal": None,  # "POSITIVE" / "NEGATIVE" / "MIXED" / "NEUTRAL"
        "source": "StockAnalysis.com",
        "error": None,
    }

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
    }

    try:
        # Try to get revision data from the analyst page
        url = f"https://stockanalysis.com/stocks/{ticker.lower()}/forecast/analyst-estimates/"
        resp = requests.get(url, headers=headers, timeout=15)
        if resp.status_code != 200:
            result["error"] = f"HTTP {resp.status_code}"
            return result

        soup = BeautifulSoup(resp.text, "html.parser")

        # Look for revision table or summary
        tables = soup.find_all("table")
        ups_total = 0
        downs_total = 0

        for table in tables:
            rows = table.find_all("tr")
            for row in rows:
                cells = [td.get_text(strip=True) for td in row.find_all(["td", "th"])]
                if len(cells) >= 2:
                    label = cells[0].lower()
                    if "up" in label or "raised" in label or "positive" in label:
                        try:
                            ups_total += int("".join(filter(str.isdigit, cells[1])) or "0")
                        except Exception:
                            ups_total += 1
                    elif "down" in label or "cut" in label or "lowered" in label or "negative" in label:
                        try:
                            downs_total += int("".join(filter(str.isdigit, cells[1])) or "0")
                        except Exception:
                            downs_total += 1

        if ups_total > 0 or downs_total > 0:
            result["eps_revisions"] = [
                {"direction": "up", "count": ups_total},
                {"direction": "down", "count": downs_total},
            ]
            if ups_total > downs_total * 1.5:
                result["revision_signal"] = "POSITIVE"
            elif downs_total > ups_total * 1.5:
                result["revision_signal"] = "NEGATIVE"
            elif ups_total > 0 and downs_total > 0:
                result["revision_signal"] = "MIXED"
            else:
                result["revision_signal"] = "NEUTRAL"

    except Exception as e:
        result["error"] = str(e)

    return result


def _safe_float_local(v):
    """Local helper to safely convert to float."""
    try:
        import math
        f = float(v)
        return None if math.isnan(f) else round(f, 4)
    except (TypeError, ValueError):
        return None


def get_consensus_estimates(ticker: str, company_name: str = "") -> dict:
    """
    Combines yfinance earnings data with StockAnalysis.com scrape
    for a complete consensus estimates picture.
    """
    result = {
        "ticker": ticker.upper(),
        "company_name": company_name,
        "yf_earnings_trend": [],
        "yf_eps_history": [],
        "stockanalysis_annual": [],
        "stockanalysis_quarterly": [],
        "revision_signal": None,
        "error": None,
    }

    # 1. yfinance earnings trend (has consensus EPS estimates)
    try:
        stock = yf.Ticker(ticker)

        # earnings_trend: DataFrame with period, growth estimates, EPS estimates
        trend = stock.earnings_trend
        if trend is not None and not trend.empty:
            for _, row in trend.iterrows():
                entry = {}
                for col in trend.columns:
                    val = row.get(col)
                    if val is not None:
                        try:
                            import math
                            if isinstance(val, float) and math.isnan(val):
                                continue
                        except Exception:
                            pass
                        entry[col] = val
                if entry:
                    result["yf_earnings_trend"].append(entry)
    except Exception:
        pass

    try:
        stock = yf.Ticker(ticker)
        # earnings_history: actual vs estimate EPS per quarter
        hist = stock.earnings_history
        if hist is not None and not hist.empty:
            for _, row in hist.head(8).iterrows():
                entry = {
                    "quarter": str(row.get("quarter", row.name))[:10] if hasattr(row, "get") else str(row.name)[:10],
                    "eps_estimate": _safe_float_local(row.get("epsEstimate")),
                    "eps_actual": _safe_float_local(row.get("epsActual")),
                    "eps_surprise_pct": _safe_float_local(row.get("epsDifference")),
                }
                if entry["eps_estimate"] is not None or entry["eps_actual"] is not None:
                    result["yf_eps_history"].append(entry)
    except Exception:
        pass

    # 2. StockAnalysis.com estimates
    try:
        sa_estimates = scrape_stockanalysis_estimates(ticker)
        result["stockanalysis_annual"] = sa_estimates.get("annual_estimates", [])
        result["stockanalysis_quarterly"] = sa_estimates.get("quarterly_estimates", [])
    except Exception:
        pass

    # 3. StockAnalysis.com revisions
    try:
        sa_revisions = scrape_stockanalysis_revisions(ticker)
        result["revision_signal"] = sa_revisions.get("revision_signal")
        result["eps_revisions"] = sa_revisions.get("eps_revisions", [])
    except Exception:
        pass

    return result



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
