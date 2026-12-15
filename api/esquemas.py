"""Modelos del contrato de tablas v1.2 (docs/estructura_datos.json): mismas columnas y mismo orden. Una columna de mas o de menos
hace fallar el arranque (extra="forbid") y la prueba test_modelo_igual_al_contrato. Lo nuevo se anade siempre AL FINAL."""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from typing_extensions import Annotated

Fecha = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]
# Regex de la guia de Ciber; el motor de pydantic no admite lookahead, asi que el limite de 253 caracteres va en max_length
Dominio = Annotated[str, StringConstraints(pattern=r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$", max_length=253)]
Producto = Literal["total_protection", "total_backup", "dmarc_manager", "security_awareness", "permission_manager", "vm_backup"]
SECTORES = Literal["B", "C", "D", "E", "G45", "G46", "G47", "H", "I", "J", "L", "M", "N", "P", "Q", "R", "S"]


class Fila(BaseModel):
    model_config = ConfigDict(extra="forbid")

class Empresa(Fila):
    dominio: str
    razon_social: Optional[str]
    provincia: str
    sector: Literal['B', 'C', 'D', 'E', 'G45', 'G46', 'G47', 'H', 'I', 'J', 'L', 'M', 'N', 'P', 'Q', 'R', 'S']
    cnae: str
    forma_juridica: Literal['Agrupación de interés económico', 'Asociación no definida', 'Sociedad anónima', 'Sociedad anónima profesional', 'Sociedad anónima unipersonal', 'Sociedad cooperativa', 'Sociedad cooperativa andaluza', 'Sociedad limitada', 'Sociedad limitada profesional', 'Sociedad limitada unipersonal']
    empleados: Optional[int]
    facturacion_eur: Optional[int]
    fuente_facturacion: Literal['importe_publicado', 'estimada_por_puesto', 'einforma']
    crecimiento_ventas: Optional[float]
    resultado_eur: Optional[int]
    origen: Literal['real', 'sintetico']
    actualizado_en: Fecha

class Senal(Fila):
    dominio: str
    escaneado_en: Fecha
    proveedor_correo: Literal['m365', 'google', 'pasarela', 'otro', 'sin_mx', 'desconocido']
    pasarela: Optional[str]
    mx_principal: Optional[str]
    grupo_hornet: bool
    grupo_hornet_spf: bool
    spf_existe: bool
    spf_estricto: bool
    spf_incluye_m365: bool
    spf_incluye_google: bool
    spf_n_servicios: int
    spf_servicios_seguridad: list[str]
    dmarc_politica: Literal['sin_dmarc', 'none', 'quarantine', 'reject']
    dmarc_pct: Optional[int]
    m365_verificado: bool
    tenant_tipo: Literal['managed', 'federated', 'unknown']
    autodiscover: Literal['m365', 'propio', 'no_existe']
    intune: bool
    teams: bool
    adfs: bool
    competidor_awareness: bool
    competidor_dmarc: bool

class Puntuacion(Fila):
    dominio: str
    calculado_en: Fecha
    escaneado_en: Fecha
    producto: str
    nota: int
    motivos: list[str]
    version_reglas: str

class Recomendacion(Fila):
    dominio: str
    calculado_en: Fecha
    escaneado_en: Fecha
    estado: Literal['llamar', 'nutrir', 'excluir_grupo', 'sin_datos']
    nba: Optional[str]
    siguientes_productos: list[str]
    plan_recomendado: Optional[Literal['plan_1_business', 'plan_2_enterprise', 'plan_3_enterprise_backup', 'plan_4_compliance_awareness']]
    prob_venta: Optional[float]
    lead_score: Optional[int]
    segmento: Optional[Literal['alta', 'media', 'baja']]
    version_modelo: Optional[str]
    escenario: Optional[Literal['pesimista', 'central', 'optimista']]

class Aviso(Fila):
    id: int
    dominio: str
    fecha: Fecha
    tipo: Literal['paso_a_m365', 'cambio_pasarela', 'cambio_dmarc', 'cambio_nba', 'sube_nota', 'competidor_detectado', 'cliente_grupo']
    detalle: str
    nota_antes: Optional[int]
    nota_despues: Optional[int]

class ResultadoLlamada(Fila):
    id: int
    dominio: str
    fecha: Fecha
    producto_ofrecido: str
    resultado: Literal['compro', 'no_interesa', 'ya_tiene_proveedor', 'sin_respuesta', 'volver_a_llamar', 'reunion_conseguida']
    comercial: str
    notas: Optional[str]
    oportunidad: Optional[bool]
    estado_oportunidad: Optional[Literal['abierta', 'ganada', 'perdida']]
    importe_eur: Optional[float]
    fecha_cierre: Optional[Fecha]

TABLAS = {"empresas": Empresa, "senales": Senal, "puntuaciones": Puntuacion, "recomendaciones": Recomendacion,
          "avisos": Aviso, "resultados_llamadas": ResultadoLlamada}


# ---------------- Envoltorios de respuesta (la API anade cosas AQUI, nunca dentro de las filas) ----------------
class Pagina(BaseModel):
    total: int
    limit: int
    offset: int


class PaginaEmpresas(Pagina):
    datos: list[Empresa]
    empresas: list[Empresa]  # mismo contenido que datos; alias anadido al final para Full Stack


class Potencial(BaseModel):
    empresa: Empresa
    recomendacion: Recomendacion
    nota_producto: int


class PaginaPotenciales(Pagina):
    datos: list[Potencial]
    empresas: list[Potencial]  # mismo contenido que datos; alias anadido al final para Full Stack


class PaginaAvisos(Pagina):
    datos: list[Aviso]


class Ficha(BaseModel):
    empresa: Empresa
    senales: Optional[Senal]
    puntuaciones: list[Puntuacion]
    recomendacion: Optional[Recomendacion]
    avisos: list[Aviso]


class CeldaMapa(BaseModel):
    provincia: str
    sector: str
    empresas_llamar: int
    segmento_alta: int
    nota_media: float


class MapaCalor(BaseModel):
    producto: Optional[str]
    datos: list[CeldaMapa]


# ---------------- Entrada de la prediccion con el modelo (POST /api/v1/predecir) ----------------
# Reciben las senales YA calculadas (mismas columnas que la tabla senales). La API no hace ninguna peticion saliente.
class SenalesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proveedor_correo: Literal["m365", "google", "pasarela", "otro", "sin_mx", "desconocido"]
    dmarc_politica: Literal["sin_dmarc", "none", "quarantine", "reject"]
    pasarela: Optional[Annotated[str, Field(max_length=40)]] = None
    grupo_hornet: bool = False
    grupo_hornet_spf: bool = False
    spf_existe: Optional[bool] = None
    spf_estricto: bool = False
    spf_incluye_m365: bool = False
    spf_incluye_google: bool = False
    spf_n_servicios: Optional[int] = Field(default=None, ge=0, le=100)
    dmarc_pct: Optional[int] = Field(default=None, ge=0, le=100)
    m365_verificado: bool = False
    tenant_tipo: Literal["managed", "federated", "unknown"] = "unknown"
    autodiscover: Literal["m365", "propio", "no_existe"] = "no_existe"
    intune: bool = False
    teams: bool = False
    adfs: bool = False
    competidor_awareness: Optional[bool] = None
    competidor_dmarc: Optional[bool] = None


class EmpresaIn(BaseModel):
    """Datos de empresa que no salen del DNS. Todos opcionales: lo que falte se estima y se avisa en campos_estimados."""
    model_config = ConfigDict(extra="forbid")
    sector: Optional[SECTORES] = None
    cnae: Optional[Annotated[str, StringConstraints(pattern=r"^[0-9]{4}$")]] = None
    provincia: Optional[Annotated[str, Field(max_length=40)]] = None
    forma_juridica: Optional[Annotated[str, Field(max_length=60)]] = None
    facturacion_eur: Optional[float] = Field(default=None, ge=1, le=1e11)
    crecimiento_ventas: Optional[float] = Field(default=None, ge=-100, le=10000)
    resultado_eur: Optional[float] = Field(default=None, ge=-1e11, le=1e11)


class PredecirIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dominio: Optional[Dominio] = None
    senales: SenalesIn
    empresa: Optional[EmpresaIn] = None


class NotaProducto(BaseModel):
    producto: str
    nota: int
    motivos: list[str]


class Prediccion(BaseModel):
    dominio: Optional[str]
    calculado_en: Fecha
    estado: Literal["llamar", "nutrir", "excluir_grupo", "sin_datos"]
    nba: Optional[str]
    siguientes_productos: list[str]
    plan_recomendado: Optional[str]
    prob_venta: Optional[float]
    lead_score: Optional[int]
    segmento: Optional[Literal["alta", "media", "baja"]]
    puntuaciones: list[NotaProducto]
    campos_estimados: list[str]
    version_reglas: str
    version_modelo: Optional[str]
    escenario: Optional[str]
