"""Pruebas del endpoint POST /api/v1/predecir: el modelo puntua senales ya calculadas, sin peticiones salientes."""
import json
import os
import socket
from pathlib import Path

import pytest

TOKEN = "t" * 48
os.environ["DATA_API_TOKEN"] = TOKEN
os.environ["APP_ENV"] = "production"

from fastapi.testclient import TestClient  # noqa: E402

from api.main import crear_app  # noqa: E402

RAIZ = Path(__file__).resolve().parents[2]
OK = {"Authorization": f"Bearer {TOKEN}"}
RUTA = "/api/v1/predecir"


@pytest.fixture(scope="module")
def c():
    # Este modulo hace cientos de llamadas seguidas: sube el limite solo para su app (el limite se prueba en test_api.py)
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("RATE_LIMIT_POR_MINUTO", "100000")
        yield TestClient(crear_app())


def _senales(fila):
    claves = ("proveedor_correo", "pasarela", "grupo_hornet", "grupo_hornet_spf", "spf_existe", "spf_estricto", "spf_incluye_m365",
              "spf_incluye_google", "spf_n_servicios", "dmarc_politica", "dmarc_pct", "m365_verificado", "tenant_tipo",
              "autodiscover", "intune", "teams", "adfs", "competidor_awareness", "competidor_dmarc")
    return {k: fila[k] for k in claves}


def _datos(dominio):
    senal = next(s for s in json.loads((RAIZ / "data/fullstack/senales.json").read_text(encoding="utf-8")) if s["dominio"] == dominio)
    e = next(x for x in json.loads((RAIZ / "data/fullstack/empresas.json").read_text(encoding="utf-8")) if x["dominio"] == dominio)
    empresa = {k: e[k] for k in ("sector", "cnae", "provincia", "forma_juridica", "facturacion_eur", "crecimiento_ventas", "resultado_eur")}
    empresa = {k: v for k, v in empresa.items() if v is not None}
    return {"dominio": dominio, "senales": _senales(senal), "empresa": empresa}


def test_exige_token(c):
    assert c.post(RUTA, json={}).status_code == 401
    assert c.post(RUTA, json={}, headers={"Authorization": "Bearer malo"}).json() == {"error": "no_autorizado"}


def test_get_no_permitido(c):
    assert c.get(RUTA, headers=OK).status_code == 405


def test_coincide_con_lo_guardado_para_el_universo(c):
    """Con las senales y datos de las 904 empresas del universo, da lo mismo que el pipeline (data/fullstack).
    Estado, notas, motivos, nba y plan son exactos. La probabilidad puede diferir algo en los sectores raros (E, J, G45), porque
    03_limpiar.py los agrupa como 'otros' segun los recuentos del universo y el modelo se entreno con ellos por separado."""
    guardado = json.loads((RAIZ / "data/fullstack/recomendaciones.json").read_text(encoding="utf-8"))
    notas = {}
    for p in json.loads((RAIZ / "data/fullstack/puntuaciones.json").read_text(encoding="utf-8")):
        notas.setdefault(p["dominio"], {})[p["producto"]] = (p["nota"], p["motivos"])
    segmentos_distintos = 0
    for g in guardado:
        r = c.post(RUTA, json=_datos(g["dominio"]), headers=OK)
        assert r.status_code == 200, g["dominio"]
        o = r.json()
        assert o["estado"] == g["estado"], g["dominio"]
        assert {x["producto"]: (x["nota"], x["motivos"]) for x in o["puntuaciones"]} == notas[g["dominio"]], g["dominio"]
        assert (o["nba"], o["plan_recomendado"], o["siguientes_productos"]) == (g["nba"], g["plan_recomendado"], g["siguientes_productos"])
        if g["estado"] == "llamar":
            assert abs(o["prob_venta"] - g["prob_venta"]) < 0.001 and abs(o["lead_score"] - g["lead_score"]) <= 10, g["dominio"]
            segmentos_distintos += o["segmento"] != g["segmento"]
    assert segmentos_distintos <= 10


def test_no_llamar_no_lleva_prediccion(c):
    d = _datos(next(r["dominio"] for r in json.loads((RAIZ / "data/fullstack/recomendaciones.json").read_text(encoding="utf-8"))
                    if r["estado"] == "excluir_grupo"))
    o = c.post(RUTA, json=d, headers=OK).json()
    assert o["estado"] == "excluir_grupo" and o["prob_venta"] is None and o["lead_score"] is None and o["segmento"] is None
    assert o["siguientes_productos"] == [] and o["nba"] is None


