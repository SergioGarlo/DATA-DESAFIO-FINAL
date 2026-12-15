FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Solo lo que la API necesita (el resto del repo queda fuera por .dockerignore)
COPY app ./app
COPY scripts/reglas_ciber.py scripts/recon_dominios.py scripts/parametros.json ./scripts/
COPY docs/diccionario_empresas_modelo.csv ./docs/
COPY data/synthetic/modelo/empresas_modelo_central.csv ./data/synthetic/modelo/
COPY data/synthetic/universo/empresas.csv data/synthetic/universo/senales.csv ./data/synthetic/universo/
COPY data/fullstack/recomendaciones.json ./data/fullstack/

# Usuario sin privilegios
RUN useradd --system --no-create-home --uid 10001 api
USER api

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=4)"
# API_KEY y ALLOWED_ORIGINS se pasan como variables de entorno en el servicio (nunca en la imagen)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
