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
MODEL = "claude-sonnet-4-20250514"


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
