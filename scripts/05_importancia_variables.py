"""importancia_variables.py - Importancia de variables del modelo de P(reunion), con validacion por folds.

Uso (desde la raiz del repo):
  python3 -I scripts/importancia_variables.py TABLA_MODELO.csv DICCIONARIO.csv CARPETA_SALIDA
  p. ej.: python3 -I scripts/importancia_variables.py data/synthetic/modelo/empresas_modelo_central.csv docs/diccionario_empresas_modelo.csv docs/importancia

Que hace (y por que es mas fiable que una sola permutacion):
  1. Para CADA uno de los 5 folds (agrupados por perfil tecnico): entrena la logistica con los otros 4 y mide la importancia en el fold
     que no ha visto. Nunca se mide sobre datos de entrenamiento.
  2. Importancia por permutacion de cada variable (30 repeticiones): caida de PR-AUC y de ROC-AUC al barajar la columna.
  3. Suelo de ruido: se anaden dos variables ALEATORIAS (una numerica y una categorica) al modelo. Niveles: 'robusta' = el intervalo de la media
     (media - 2 errores estandar entre folds) queda por encima del ruido; 'probable' = positiva en >=4 folds y sobre el ruido;
     'no_distinguible_del_ruido' = el resto.
  4. Importancia por bloques (se barajan juntas las variables que miden lo mismo: p. ej. SPF + DMARC), porque las variables
     correlacionadas se reparten la importancia y por separado parecen menos importantes de lo que son.
  5. Coeficientes de la logistica (variables tipificadas): direccion y tamano del efecto, media y desviacion entre folds.
Salida: importancia_variables.csv, importancia_bloques.csv, coeficientes_logistica.csv, importancia_variables.png, resumen.json
Analiza todas las candidatas (feature + feature_amplia) entrenando solo con 'llamar'.
Las etiquetas son SIMULADAS (HIPOTESIS): la importancia refleja lo que se puso en el generador, no un hallazgo del mercado."""
import sys, os, json
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

CSV, DIC, OUT = sys.argv[1:4]
TARGET, REP, SEED = "reunion_conseguida", 30, 0
os.makedirs(OUT, exist_ok=True)
df = pd.read_csv(CSV, dtype={"cnae": str, "cnae_division": str})
dic = pd.read_csv(DIC)
feats = dic.loc[dic.rol.isin(["feature", "feature_amplia"]), "variable"].tolist()
assert not ({"grupo_hornet", "grupo_hornet_spf", "perfil_id", "fold", "excluir_entrenamiento", TARGET} & set(feats))

# --- misma preparacion que entrenar_modelo.py
X = df[feats].copy()
if "facturacion" in X: X["facturacion"] = np.log(X.facturacion)
if "dmarc_pct" in X: X["dmarc_pct"] = X.dmarc_pct.fillna(0)
if "resultado_ejercicio" in X:
    X["resultado_positivo"] = (df.resultado_ejercicio > 0).astype(int)
    X = X.drop(columns=["resultado_ejercicio"])
for c in X.columns:
    if X[c].dtype == bool:
        X[c] = X[c].astype(int)
    elif X[c].dtype == object or str(X[c].dtype).startswith("str"):
        X[c] = X[c].astype(str)
m = ~df.excluir_entrenamiento.values & df.llamar.astype(bool).values
Xt = X[m].reset_index(drop=True)
y = df.loc[m, TARGET].reset_index(drop=True).values
ft = df.loc[m, "fold"].reset_index(drop=True).values

# --- suelo de ruido: dos variables aleatorias que el modelo tambien recibe
rng = np.random.default_rng(SEED)
Xt["ruido_aleatorio"] = rng.normal(size=len(Xt))
Xt["ruido_categorico"] = rng.choice(["a", "b", "c", "d"], size=len(Xt))
cat = [c for c in Xt.columns if Xt[c].dtype == object or str(Xt[c].dtype).startswith("str")]
num = [c for c in Xt.columns if c not in cat]

