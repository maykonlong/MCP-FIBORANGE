import subprocess
import sys

def run(csv, perfil, scale, label):
    cmd = [sys.executable, 'scripts/agent_fiborange_dolar.py', '--csv', csv, '--perfil', perfil, '--scale', str(scale)]
    print(f'\n=== {label} ===')
    subprocess.run(cmd, check=False)

if __name__ == '__main__':
    run('data/_10d_dolar.csv', 'dolar_conservador', 100_000, 'DÓLAR conservador (stop R$50, meta R$100, min_score=0.55)')
    run('data/WIN$N_M15.csv', 'conservador', 1, 'MINI ÍNDICE conservador (stop R$50, meta R$100)')