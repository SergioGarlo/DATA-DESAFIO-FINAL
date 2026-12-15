# Hornet Leads · Data

Pipeline de Data del reto Hornetsecurity: de las señales DNS de una empresa a su posición en la lista de llamadas.

> «Gana la decisión con mejor esperanza matemática ajustada al riesgo.»

**Todos los datos del repo son sintéticos.** Las etapas del embudo (reunión → oportunidad → ganada) y sus tasas son **HIPÓTESIS** del equipo, no datos de Hornetsecurity. Cada supuesto y su fuente está en `scripts/parametros.json`.

## Qué es real y qué es simulado

| Pieza | En el MVP | En producción |
| --- | --- | --- |
| Universo de empresas | 904 sintéticas. La N es real: eInforma da 990 empresas de 250–300 empleados con web, menos 39 de Administración Pública (CNAE 84) y 47 de IT (CNAE 62/63) | API Marketing de eInforma |
| Señales técnicas (MX, SPF, DMARC, Microsoft 365) | Perfiles copiados de 300 empresas reales escaneadas el 10/12/2026 (unos 243 perfiles distintos) | `scripts/recon_dominios.py` sobre cada dominio |
| Notas por producto, estado, NBA y plan | Reglas acordadas con Ciber (`scripts/reglas_ciber.py`) | Las mismas |
| Resultado de las llamadas | Simulado en 3 escenarios (`scripts/generar_embudo.py`) | Lo registran los comerciales (`resultados_llamadas`) |
| Modelo de P(reunión) | Regresión logística, 5 folds agrupados por perfil técnico | El mismo, reentrenado con llamadas reales |

## Instalación

```bash
python -m venv .venv
source .venv/bin/activate        # en Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # solo si se usa la API de eInforma
```

## Orden de ejecución (desde la raíz del repo)

Los pasos 0 y 1 necesitan la muestra real en `data/private/muestra_real_v2.csv`, que **no está en el repo** (datos reales; se comparte por Drive). Sus resultados ya están en `data/synthetic/`, así que se puede empezar en el paso 2.

```bash
# 0. Sintéticos base (entrenamiento) y del universo
python3 -I scripts/generar_sinteticos_v2.py 3000 42      # -> data/synthetic/generado_n3000_s42  (= data/synthetic/base)
python3 -I scripts/generar_sinteticos_v2.py 1000 2026    # -> data/synthetic/generado_n1000_s2026
# 1. Universo de la demo: sin CNAE 62/63/84 y 904 al azar
python3 -I scripts/seleccionar_universo.py data/synthetic/generado_n1000_s2026 data/synthetic/universo

cd scripts
# 2. Embudo simulado (reglas de Ciber x tasas del escenario)
python3 -I generar_embudo.py ../data/synthetic/base ../salida/d_central central        # pesimista | central | optimista
python3 -I generar_embudo.py ../data/synthetic/universo ../salida/d_uni central 2026
# 3. Tabla del modelo (perfil_id, folds, nulos explícitos, exclusión de clientes del grupo)
python3 -I limpiar.py ../salida/d_central ../salida/m_central
python3 -I limpiar.py ../salida/d_uni ../salida/m_uni
# 4. Modelo de P(reunión), métricas y techo del generador
python3 -I entrenar_modelo.py ../salida/m_central/empresas_modelo.csv ../salida/m_central/diccionario_empresas_modelo.csv \
        ../salida/r_central ../salida/d_central/notas_ciber_y_probabilidades.csv
# 5. Puntuar el universo con los 5 modelos entrenados solo con la base
python3 -I puntuar_universo.py ../salida/m_central/empresas_modelo.csv ../salida/m_central/diccionario_empresas_modelo.csv \
        ../salida/d_central/notas_ciber_y_probabilidades.csv ../salida/m_uni/empresas_modelo.csv \
        ../salida/d_uni/notas_ciber_y_probabilidades.csv ../salida/u_final pesimista
# 6. Las 6 tablas JSON para Full Stack, comprobadas contra docs/estructura_datos.json (v1.2)
python3 -I exportar_fullstack.py ../data/synthetic/universo ../salida/u_final/universo_puntuado.csv ../data/fullstack
```

