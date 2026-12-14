"""seleccionar_universo.py - Universo de la demo: quita los CNAE excluidos (parametros.json) y toma n_demo empresas al azar.

Uso (desde la raíz del repo): python3 -I scripts/seleccionar_universo.py data/synthetic/generado_n1000_s2026 data/synthetic/universo
N de la demo = 904: dato real de eInforma (990 empresas de 250-300 empleados con web - 39 de CNAE 84 - 47 de CNAE 62/63).
"""
import json
import os
import sys

import pandas as pd

ENT, SAL = sys.argv[1], sys.argv[2]
HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "parametros.json"), encoding="utf-8") as f:
    P = json.load(f)
SEMILLA_UNIVERSO = 2026

e = pd.read_csv(os.path.join(ENT, "empresas.csv"), dtype={"cnae": str})
fuera = e.cnae.str.zfill(4).str[:2].isin(P["universo"]["excluir_cnae_division"])
ids = e[~fuera].sample(P["universo"]["n_demo"], random_state=SEMILLA_UNIVERSO).empresa_id.sort_values()
os.makedirs(SAL, exist_ok=True)
for t in ["empresas", "senales", "variables_ocultas"]:
    d = pd.read_csv(os.path.join(ENT, f"{t}.csv"), dtype={"cnae": str} if t == "empresas" else None)
    d[d.empresa_id.isin(ids)].to_csv(os.path.join(SAL, f"{t}.csv"), index=False)
print(f"{int(fuera.sum())} empresas fuera por CNAE {P['universo']['excluir_cnae_division']}; universo: {len(ids)}")
