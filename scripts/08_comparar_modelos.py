"""comparar_modelos.py - Banco de pruebas: compara familias de Machine Learning con el mismo protocolo.

Uso (desde scripts/):
  python3 -I 08_comparar_modelos.py CARPETA_BASE CARPETA_UNIVERSO CARPETA_SALIDA [N_SIMULACIONES] [ESCENARIO]
  p. ej.: python3 -I 08_comparar_modelos.py ../data/synthetic/base ../data/synthetic/universo ../salida/comparacion 10 central

Con ~230 reuniones, el ROC-AUC de una sola ejecucion varia +-0,02 por azar, asi que comparar modelos con una sola
semilla elige al que tuvo suerte. Aqui se repite el embudo con N semillas y todos los modelos se comparan sobre LAS
MISMAS simulaciones (comparacion pareada).

Protocolo (el mismo que entrenar_modelo.py, para que los numeros sean comparables):
  - 5 folds agrupados por perfil_id; se entrena solo con excluir_entrenamiento == False y llamar == True.
  - Dos conjuntos de variables: 'nucleo' (rol feature) y 'amplio' (feature + feature_amplia).
  - La seleccion se hace por AUC de validacion cruzada en la BASE; el universo se mira solo al final.
  - Referencias: techo verdadero (p_reunion, incluye la oculta canal_msp), techo observable (la formula del generador
    sin canal_msp: el maximo alcanzable) y ordenar solo por la nota de Ciber.

xgboost, lightgbm e imbalanced-learn no estan en requirements.txt: si faltan, esas familias se saltan y queda anotado
en resumen.json.

Salida: ranking.csv, comparacion_pareada.csv, evaluaciones.csv y resumen.json. Las simulaciones intermedias (~23 MB)
van a salida/comparacion_simulaciones (fuera del repo por el .gitignore) y se reutilizan si ya existen.
Las etiquetas son SIMULADAS (HIPOTESIS): el ranking dice que modelo ordena mejor ESTE generador, no el mercado real.
"""
import sys, os, json, subprocess, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
from joblib import Parallel, delayed
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression, RidgeClassifier, SGDClassifier
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis, QuadraticDiscriminantAnalysis
from sklearn.naive_bayes import GaussianNB
from sklearn.neighbors import KNeighborsClassifier
from sklearn.svm import SVC, LinearSVC
from sklearn.tree import DecisionTreeClassifier
from sklearn.ensemble import (RandomForestClassifier, ExtraTreesClassifier, GradientBoostingClassifier,
                              HistGradientBoostingClassifier, AdaBoostClassifier, BaggingClassifier,
                              StackingClassifier, VotingClassifier)
from sklearn.neural_network import MLPClassifier
from sklearn.calibration import CalibratedClassifierCV
from sklearn.metrics import roc_auc_score, average_precision_score

HERE = os.path.dirname(os.path.abspath(__file__))
BASE, UNIVERSO, OUT = sys.argv[1:4]
N_SIM = int(sys.argv[4]) if len(sys.argv) > 4 else 10
ESCENARIO = sys.argv[5] if len(sys.argv) > 5 else "central"
SIM = os.path.join(HERE, "..", "salida", "comparacion_simulaciones")
os.makedirs(SIM, exist_ok=True)
os.makedirs(OUT, exist_ok=True)

with open(os.path.join(HERE, "parametros.json"), encoding="utf-8") as fh:
    PAR = json.load(fh)
TASA = PAR["tasas_embudo"]["reunion"][ESCENARIO]
POS_W = round((1 - TASA) / TASA, 1)          # negativos/positivos, para scale_pos_weight

# --- familias opcionales -------------------------------------------------------
FALTAN = []
try:
    from xgboost import XGBClassifier
except ImportError:
    XGBClassifier = None; FALTAN.append("xgboost")
try:
    from lightgbm import LGBMClassifier
except ImportError:
    LGBMClassifier = None; FALTAN.append("lightgbm")
try:
    from imblearn.over_sampling import SMOTE, RandomOverSampler
    from imblearn.under_sampling import RandomUnderSampler
    from imblearn.pipeline import Pipeline as ImbPipeline
except ImportError:
    SMOTE = None; FALTAN.append("imbalanced-learn")

NOTAS = ["nota_total_protection", "nota_total_backup", "nota_dmarc_manager", "nota_security_awareness",
         "nota_permission_manager", "nota_vm_backup"]


