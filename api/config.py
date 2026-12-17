"""Configuracion de la API de Data. Todo lo sensible entra por variables de entorno; nada de secretos en el repo."""
import json
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ENTORNOS = ("production", "development")
ESCENARIOS = ("pesimista", "central", "optimista")


class Config:
    """Se lee al crear la app (no al importar el modulo), para que las pruebas puedan cambiar variables."""

    def __init__(self):
        self.token = os.environ.get("DATA_API_TOKEN", "")
        # Sin token largo no se arranca: es el "denegar por defecto" de la guia de Ciber.
        if len(self.token) < 32:
            raise RuntimeError("DATA_API_TOKEN falta o es demasiado corto (minimo 32 caracteres)")
        self.entorno = os.environ.get("APP_ENV", "production")
        if self.entorno not in ENTORNOS:
            raise RuntimeError("APP_ENV debe ser production o development")
        self.desarrollo = self.entorno == "development"
        self.carpeta_datos = Path(os.environ.get("DATA_DIR", str(RAIZ / "data" / "fullstack")))
        self.limite_por_minuto = int(os.environ.get("RATE_LIMIT_POR_MINUTO", "5000"))
        self.escenario = os.environ.get("ESCENARIO", "pesimista")
        if self.escenario not in ESCENARIOS:
            raise RuntimeError("ESCENARIO no valido")
        # Datos sinteticos y reglas que necesita el modelo (no se escribe ni se carga ningun .pkl/.joblib)
        self.scripts = RAIZ / "scripts"
        self.tabla_entrenamiento = RAIZ / "data" / "synthetic" / "modelo" / "empresas_modelo_central.csv"
        self.diccionario = RAIZ / "docs" / "diccionario_empresas_modelo.csv"
        with open(self.scripts / "parametros.json", encoding="utf-8") as fh:
            self.params = json.load(fh)
