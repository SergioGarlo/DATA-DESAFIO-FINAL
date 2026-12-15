import os
import sys
from pathlib import Path

# Variables de entorno ANTES de importar la app (app/config.py las lee al importarse)
os.environ["API_KEY"] = "clave-solo-para-tests"
os.environ["ENTORNO"] = "prod"
os.environ["LIMITE_POR_MINUTO"] = "100000"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
