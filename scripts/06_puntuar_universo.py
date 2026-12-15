"""puntuar_universo.py - Puntua el universo de la demo con 5 modelos entrenados SOLO con la tabla de entrenamiento.
Uso: python3 -I puntuar_universo.py TABLA_ENTRENAMIENTO.csv DICCIONARIO.csv NOTAS_ENTRENAMIENTO.csv UNIVERSO.csv NOTAS_UNIVERSO.csv CARPETA_SALIDA ESCENARIO
  TABLA_ENTRENAMIENTO / UNIVERSO: empresas_modelo.csv de limpiar.py (el universo se genera APARTE, con otra semilla, para que
  ningun modelo lo haya visto). NOTAS_*: notas_ciber_y_probabilidades.csv de generar_embudo.py. ESCENARIO: pesimista|central|optimista.
Pasos: 5 modelos (uno por fold) -> P(reunion) corregida al prior de la tasa del escenario -> p_ajustada = media - desviacion ->
       esperanza = p_ajustada x P(oportunidad) x P(ganar) x importe -> lead_score (percentil) -> segmento (cortes de parametros.json).
Solo se entrena y puntua con las empresas en estado 'llamar'; fuera, P(reunion) = 0. Salida: universo_puntuado.csv, curva_ganancia.csv, auc_solo_nota_ciber.json, estabilidad_p_ajustada.json"""
import sys, os, json
import numpy as np, pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

CSV, DIC, NOTAS, UNI, NOTAS_U, OUT, ESC = sys.argv[1:8]
HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "parametros.json"), encoding="utf-8") as fh:
    P = json.load(fh)
os.makedirs(OUT, exist_ok=True)
rd = lambda f: pd.read_csv(f, dtype={"cnae": str, "cnae_division": str})
df, u, dic = rd(CSV), rd(UNI), pd.read_csv(DIC)
nt, ntu = pd.read_csv(NOTAS).set_index("empresa_id"), pd.read_csv(NOTAS_U).set_index("empresa_id")
feats = dic.loc[dic.rol == "feature", "variable"].tolist()
assert not ({"grupo_hornet", "grupo_hornet_spf", "perfil_id", "fold", "reunion_conseguida", "oportunidad_abierta", "venta_ganada"} & set(feats))

def preparar(d):
    X = d[feats].copy()
    if "facturacion" in X: X["facturacion"] = np.log(X.facturacion)
    if "dmarc_pct" in X: X["dmarc_pct"] = X.dmarc_pct.fillna(0)
    if "resultado_ejercicio" in X:
        X["resultado_positivo"] = (d.resultado_ejercicio > 0).astype(int); X = X.drop(columns=["resultado_ejercicio"])
    for c in X.columns:
        if X[c].dtype == bool: X[c] = X[c].astype(int)
        elif X[c].dtype == object or str(X[c].dtype).startswith("str"): X[c] = X[c].astype(str)
    return X
X, Xu = preparar(df), preparar(u)
assert list(X.columns) == list(Xu.columns)
cat = [c for c in X.columns if X[c].dtype == object or str(X[c].dtype).startswith("str")]
num = [c for c in X.columns if c not in cat]
mk = lambda: Pipeline([("p", ColumnTransformer([("c", OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=30, sparse_output=False), cat),
                                                 ("n", StandardScaler(), num)])), ("m", LogisticRegression(C=1.0, max_iter=2000))])
ev = ~df.excluir_entrenamiento                      # evaluacion: todas las no excluidas
tr = ev & df.llamar.astype(bool)                    # entrenamiento: solo 'llamar'
assert (df.llamar.astype(bool).values == (nt.loc[df.empresa_id, "estado"] == "llamar").values).all()
y = df.reunion_conseguida
modelos = {k: mk().fit(X[tr & (df.fold != k)], y[tr & (df.fold != k)]) for k in range(5)}