# --- 1. simulaciones: se repite el embudo (02) y la tabla del modelo (03) con N semillas ---
def simular(semilla):
    """Genera base y universo para una semilla. Devuelve (carpeta_base, carpeta_universo)."""
    salidas = []
    for entrada, etiqueta, desplazamiento in ((BASE, "b", 1000), (UNIVERSO, "u", 2000)):
        d, m = f"{SIM}/d_{etiqueta}{semilla}", f"{SIM}/m_{etiqueta}{semilla}"
        if not os.path.exists(f"{m}/empresas_modelo.csv"):
            for guion, args in (("02_generar_embudo.py", [entrada, d, ESCENARIO, str(desplazamiento + semilla)]),
                                ("03_limpiar.py", [d, m])):
                r = subprocess.run([sys.executable, "-I", os.path.join(HERE, guion)] + args,
                                   capture_output=True, text=True)
                assert r.returncode == 0, f"fallo {guion} (semilla {semilla}): {r.stderr[-400:]}"
        salidas.append(m)
    return salidas


def cargar(carpeta_modelo, carpeta_embudo):
    df = pd.read_csv(f"{carpeta_modelo}/empresas_modelo.csv", dtype={"cnae": str, "cnae_division": str})
    nc = pd.read_csv(f"{carpeta_embudo}/notas_ciber_y_probabilidades.csv")
    df = df.merge(nc[["empresa_id", "p_reunion"]], on="empresa_id", how="left")
    df = df[df.excluir_entrenamiento == False].reset_index(drop=True)
    df["log_fact"] = np.log(df.facturacion)
    return df


# --- 2. preparacion de variables (la misma que 04 y 06) -------------------------
def matriz(df, cols):
    X = df[cols].copy()
    if "facturacion" in X:
        X["facturacion"] = np.log(X.facturacion)
    if "dmarc_pct" in X:
        X["dmarc_pct"] = X.dmarc_pct.fillna(0)
    if "resultado_ejercicio" in X:
        X["resultado_positivo"] = (df.resultado_ejercicio > 0).astype(int)
        X = X.drop(columns="resultado_ejercicio")
    for c in X.columns:
        if X[c].dtype == bool:
            X[c] = X[c].astype(int)
    cat = [c for c in X.columns if X[c].dtype == object or str(X[c].dtype).startswith("str")]
    for c in cat:
        X[c] = X[c].astype(str)
    return X, cat, [c for c in X.columns if c not in cat]


def pre(cat, num):
    return ColumnTransformer([
        ("c", OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=30, sparse_output=False), cat),
        ("n", StandardScaler(), num)])


# --- 3. catalogo de modelos ----------------------------------------------------
LR = lambda **k: LogisticRegression(max_iter=4000, **k)
RF = lambda **k: RandomForestClassifier(n_estimators=500, min_samples_leaf=30, random_state=0, n_jobs=1, **k)
HGB = lambda **k: HistGradientBoostingClassifier(max_depth=2, learning_rate=0.03, max_iter=200,
                                                 min_samples_leaf=60, l2_regularization=1.0, random_state=0, **k)


