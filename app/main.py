"""API de Data (FastAPI). Endpoints: GET /health, POST /puntuar, GET /universo.
Arrancar en local:  ENTORNO=dev uvicorn app.main:app --reload     (docs interactivas en http://127.0.0.1:8000/docs)
En produccion la variable API_KEY es obligatoria; los clientes la envian en la cabecera X-API-Key."""
import logging
import secrets
import sys
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from typing import Any, Literal, Optional

import pandas as pd
import requests
from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware

from . import config as C
from .esquemas import NotaProducto, PuntuarIn, PuntuarOut, Salud
from .features import ahora, completar_senales_escaneo, construir_features
from .modelo import PLANES, Distribucion, Modelo

sys.path.insert(0, str(C.SCRIPTS))
import recon_dominios as RECON  # noqa: E402  (escaneo DNS con validacion anti-SSRF)
import reglas_ciber as R  # noqa: E402  (unica implementacion de las reglas de Ciber)

log = logging.getLogger("api")
CAMPOS_EMPRESA = {"facturacion_eur": "facturacion", "resultado_eur": "resultado_ejercicio"}


class Fila:
    """Objeto con atributos para reglas_ciber.detalle(); lo que falte vale None."""

    def __init__(self, d):
        self.__dict__.update(d)

    def __getattr__(self, nombre):
        return None


def _cargar_demo():
    e = pd.read_csv(C.UNIVERSO_DIR / "empresas.csv", dtype={"cnae": str})
    s = pd.read_csv(C.UNIVERSO_DIR / "senales.csv")
    m = e.merge(s, on="empresa_id")
    return {r["dominio"]: r for r in m.to_dict("records")}


@asynccontextmanager
async def ciclo_vida(app: FastAPI):
    if not C.API_KEY and C.ENTORNO != "dev":
        raise RuntimeError("Falta API_KEY (o ENTORNO=dev solo en local)")
    app.state.modelo = Modelo()
    app.state.dist = Distribucion()
    app.state.demo = _cargar_demo()
    app.state.visitas = defaultdict(deque)
    yield


app = FastAPI(title="Hornet Leads - Data", version="1.2", lifespan=ciclo_vida)
# Version de la API en la URL: /v1/... Si cambia el modelo o el contrato, se crea otro router /v2 y /v1 sigue funcionando.
v1 = APIRouter(prefix="/v1")
app.add_middleware(CORSMiddleware, allow_origins=C.ORIGENES, allow_methods=["GET", "POST"],
                   allow_headers=["X-API-Key", "Content-Type"])


def autenticar(x_api_key: Optional[str] = Header(default=None)):
    if not C.API_KEY:
        if C.ENTORNO == "dev":
            return
        raise HTTPException(503, "API sin configurar")
    if not x_api_key or not secrets.compare_digest(x_api_key, C.API_KEY):
        raise HTTPException(401, "Clave de API no valida")


def limitar(request: Request):
    """Limite simple por IP y minuto, en memoria (suficiente para una instancia; con varias, usar el del balanceador)."""
    ip = request.client.host if request.client else "desconocida"
    cola, ahora_s = request.app.state.visitas[ip], time.monotonic()
    while cola and ahora_s - cola[0] > 60:
        cola.popleft()
    if len(cola) >= C.LIMITE_POR_MINUTO:
        raise HTTPException(429, "Demasiadas peticiones; espera un minuto")
    cola.append(ahora_s)


@app.get("/health", response_model=Salud)  # sin version: lo usan el balanceador y el healthcheck de Docker
@v1.get("/health", response_model=Salud)
def health(request: Request):
    return Salud(estado="ok", version_reglas=R.VERSION_REGLAS, version_modelo=request.app.state.modelo.version,
                 escenario=C.ESCENARIO, dominios_demo=len(request.app.state.demo))