## Qué hay en cada sitio

| Ruta | Contenido |
| --- | --- |
| `scripts/reglas_ciber.py` | Única implementación de las reglas de Ciber (`acordadas-ciber-2026-12-11`): notas, motivos, estado y plan |
| `scripts/parametros.json` | Tasas, coeficientes, importes y cortes de segmento, cada uno con su fuente o HIPÓTESIS |
| `scripts/recon_dominios.py` | Escaneo real de un dominio: solo consultas pasivas y públicas, con validación anti-SSRF y pausas |
| `data/fuentes_publicas/` | Estadísticas del INE usadas para calibrar |
| `data/synthetic/` | Datos sintéticos: base (3.000), universo de la demo (904) y tablas del modelo por escenario |
| `data/fullstack/` | Las 6 tablas que recibe Full Stack (estructura v1.2) |
| `docs/estructura_datos.json` | Contrato de datos con Full Stack (v1.2) |
| `docs/diccionario_empresas_modelo.csv` | Cada variable de la tabla del modelo y su rol (feature, objetivo, NO_USAR…) |

## Resultados (universo no visto, escenario pesimista para ordenar)

| Métrica | Valor |
| --- | --- |
| ROC-AUC ordenando solo por la nota de Ciber | 0,620 |
| ROC-AUC del modelo | 0,624 |
| Techo del generador (probabilidad verdadera) | 0,66 |
| Reuniones en el 20 % superior de la lista | 28,6 % (con solo 70 reuniones: dato ruidoso) |

Con datos simulados, el modelo apenas mejora a las reglas de Ciber. Su valor es que está listo para aprender de las llamadas reales.

## Reglas del repo

- Nada de datos reales, claves ni `.env` (ver `.gitignore`). `variables_ocultas` mueve el embudo simulado pero **nunca** entra al modelo.
- Rama `feature/<tarea>` desde `develop` → PR a `develop` con 1 aprobación de Data → PR `develop → main` con 2 aprobaciones: Data y Ciber.
- Si cambian las reglas de Ciber, se edita solo `reglas_ciber.py` y se repite desde el paso 2.

## API de Data (`api/`)

API (FastAPI) que sirve al backend de Full Stack las 6 tablas del contrato v1.2 de `data/fullstack/` (5 `GET` de solo lectura) y puntúa con el modelo una empresa nueva a partir de sus señales (`POST /api/v1/predecir`, sin peticiones salientes; el modelo se entrena al arrancar con datos sintéticos, sin `.pkl`). Contrato de la API: [`docs/contrato_api_v1.md`](docs/contrato_api_v1.md).

Arrancar en local:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r api/requirements-dev.txt   # fastapi, uvicorn, pydantic, pandas, numpy, scikit-learn
cp .env.example .env          # rellena DATA_API_TOKEN (32 caracteres o más)
set -a && source .env && set +a
python -m pytest -q api/tests
uvicorn api.main:app --port 8000 --no-server-header
```

Con Docker: `docker build -f api/Dockerfile -t data-api .`

Seguridad (guía de Ciber): token de servicio obligatorio, validación con pydantic y listas blancas, errores genéricos, sin CORS, límite de peticiones, `/docs` cerrado en producción y contenedor sin root. Solo la llama el backend por la red interna de Docker.

Estructura: `api/routers/v1/` (endpoints de la v1, prefijo `/api/v1`), `api/servicios.py` (lógica compartida entre versiones), `api/esquemas.py` (contrato), `api/datos.py` (carga de tablas) y `api/prediccion.py` (reglas de Ciber + modelo). Para una versión nueva se crea `api/routers/v2/` con su prefijo `/api/v2`, se registra en `api/main.py` con una línea y `/api/v1` sigue igual.

