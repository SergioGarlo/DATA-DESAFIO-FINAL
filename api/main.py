"""API de Data v1. Solo la llama el backend de Full Stack, por la red interna de Docker y con un token de servicio.
Reglas de Ciber (docs/GUIA_SEGURIDAD.md): entrada validada con pydantic, token comparado en tiempo constante, errores genericos,
/docs cerrado en produccion, sin CORS, cabeceras de seguridad, limite de peticiones y ninguna peticion saliente."""
import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware

from .config import Config
from .datos import Almacen
from .prediccion import cargar_predictor
from .routers import v1
from .servicios import EntradaNoValida, NoEncontrado
from .seguridad import CABECERAS, LimitePeticiones

log = logging.getLogger("api")
MAX_CUERPO = 20_000  # bytes; la unica peticion con cuerpo (/predecir) pesa menos de 1 KB
CODIGOS = {400: "peticion_no_valida", 401: "no_autorizado", 404: "no_encontrado", 405: "metodo_no_permitido",
           413: "peticion_no_valida", 429: "demasiadas_peticiones"}


def _respuesta(status, codigo, desarrollo=False):
    cabeceras = dict(CABECERAS)
    if desarrollo:
        cabeceras.pop("Content-Security-Policy")  # el /docs de desarrollo necesita cargar scripts
    return JSONResponse({"error": codigo}, status_code=status, headers=cabeceras)


async def error_http(request: Request, exc: StarletteHTTPException):
    return _respuesta(exc.status_code, CODIGOS.get(exc.status_code, "error_interno"))


async def error_entrada(request: Request, exc: EntradaNoValida):
    return _respuesta(400, "peticion_no_valida")


async def error_no_encontrado(request: Request, exc: NoEncontrado):
    return _respuesta(404, "no_encontrado")


async def error_validacion(request: Request, exc: RequestValidationError):
    # No se devuelve el detalle de pydantic: repite la entrada y explica que esperaba.
    return _respuesta(400, "peticion_no_valida")


async def error_interno(request: Request, exc: Exception):
    log.error("error no previsto en %s %s", request.method, request.url.path, exc_info=exc)  # el detalle solo va al log
    return _respuesta(500, "error_interno")


async def filtro(request: Request, call_next):
    """Limite de peticiones por IP, tamano maximo del cuerpo y cabeceras de seguridad en todas las respuestas."""
    estado = request.app.state
    ip = request.client.host if request.client else "desconocida"
    if not estado.limite.permitir(ip):
        return _respuesta(429, CODIGOS[429], estado.config.desarrollo)
    declarado = request.headers.get("content-length", "0")
    if not declarado.isdigit() or int(declarado) > MAX_CUERPO:
        return _respuesta(413, CODIGOS[413], estado.config.desarrollo)
    respuesta = await call_next(request)
    for nombre, valor in CABECERAS.items():
        if nombre == "Content-Security-Policy" and estado.config.desarrollo:
            continue
        respuesta.headers[nombre] = valor
    return respuesta


def crear_app() -> FastAPI:
    cfg = Config()  # falla aqui, antes de abrir ningun puerto, si falta el token o es corto
    dev = cfg.desarrollo
    app = FastAPI(title="Data API", version="1.0",
                  docs_url="/docs" if dev else None, redoc_url=None, openapi_url="/openapi.json" if dev else None)
    app.state.config = cfg
    app.state.limite = LimitePeticiones(cfg.limite_por_minuto)
    app.state.almacen = Almacen(Path(cfg.carpeta_datos))
    app.state.predictor = cargar_predictor(cfg)
    app.add_exception_handler(StarletteHTTPException, error_http)
    app.add_exception_handler(RequestValidationError, error_validacion)
    app.add_exception_handler(EntradaNoValida, error_entrada)
    app.add_exception_handler(NoEncontrado, error_no_encontrado)
    app.add_exception_handler(Exception, error_interno)
    app.add_middleware(BaseHTTPMiddleware, dispatch=filtro)
    # Una linea por version de la API; cada una tiene su prefijo (/api/v1, /api/v2...) y evoluciona por separado.
    app.include_router(v1.router)
    app.add_route("/health", salud, methods=["GET"])
    return app


async def salud(request: Request):
    return JSONResponse({"estado": "ok"}, headers=CABECERAS)


app = crear_app()
