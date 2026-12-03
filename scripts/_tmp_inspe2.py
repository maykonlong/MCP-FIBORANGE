import csv

def first_last(path):
    with open(path, 'r', encoding='utf-8-sig') as f:
        r = csv.DictReader(f)
        rows = list(r)
    if not rows:
        return None, None
    return rows[0]['time'], rows[-1]['time']

for p in ['data/_10d_bvsp.csv', 'data/_10d_dolar.csv', 'data/_10d_dolar_scale.csv']:
    try:
        f, l = first_last(p)
        print(p, '->', f, 'a', l)
    except Exception as e:
        print(p, 'ERRO', e)
