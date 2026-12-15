# Imagen de la API de Data. Se construye desde la raíz del repo:
#   docker build -f api/Dockerfile -t data-api .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 APP_ENV=production

WORKDIR /app
COPY api/requirements.txt api/requirements.txt
RUN pip install --no-cache-dir -r api/requirements.txt

# Solo lo necesario: el código de la API, las 6 tablas (sintéticas) y lo que el modelo usa para entrenarse al arrancar
# (reglas de Ciber, parámetros y la tabla sintética de entrenamiento). No hay ningún .pkl/.joblib ni datos reales.
COPY api/ api/
COPY data/fullstack/ data/fullstack/
COPY scripts/reglas_ciber.py scripts/parametros.json scripts/
COPY data/synthetic/modelo/empresas_modelo_central.csv data/synthetic/modelo/
COPY docs/diccionario_empresas_modelo.csv docs/

# Usuario sin privilegios (nunca root)
RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=30s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
