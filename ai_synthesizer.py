"""
ai_synthesizer.py — Módulo de síntese com IA (Claude API)
Responsável por: sumarizar notícias, gerar análise, comparar snapshots, análise setorial
"""

import os
import json
from datetime import datetime
from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv()

client = Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
MODEL = "claude-sonnet-4-6"


# ─────────────────────────────────────────────
# 1. SUMARIZAÇÃO DE NOTÍCIAS
# ─────────────────────────────────────────────

def summarize_news(ticker: str, company_name: str, news: list[dict], market_data: dict = None) -> str:
    """
    Recebe lista de notícias e dados de mercado, retorna resumo estruturado.
    """
    if not news:
        return f"Nenhuma notícia recente encontrada para {company_name} ({ticker})."
    
    # Monta contexto de notícias
    news_text = ""
    for i, n in enumerate(news, 1):
        news_text += f"\n{i}. [{n['published_at']}] {n['title']}"
        if n.get('description'):
            news_text += f"\n   {n['description']}"
        news_text += f"\n   Source: {n['source']}\n"
    
    # Contexto de mercado (opcional)
    market_context = ""
    if market_data and market_data.get("status") == "ok":
        market_context = f"""
Current Market Data:
- Price: ${market_data.get('current_price', 'N/A')} ({market_data.get('price_change_pct', 'N/A')}% today)
- P/E: {market_data.get('pe_ratio', 'N/A')} | Forward P/E: {market_data.get('forward_pe', 'N/A')}
- EV/EBITDA: {market_data.get('ev_ebitda', 'N/A')}
- Market Cap: ${_format_large_number(market_data.get('market_cap'))}
- 52w Range: ${market_data.get('fifty_two_week_low', 'N/A')} - ${market_data.get('fifty_two_week_high', 'N/A')}
- Sector: {market_data.get('sector', 'N/A')} | Industry: {market_data.get('industry', 'N/A')}
"""

    prompt = f"""You are a senior equity research analyst preparing a brief for an investment committee.

Company: {company_name} ({ticker})
{market_context}
Recent News (last 30 days):
{news_text}

Write a concise intelligence brief in English with these sections:

**Key Developments**
The 2-3 most material events or announcements. Focus on what actually matters for an investor.

**Market Sentiment & Outlook**
What is the overall narrative around this stock? Is sentiment improving or deteriorating? Any upcoming catalysts?

**Risks & Watch Items**
Specific risks to monitor or red flags from the news flow.

**Bottom Line**
One sentence: what's the single most important thing an analyst needs to know about this company right now?

Rules:
- Be concise and actionable — this is a quick-scan brief, not a research report
- Distinguish between material news and noise
- If news is sparse or low-quality, say so honestly
- Use bullet points sparingly, prefer dense prose
- Total length: 200-350 words max"""

    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=800,
            messages=[{"role": "user", "content": prompt}]
        )
        return response.content[0].text
    except Exception as e:
        return f"[AI Summary Error] {str(e)}"


# ─────────────────────────────────────────────
# 2. COMPARAÇÃO "O QUE MUDOU"
# ─────────────────────────────────────────────

def compare_snapshots(ticker: str, company_name: str, 
                       current: dict, previous: dict) -> str:
    """
    Compara snapshot atual com anterior e gera resumo de mudanças.
    current/previous = dict com market_data + summary da época.
    """
    if not previous:
        return "First review — no previous snapshot to compare."
    
    prompt = f"""You are a senior equity research analyst. Compare these two snapshots of {company_name} ({ticker}) and highlight what changed.

PREVIOUS SNAPSHOT ({previous.get('date', 'unknown date')}):
- Price: ${previous.get('price', 'N/A')}
- P/E: {previous.get('pe_ratio', 'N/A')}
- EV/EBITDA: {previous.get('ev_ebitda', 'N/A')}
- Summary at the time: {previous.get('summary', 'N/A')}

CURRENT SNAPSHOT ({current.get('date', 'today')}):
- Price: ${current.get('price', 'N/A')}
- P/E: {current.get('pe_ratio', 'N/A')}
- EV/EBITDA: {current.get('ev_ebitda', 'N/A')}
- Current summary: {current.get('summary', 'N/A')}

Write a brief "What Changed" section (100-150 words):
1. Key metric changes (price, valuation shifts)
2. New developments since last review
3. Has the investment thesis changed? Better or worse?

Be direct and specific. Start with the most important change."""

    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=400,
            messages=[{"role": "user", "content": prompt}]
        )
        return response.content[0].text
    except Exception as e:
        return f"[Comparison Error] {str(e)}"


# ─────────────────────────────────────────────
# 3. ANÁLISE SETORIAL
# ─────────────────────────────────────────────

