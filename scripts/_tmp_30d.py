import sys
sys.path.insert(0, r'scripts')
from agent_fiborange_dolar import baixar_dolar_yahoo, run_dolar_backtest

csv_path = baixar_dolar_yahoo('15m', '3mo')
print('CSV:', csv_path)
trades, stats = run_dolar_backtest(csv_path, perfil_nome='dolar_assertivo', scale=100000)
print('Total trades:', len(trades))
for t in trades:
    print(f"{t['gatilho'][:10]} | {t['lado']} | entry {t['preco_entrada']:.1f} -> exit {t['preco_saida']:.1f} | pts {t['pontos']:.1f} | R$ {t['brl']:.2f} | {t['resultado']} | motivo {t['motivo']}")
print('---')
print('Pontos líquidos:', stats.get('pontos_liquido'))
print('R$ líquido:', stats.get('brl_liquido', stats.get('pontos_liquido') * 0.2))
print('Skips:', stats.get('skips'))