def test_empresa_nueva_minima_avisa_de_lo_estimado(c):
    cuerpo = {"senales": {"proveedor_correo": "m365", "dmarc_politica": "none", "m365_verificado": True, "teams": True}}
    r = c.post(RUTA, json=cuerpo, headers=OK)
    assert r.status_code == 200
    o = r.json()
    assert o["dominio"] is None and o["estado"] in ("llamar", "nutrir", "excluir_grupo", "sin_datos")
    if o["estado"] == "llamar":
        assert 0 < o["prob_venta"] < 1 and 1 <= o["lead_score"] <= 100 and o["segmento"] in ("alta", "media", "baja")
        assert {"sector", "cnae", "facturacion", "spf_n_servicios"} <= set(o["campos_estimados"])


def test_respuesta_con_forma_estable(c):
    o = c.post(RUTA, json=_datos("empresa-0100.example"), headers=OK).json()
    assert list(o) == ["dominio", "calculado_en", "estado", "nba", "siguientes_productos", "plan_recomendado", "prob_venta",
                       "lead_score", "segmento", "puntuaciones", "campos_estimados", "version_reglas", "version_modelo", "escenario"]


@pytest.mark.parametrize("cuerpo", [
    {},                                                                                        # falta senales
    {"senales": {"proveedor_correo": "m365"}},                                                 # falta dmarc_politica
    {"senales": {"proveedor_correo": "yahoo", "dmarc_politica": "none"}},                      # valor fuera de lista
    {"senales": {"proveedor_correo": "m365", "dmarc_politica": "none", "admin": True}},        # campo desconocido
    {"senales": {"proveedor_correo": "m365", "dmarc_politica": "none", "dmarc_pct": 500}},     # fuera de rango
    {"senales": {"proveedor_correo": "m365", "dmarc_politica": "none"}, "dominio": "http://x"}, # dominio no valido
    {"senales": {"proveedor_correo": "m365", "dmarc_politica": "none"}, "dominio": "127.0.0.1"},
    {"senales": {"proveedor_correo": "m365", "dmarc_politica": "none"}, "empresa": {"sector": "Z"}},
    {"senales": {"proveedor_correo": "m365", "dmarc_politica": "none"}, "empresa": {"cnae": "12"}},
    {"senales": {"proveedor_correo": "m365", "dmarc_politica": "none"}, "empresa": {"provincia": "Atlantida"}},
    {"senales": {"proveedor_correo": "m365", "dmarc_politica": "none"}, "empresa": {"forma_juridica": "' OR 1=1 --"}},
    {"senales": {"proveedor_correo": "m365", "dmarc_politica": "none"}, "empresa": {"facturacion_eur": -5}},
])
def test_entrada_mala_400_generico(c, cuerpo):
    r = c.post(RUTA, json=cuerpo, headers=OK)
    assert r.status_code == 400 and r.json() == {"error": "peticion_no_valida"}


def test_cuerpo_demasiado_grande(c):
    r = c.post(RUTA, content=b"x" * 30_000, headers={**OK, "Content-Type": "application/json"})
    assert r.status_code == 413 and r.json() == {"error": "peticion_no_valida"}


def test_no_hace_peticiones_salientes(c, monkeypatch):
    """La prediccion no abre ninguna conexion de red: si lo intentara, esta prueba falla."""
    def prohibido(*a, **k):
        raise AssertionError("peticion saliente")
    monkeypatch.setattr(socket, "getaddrinfo", prohibido)
    monkeypatch.setattr(socket.socket, "connect", prohibido)
    assert c.post(RUTA, json=_datos("empresa-0100.example"), headers=OK).status_code == 200


def test_error_interno_generico(monkeypatch):
    app = crear_app()
    def falla(*a, **k):
        raise RuntimeError("secreto interno 10.1.2.3")
    monkeypatch.setattr(app.state.predictor, "puntuar", falla)
    cl = TestClient(app, raise_server_exceptions=False)
    r = cl.post(RUTA, json=_datos("empresa-0100.example"), headers=OK)
    assert r.status_code == 500 and r.json() == {"error": "error_interno"} and "secreto" not in r.text
    assert r.headers["x-content-type-options"] == "nosniff"
