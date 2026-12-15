"""entrenar_modelo.py - Modelo: P(reunion) = probabilidad de conseguir reunion (reunion_conseguida).

Uso: python3 -I entrenar_modelo.py empresas_modelo.csv diccionario_empresas_modelo.csv CARPETA_SALIDA [notas_ciber_y_probabilidades.csv]
  El 4.o argumento (opcional) da el TECHO del generador: AUC/PR-AUC de la probabilidad verdadera con la que se simularon las etiquetas.
Decisiones del equipo: sin remuestreo, particion por perfil (columna fold), metricas PR-AUC y Brier,
correccion del prior. Se entrena SOLO con excluir_entrenamiento == False y llamar == True: fuera de 'llamar' no hay
llamada, asi que P(reunion) = 0. Las metricas se dan sobre todas las no excluidas y tambien solo sobre 'llamar'.
"""
import sys, os, json
import numpy as np, pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.calibration import CalibratedClassifierCV
from sklearn.inspection import permutation_importance
from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss

CSV, DIC, OUT = sys.argv[1:4]
TECHO = sys.argv[4] if len(sys.argv) > 4 else None
TARGET = "reunion_conseguida"
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "parametros.json"), encoding="utf-8") as fh:
    PAR = json.load(fh)
os.makedirs(OUT, exist_ok=True)
df = pd.read_csv(CSV, dtype={"cnae": str, "cnae_division": str})
dic = pd.read_csv(DIC)

# 1. Variables: las que el diccionario marca como 'feature'. Nunca grupo_hornet*, perfil_id, fold ni etiquetas.
feats = dic.loc[dic.rol == "feature", "variable"].tolist()
prohibidas = {"grupo_hornet", "grupo_hornet_spf", "perfil_id", "fold", "excluir_entrenamiento"}
assert not (set(feats) & prohibidas) and TARGET not in feats and not any(f in feats for f in ("oportunidad_abierta", "venta_ganada", "plan_vendido", "importe_relativo", "etapa_final"))

# 2. Preparacion: log de importes, resultado positivo, booleanas a 0/1
X = df[feats].copy()
X["facturacion"] = np.log(X.facturacion)
if "dmarc_pct" in X:                      # vacio = sin DMARC; ya lo recoge dmarc_politica, aqui se pone 0 solo para el ajuste
    X["dmarc_pct"] = X.dmarc_pct.fillna(0)
if "resultado_ejercicio" in X:
    X["resultado_positivo"] = (df.resultado_ejercicio > 0).astype(int)
    X = X.drop(columns=["resultado_ejercicio"])
for c in X.columns:
    if X[c].dtype == bool:
        X[c] = X[c].astype(int)
cat = [c for c in X.columns if X[c].dtype == object or str(X[c].dtype).startswith("str")]
num = [c for c in X.columns if c not in cat]
for c in cat:
    X[c] = X[c].astype(str)

m = ~df.excluir_entrenamiento
Xt, yt, ft = X[m].reset_index(drop=True), df.loc[m, TARGET].reset_index(drop=True), df.loc[m, "fold"].reset_index(drop=True)
ll = df.loc[m, "llamar"].astype(bool).reset_index(drop=True).values
assert yt[~ll].sum() == 0, "hay reuniones fuera de 'llamar'"
print(f"evaluacion: {len(Xt)} empresas no excluidas, {yt.sum()} reuniones ({yt.mean():.1%}) | entrenamiento: {ll.sum()} en 'llamar' "
      f"({yt[ll].mean():.1%}) | variables: {list(Xt.columns)}")

# 3. Modelos
def pre_lineal():
    return ColumnTransformer([
        ("c", OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=30, sparse_output=False), cat),
        ("n", StandardScaler(), num)])

def pre_arbol():
    from sklearn.preprocessing import OrdinalEncoder
    return ColumnTransformer([
        ("c", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1, min_frequency=30), cat),
        ("n", "passthrough", num)])

def hgb():
    return HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200, min_samples_leaf=40,
                                          l2_regularization=1.0, random_state=0)

MODELOS = {
    "logistica": lambda: Pipeline([("p", pre_lineal()), ("m", LogisticRegression(C=1.0, max_iter=2000))]),
    "boosting": lambda: Pipeline([("p", pre_arbol()), ("m", hgb())]),
    "boosting_calibrado": lambda: Pipeline([("p", pre_arbol()), ("m", CalibratedClassifierCV(hgb(), method="sigmoid", cv=3))]),
}

# 4. Validacion por fold (un perfil nunca esta en dos folds)
oof = {k: np.zeros(len(yt)) for k in MODELOS}
for k in sorted(ft.unique()):
    te = (ft == k).values
    for nombre, mk in MODELOS.items():
        mod = mk().fit(Xt[~te & ll], yt[~te & ll])
        oof[nombre][te] = np.where(ll[te], mod.predict_proba(Xt[te])[:, 1], 0.0)

