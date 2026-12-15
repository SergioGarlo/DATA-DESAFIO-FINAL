"""De las senales DNS crudas (recon_dominios.py o CSV del universo) y los datos de empresa a las variables del modelo.
Replica la normalizacion de scripts/03_limpiar.py; tests/test_api.py comprueba que da lo mismo fila a fila."""
import re
from datetime import datetime, timezone

import numpy as np
import pandas as pd

BANDERAS_GRUPO_SPF = ("hornetsecurity", "antispameurope", "pphosted", "proofpoint")


def _b(v):
    return False if v is None or (isinstance(v, float) and np.isnan(v)) else bool(v)


def _nulo(v):
    return v is None or (isinstance(v, float) and np.isnan(v))


class Referencia:
    """Valores tipicos del entrenamiento: sirven para rellenar lo que no se conoce (y se avisa de ello)."""

    def __init__(self, tabla: pd.DataFrame):
        t = tabla[~tabla.excluir_entrenamiento]
        self.sectores = set(t.sector_agrupado.unique())
        self.moda = {c: t[c].mode().iloc[0] for c in ("provincia", "forma_juridica", "sector_agrupado", "cnae_division")}
        self.mediana = {c: float(t[c].median()) for c in ("facturacion", "crecimiento_ventas", "resultado_ejercicio")}


def construir_features(senales: dict, empresa: dict, ref: Referencia):
    """senales: nombres originales (missing, Managed...). empresa: sector, cnae, provincia, forma_juridica, facturacion,
    crecimiento_ventas, resultado_ejercicio (cualquiera puede faltar). Devuelve (variables_del_modelo, campos_estimados)."""
    est = []
    s = dict(senales)
    prov = s.get("proveedor_correo")
    prov = "desconocido" if _nulo(prov) or prov == "error" else prov
    pas = s.get("pasarela")
    dm = s.get("dmarc_politica")
    dm = "sin_dmarc" if dm == "missing" else ("desconocido" if _nulo(dm) or dm == "error" else dm)
    tenant = str(s.get("tenant_tipo") or "unknown").lower()
    tenant = "unknown" if tenant == "error" else tenant

    spf_raw = s.get("spf_raw")
    if "spf_existe" in s and not _nulo(s["spf_existe"]):
        spf_existe = _b(s["spf_existe"])
    else:
        spf_existe = not _nulo(spf_raw)
    if "spf_n_servicios" in s and not _nulo(s["spf_n_servicios"]):
        n_serv = int(s["spf_n_servicios"])
    else:
        n_serv = 0 if _nulo(spf_raw) else len(re.findall(r"include:|redirect=", str(spf_raw).lower()))
        est.append("spf_n_servicios")
    if dm == "sin_dmarc":
        dmarc_pct = np.nan
    elif "dmarc_pct" in s and not _nulo(s["dmarc_pct"]):
        dmarc_pct = float(s["dmarc_pct"])
    else:
        dmarc_pct = 100.0
        est.append("dmarc_pct")
    for c in ("competidor_awareness", "competidor_dmarc"):
        if c not in s:
            est.append(c)

    sector = empresa.get("sector")
    cnae = None if _nulo(empresa.get("cnae")) else str(empresa["cnae"]).zfill(4)
    out = {"proveedor_correo": prov, "pasarela": "ninguna" if _nulo(pas) else pas,
           "spf_existe": spf_existe, "spf_estricto": _b(s.get("spf_estricto")),
           "spf_incluye_m365": _b(s.get("spf_incluye_m365")), "spf_incluye_google": _b(s.get("spf_incluye_google")),
           "m365_verificado": _b(s.get("m365_verificado")), "dmarc_politica": dm, "dmarc_pct": dmarc_pct,
           "autodiscover": s.get("autodiscover") or "no_existe", "intune": _b(s.get("intune")), "teams": _b(s.get("teams")),
           "tenant_tipo": tenant, "adfs": _b(s.get("adfs")), "spf_n_servicios": n_serv,
           "competidor_awareness": _b(s.get("competidor_awareness")), "competidor_dmarc": _b(s.get("competidor_dmarc"))}

    if _nulo(sector):
        sector_agr = ref.moda["sector_agrupado"]; est.append("sector")
    else:
        sector_agr = sector if sector in ref.sectores else "otros"
    out["sector_agrupado"] = sector_agr
    if cnae is None:
        out["cnae_division"] = ref.moda["cnae_division"]; est.append("cnae")
    else:
        out["cnae_division"] = cnae[:2]
    for c in ("provincia", "forma_juridica"):
        v = empresa.get(c)
        if _nulo(v):
            out[c] = ref.moda[c]; est.append(c)
        else:
            out[c] = v
    for c in ("facturacion", "crecimiento_ventas", "resultado_ejercicio"):
        v = empresa.get(c)
        if _nulo(v):
            out[c] = ref.mediana[c]; est.append(c)
        else:
            out[c] = float(v)
    out["obligacion_normativa"] = bool((not _nulo(sector) and sector in ("Q", "P")) or (cnae is not None and cnae[:2] in ("64", "65", "66", "69")))
    return out, est


def completar_senales_escaneo(f: dict) -> dict:
    """Anade a la fila de recon_dominios.analizar() lo que ese escaneo no calcula (grupo Hornet por SPF)."""
    f = dict(f)
    spf = str(f.get("spf_raw") or "").lower()
    f.setdefault("grupo_hornet_spf", any(x in spf for x in BANDERAS_GRUPO_SPF))
    return f


def ahora():
    return datetime.now(timezone.utc).date().isoformat()
