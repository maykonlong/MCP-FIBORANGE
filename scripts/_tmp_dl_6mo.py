import sys
import csv
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "scripts"))
from baixar_dados_yahoo import baixar  # noqa

candles = baixar("BRL=X", "15m", "5d")
p = BASE / "data" / "_dl_dolar_yahoo.csv"
with open(p, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=["time", "open", "high", "low", "close", "volume"])
    w.writeheader()
    for c in candles:
        w.writerow({
            "time": c["time"],
            "open": c["open"],
            "high": c["high"],
            "low": c["low"],
            "close": c["close"],
            "volume": int(c.get("volume") or 0),
        })
print("total:", len(candles))
print("first:", candles[0]["time"])
print("last:", candles[-1]["time"])