# prior: tasa de reunion de las 'llamar' en el entrenamiento -> tasa del escenario (no cambia el orden)
llt_mask = (nt.loc[df.empresa_id, "estado"] == "llamar").values
tasa_train = float(y[tr.values & llt_mask].mean()); tasa_obj = P["tasas_embudo"]["reunion"][ESC]
def corregir_prior(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    lg = np.log(p / (1 - p)) + np.log(tasa_obj / (1 - tasa_obj)) - np.log(tasa_train / (1 - tasa_train))
    return 1 / (1 + np.exp(-lg))

llu_m = u.llamar.astype(bool).values[:, None]   # fuera de 'llamar', P(reunion) = 0
pk = np.where(llu_m, np.column_stack([corregir_prior(modelos[k].predict_proba(Xu)[:, 1]) for k in range(5)]), 0.0)
u["p_media"], u["p_std"] = pk.mean(1), pk.std(1, ddof=1)
u["p_ajustada"] = np.clip(u.p_media - u.p_std, 0, 1)
u = u.join(ntu[["estado", "plan_regla"]], on="empresa_id")
I = P["importe_relativo_plan"]; imp = {1: I["plan_1"], 3: I["plan_3"], 4: I["plan_4"]}
u["importe_relativo_recomendado"] = [imp.get(p, I["producto_suelto"]) if pd.notna(p) else I["producto_suelto"] for p in u.plan_regla]
T = P["tasas_embudo"]
u["p_oportunidad"], u["p_ganada"] = T["oportunidad"][ESC], T["ganada"][ESC]
S = P["segmentos"]
ll = u.estado == "llamar"

def puntuar(p):
    esp = p * u.p_oportunidad * u.p_ganada * u.importe_relativo_recomendado
    ls = pd.Series(np.nan, index=u.index); ls[ll] = (esp[ll].rank(pct=True) * 100).round(1)
    seg = np.where(~ll, "", np.where(ls > 100 * (1 - S["alta"]), "alta", np.where(ls > 100 * (1 - S["alta"] - S["media"]), "media", "baja")))
    return esp, ls, seg
u["prob_venta"] = u.p_ajustada * u.p_oportunidad * u.p_ganada
u["esperanza"], u["lead_score"], u["segmento"] = puntuar(u.p_ajustada)
_, _, seg_media = puntuar(u.p_media)

# estabilidad de p_ajustada frente a p_media
est = {"spearman_p_media_vs_p_ajustada": round(float(u.p_media[ll].rank().corr(u.p_ajustada[ll].rank())), 4),
       "p_std_media": round(float(u.p_std[ll].mean()), 5), "p_std_max": round(float(u.p_std[ll].max()), 5),
       "p_media_media": round(float(u.p_media[ll].mean()), 4), "empresas_llamar": int(ll.sum()),
       "empresas_que_cambian_de_segmento": int((seg_media[ll] != u.segmento[ll]).sum())}
with open(f"{OUT}/estabilidad_p_ajustada.json", "w", encoding="utf-8") as fh:
    json.dump(est, fh, indent=1)

cols = ["empresa_id", "dominio", "estado", "plan_regla", "p_media", "p_std", "p_ajustada", "p_oportunidad", "p_ganada", "prob_venta",
        "importe_relativo_recomendado", "esperanza", "lead_score", "segmento", "excluir_entrenamiento", "reunion_conseguida", "venta_ganada"]
u[cols].round(5).to_csv(f"{OUT}/universo_puntuado.csv", index=False)

# curva de ganancia con el universo NUNCA visto por los modelos
w = u[ll].sort_values("esperanza", ascending=False).reset_index(drop=True); tot = w.reunion_conseguida.sum()
curva = pd.DataFrame({"pct_lista": [10, 20, 30, 40, 50, 60, 80, 100]})
curva["pct_reuniones"] = [round(100 * w.reunion_conseguida.iloc[:int(np.ceil(len(w) * q / 100))].sum() / tot, 1) for q in curva.pct_lista]
curva.to_csv(f"{OUT}/curva_ganancia.csv", index=False)

# ROC-AUC de ordenar solo por la nota de Ciber vs modelo, en el UNIVERSO (no visto) y en el entrenamiento (fuera de muestra)
def auc_nota(nts, ids, yv, llm, pred):
    nn = nts.loc[ids]; nm = nn[[c for c in nn.columns if c.startswith("nota_")]].max(axis=1).values
    return {"n": int(len(yv)), "reuniones": int(yv.sum()), "roc_auc_solo_nota_ciber_max": round(roc_auc_score(yv, nm), 4),
            "roc_auc_modelo": round(roc_auc_score(yv, pred), 4),
            "solo_llamar": {"n": int(llm.sum()), "roc_auc_nota_ciber_max": round(roc_auc_score(yv[llm], nm[llm]), 4),
                            "roc_auc_modelo": round(roc_auc_score(yv[llm], pred[llm]), 4)}}
oof = np.zeros(len(df))
for k in range(5):
    te = (df.fold == k).values & tr.values
    oof[te] = modelos[k].predict_proba(X[te])[:, 1]
m_tr = ev.values
res = {"entrenamiento_fuera_de_muestra": auc_nota(nt, df.empresa_id[m_tr], y[m_tr].values, llt_mask[m_tr], oof[m_tr])}
mu = ~u.excluir_entrenamiento.values
llu = ll.values[mu]
res["universo_no_visto"] = auc_nota(ntu, u.empresa_id[mu], u.reunion_conseguida[mu].values, llu, u.p_media[mu].values)
with open(f"{OUT}/auc_solo_nota_ciber.json", "w", encoding="utf-8") as fh:
    json.dump(res, fh, indent=1)
print(json.dumps(res, indent=1)); print(json.dumps(est, indent=1)); print(curva.to_string(index=False))
print(f"prior: {tasa_train:.4f} -> {tasa_obj} | universo: {len(u)} | llamar: {int(ll.sum())} | segmentos: {u.segmento.value_counts().to_dict()}")
