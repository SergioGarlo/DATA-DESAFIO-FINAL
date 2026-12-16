import json
import os
from pathlib import Path

import pytest

TOKEN = "t" * 48
os.environ["DATA_API_TOKEN"] = TOKEN
os.environ["APP_ENV"] = "production"

from fastapi.testclient import TestClient  # noqa: E402

from api.esquemas import TABLAS  # noqa: E402
from api.main import crear_app  # noqa: E402

RAIZ = Path(__file__).resolve().parents[2]
CONTRATO = json.loads((RAIZ / "docs" / "estructura_datos.json").read_text(encoding="utf-8"))
OK = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture(scope="module")
def c():
    return TestClient(crear_app())


def columnas(tabla):
    return list(CONTRATO["tablas"][tabla]["columnas"])


@pytest.mark.parametrize("tabla", list(TABLAS))
def test_modelo_igual_al_contrato(tabla):
    # Mismas columnas y mismo orden que docs/estructura_datos.json
    assert list(TABLAS[tabla].model_fields) == columnas(tabla)


def test_sin_token_401(c):
    for ruta in ["/api/v1/empresas", "/api/v1/potenciales", "/api/v1/mapa-calor", "/api/v1/avisos",
                 "/api/v1/empresas/empresa-0001.example"]:
        r = c.get(ruta)
        assert r.status_code == 401 and r.json() == {"error": "no_autorizado"}
        assert c.get(ruta, headers={"Authorization": "Bearer malo"}).status_code == 401


def test_health_sin_token(c):
    assert c.get("/health").json() == {"estado": "ok"}


def test_docs_cerradas_en_produccion(c):
    assert c.get("/docs").status_code == 404
    assert c.get("/openapi.json").status_code == 404


def test_cabeceras(c):
    r = c.get("/api/v1/empresas", headers=OK)
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "access-control-allow-origin" not in r.headers


def test_empresas_formato_contrato(c):
    r = c.get("/api/v1/empresas", params={"limit": 3}, headers=OK)
    assert r.status_code == 200
    cuerpo = r.json()
    assert list(cuerpo) == ["total", "limit", "offset", "datos", "empresas"]  # empresas = alias de datos, al final
    assert cuerpo["total"] == 904
    assert list(cuerpo["datos"][0]) == columnas("empresas")
    assert cuerpo["empresas"] == cuerpo["datos"]


def test_potenciales_alias_empresas(c):
    cuerpo = c.get("/api/v1/potenciales", params={"limit": 3}, headers=OK).json()
    assert list(cuerpo) == ["total", "limit", "offset", "datos", "empresas"]
    assert cuerpo["empresas"] == cuerpo["datos"] and len(cuerpo["empresas"]) == 3


def test_alias_empresas_solo_en_listas_de_empresas(c):
    assert "empresas" not in c.get("/api/v1/avisos", headers=OK).json()
    assert "empresas" not in c.get("/api/v1/mapa-calor", headers=OK).json()


def test_ficha(c):
    r = c.get("/api/v1/empresas/EMPRESA-0001.example", headers=OK)
    assert r.status_code == 200
    f = r.json()
    assert list(f["empresa"]) == columnas("empresas")
    assert list(f["senales"]) == columnas("senales")
    assert list(f["recomendacion"]) == columnas("recomendaciones")
    assert all(list(p) == columnas("puntuaciones") for p in f["puntuaciones"])


def test_potenciales_ordenados(c):
    r = c.get("/api/v1/potenciales", params={"limit": 200}, headers=OK).json()
    scores = [p["recomendacion"]["lead_score"] for p in r["datos"]]
    assert scores == sorted(scores, reverse=True)
    assert all(p["recomendacion"]["estado"] == "llamar" for p in r["datos"])


def test_mapa_calor(c):
    r = c.get("/api/v1/mapa-calor", params={"producto": "total_backup"}, headers=OK)
    assert r.status_code == 200 and r.json()["datos"]


@pytest.mark.parametrize("ruta,params", [
    ("/api/v1/empresas/http:..evil", {}),
    ("/api/v1/empresas/127.0.0.1", {}),
    ("/api/v1/empresas", {"provincia": "Atlantida"}),
    ("/api/v1/empresas", {"limit": 5000}),
    ("/api/v1/empresas", {"sector": "Z"}),
    ("/api/v1/potenciales", {"nota_min": 101}),
    ("/api/v1/potenciales", {"producto": "' OR 1=1 --"}),
    ("/api/v1/avisos", {"desde": "ayer"}),
])
def test_entrada_mala_400_generico(c, ruta, params):
    r = c.get(ruta, params=params, headers=OK)
    assert r.status_code == 400 and r.json() == {"error": "peticion_no_valida"}


def test_no_existe_404(c):
    r = c.get("/api/v1/empresas/no-existe.example", headers=OK)
    assert r.status_code == 404 and r.json() == {"error": "no_encontrado"}


def test_solo_get(c):
    r = c.post("/api/v1/empresas", headers=OK, json={})
    assert r.status_code == 405 and r.json() == {"error": "metodo_no_permitido"}


def test_limite_peticiones(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_POR_MINUTO", "3")
    c3 = TestClient(crear_app())
    codigos = [c3.get("/api/v1/avisos", headers=OK).status_code for _ in range(5)]
    assert codigos == [200, 200, 200, 429, 429]
    assert c3.get("/api/v1/avisos", headers=OK).json() == {"error": "demasiadas_peticiones"}


def test_rutas_de_negocio_solo_bajo_su_version(c):
    """Cada version cuelga de su prefijo (api/routers/v1 -> /api/v1); una v2 se anadiria como api/routers/v2 sin tocar v1."""
    assert c.get("/api/v1/empresas", params={"limit": 1}, headers=OK).status_code == 200
    for ruta in ("/empresas", "/v1/empresas", "/api/v2/empresas", "/api/empresas"):
        assert c.get(ruta, headers=OK).status_code == 404, ruta
