from agent_fiborange_dolar import carregar_csv_dolar, perfil_dolar_conservador, run_agent_backtest
from pathlib import Path
import csv, os

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"

# Carregar CSV de dólar (já tem ~10 dias de dados reais)
rows = carregar_csv_dolar(str(DATA / '_10d_dolar.csv'), scale=100_000)

# Gravar CSV temporário que o mock entende
tmp = DATA / '_tmp_daily_backtest.csv'
with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=["time", "open", "high", "low", "close", "volume"])
    w.writeheader()
    for r in rows:
        w.writerow({
            "time": r["time"],
            "open": round(r["open"], 1),
            "high": round(r["high"], 1),
            "low": round(r["low"], 1),
            "close": round(r["close"], 1),
            "volume": r["volume"],
        })

os.environ["MOCK_DATA_CSV"] = str(tmp)
try:
    trades, stats = run_agent_backtest(perfil_dolar_conservador(), 0, 24)
finally:
    os.environ.pop("MOCK_DATA_CSV", None)
    tmp.unlink(missing_ok=True)

# Montar relatório dia a dia
daily = {}
for t in trades:
    day = t['gatilho'][:10]
    daily[day] = daily.get(day, 0) + t['brl']

print(f'{"Data":12s} | {"Lucro R$":>10s} | {"Trades":>6s} | {"Resultado":>8s}')
print('-'*45)
for day in sorted(daily.keys()):
    d = daily[day]
    day_trades = [t for t in trades if t['gatilho'][:10] == day]
    win = sum(1 for t in day_trades if t['resultado']=='WIN')
    loss = sum(1 for t in day_trades if t['resultado']=='LOSS')
    status = 'WIN' if d>0 else 'LOSS' if d<0 else 'BE'
    print(f'{day} | {d:>10.2f} | {len(day_trades):>6d} | {status:>8s}')

print()
print(f'Total trades: {len(trades)}')
print(f'Ganhos: {sum(1 for t in trades if t["resultado"]=="WIN")}')
print(f'Perdas: {sum(1 for t in trades if t["resultado"]=="LOSS")}')
print(f'Lucro total R$: {sum(t["brl"] for t in trades):.2f}')
print(f'Maior lucro dia: {max(daily.values()):.2f}')
print(f'Menor lucro dia: {min(daily.values()):.2f}')