filas = [{"modelo": "azar (tasa base)", "roc_auc": 0.5, "pr_auc": yt.mean(), "brier": brier_score_loss(yt, np.full(len(yt), yt.mean()))}]
for nombre, p in oof.items():
    por_fold = [roc_auc_score(yt[ft == k], p[(ft == k).values]) for k in sorted(ft.unique())]
    filas.append({"modelo": nombre, "roc_auc": roc_auc_score(yt, p), "pr_auc": average_precision_score(yt, p),
                  "brier": brier_score_loss(yt, p), "roc_auc_min_fold": min(por_fold), "roc_auc_max_fold": max(por_fold),
                  "roc_auc_solo_llamar": roc_auc_score(yt[ll], p[ll])})
res = pd.DataFrame(filas).round(4)
print(res.to_string(index=False))
res.to_csv(f"{OUT}/metricas_modelo_a.csv", index=False)

# 5. Calibracion por deciles del mejor modelo (por PR-AUC)
mejor = res.iloc[1:].sort_values("pr_auc", ascending=False).modelo.iloc[0]
p = oof[mejor]
dec = pd.qcut(p[ll], 10, labels=False, duplicates="drop")          # dentro de 'llamar': fuera, p = 0
cal = pd.DataFrame({"decil": dec, "prob_media": p[ll], "tasa_real": yt[ll].values}).groupby("decil").mean().round(3)
cal["n"] = pd.Series(dec).value_counts().sort_index().values
print(f"\nCalibracion ({mejor}):\n", cal.to_string())
cal.to_csv(f"{OUT}/calibracion_modelo_a.csv")
pl, yl = p[ll], yt[ll]
lift_top = yl[pl >= np.quantile(pl, 0.9)].mean() / yl.mean()
print(f"lift del decil superior en 'llamar': {lift_top:.2f}x  (tasa top 10 %: {yl[pl >= np.quantile(pl, 0.9)].mean():.1%} vs base {yl.mean():.1%})")

# 6. Correccion del prior: ajusta el logit a una tasa objetivo. NO cambia el orden (ranking identico).
def corregir_prior(p, tasa_train, tasa_real):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    lg = np.log(p / (1 - p)) + np.log(tasa_real / (1 - tasa_real)) - np.log(tasa_train / (1 - tasa_train))
    return 1 / (1 + np.exp(-lg))
esc = {}
for nombre, tasa in {k: v for k, v in PAR["tasas_embudo"]["reunion"].items() if k in ("pesimista", "central", "optimista")}.items():
    q = corregir_prior(p[ll], yt[ll].mean(), tasa)
    esc[nombre] = {"tasa_objetivo": tasa, "prob_media": round(float(q.mean()), 4), "prob_max": round(float(q.max()), 4)}
print("\nEscenarios (misma ordenacion, distinta escala):", json.dumps(esc))
with open(f"{OUT}/escenarios_prior.json", "w", encoding="utf-8") as fh:
    json.dump(esc, fh, indent=1)

# 7. Importancia por permutacion (en el fold 0 como prueba, entrenando con el resto)
te = (ft == 0).values
mod = MODELOS["boosting"]().fit(Xt[~te & ll], yt[~te & ll])
imp = permutation_importance(mod, Xt[te & ll], yt[te & ll], scoring="average_precision", n_repeats=10, random_state=0)
imp = pd.Series(imp.importances_mean, index=Xt.columns).sort_values(ascending=False)
print("\nImportancia por permutacion (caida de PR-AUC), top 10:\n", imp.head(10).round(4).to_string())
imp.round(5).to_csv(f"{OUT}/importancia_variables.csv", header=["caida_pr_auc"])

# 8. Guardar predicciones fuera de muestra
pd.DataFrame({"empresa_id": df.loc[m, "empresa_id"].values, "fold": ft, "llamar": ll, "y": yt, "p_oof": p}).to_csv(f"{OUT}/predicciones_oof.csv", index=False)

# 9. Techo del generador: lo mejor que se puede acertar si se conociera la probabilidad verdadera (incluye variables ocultas)
if TECHO:
    t = pd.read_csv(TECHO).set_index("empresa_id").p_reunion
    pt = t.loc[df.loc[m, "empresa_id"]].values
    techo = {"roc_auc_techo": round(roc_auc_score(yt, pt), 4), "pr_auc_techo": round(average_precision_score(yt, pt), 4)}
    print("\nTecho del generador (probabilidad verdadera):", techo)
    with open(f"{OUT}/techo_generador.json", "w", encoding="utf-8") as fh:
        json.dump(techo, fh, indent=1)