BLOQUES = {
    "Correo y gateway": ["proveedor_correo", "pasarela", "autodiscover", "tenant_tipo", "m365_verificado"],
    "SPF y DMARC": ["spf_existe", "spf_estricto", "spf_incluye_m365", "spf_incluye_google", "spf_n_servicios", "dmarc_politica", "dmarc_pct"],
    "Ecosistema Microsoft": ["intune", "teams", "adfs"],
    "Competidores en DNS": ["competidor_awareness", "competidor_dmarc"],
    "Datos economicos": ["facturacion", "crecimiento_ventas", "resultado_positivo"],
    "Sector, zona y forma juridica": ["sector_agrupado", "cnae_division", "provincia", "forma_juridica", "obligacion_normativa"],
    "Reglas de Ciber": ["nota_ciber_nba"],
    "Ruido (aleatorio)": ["ruido_aleatorio", "ruido_categorico"]}
assert sorted(sum(BLOQUES.values(), [])) == sorted(Xt.columns), "alguna variable no esta en ningun bloque"

def modelo():
    pre = ColumnTransformer([("c", OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=30, sparse_output=False), cat),
                             ("n", StandardScaler(), num)])
    return Pipeline([("p", pre), ("m", LogisticRegression(C=0.3, max_iter=2000))])

def caida(mod, Xte, yte, cols, rs):
    """caida media de PR-AUC y ROC-AUC al barajar JUNTAS las columnas `cols` (REP repeticiones)."""
    base_p = average_precision_score(yte, mod.predict_proba(Xte)[:, 1]); base_r = roc_auc_score(yte, mod.predict_proba(Xte)[:, 1])
    dp, dr = [], []
    for _ in range(REP):
        Xp = Xte.copy(); idx = rs.permutation(len(Xp))
        Xp[cols] = Xte[cols].values[idx]
        pr = mod.predict_proba(Xp)[:, 1]
        dp.append(base_p - average_precision_score(yte, pr)); dr.append(base_r - roc_auc_score(yte, pr))
    return np.mean(dp), np.mean(dr)

filas, filas_b, coefs = [], [], []
for k in sorted(set(ft)):
    te = ft == k
    mod = modelo().fit(Xt[~te], y[~te])
    Xte, yte = Xt[te].reset_index(drop=True), y[te]
    rs = np.random.default_rng(SEED + int(k))
    for c in Xt.columns:
        dp, dr = caida(mod, Xte, yte, [c], rs)
        filas.append({"variable": c, "fold": int(k), "caida_pr_auc": dp, "caida_roc_auc": dr})
    for b, cols in BLOQUES.items():
        dp, dr = caida(mod, Xte, yte, cols, rs)
        filas_b.append({"bloque": b, "fold": int(k), "caida_pr_auc": dp, "caida_roc_auc": dr})
    nombres = mod.named_steps["p"].get_feature_names_out()
    for n_, c_ in zip(nombres, mod.named_steps["m"].coef_[0]):
        coefs.append({"termino": n_.split("__", 1)[1], "fold": int(k), "coef": c_})

F = pd.DataFrame(filas)
def agrega(d, clave):
    g = d.groupby(clave)
    r = pd.DataFrame({"pr_auc_media": g.caida_pr_auc.mean(), "pr_auc_sd_folds": g.caida_pr_auc.std(),
                      "roc_auc_media": g.caida_roc_auc.mean(), "roc_auc_sd_folds": g.caida_roc_auc.std(),
                      "folds_positivos": g.caida_pr_auc.apply(lambda s: int((s > 0).sum()))})
    return r.sort_values("pr_auc_media", ascending=False)