def sector_analysis(sector: str, companies_data: list[dict]) -> str:
    """
    Gera análise consolidada de um setor a partir de dados de múltiplas empresas.
    companies_data = lista de dicts com {ticker, name, price_change_pct, pe_ratio, summary}
    """
    if not companies_data:
        return "No companies data available for sector analysis."
    
    companies_text = ""
    for c in companies_data:
        companies_text += f"\n- {c.get('name', '')} ({c.get('ticker', '')}): "
        companies_text += f"Price change: {c.get('price_change_pct', 'N/A')}%, "
        companies_text += f"P/E: {c.get('pe_ratio', 'N/A')}, "
        companies_text += f"EV/EBITDA: {c.get('ev_ebitda', 'N/A')}"
        if c.get('summary'):
            companies_text += f"\n  Recent: {c['summary'][:200]}"
    
    prompt = f"""You are a senior equity research analyst writing a sector overview.

Sector: {sector}
Companies in watchlist:
{companies_text}

Write a sector intelligence brief (150-250 words):

**Sector Trends**
What themes are emerging across these companies? Common tailwinds or headwinds?

**Relative Performance**
Who is outperforming/underperforming and why?

**Sector Outlook**
What should the investment team watch for in this sector over the next 30-60 days?

Be specific to these companies. Reference them by name."""

    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=600,
            messages=[{"role": "user", "content": prompt}]
        )
        return response.content[0].text
    except Exception as e:
        return f"[Sector Analysis Error] {str(e)}"


def summarize_theme_news(theme: str, news: list[dict], as_of_date: str | None = None) -> str:
    """
    Resume as notícias mais importantes do dia para um tema/setor.
    """
    if not news:
        return f"No relevant daily news found for {theme}."

    date_ref = as_of_date or datetime.now().strftime("%Y-%m-%d")
    news_text = ""
    for i, n in enumerate(news[:12], 1):
        news_text += f"\n{i}. [{n.get('published_at', '')}] {n.get('title', '')}"
        if n.get("description"):
            news_text += f"\n   {n['description']}"
        news_text += f"\n   Source: {n.get('source', 'Unknown')}\n"

    prompt = f"""You are preparing an end-of-day thematic briefing for an investment team.

Theme: {theme}
Date: {date_ref}
News items:
{news_text}

Write in English with:
1) What mattered most today (2-4 bullets)
2) Why it matters for investors
3) What to watch tomorrow

Keep it concise (120-220 words), avoid generic statements, and separate signal from noise."""

    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=600,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.content[0].text
    except Exception as e:
        return f"[Theme Summary Error] {str(e)}"


def generate_weekly_report(
    week_label: str,
    companies_payload: list[dict],
    theme_payload: dict[str, list[dict]],
) -> str:
    """
    Gera um relatório semanal consolidado.
    """
    companies_text = ""
    for c in companies_payload:
        companies_text += (
            f"\n- {c.get('ticker', '')} | {c.get('company_name', '')}"
            f"\n  Price: {c.get('price', 'N/A')} | P/E: {c.get('pe_ratio', 'N/A')} | EV/EBITDA: {c.get('ev_ebitda', 'N/A')}"
            f"\n  Weekly highlights: {c.get('highlights', 'N/A')[:400]}"
        )

    themes_text = ""
    for theme, items in theme_payload.items():
        themes_text += f"\nTheme: {theme}"
        for n in items[:6]:
            themes_text += f"\n- {n.get('title', '')} ({n.get('source', 'Unknown')})"

    prompt = f"""You are writing a weekly portfolio intelligence report for buy-side analysts.

Week: {week_label}

Company inputs:
{companies_text}

Theme inputs:
{themes_text}

Write the report in English with sections:
1) Weekly Executive Summary
2) Company Highlights (by ticker)
3) Theme/Sector Highlights
4) Risks and Watchlist for next week
5) Data quality caveats (if any)

Keep it actionable and concise (400-700 words)."""
    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=1400,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.content[0].text
    except Exception as e:
        return f"[Weekly Report Error] {str(e)}"


# ─────────────────────────────────────────────
# 5. VALUATION SANITY CHECK
# ─────────────────────────────────────────────

