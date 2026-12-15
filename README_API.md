# API de puntuación (FastAPI)

Recibe un dominio y devuelve estado, notas por producto, NBA, plan recomendado, `prob_venta`, `lead_score` y segmento
(contrato v1.2). El modelo NO se guarda en disco: se reentrena al arrancar (unos segundos) con
`data/synthetic/modelo/empresas_modelo_central.csv`, así no hay `.pkl` en el repo.

## Arrancar en local
    pip install -r requirements.txt -r requirements-dev.txt
    ENTORNO=dev uvicorn app.main:app --reload        # sin API_KEY solo en desarrollo
    # documentación interactiva: http://127.0.0.1:8000/docs

## Endpoints
Versionada en la URL (base: `https://<host>/v1`). Si hay un cambio de modelo o de contrato se publica `/v2` con los mismos
endpoints y `/v1` sigue funcionando hasta que Full Stack migre.
- `GET /v1/health` (abierto; tambien `GET /health` sin version, para el balanceador)
- `POST /v1/puntuar` `{"dominio": "empresa-0001.example", "empresa": {...opcional...}}`
- `GET /v1/universo?segmento=alta&limit=50&offset=0`
Todos menos `/health` y `/v1/health` exigen la cabecera `X-API-Key`.

## Variables de entorno
| Variable | Por defecto | Para qué |
|---|---|---|
| `API_KEY` | (obligatoria en producción) | clave que debe enviar Full Stack |
| `ENTORNO` | `prod` | `dev` permite arrancar sin API_KEY |
| `ALLOWED_ORIGINS` | localhost:3000,5173 | dominios del front (CORS), separados por comas |
| `ESCENARIO` | `pesimista` | escenario de tasas de `parametros.json` |
| `LIMITE_POR_MINUTO` | 30 | peticiones por IP y minuto |
| `ESCANEO_REAL` | `1` | `0` = solo dominios del universo demo |

## Tests
    pytest -q tests

## Docker
    docker build -t hornet-api .
    docker run --rm -p 8000:8000 -e API_KEY=cambia-esto -e ALLOWED_ORIGINS=http://localhost:3000 hornet-api
