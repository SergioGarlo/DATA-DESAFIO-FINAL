"""API v1 (prefijo /api/v1): 5 GET de solo lectura sobre las tablas del contrato v1.2 y 1 POST que puntua con el modelo.
Esta capa solo valida la peticion HTTP y da forma a la respuesta; la logica esta en api/servicios.py.
Regla con Full Stack: en v1 no se renombra ni se quita nada; lo nuevo va al final. Si hay que romper algo, se crea api/routers/v2/."""
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Depends, Query, Request

from ... import servicios
from ...esquemas import Ficha, MapaCalor, PaginaAvisos, PaginaEmpresas, PaginaPotenciales, PredecirIn, Prediccion
from ...seguridad import exigir_token

PREFIJO = "/api/v1"
router = APIRouter(prefix=PREFIJO, tags=["v1"], dependencies=[Depends(exigir_token)])

SECTORES = Literal["B", "C", "D", "E", "G45", "G46", "G47", "H", "I", "J", "L", "M", "N", "P", "Q", "R", "S"]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0, le=10000)]
NotaMin = Annotated[int, Query(ge=0, le=100)]
Texto = Annotated[Optional[str], Query(max_length=40)]
Desde = Annotated[Optional[str], Query(pattern=r"^\d{4}-\d{2}-\d{2}$")]


@router.get("/empresas", response_model=PaginaEmpresas)
def listar_empresas(request: Request, provincia: Texto = None, sector: Optional[SECTORES] = None,
                    estado: Optional[Literal["sin_datos", "excluir_grupo", "llamar", "nutrir"]] = None,
                    limit: Limit = 50, offset: Offset = 0):
    return servicios.listar_empresas(request.app.state.almacen, provincia, sector, estado, limit, offset)


@router.get("/empresas/{dominio}", response_model=Ficha)
def ficha(request: Request, dominio: str):
    return servicios.ficha(request.app.state.almacen, dominio)


@router.get("/potenciales", response_model=PaginaPotenciales)
def potenciales(request: Request, producto: Texto = None, provincia: Texto = None, sector: Optional[SECTORES] = None,
                segmento: Optional[Literal["alta", "media", "baja"]] = None, nota_min: NotaMin = 50,
                limit: Limit = 50, offset: Offset = 0):
    return servicios.potenciales(request.app.state.almacen, producto, provincia, sector, segmento, nota_min, limit, offset)


@router.get("/mapa-calor", response_model=MapaCalor)
def mapa_calor(request: Request, producto: Texto = None):
    return servicios.mapa_calor(request.app.state.almacen, producto)


@router.get("/avisos", response_model=PaginaAvisos)
def avisos(request: Request, desde: Desde = None, tipo: Texto = None, limit: Limit = 50, offset: Offset = 0):
    return servicios.avisos(request.app.state.almacen, desde, tipo, limit, offset)


@router.post("/predecir", response_model=Prediccion)
def predecir(request: Request, datos: PredecirIn):
    """Puntua con el modelo una empresa que no esta en el universo. No escanea nada ni hace peticiones salientes; no guarda nada."""
    return servicios.predecir(request.app.state.almacen, request.app.state.predictor, datos)