def valuation_sanity_check(
    ticker: str,
    company_name: str,
    market_data: dict,
    watchlist_sector_peers: list[dict] | None = None,
    snapshot_history: list[dict] | None = None,
) -> str:
    """
    AI-powered valuation assessment: compares current multiples vs sector peers,
    historical snapshots, 52w range, and analyst consensus.
    """
    current = market_data.get("current_price") or 0
    high_52w = market_data.get("fifty_two_week_high") or 0
    low_52w = market_data.get("fifty_two_week_low") or 0
    target = market_data.get("analyst_target_price") or 0

    pct_from_high = f"{((current - high_52w) / high_52w * 100):.1f}%" if high_52w else "N/A"
    pct_from_low = f"{((current - low_52w) / low_52w * 100):.1f}%" if low_52w else "N/A"
    upside_to_target = f"{((target - current) / current * 100):.1f}%" if current and target else "N/A"

    # Sector peers context
    peer_context = ""
    if watchlist_sector_peers:
        peer_context = "\nSector peers (from watchlist — same sector):\n"
        for p in watchlist_sector_peers:
            peer_context += (
                f"  - {p.get('name', '')} ({p.get('ticker', '')}): "
                f"P/E={p.get('pe_ratio', 'N/A')}, "
                f"Fwd P/E={p.get('forward_pe', 'N/A')}, "
                f"EV/EBITDA={p.get('ev_ebitda', 'N/A')}, "
                f"P/B={p.get('price_to_book', 'N/A')}\n"
            )

    # Historical snapshots context
    hist_context = ""
    if snapshot_history and len(snapshot_history) >= 2:
        hist_context = "\nHistorical P/E from prior snapshots (newest first):\n"
        for snap in snapshot_history[:5]:
            hist_context += f"  - {snap.get('snapshot_date', '')}: P/E={snap.get('pe_ratio', 'N/A')}, Price=${snap.get('price', 'N/A')}\n"

    prompt = f"""You are a senior equity analyst performing a quick valuation sanity check.

Company: {company_name} ({ticker})
Sector: {market_data.get('sector', 'N/A')} | Industry: {market_data.get('industry', 'N/A')}

Current Valuation Multiples:
- Price: ${current}
- P/E (TTM): {market_data.get('pe_ratio', 'N/A')}
- Forward P/E: {market_data.get('forward_pe', 'N/A')}
- EV/EBITDA: {market_data.get('ev_ebitda', 'N/A')}
- Price/Book: {market_data.get('price_to_book', 'N/A')}
- Dividend Yield: {market_data.get('dividend_yield', 'N/A')}

Price Range & Consensus:
- 52w High: ${high_52w} → {pct_from_high} from current
- 52w Low: ${low_52w} → {pct_from_low} from current
- Consensus Target: ${target} → {upside_to_target} upside/downside
- # Analyst Opinions: {market_data.get('analyst_opinions_count', 'N/A')}
- Earnings Growth (yoy): {market_data.get('earnings_growth', 'N/A')}
- Revenue Growth (yoy): {market_data.get('revenue_growth', 'N/A')}
{peer_context}{hist_context}
Write a concise valuation sanity check (150–200 words) with these labeled sections:

**Valuation Signal:** [CHEAP / FAIR VALUE / RICH / VERY RICH] — one-line rationale.

**vs Peers:** How do current multiples compare to sector peers? Is any premium/discount justified?

**vs Own History:** Has valuation expanded or compressed recently? What does that signal?

**Analyst View:** What does the consensus target imply? Is conviction high or low?

**Key Risk:** The single biggest valuation risk to flag (multiple compression, miss risk, etc.).

Be direct. Reference specific numbers. Flag stretched or unusually cheap multiples explicitly."""

    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=550,
            messages=[{"role": "user", "content": prompt}]
        )
        return response.content[0].text
    except Exception as e:
        return f"[Valuation Check Error] {str(e)}"


# ─────────────────────────────────────────────
# UTILS
# ─────────────────────────────────────────────

def _format_large_number(n) -> str:
    """Formata números grandes: 1.5T, 230B, 45M"""
    if n is None:
        return "N/A"
    n = float(n)
    if n >= 1e12:
        return f"{n/1e12:.1f}T"
    elif n >= 1e9:
        return f"{n/1e9:.1f}B"
    elif n >= 1e6:
        return f"{n/1e6:.1f}M"
    else:
        return f"{n:,.0f}"


# ─────────────────────────────────────────────
# TEST
# ─────────────────────────────────────────────

if __name__ == "__main__":
    # Teste rápido com dados mock
    mock_news = [
        {
            "title": "Apple Reports Record Q1 Revenue of $124 Billion",
            "source": "Reuters",
            "published_at": "2025-02-28",
            "description": "Apple exceeded analyst expectations with strong iPhone and services growth."
        },
        {
            "title": "Apple Vision Pro Sales Disappoint in First Year",
            "source": "Bloomberg",
            "published_at": "2025-02-25",
            "description": "The mixed reality headset sold below initial projections, raising questions about the product category."
        },
        {
            "title": "Apple Expands AI Features with iOS 18.4 Update",
            "source": "TechCrunch",
            "published_at": "2025-02-20",
            "description": "New Apple Intelligence features rolling out including enhanced Siri capabilities."
        }
    ]
    
    print("Testing AI summarization...")
    summary = summarize_news("AAPL", "Apple Inc.", mock_news)
    print(summary)
