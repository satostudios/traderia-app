
import asyncio
import json
import asyncpg
import os
from datetime import datetime
import yfinance as yf
import pandas as pd

# Defina DATABASE_URL no ambiente; nunca versionar a senha do banco.
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://market_user:<defina-a-senha>@db:5432/traderia_db")

async def get_current_prices(tickers):
    data = {}
    valid_tickers = [t for t in tickers if t and isinstance(t, str)]
    chunk_size = 20
    for i in range(0, len(valid_tickers), chunk_size):
        chunk = valid_tickers[i:i + chunk_size]
        try:
            batch = yf.download(chunk, period='1d', interval='1d', progress=False)
            if not batch.empty:
                for ticker in chunk:
                    if ticker in batch['Close']:
                        val = batch['Close'][ticker].iloc[-1]
                        if pd.notna(val):
                            data[ticker] = float(val)
                    elif len(chunk) == 1:
                        val = batch['Close'].iloc[-1]
                        if pd.notna(val):
                            data[chunk[0]] = float(val)
        except Exception as e:
            pass
    return data

async def backtest():
    conn = await asyncpg.connect(DATABASE_URL)
    rows = await conn.fetch("SELECT report_date, report_json FROM daily_reports WHERE report_json->'screener' IS NOT NULL ORDER BY report_date ASC;")
    
    recommendations = []
    all_tickers = set()
    
    for row in rows:
        report_date = row['report_date']
        report_json = row['report_json']
        if isinstance(report_json, str):
            report_json = json.loads(report_json)
            
        screener = report_json.get('screener', {})
        for market, market_data in screener.items():
            hits = market_data.get('hits', [])
            for hit in hits:
                ai = hit.get('ai_analysis')
                if ai and ai != 'null':
                    if isinstance(ai, str):
                        try:
                            ai = json.loads(ai)
                        except:
                            continue
                    
                    score = ai.get('score_confianca') or ai.get('confidence_score')
                    if score and score >= 85:
                        ticker = hit.get('ticker')
                        entry = hit.get('close')
                        if ticker and entry:
                            recommendations.append({
                                'date': report_date.strftime('%Y-%m-%d'),
                                'ticker': ticker,
                                'entry_price': float(entry),
                                'score': score,
                                'direction': ai.get('direcao', 'compra')
                            })
                            all_tickers.add(ticker)
    
    current_prices = await get_current_prices(list(all_tickers))
    
    results = []
    wins = 0
    total_gain = 0
    
    for rec in recommendations:
        curr = current_prices.get(rec['ticker'])
        if curr:
            gain = ((curr - rec['entry_price']) / rec['entry_price']) * 100
            if rec['direction'] == 'venda':
                gain = -gain
            
            # Filter out extreme outliers likely due to stock splits not adjusted in raw entry prices
            # (e.g. a stock split not reflected in the stored entry price)
            if gain < -50 or gain > 200:
                continue

            wins += 1 if gain > 0 else 0
            total_gain += gain
                
            results.append({
                "Data": rec['date'],
                "Ticker": rec['ticker'],
                "Score": rec['score'],
                "Direção": rec['direction'],
                "Entrada": rec['entry_price'],
                "Atual": round(curr, 2),
                "Ganho %": round(gain, 2),
                "Resultado": "✅ LUCRO" if gain > 0 else "❌ PREJUÍZO"
            })
    
    results.sort(key=lambda x: x['Data'])
    
    if not results:
        print("No valid recommendations found.")
        return

    win_rate = (wins / len(results)) * 100
    avg_gain = total_gain / len(results)

    output = f"# Backtesting & System Validation - Traderia\n\n"
    output += f"**Período:** {results[0]['Data']} a {results[-1]['Data']}\n"
    output += f"**Filtro:** Score de Confiança >= 85%\n"
    output += f"**Total de Sinais Analisados:** {len(results)}\n"
    output += f"**Taxa de Acerto (Win Rate):** {win_rate:.2f}%\n"
    output += f"**Retorno Médio por Trade:** {avg_gain:.2f}%\n\n"
    
    output += "## Sumário de Operações\n\n"
    output += "| Data | Ticker | Score | Direção | Entrada | Atual | Ganho % | Resultado |\n"
    output += "|------|--------|-------|---------|---------|-------|---------|-----------|\n"
    for r in results:
        output += f"| {r['Data']} | {r['Ticker']} | {r['Score']} | {r['Direção']} | {r['Entrada']} | {r['Atual']} | {r['Ganho %']}% | {r['Resultado']} |\n"

    print(output)
    await conn.close()

if __name__ == "__main__":
    asyncio.run(backtest())