def catalogo():
    """nombre -> estimador. El numero inicial agrupa por familia."""
    votantes = [("lr", LR(C=1.0)), ("rf", RF()), ("hgb", HGB())]
    M = {
        "00 Dummy (tasa base)":                DummyClassifier(strategy="prior"),
        # lineales
        "01 Logistica L2 C=1 (la del repo)":   LR(C=1.0),
        "02 Logistica L2 C=0.1":               LR(C=0.1),
        "03 Logistica L1 (lasso)":             LR(C=1.0, l1_ratio=1.0, solver="saga"),
        "04 Logistica ElasticNet":             LR(C=1.0, l1_ratio=0.5, solver="saga"),
        "05 Logistica class_weight":           LR(C=1.0, class_weight="balanced"),
        "06 Ridge (clasificador)":             RidgeClassifier(alpha=1.0),
        "07 SGD (log loss)":                   SGDClassifier(loss="log_loss", random_state=0),
        # discriminantes y bayesianos
        "08 LDA":                              LinearDiscriminantAnalysis(),
        "09 QDA":                              QuadraticDiscriminantAnalysis(reg_param=0.1),
        "10 Naive Bayes gaussiano":            GaussianNB(),
        # vecinos
        "11 kNN k=50":                         KNeighborsClassifier(n_neighbors=50),
        "12 kNN k=200 (distancia)":            KNeighborsClassifier(n_neighbors=200, weights="distance"),
        # maquinas de vector soporte
        "13 SVM rbf":                          SVC(kernel="rbf", C=1.0, probability=True, random_state=0),
        "14 SVM rbf class_weight":             SVC(kernel="rbf", C=1.0, probability=True, class_weight="balanced",
                                                   random_state=0),
        "15 SVM lineal calibrado":             CalibratedClassifierCV(LinearSVC(C=0.1, max_iter=5000), cv=3),
        "16 SVM polinomico g2":                SVC(kernel="poly", degree=2, C=1.0, probability=True, random_state=0),
        # arboles y bosques
        "17 Arbol de decision":                DecisionTreeClassifier(max_depth=4, min_samples_leaf=50, random_state=0),
        "18 Random Forest":                    RF(),
        "19 Random Forest class_weight":       RF(class_weight="balanced"),
        "20 Random Forest balanced_subsample": RF(class_weight="balanced_subsample"),
        "21 Extra Trees":                      ExtraTreesClassifier(n_estimators=500, min_samples_leaf=30,
                                                                    random_state=0, n_jobs=1),
        # boosting
        "22 Gradient Boosting":                GradientBoostingClassifier(max_depth=2, learning_rate=0.05,
                                                                          n_estimators=200, random_state=0),
        "23 HistGradientBoosting":             HGB(),
        "24 HGB class_weight":                 HGB(class_weight="balanced"),
        "25 AdaBoost":                         AdaBoostClassifier(n_estimators=200, learning_rate=0.5, random_state=0),
        # bagging
        "32 Bagging de logisticas":            BaggingClassifier(LR(C=1.0), n_estimators=50, random_state=0, n_jobs=1),
        # redes neuronales
        "33 Red neuronal (16)":                MLPClassifier(hidden_layer_sizes=(16,), alpha=1.0, max_iter=2000,
                                                             random_state=0),
        "34 Red neuronal (32,16)":             MLPClassifier(hidden_layer_sizes=(32, 16), alpha=1.0, max_iter=2000,
                                                             random_state=0),
        # combinaciones
        "35 Voting (lr+rf+hgb)":               VotingClassifier(votantes, voting="soft"),
        "36 Stacking (lr+rf+hgb -> lr)":       StackingClassifier(votantes, final_estimator=LR(C=1.0), cv=3),
        # calibrados
        "37 RF calibrado (isotonica)":         CalibratedClassifierCV(RF(), method="isotonic", cv=3),
        "38 HGB calibrado (sigmoide)":         CalibratedClassifierCV(HGB(), method="sigmoid", cv=3),
    }
    if XGBClassifier is not None:
        xgb = lambda **k: XGBClassifier(max_depth=2, learning_rate=0.03, n_estimators=300, subsample=0.8,
                                        colsample_bytree=0.8, reg_lambda=1.0, random_state=0,
                                        eval_metric="logloss", n_jobs=1, **k)
        M["26 XGBoost"] = xgb()
        M["27 XGBoost scale_pos_weight"] = xgb(scale_pos_weight=POS_W)
        M["28 XGBoost profundo (d=4)"] = XGBClassifier(max_depth=4, learning_rate=0.05, n_estimators=400,
                                                       subsample=0.8, colsample_bytree=0.8, random_state=0,
                                                       eval_metric="logloss", n_jobs=1)
    if LGBMClassifier is not None:
        lgb = lambda **k: LGBMClassifier(max_depth=2, learning_rate=0.03, n_estimators=300, num_leaves=4,
                                         min_child_samples=60, random_state=0, n_jobs=1, verbose=-1, **k)
        M["29 LightGBM"] = lgb()
        M["30 LightGBM scale_pos_weight"] = lgb(scale_pos_weight=POS_W)
        M["31 LightGBM class_weight"] = lgb(class_weight="balanced")
    return M


def remuestreos():
    """Balanceo de clases (imbalanced-learn): se aplica solo al entrenamiento, dentro del pipeline."""
    if SMOTE is None:
        return {}
    M = {
        "39 SMOTE + logistica":             (SMOTE(random_state=0), LR(C=1.0)),
        "40 SMOTE + Random Forest":         (SMOTE(random_state=0), RF()),
        "42 OverSampling + logistica":      (RandomOverSampler(random_state=0), LR(C=1.0)),
        "43 UnderSampling + logistica":     (RandomUnderSampler(random_state=0), LR(C=1.0)),
        "44 UnderSampling + Random Forest": (RandomUnderSampler(random_state=0), RF()),
    }
    if XGBClassifier is not None:
        M["41 SMOTE + XGBoost"] = (SMOTE(random_state=0),
                                   XGBClassifier(max_depth=2, learning_rate=0.03, n_estimators=300, subsample=0.8,
                                                 colsample_bytree=0.8, reg_lambda=1.0, random_state=0,
                                                 eval_metric="logloss", n_jobs=1))
    return M


