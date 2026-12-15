import json

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import config as C
from app import main as M
from app.features import Referencia, construir_features

CLAVE = {"X-API-Key": "clave-solo-para-tests"}
# Sectores que 03_limpiar.py agrupa como 'otros' en el universo segun SUS propios recuentos (J, G45, E...), mientras que el
# modelo se entreno con esas categorias separadas: la API usa las del entrenamiento, asi que en ellos el resultado difiere.
SECTORES_DISTINTOS = {"J", "G45", "E", "D", "L", "B"}


@pytest.fixture(scope="module")
def cliente():
    with TestClient(M.app) as c:
        yield c


@pytest.fixture(scope="module")
def guardado():
    with open(C.RECOMENDACIONES, encoding="utf-8") as fh:
        return json.load(fh)


@pytest.mark.parametrize("ruta", ["/health", "/v1/health"])
def test_health_abierto(cliente, ruta):
    r = cliente.get(ruta)
    assert r.status_code == 200 and r.json()["estado"] == "ok" and r.json()["dominios_demo"] == 904


@pytest.mark.parametrize("ruta", ["/puntuar", "/universo"])
def test_sin_version_no_existe(cliente, ruta):
    assert cliente.request("POST" if ruta == "/puntuar" else "GET", ruta, headers=CLAVE, json={"dominio": "empresa-0001.example"}).status_code in (404, 405)


@pytest.mark.parametrize("cabeceras", [{}, {"X-API-Key": "otra"}])
def test_puntuar_exige_clave(cliente, cabeceras):
    assert cliente.post("/v1/puntuar", json={"dominio": "empresa-0001.example"}, headers=cabeceras).status_code == 401
    assert cliente.get("/v1/universo", headers=cabeceras).status_code == 401


@pytest.mark.parametrize("dominio", ["localhost", "10.0.0.1", "no es un dominio", "a_b.com", "x"])
def test_dominio_invalido(cliente, dominio):
    assert cliente.post("/v1/puntuar", json={"dominio": dominio}, headers=CLAVE).status_code in (422,)


def test_campos_extra_rechazados(cliente):
    r = cliente.post("/v1/puntuar", json={"dominio": "empresa-0001.example", "admin": True}, headers=CLAVE)
    assert r.status_code == 422


def test_empresa_invalida(cliente):
    r = cliente.post("/v1/puntuar", json={"dominio": "empresa-0001.example", "empresa": {"cnae": "12"}}, headers=CLAVE)
    assert r.status_code == 422


def test_resultado_coincide_con_lo_guardado(cliente, guardado):
    """Para el universo de la demo la API debe dar lo mismo que el pipeline (data/fullstack)."""
    emp = pd.read_csv(C.UNIVERSO_DIR / "empresas.csv").set_index("dominio").sector
    ll = [r for r in guardado if r["estado"] == "llamar" and emp[r["dominio"]] not in SECTORES_DISTINTOS][:200]
    assert len(ll) >= 150
    for r in ll:
        o = cliente.post("/v1/puntuar", json={"dominio": r["dominio"]}, headers=CLAVE).json()
        assert (o["nba"], o["plan_recomendado"], o["segmento"]) == (r["nba"], r["plan_recomendado"], r["segmento"]), r["dominio"]
        assert abs(o["lead_score"] - r["lead_score"]) <= 1 and abs(o["prob_venta"] - r["prob_venta"]) <= 6e-6, r["dominio"]
        assert o["origen"] == "universo_demo" and o["campos_estimados"] == []


@pytest.mark.parametrize("estado", ["excluir_grupo", "nutrir", "sin_datos"])
def test_estados_sin_prediccion(cliente, guardado, estado):
    d = next((r["dominio"] for r in guardado if r["estado"] == estado), None)
    if d is None:
        pytest.skip(f"no hay {estado} en el universo")
    o = cliente.post("/v1/puntuar", json={"dominio": d}, headers=CLAVE).json()
    assert o["estado"] == estado and o["prob_venta"] is None and o["lead_score"] is None and o["segmento"] is None


def test_universo_filtra_y_pagina(cliente):
    todos = cliente.get("/v1/universo?limit=1000", headers=CLAVE).json()
    altas = cliente.get("/v1/universo?segmento=alta&limit=1000", headers=CLAVE).json()
    assert len(todos) == 742 and all(r["segmento"] == "alta" for r in altas) and 0 < len(altas) < len(todos)
    assert todos[0]["lead_score"] >= todos[-1]["lead_score"]
    assert cliente.get("/v1/universo?limit=5000", headers=CLAVE).status_code == 422
    assert cliente.get("/v1/universo?segmento=caliente", headers=CLAVE).status_code == 422


