"""Modelo de P(reunion): 5 logisticas (una por fold), entrenadas AL ARRANCAR con la tabla sintetica del repo.
No se guarda ningun archivo del modelo (ni pickle ni joblib): el pipeline de Ciber los bloquea y no hace falta, tarda segundos.
Misma preparacion y mismos hiperparametros que scripts/06_puntuar_universo.py."""
import json

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from .features import Referencia

PLANES = {1: "plan_1_business", 3: "plan_3_enterprise_backup", 4: "plan_4_compliance_awareness"}


def preparar(d: pd.DataFrame, feats: list) -> pd.DataFrame:
    X = d[feats].copy()
    X["facturacion"] = np.log(X.facturacion.astype(float))
    X["dmarc_pct"] = X.dmarc_pct.astype(float).fillna(0)
    X["resultado_positivo"] = (d.resultado_ejercicio.astype(float) > 0).astype(int)
    X = X.drop(columns=["resultado_ejercicio"])
    for c in X.columns:
        if X[c].dtype == bool:
            X[c] = X[c].astype(int)
        elif X[c].dtype == object or str(X[c].dtype).startswith("str"):
            X[c] = X[c].astype(str)
    return X


class Modelo:
    def __init__(self, cfg):
        self.cfg = cfg
        df = pd.read_csv(cfg.tabla_entrenamiento, dtype={"cnae": str, "cnae_division": str})
        dic = pd.read_csv(cfg.diccionario)
        self.feats = dic.loc[dic.rol == "feature", "variable"].tolist()
        prohibidas = {"grupo_hornet", "grupo_hornet_spf", "perfil_id", "fold", "reunion_conseguida", "oportunidad_abierta", "venta_ganada"}
        assert not (prohibidas & set(self.feats))
        self.ref = Referencia(df)
        X = preparar(df, self.feats)
        cat = [c for c in X.columns if X[c].dtype == object or str(X[c].dtype).startswith("str")]
        num = [c for c in X.columns if c not in cat]

        def pipe():
            pre = ColumnTransformer([("c", OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=30, sparse_output=False), cat),
                                     ("n", StandardScaler(), num)])
            return Pipeline([("p", pre), ("m", LogisticRegression(C=0.3, max_iter=2000))])

        tr = ~df.excluir_entrenamiento
        y = df.reunion_conseguida
        self.modelos = [pipe().fit(X[tr & (df.fold != k)], y[tr & (df.fold != k)]) for k in range(5)]
        llamar = df.etapa_final != "no_llamar"
        self.tasa_train = float(y[tr & llamar].mean())
        self.columnas = list(X.columns)
        self.version = f"logistica-5folds-{cfg.params['version']}-sintetico"

    def _prior(self, p, tasa_obj):
        p = np.clip(p, 1e-6, 1 - 1e-6)
        lg = np.log(p / (1 - p)) + np.log(tasa_obj / (1 - tasa_obj)) - np.log(self.tasa_train / (1 - self.tasa_train))
        return 1 / (1 + np.exp(-lg))

    def predecir(self, filas: pd.DataFrame, escenario: str):
        """Devuelve p_media, p_std y p_ajustada (= media - desviacion entre los 5 modelos), ya corregidas al prior del escenario."""
        tasa_obj = self.cfg.params["tasas_embudo"]["reunion"][escenario]
        X = preparar(filas, self.feats)[self.columnas]
        pk = np.column_stack([self._prior(m.predict_proba(X)[:, 1], tasa_obj) for m in self.modelos])
        media, std = pk.mean(1), pk.std(1, ddof=1)
        return media, std, np.clip(media - std, 0, 1)


class Distribucion:
    """Esperanza de valor del universo ya puntuado (data/fullstack): sirve para dar el lead_score de una empresa nueva
    como percentil frente a esa lista, con los mismos cortes de segmento que el resto del pipeline."""

    def __init__(self, cfg):
        with open(cfg.carpeta_datos / "recomendaciones.json", encoding="utf-8") as fh:
            rec = json.load(fh)
        imp = cfg.params["importe_relativo_plan"]
        valores = []
        for r in rec:
            if r["estado"] != "llamar":
                continue
            plan = {"plan_1_business": imp["plan_1"], "plan_3_enterprise_backup": imp["plan_3"],
                    "plan_4_compliance_awareness": imp["plan_4"]}.get(r["plan_recomendado"], imp["producto_suelto"])
            valores.append(r["prob_venta"] * plan)
        self.valores = np.sort(np.array(valores))
        self.recomendaciones = rec
        seg = cfg.params["segmentos"]
        self.corte_alta = 100 * (1 - seg["alta"])
        self.corte_media = 100 * (1 - seg["alta"] - seg["media"])

    def lead_score(self, esperanza: float) -> float:
        menor = np.searchsorted(self.valores, esperanza, side="left")
        menor_igual = np.searchsorted(self.valores, esperanza, side="right")
        return 100 * (menor + 0.5 * (menor_igual - menor)) / len(self.valores)

    def segmento(self, score: float) -> str:
        return "alta" if score > self.corte_alta else ("media" if score > self.corte_media else "baja")