# --- 4. evaluacion de una simulacion -------------------------------------------
def probabilidad(mod, X):
    if hasattr(mod, "predict_proba"):
        return mod.predict_proba(X)[:, 1]
    return mod.decision_function(X)        # Ridge no da probabilidad, pero ordena igual


def una_simulacion(semilla, conjuntos):
    mb, mu = simular(semilla)
    base = cargar(mb, f"{SIM}/d_b{semilla}")
    uni = cargar(mu, f"{SIM}/d_u{semilla}")
    y, yu = base.reunion_conseguida.values, uni.reunion_conseguida.values
    ll, llu = base.llamar.values.astype(bool), uni.llamar.values.astype(bool)

    def medir(nombre, conjunto, pb, pu, segundos=np.nan):
        return {"conjunto": conjunto, "modelo": nombre, "semilla": semilla,
                "auc_base": roc_auc_score(y, pb), "pr_base": average_precision_score(y, pb),
                "auc_base_llamar": roc_auc_score(y[ll], pb[ll]),
                "auc_universo": roc_auc_score(yu, pu), "pr_universo": average_precision_score(yu, pu),
                "auc_universo_llamar": roc_auc_score(yu[llu], pu[llu]), "segundos": segundos}

    # referencias: techo verdadero, techo observable y la nota de Ciber a secas
    C = PAR["coeficientes_logit"]["reunion"]
    def observable(d):
        m = d.llamar.values.astype(bool); lf = d.log_fact.values
        z = (lf - lf[m].mean()) / lf[m].std()
        return (C["nota_ciber_nba_por_100"]["valor"] * d.nota_ciber_nba.values / 100
                + C["log_facturacion_z"]["valor"] * z
                + C["sector_sensible"]["valor"] * d.obligacion_normativa.values.astype(float)
                + np.where(m, 0.0, -99.0))
    filas = [medir("ZZ TECHO verdadero (p_reunion, con canal_msp)", "-", base.p_reunion.values, uni.p_reunion.values),
             medir("ZY TECHO observable (sin canal_msp)", "-", observable(base), observable(uni)),
             medir("ZX Solo la nota de Ciber", "-", base.nota_ciber_nba.values * ll, uni.nota_ciber_nba.values * llu)]

    for cols, conjunto in conjuntos:
        Xb, cat, num = matriz(base, cols)
        Xu, _, _ = matriz(uni, cols)
        trabajos = [(n, lambda e=e: Pipeline([("p", pre(cat, num)), ("m", e)])) for n, e in catalogo().items()]
        trabajos += [(n, lambda s=s, e=e: ImbPipeline([("p", pre(cat, num)), ("s", s), ("m", e)]))
                     for n, (s, e) in remuestreos().items()]
        for nombre, construir in sorted(trabajos):
            import time
            t0 = time.time()
            try:
                oof = np.zeros(len(y))
                for k in sorted(base.fold.unique()):
                    te = (base.fold == k).values
                    oof[te] = probabilidad(construir().fit(Xb[~te & ll], y[~te & ll]), Xb[te])
                oof = np.where(ll, oof, oof.min() - 1)          # fuera de 'llamar': al final de la lista
                pu = probabilidad(construir().fit(Xb[ll], y[ll]), Xu)
                pu = np.where(llu, pu, pu.min() - 1)
                filas.append(medir(nombre, conjunto, oof, pu, round(time.time() - t0, 2)))
            except Exception as ex:
                filas.append({"conjunto": conjunto, "modelo": nombre, "semilla": semilla,
                              "error": f"{type(ex).__name__}: {str(ex)[:80]}"})
    return filas