def _senales_simuladas():
    return {"dominio": "empresa-nueva.com", "proveedor_correo": "m365", "pasarela": None, "grupo_hornet": False,
            "spf_raw": "v=spf1 include:spf.protection.outlook.com include:_spf.google.com -all", "spf_estricto": True,
            "spf_incluye_m365": True, "spf_incluye_google": True, "m365_verificado": True, "dmarc_politica": "none",
            "tenant_tipo": "Managed", "intune": True, "teams": True, "autodiscover": "m365", "adfs": False}


def test_escaneo_real_con_datos_estimados(cliente, monkeypatch):
    monkeypatch.setattr(M.RECON, "analizar", lambda dominio, sesion, usar_crtsh=True: _senales_simuladas())
    o = cliente.post("/v1/puntuar", json={"dominio": "empresa-nueva.com"}, headers=CLAVE).json()
    assert o["origen"] == "escaneo_real" and o["estado"] == "llamar" and o["segmento"] in ("alta", "media", "baja")
    for campo in ("sector", "cnae", "facturacion", "dmarc_pct", "competidor_awareness"):
        assert campo in o["campos_estimados"]
    o2 = cliente.post("/v1/puntuar", json={"dominio": "empresa-nueva.com", "empresa": {"sector": "Q", "cnae": "6419", "facturacion_eur": 5e7}},
                      headers=CLAVE).json()
    assert "sector" not in o2["campos_estimados"] and "facturacion" not in o2["campos_estimados"]


def test_fallo_de_escaneo_no_filtra_detalles(cliente, monkeypatch):
    def falla(*a, **k):
        raise RuntimeError("secreto interno 10.1.2.3")
    monkeypatch.setattr(M.RECON, "analizar", falla)
    r = cliente.post("/v1/puntuar", json={"dominio": "otra-empresa.com"}, headers=CLAVE)
    assert r.status_code == 502 and "secreto" not in r.text and "10.1.2.3" not in r.text


def test_escaneo_desactivado(cliente, monkeypatch):
    monkeypatch.setattr(C, "ESCANEO_REAL", False)
    assert cliente.post("/v1/puntuar", json={"dominio": "otra-empresa.com"}, headers=CLAVE).status_code == 404


def test_limite_de_peticiones(monkeypatch):
    monkeypatch.setattr(C, "LIMITE_POR_MINUTO", 3)
    with TestClient(M.app) as c:
        codigos = [c.get("/v1/universo?limit=1", headers=CLAVE).status_code for _ in range(5)]
    assert codigos[:3] == [200, 200, 200] and codigos[3:] == [429, 429]


def test_features_iguales_que_limpiar():
    """construir_features() debe reproducir la tabla que genera 03_limpiar.py (mismas variables del modelo, fila a fila)."""
    base = C.RAIZ / "data/synthetic/base"
    e = pd.read_csv(base / "empresas.csv", dtype={"cnae": str})
    s = pd.read_csv(base / "senales.csv")
    t = pd.read_csv(C.TABLA_ENTRENAMIENTO, dtype={"cnae": str, "cnae_division": str})
    feats = pd.read_csv(C.DICCIONARIO).query("rol == 'feature'").variable.tolist()
    ref = Referencia(t)
    m = e.merge(s, on="empresa_id").merge(t[["empresa_id"]], on="empresa_id").sample(200, random_state=0)
    ti = t.set_index("empresa_id")
    for r in m.to_dict("records"):
        emp = {"sector": r["sector"], "cnae": r["cnae"], "provincia": r["provincia"], "forma_juridica": r["forma_juridica"],
               "facturacion": r["facturacion"], "crecimiento_ventas": r["crecimiento_ventas"], "resultado_ejercicio": r["resultado_ejercicio"]}
        f, _ = construir_features(r, emp, ref)
        esperado = ti.loc[r["empresa_id"]]
        for c in feats:
            a, b = f[c], esperado[c]
            if isinstance(b, (float, np.floating)) and not isinstance(b, bool):
                assert (np.isnan(a) and np.isnan(b)) or np.isclose(a, b), (r["empresa_id"], c, a, b)
            else:
                assert a == b, (r["empresa_id"], c, a, b)
