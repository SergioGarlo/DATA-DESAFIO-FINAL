"""Esquemas de entrada y salida (Pydantic). Toda entrada se valida aqui; la salida sigue el contrato v1.2 (docs/estructura_datos.json)."""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class EmpresaIn(BaseModel):
    """Datos de la empresa que NO salen del DNS (de eInforma o del CRM). Todos opcionales: lo que falte se estima y se avisa."""
    model_config = ConfigDict(extra="forbid")
    sector: Optional[str] = Field(default=None, pattern=r"^[A-Z][0-9]{0,2}$", examples=["C"])
    cnae: Optional[str] = Field(default=None, pattern=r"^[0-9]{4}$", examples=["2511"])
    provincia: Optional[str] = Field(default=None, max_length=40)
    forma_juridica: Optional[str] = Field(default=None, max_length=60)
    facturacion_eur: Optional[float] = Field(default=None, ge=0, le=1e11)
    crecimiento_ventas: Optional[float] = Field(default=None, ge=-100, le=10000)
    resultado_eur: Optional[float] = Field(default=None, ge=-1e11, le=1e11)


class PuntuarIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dominio: str = Field(min_length=4, max_length=253, examples=["empresa-0001.example"])
    empresa: Optional[EmpresaIn] = None


class NotaProducto(BaseModel):
    producto: str
    nota: int
    motivos: list[str]


class PuntuarOut(BaseModel):
    dominio: str
    origen: Literal["universo_demo", "escaneo_real"]
    calculado_en: str
    estado: Literal["llamar", "nutrir", "excluir_grupo", "sin_datos"]
    nba: Optional[str] = None
    siguientes_productos: list[str] = []
    plan_recomendado: Optional[str] = None
    puntuaciones: list[NotaProducto]
    p_media: Optional[float] = None
    p_std: Optional[float] = None
    p_ajustada: Optional[float] = None
    prob_venta: Optional[float] = None
    esperanza: Optional[float] = None
    lead_score: Optional[int] = None
    segmento: Optional[Literal["alta", "media", "baja"]] = None
    campos_estimados: list[str] = []
    version_reglas: str
    version_modelo: Optional[str] = None
    escenario: Optional[str] = None


class Salud(BaseModel):
    estado: Literal["ok"]
    version_reglas: str
    version_modelo: str
    escenario: str
    dominios_demo: int