@v1.post("/puntuar", response_model=PuntuarOut, dependencies=[Depends(autenticar), Depends(limitar)])
def puntuar(datos: PuntuarIn, request: Request):
    st = request.app.state
    try:
        dominio = RECON.validar_dominio(datos.dominio)
    except ValueError:
        raise HTTPException(422, "Dominio no valido")

    emp_in = datos.empresa.model_dump(exclude_none=True) if datos.empresa else {}
    emp_in = {CAMPOS_EMPRESA.get(k, k): v for k, v in emp_in.items()}
    reg = st.demo.get(dominio)
    if reg is not None:
        origen, senales = "universo_demo", dict(reg)
        empresa = {k: reg.get(k) for k in ("sector", "cnae", "provincia", "forma_juridica", "facturacion", "crecimiento_ventas", "resultado_ejercicio")}
        empresa.update(emp_in)
    elif C.ESCANEO_REAL:
        origen, empresa = "escaneo_real", emp_in
        try:
            with requests.Session() as sesion:
                sesion.headers["User-Agent"] = RECON.USER_AGENT
                senales = completar_senales_escaneo(RECON.analizar(dominio, sesion, usar_crtsh=False))
        except Exception:
            log.exception("fallo al escanear %s", dominio)
            raise HTTPException(502, "No se pudo escanear el dominio")
    else:
        raise HTTPException(404, "Dominio fuera del universo de la demo y escaneo real desactivado")

    fila = Fila({**senales, "sector": empresa.get("sector"), "cnae": empresa.get("cnae")})
    N, M, estado, plan = R.detalle(fila)
    orden = sorted(R.PRIORIDAD, key=lambda x: (-N[x], R.PRIORIDAD.index(x)))
    llamar = estado == "llamar"
    out = dict(dominio=dominio, origen=origen, calculado_en=ahora(), estado=estado,
               nba=orden[0] if llamar else None,
               siguientes_productos=[x for x in orden[1:] if N[x] >= R.UMBRAL] if llamar else [],
               plan_recomendado=PLANES.get(plan) if llamar else None,
               puntuaciones=[NotaProducto(producto=p, nota=int(N[p]), motivos=M[p]) for p in R.PRIORIDAD],
               version_reglas=R.VERSION_REGLAS)
    if llamar:
        feats, estimados = construir_features(senales, empresa, st.modelo.ref)
        media, std, aj = st.modelo.predecir(pd.DataFrame([feats]), C.ESCENARIO)
        tasas, imp = C.PARAMS["tasas_embudo"], C.PARAMS["importe_relativo_plan"]
        importe = {1: imp["plan_1"], 3: imp["plan_3"], 4: imp["plan_4"]}.get(plan, imp["producto_suelto"])
        prob = float(aj[0]) * tasas["oportunidad"][C.ESCENARIO] * tasas["ganada"][C.ESCENARIO]
        esperanza = prob * importe
        score = float(st.dist.lead_score(esperanza))
        out.update(p_media=round(float(media[0]), 6), p_std=round(float(std[0]), 6), p_ajustada=round(float(aj[0]), 6),
                   prob_venta=round(prob, 6), esperanza=round(esperanza, 6), lead_score=int(round(score)),
                   segmento=st.dist.segmento(score), campos_estimados=estimados,
                   version_modelo=st.modelo.version, escenario=C.ESCENARIO)
    return PuntuarOut(**out)


@v1.get("/universo", response_model=list[dict[str, Any]], dependencies=[Depends(autenticar), Depends(limitar)])
def universo(request: Request, segmento: Optional[Literal["alta", "media", "baja"]] = None,
             limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0)):
    """Lista del universo de la demo ya puntuado (contrato v1.2: tabla recomendaciones), ordenada por lead_score."""
    filas = [r for r in request.app.state.dist.recomendaciones if r["estado"] == "llamar" and (segmento is None or r["segmento"] == segmento)]
    filas.sort(key=lambda r: (-(r["lead_score"] or 0), r["dominio"]))
    return filas[offset: offset + limit]


app.include_router(v1)
