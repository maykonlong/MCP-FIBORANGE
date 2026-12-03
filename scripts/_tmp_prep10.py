# Temp: prepara CSVs de 10 dias uteis B3 (indice ^BVSP e dolar BRL=X) p/ backtest
# (deletar depois; data/ e gitignored)
import csv
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from baixar_dados_yahoo import baixar  # noqa: E402


def ultimos_dias(candles, n=10):
    datas = sorted({c["time"][:10] for c in candles})
    biz = [d for d in datas if datetime.strptime(d, "%Y-%m-%d").weekday() < 5]
    return set(biz[-n:])


def salvar(candles, dias, path, scale=1.0):
    rows = sorted((c for c in candles if c["time"][:10] in dias), key=lambda c: c["time"])
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["time", "open", "high", "low", "close", "volume"])
        w.writeheader()
        for c in rows:
            w.writerow({
                "time": c["time"],
                "open": round(c["open"] * scale, 1),
                "high": round(c["high"] * scale, 1),
                "low": round(c["low"] * scale, 1),
                "close": round(c["close"] * scale, 1),
                "volume": int(c.get("volume") or 0),
            })
    return rows


N = 10
SCALE_DOLAR = 100_000

bv = baixar("^BVSP", "15m", "1mo")
dol = baixar("BRL=X", "15m", "1mo")

dias = ultimos_dias(bv, N)

r1 = salvar(bv, dias, BASE / "data" / "_10d_bvsp.csv")
r2 = salvar(dol, dias, BASE / "data" / "_10d_dolar.csv")
r3 = salvar(dol, dias, BASE / "data" / "_10d_dolar_scale.csv", scale=SCALE_DOLAR)

print("10 dias uteis B3:", sorted(dias))
print("candles indice:", len(r1), "| ult:", r1[-1]["time"], r1[-1]["close"])
print("candles dolar :", len(r2), "| ult:", r2[-1]["time"], r2[-1]["close"])
for d in sorted(dias):
    n1 = sum(1 for c in r1 if c["time"][:10] == d)
    n2 = sum(1 for c in r2 if c["time"][:10] == d)
    print(f"   {d}: indice {n1:>2} | dolar {n2:>2}")
print("DONE_PREP")