R = agrega(F, "variable")
suelo = float(R.loc[["ruido_aleatorio", "ruido_categorico"], "pr_auc_media"].max())
ES = R.pr_auc_sd_folds / np.sqrt(5)            # error estandar de la media entre 5 folds
R["limite_inferior"] = R.pr_auc_media - 2 * ES                     # ~95 %: la mitad inferior del intervalo
# nivel: robusta = el intervalo no toca el suelo de ruido; probable = positiva en >= 4 folds y sobre el suelo; ruido = el resto
R["nivel"] = np.where(R.limite_inferior > max(suelo, 0), "robusta",
              np.where((R.folds_positivos >= 4) & (R.pr_auc_media > max(suelo, 0)), "probable", "no_distinguible_del_ruido"))
R.loc[["ruido_aleatorio", "ruido_categorico"], "nivel"] = "ruido (control)"
R["supera_ruido"] = R.nivel.isin(["robusta", "probable"])
R["bloque"] = [next(b for b, cs in BLOQUES.items() if v in cs) for v in R.index]
R.round(5).to_csv(f"{OUT}/importancia_variables.csv")
RB = agrega(pd.DataFrame(filas_b), "bloque"); RB.round(5).to_csv(f"{OUT}/importancia_bloques.csv")
C = pd.DataFrame(coefs).groupby("termino").coef.agg(["mean", "std"]).rename(columns={"mean": "coef_media", "std": "coef_sd_folds"})
C["abs"] = C.coef_media.abs(); C = C.sort_values("abs", ascending=False).drop(columns="abs")
C = C[~C.index.str.startswith("ruido")]
C.round(4).to_csv(f"{OUT}/coeficientes_logistica.csv")

# --- grafico
fig, ax = plt.subplots(1, 2, figsize=(13, 7), gridspec_kw={"width_ratios": [3, 2]})
top = R.drop(index=["ruido_aleatorio", "ruido_categorico"]).head(15)[::-1]
ax[0].barh(top.index, top.pr_auc_media, xerr=top.pr_auc_sd_folds, color={"robusta": "#1f6fb4", "probable": "#7fb0d8"}.get(0, None) or [{"robusta": "#1f6fb4", "probable": "#8fbbe0"}.get(n, "#b0b7bf") for n in top.nivel], capsize=3)
ax[0].axvline(suelo, color="#c0392b", ls="--", label=f"suelo de ruido ({suelo:.3f})"); ax[0].axvline(0, color="k", lw=.6)
ax[0].set_title("Importancia por variable (caida de PR-AUC al barajarla)\nmedia de 5 folds, barra = desviacion entre folds"); ax[0].legend(loc="lower right")
rb = RB[::-1]
ax[1].barh(rb.index, rb.pr_auc_media, xerr=rb.pr_auc_sd_folds, color=["#b0b7bf" if i.startswith("Ruido") else "#1f6fb4" for i in rb.index], capsize=3)
ax[1].axvline(0, color="k", lw=.6); ax[1].set_title("Importancia por bloques de variables")
for a in ax: a.set_xlabel("caida de PR-AUC")
plt.tight_layout(); plt.savefig(f"{OUT}/importancia_variables.png", dpi=130); plt.close()

resumen = {"empresas": int(len(Xt)), "reuniones": int(y.sum()), "repeticiones": REP, "suelo_ruido_pr_auc": round(suelo, 5),
           "variables_robustas": R.index[R.nivel == "robusta"].tolist(),
           "variables_probables": R.index[R.nivel == "probable"].tolist(),
           "bloques_ordenados": RB.index.tolist()}
with open(f"{OUT}/resumen.json", "w", encoding="utf-8") as fh:
    json.dump(resumen, fh, indent=1, ensure_ascii=False)
print(json.dumps(resumen, indent=1, ensure_ascii=False))
print(R.head(14)[["pr_auc_media", "pr_auc_sd_folds", "folds_positivos", "nivel", "bloque"]].round(4).to_string())
print(RB.round(4).to_string()); print(C.head(10).round(3).to_string())
