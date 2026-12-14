"""generar_embudo.py - resultados de llamadas SIMULADOS (HIPOTESIS): embudo reunion -> oportunidad -> ganada/perdida.
Uso: python3 -I generar_embudo.py CARPETA_ENTRADA CARPETA_SALIDA ESCENARIO [SEMILLA]   (ESCENARIO = pesimista | central | optimista)
SEMILLA (opcional) sustituye a la de parametros.json.
Entrada: empresas.csv, senales.csv, variables_ocultas.csv.  Parametros: parametros.json (junto al script).
Pasos: quita sector IT y AAPP (CNAE 62/63/84) -> notas Ciber (reglas_ciber.py) -> variables ocultas nuevas (canal_msp, incidente)
       -> 3 etapas con logit calibrado a la tasa del escenario -> embudo.csv.
Solo las empresas en estado 'llamar' entran al embudo. Ocultas (canal_msp, incidente, presupuesto_ti, madurez) mueven el
embudo pero NO salen en empresas_modelo.csv."""
import sys, os, json
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import reglas_ciber as R

ent, sal, esc = sys.argv[1], sys.argv[2], sys.argv[3]
with open(os.path.join(HERE, "parametros.json"), encoding="utf-8") as fh:
    P = json.load(fh)
os.makedirs(sal, exist_ok=True)
rng = np.random.default_rng(int(sys.argv[4]) if len(sys.argv) > 4 else P["semilla"])

e = pd.read_csv(f"{ent}/empresas.csv", dtype={"cnae": str}); s = pd.read_csv(f"{ent}/senales.csv"); o = pd.read_csv(f"{ent}/variables_ocultas.csv")
it = e.cnae.str.zfill(4).str[:2].isin(P["universo"]["excluir_cnae_division"])
keep = set(e.empresa_id[~it])
print(f"CNAE excluidos {P['universo']['excluir_cnae_division']} fuera: {int(it.sum())} empresas; quedan {len(keep)}")
e, s, o = [t[t.empresa_id.isin(keep)].reset_index(drop=True) for t in (e, s, o)]
m = e.merge(s, on="empresa_id").merge(o, on="empresa_id")

# notas de Ciber
rows = []
for r in m.itertuples():
    N, estado, plan = R.notas(r)
    nba = max(R.PRIORIDAD, key=lambda p: (N[p], -R.PRIORIDAD.index(p)))
    rows.append({"empresa_id": r.empresa_id, **{f"nota_{p}": N[p] for p in R.PRIORIDAD}, "estado": estado,
                 "plan_regla": plan, "nba": nba if estado == "llamar" else None})
n = pd.DataFrame(rows)
ll = (n.estado == "llamar").values
nota_nba = np.array([n.at[i, f"nota_{n.at[i, 'nba']}"] if ll[i] else 0 for i in n.index]) / 100
sens = (m.sector.isin(["Q", "P"]) | m.cnae.str.zfill(4).str[:2].isin(["64", "65", "66", "69"])).values.astype(float)

# ocultas nuevas
Ho = P["variables_ocultas_nuevas"]
msp = (rng.random(len(m)) < Ho["canal_msp"]["prob"]).astype(float)
inc = (rng.random(len(m)) < np.where(sens == 1, Ho["incidente_reciente"]["prob_sector_sensible"], Ho["incidente_reciente"]["prob"])).astype(float)
pres = m.presupuesto_ti.values; mad = m.madurez_seguridad.values
lf = np.log(m.facturacion.values); fz = (lf - lf[ll].mean()) / lf[ll].std()
comp = (m.competidor_awareness.astype(bool) | m.competidor_dmarc.astype(bool)).values.astype(float)
obl = sens  # obligacion normativa = sector sensible (NIS2/ENS)

def prob(lin, tasa):
    """logit con intercepto calibrado: media sobre las 'llamar' = tasa."""
    lo, hi = -15.0, 15.0
    for _ in range(60):
        mid = (lo + hi) / 2
        p = 1 / (1 + np.exp(-(lin + mid)))
        if p[ll].mean() < tasa: lo = mid
        else: hi = mid
    return np.where(ll, 1 / (1 + np.exp(-(lin + mid))), 0.0)

C = P["coeficientes_logit"]; T = P["tasas_embudo"]; v = lambda d, k: d[k]["valor"]
lin1 = v(C["reunion"], "nota_ciber_nba_por_100") * nota_nba + v(C["reunion"], "log_facturacion_z") * fz + v(C["reunion"], "sector_sensible") * sens + v(C["reunion"], "canal_msp") * msp
lin2 = v(C["oportunidad"], "presupuesto_ti") * pres + v(C["oportunidad"], "incidente_reciente") * inc + v(C["oportunidad"], "obligacion_normativa") * obl
lin3 = v(C["ganada"], "competidor_en_dns") * comp + v(C["ganada"], "madurez_seguridad") * mad + v(C["ganada"], "canal_msp") * msp + v(C["ganada"], "nota_ciber_nba_por_100") * nota_nba
p1, p2, p3 = prob(lin1, T["reunion"][esc]), prob(lin2, T["oportunidad"][esc]), prob(lin3, T["ganada"][esc])
reunion = (rng.random(len(m)) < p1) & ll
opp = reunion & (rng.random(len(m)) < p2)
gana = opp & (rng.random(len(m)) < p3)

I = P["importe_relativo_plan"]
imp_plan = {1: I["plan_1"], 3: I["plan_3"], 4: I["plan_4"]}
plan_v = n.plan_regla.where(gana)
importe = np.where(gana, [imp_plan.get(p, I["producto_suelto"]) if pd.notna(p) else I["producto_suelto"] for p in n.plan_regla], 0.0)
etapa = np.select([gana, opp, reunion], ["ganada", "oportunidad_perdida", "reunion_sin_oportunidad"], "sin_reunion")
etapa = np.where(ll, etapa, "no_llamar")
emb = pd.DataFrame({"empresa_id": n.empresa_id, "reunion_conseguida": reunion.astype(int), "oportunidad_abierta": opp.astype(int),
                    "venta_ganada": gana.astype(int), "producto_vendido": np.where(gana, n.nba, ""),
                    "plan_vendido": plan_v.fillna(0).astype(int), "importe_relativo": importe, "etapa_final": etapa})
emb.to_csv(f"{sal}/embudo.csv", index=False)
n.assign(p_reunion=p1.round(5), p_oportunidad=p2.round(5), p_ganada=p3.round(5)).to_csv(f"{sal}/notas_ciber_y_probabilidades.csv", index=False)
e.to_csv(f"{sal}/empresas.csv", index=False); s.to_csv(f"{sal}/senales.csv", index=False)
print(f"escenario {esc}: llamar={int(ll.sum())}  reuniones={int(reunion.sum())} ({reunion[ll].mean():.1%})  oportunidades={int(opp.sum())}  ganadas={int(gana.sum())}")
print("plan_regla entre llamar:", n[ll].plan_regla.value_counts(dropna=False).to_dict(), "| estado:", n.estado.value_counts().to_dict())
