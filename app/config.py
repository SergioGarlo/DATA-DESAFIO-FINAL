"""Configuracion de la API. Todo lo sensible entra por variables de entorno; nada de claves en el repo."""
import json
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SCRIPTS = RAIZ / "scripts"                      # reglas_ciber.py, recon_dominios.py y parametros.json viven aqui
TABLA_ENTRENAMIENTO = RAIZ / "data/synthetic/modelo/empresas_modelo_central.csv"
DICCIONARIO = RAIZ / "docs/diccionario_empresas_modelo.csv"
UNIVERSO_DIR = RAIZ / "data/synthetic/universo"
RECOMENDACIONES = RAIZ / "data/fullstack/recomendaciones.json"

with open(SCRIPTS / "parametros.json", encoding="utf-8") as fh:
    PARAMS = json.load(fh)

ESCENARIO = os.getenv("ESCENARIO", "pesimista")          # tasas de oportunidad/ganar e importes: parametros.json
assert ESCENARIO in ("pesimista", "central", "optimista"), "ESCENARIO no valido"
ENTORNO = os.getenv("ENTORNO", "prod")                   # 'dev' permite arrancar sin API_KEY (solo en local)
API_KEY = os.getenv("API_KEY", "")
ORIGENES = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "http://localhost:3000,http://localhost:5173").split(",") if o.strip()]
LIMITE_POR_MINUTO = int(os.getenv("LIMITE_POR_MINUTO", "30"))
ESCANEO_REAL = os.getenv("ESCANEO_REAL", "1") == "1"      # 0 = solo dominios del universo de la demo (sin salir a internet)
