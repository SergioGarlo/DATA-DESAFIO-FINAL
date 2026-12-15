"""Puntuar una empresa NUEVA con las reglas de Ciber y el modelo, a partir de senales ya calculadas.
No hace ninguna peticion saliente (ni DNS ni HTTP): el escaneo de dominios nuevos queda fuera, en recon-api de Ciber.
El modelo se entrena al arrancar con la tabla sintetica del repo; no se carga ningun pickle/joblib."""
import sys

import pandas as pd

from .features import ahora, construir_features
from .modelo import PLANES, Distribucion, Modelo


def _importar_reglas(scripts):
    ruta = str(scripts)
    if ruta not in sys.path:
        sys.path.insert(0, ruta)
    import reglas_ciber  # noqa: PLC0415  (unica implementacion de las reglas acordadas con Ciber)
    return reglas_ciber


class Fila:
    """Objeto con atributos para reglas_ciber.detalle(); lo que falte vale None."""

    def __init__(self, datos):
        self.__dict__.update(datos)

    def __getattr__(self, nombre):
        return None


def a_nombres_originales(senales: dict) -> dict:
    """El contrato usa 'managed' y 'sin_dmarc'; reglas_ciber.py (como todo el pipeline) usa 'Managed' y 'missing'."""
    s = dict(senales)
    s["tenant_tipo"] = {"managed": "Managed", "federated": "Federated"}.get(s.get("tenant_tipo"), "Unknown")
    if s.get("dmarc_politica") == "sin_dmarc":
        s["dmarc_politica"] = "missing"
    return s


class Predictor:
    def __init__(self, cfg):
        self.cfg = cfg
        self.reglas = _importar_reglas(cfg.scripts)
        self.modelo = Modelo(cfg)
        self.dist = Distribucion(cfg)

    def puntuar(self, dominio, senales: dict, empresa: dict) -> dict:
        R, cfg = self.reglas, self.cfg
        fila = Fila({**a_nombres_originales(senales), "sector": empresa.get("sector"), "cnae": empresa.get("cnae")})
        N, M, estado, plan = R.detalle(fila)
        orden = sorted(R.PRIORIDAD, key=lambda x: (-N[x], R.PRIORIDAD.index(x)))
        llamar = estado == "llamar"
        out = {"dominio": dominio, "calculado_en": ahora(), "estado": estado,
               "nba": orden[0] if llamar else None,
               "siguientes_productos": [x for x in orden[1:] if N[x] >= R.UMBRAL] if llamar else [],
               "plan_recomendado": PLANES.get(plan) if llamar else None,
               "prob_venta": None, "lead_score": None, "segmento": None,
               "puntuaciones": [{"producto": p, "nota": int(N[p]), "motivos": M[p]} for p in R.PRIORIDAD],
               "campos_estimados": [], "version_reglas": R.VERSION_REGLAS, "version_modelo": None, "escenario": None}
        if llamar:
            feats, estimados = construir_features(senales, empresa, self.modelo.ref)
            _, _, ajustada = self.modelo.predecir(pd.DataFrame([feats]), cfg.escenario)
            tasas, imp = cfg.params["tasas_embudo"], cfg.params["importe_relativo_plan"]
            importe = {1: imp["plan_1"], 3: imp["plan_3"], 4: imp["plan_4"]}.get(plan, imp["producto_suelto"])
            prob = float(ajustada[0]) * tasas["oportunidad"][cfg.escenario] * tasas["ganada"][cfg.escenario]
            score = float(self.dist.lead_score(prob * importe))
            out.update(prob_venta=round(prob, 6), lead_score=int(round(score)), segmento=self.dist.segmento(score),
                       campos_estimados=estimados, version_modelo=self.modelo.version, escenario=cfg.escenario)
        return out


_CACHE = {}


def cargar_predictor(cfg) -> Predictor:
    """Entrenar tarda unos segundos; se reutiliza si se crea otra app con la misma configuracion (pruebas)."""
    clave = (str(cfg.tabla_entrenamiento), str(cfg.carpeta_datos), cfg.escenario)
    if clave not in _CACHE:
        _CACHE[clave] = Predictor(cfg)
    return _CACHE[clave]