# --- 5. ejecucion --------------------------------------------------------------
if __name__ == "__main__":
    dic = pd.read_csv(os.path.join(HERE, "..", "docs", "diccionario_empresas_modelo.csv"))
    nucleo = dic.loc[dic.rol == "feature", "variable"].tolist()
    amplio = nucleo + dic.loc[dic.rol == "feature_amplia", "variable"].tolist()
    conjuntos = [(nucleo, f"nucleo ({len(nucleo)})"), (amplio, f"amplio ({len(amplio)})")]
    n_modelos = len(catalogo()) + len(remuestreos())
    print(f"{n_modelos} modelos x {len(conjuntos)} conjuntos de variables x {N_SIM} simulaciones "
          f"= {n_modelos * len(conjuntos) * N_SIM} evaluaciones" + (f" | sin instalar: {', '.join(FALTAN)}" if FALTAN else ""))

    lotes = Parallel(n_jobs=min(N_SIM, max(1, (os.cpu_count() or 2) - 2)), verbose=5)(
        delayed(una_simulacion)(s, conjuntos) for s in range(1, N_SIM + 1))
    r = pd.DataFrame([f for lote in lotes for f in lote])
    r.to_csv(f"{OUT}/evaluaciones.csv", index=False)
    fallos = r[r.get("error", pd.Series(index=r.index, dtype=object)).notna()] if "error" in r else r.iloc[:0]
    r = r[r.auc_base.notna()] if "auc_base" in r else r

    # ranking: se ORDENA por la validacion cruzada en la base, nunca por el universo
    g = r.groupby(["conjunto", "modelo"])
    cols = ["auc_base", "pr_base", "auc_base_llamar", "auc_universo", "pr_universo", "auc_universo_llamar"]
    rk = g[cols].mean()
    rk["sd_auc_base"] = g.auc_base.std()
    rk["simulaciones"] = g.auc_base.size()
    rk["segundos"] = g.segundos.mean().round(1)
    rk = rk.sort_values("auc_base", ascending=False)
    rk.round(4).to_csv(f"{OUT}/ranking.csv")

    # comparacion pareada contra el modelo del repo (misma simulacion = mismas etiquetas)
    REF = "01 Logistica L2 C=1 (la del repo)"
    act = r[(r.conjunto == conjuntos[0][1]) & (r.modelo == REF)].set_index("semilla")
    filas = []
    for (cj, mo), b in r.groupby(["conjunto", "modelo"]):
        if mo.startswith(("ZZ", "ZY", "ZX")):
            continue
        b = b.set_index("semilla")
        d = (b.auc_base - act.auc_base).dropna()
        if len(d) < 2:
            continue
        t = d.mean() / (d.std() / np.sqrt(len(d))) if d.std() > 0 else 0.0
        filas.append({"conjunto": cj, "modelo": mo, "auc_base": b.auc_base.mean(), "diferencia": d.mean(),
                      "gana_en": int((d > 0).sum()), "de": len(d), "t": t,
                      "diferencia_universo": (b.auc_universo - act.auc_universo).dropna().mean()})
    cmp = pd.DataFrame(filas, columns=["conjunto", "modelo", "auc_base", "diferencia", "gana_en", "de", "t",
                                       "diferencia_universo"]).sort_values("auc_base", ascending=False)
    cmp.round(4).to_csv(f"{OUT}/comparacion_pareada.csv", index=False)

    techo = r[r.modelo.str.startswith("ZY")]
    mejores = cmp[(cmp.t > 2.0) & (cmp.diferencia > 0)]
    resumen = {
        "simulaciones": int(N_SIM), "escenario": ESCENARIO, "modelos": int(n_modelos),
        "conjuntos_de_variables": [c[1] for c in conjuntos],
        "evaluaciones": int(len(r)), "fallos": int(len(fallos)), "familias_sin_instalar": FALTAN,
        "modelo_de_referencia": REF,
        "auc_base_referencia": round(float(act.auc_base.mean()), 4),
        "auc_universo_referencia": round(float(act.auc_universo.mean()), 4),
        "techo_observable_auc_base": round(float(techo.auc_base.mean()), 4),
        "techo_observable_auc_universo": round(float(techo.auc_universo.mean()), 4),
        "hueco_hasta_el_techo": round(float(techo.auc_base.mean() - act.auc_base.mean()), 4),
        "ruido_entre_simulaciones_sd": round(float(act.auc_base.std()), 4),
        "mejor_del_ranking": next((m for cj, m in rk.index if cj != "-"), None),
        "modelos_mejores_con_significacion": mejores.modelo.tolist(),
        "conclusion": ("Ningun modelo supera al de referencia con significacion estadistica (t>2): las diferencias del "
                       "top son menores que el ruido entre simulaciones." if mejores.empty else
                       "Hay modelos mejores con significacion: revisar comparacion_pareada.csv."),
    }
    with open(f"{OUT}/resumen.json", "w", encoding="utf-8") as fh:
        json.dump(resumen, fh, indent=1, ensure_ascii=False)

    if len(fallos):
        print("\nFALLOS:\n", fallos[["conjunto", "modelo", "error"]].drop_duplicates().to_string(index=False))
    print("\n==== ranking (media de", N_SIM, "simulaciones, ordenado por AUC de validacion cruzada en la BASE) ====")
    print(rk[cols[:1] + ["sd_auc_base"] + cols[3:4] + ["simulaciones"]].round(4).to_string())
    print("\n==== comparacion pareada contra", REF, "(top 10) ====")
    print(cmp.head(10).round(4).to_string(index=False))
    print("\n" + json.dumps(resumen, indent=1, ensure_ascii=False))
