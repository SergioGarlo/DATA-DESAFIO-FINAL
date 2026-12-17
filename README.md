# WaspGuard · Data

![Arquitectura de Hornet Leads](docs/img/horizontal_positivo.webp)

Este es el trabajo de la vertical de Data en el reto de Hornetsecurity (Desafío de Tripulaciones). Partimos de las señales DNS de una empresa para decidir en qué lugar de la lista de llamadas debe aparecer, y ofrecemos una API para que Full Stack pueda mostrar esos resultados.

> «Gana la decisión con mejor esperanza matemática ajustada al riesgo.»

**Todos los datos de este repositorio son sintéticos.** Hornetsecurity no nos ha facilitado datos de ventas, así que las etapas del embudo (reunión → oportunidad → ganada) y sus tasas son **HIPÓTESIS** nuestras. Preferimos decirlo con claridad: cada supuesto y su fuente están recogidos en `scripts/parametros.json`.

## Qué contiene

El proyecto tiene dos partes que se apoyan una en la otra:

1. **El pipeline (`scripts/`).** Genera el universo sintético, aplica las reglas acordadas con Ciber (nota por producto, estado, siguiente mejor acción y plan), simula el embudo, entrena el modelo de probabilidad de reunión, puntúa el universo y exporta las seis tablas del contrato.
2. **La API (`api/`).** Una aplicación FastAPI de solo lectura que entrega esas tablas a Full Stack y que además puntúa empresas nuevas (`POST /predecir`). Está desplegada en AWS (ECS, con la imagen en ECR).

```text
señales DNS ──► reglas de Ciber ──► embudo simulado ──► modelo P(reunión) ──► universo puntuado
                                                                                     │
                                                          data/fullstack/*.json ◄────┘
                                                                  │
                                                       API (api/) ──► backend de Full Stack
```

## Qué es real y qué es simulado

Conviene tener esto claro antes de leer cualquier cifra:

| Pieza | En el MVP | En producción |
| --- | --- | --- |
| Universo de empresas | 904 sintéticas. La N es real: eInforma da 990 empresas de 250–300 empleados con web, menos 39 de Administración Pública (CNAE 84) y 47 de IT (CNAE 62/63) | API Marketing de eInforma |
| Señales técnicas (MX, SPF, DMARC, Microsoft 365) | Perfiles copiados de 300 empresas reales escaneadas el 10/12/2026 (unos 243 perfiles distintos) | `scripts/recon_dominios.py` sobre cada dominio |
| Notas por producto, estado, NBA y plan | Reglas acordadas con Ciber (`scripts/reglas_ciber.py`, versión `acordadas-ciber-2026-12-11`) | Las mismas |
| Resultado de las llamadas | Simulado en 3 escenarios (pesimista, central, optimista) | Lo registran los comerciales (`resultados_llamadas`) |
| Modelo de P(reunión) | Regresión logística, 5 folds agrupados por perfil técnico | El mismo, reentrenado con llamadas reales |

## Estructura del repo

```text
.
├── api/                         API de Data (FastAPI)
│   ├── main.py                  App, cabeceras de seguridad, errores genéricos
│   ├── config.py                Configuración por variables de entorno
│   ├── seguridad.py             Token Bearer, límite de peticiones por IP
│   ├── datos.py                 Carga y valida las 6 tablas al arrancar
│   ├── esquemas.py              Modelos pydantic de las respuestas (contrato)
│   ├── servicios.py             Lógica compartida por todas las versiones
│   ├── modelo.py, features.py   Modelo de P(reunión), entrenado al arrancar
│   ├── prediccion.py            Puntuar una empresa nueva
│   ├── routers/v1/rutas.py      Endpoints de /api/v1
│   ├── tests/                   49 pruebas (pytest)
│   ├── Dockerfile               Imagen de la API
│   └── requirements*.txt        Dependencias de la API y de desarrollo
├── scripts/                     Pipeline de datos y modelo (se ejecutan en orden 00 → 07)
│   ├── 00_generar_sinteticos.py
│   ├── 01_seleccionar_universo.py
│   ├── 02_generar_embudo.py
│   ├── 03_limpiar.py
│   ├── 04_entrenar_modelo.py
│   ├── 05_importancia_variables.py
│   ├── 06_puntuar_universo.py
│   ├── 07_exportar_fullstack.py
│   ├── reglas_ciber.py          Única implementación de las reglas de Ciber
│   ├── parametros.json          Tasas, coeficientes, importes y cortes, cada uno con su fuente
│   └── recon_dominios.py        Escaneo real de un dominio (solo consultas pasivas y públicas)
├── data/
│   ├── fuentes_publicas/        Estadísticas del INE usadas para calibrar
│   ├── synthetic/               Sintéticos: base (3.000), universo de la demo (904) y tablas del modelo por escenario
│   └── fullstack/               Las 6 tablas que sirve la API (estructura v1.2)
├── docs/
│   ├── documentacion_tecnica_data.md          Documentación técnica de Data: arquitectura, pipeline, modelo, API, coste y ROI
│   ├── informe_uso_ia.md                      Informe de uso de la IA: qué hizo la IA, qué hicimos nosotros y qué corregimos
│   ├── informe_datos_reales_y_sinteticos.md   Qué datos son reales, cuáles sintéticos y cuáles son hipótesis
│   ├── roi_herramienta_leads.xlsx             Hoja del ROI: costes, supuestos y tres escenarios
│   ├── contrato_api_v1.md                     Contrato de la API (endpoints, errores, cifras de referencia)
│   ├── estructura_datos.json                  Contrato de datos con Full Stack (v1.2)
│   ├── diccionario_empresas_modelo.csv        Cada variable de la tabla del modelo y su rol (feature, objetivo, NO_USAR…)
│   └── img/                                   Imágenes del README y de los documentos
├── notebooks/01_eda.ipynb       Análisis exploratorio
├── .github/                     Pipeline de seguridad de Ciber, CODEOWNERS, plantilla de PR, Dependabot
├── .env.example                 Variables de entorno (sin valores)
└── requirements.txt             Dependencias del pipeline y de la API
```

`data/private/` (la muestra real) y `salida/` (resultados intermedios) están en `.gitignore`, de modo que nunca se suben.

## Instalación

```bash
python -m venv .venv
source .venv/bin/activate        # en Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # y rellena los valores (el .env nunca se sube)
```

## Pipeline de datos

Todos los comandos se ejecutan desde la **raíz del repositorio**. Los pasos 0 y 1 necesitan la muestra real en `data/private/muestra_real_v2.csv`. Al tratarse de datos reales, no está en el repo y se comparte por Drive. No hace falta tenerla para trabajar: sus resultados ya están en `data/synthetic/`, así que puedes empezar directamente en el paso 2.

```bash
# 0. Sintéticos base (entrenamiento) y del universo
python3 -I scripts/00_generar_sinteticos.py 3000 42      # -> data/synthetic/generado_n3000_s42  (= data/synthetic/base)
python3 -I scripts/00_generar_sinteticos.py 1000 2026    # -> data/synthetic/generado_n1000_s2026
# 1. Universo de la demo: sin CNAE 62/63/84 y 904 al azar
python3 -I scripts/01_seleccionar_universo.py data/synthetic/generado_n1000_s2026 data/synthetic/universo

# 2. Embudo simulado (reglas de Ciber x tasas del escenario: pesimista | central | optimista)
python3 -I scripts/02_generar_embudo.py data/synthetic/base salida/d_central central
python3 -I scripts/02_generar_embudo.py data/synthetic/universo salida/d_uni central 2026
# 3. Tabla del modelo (perfil_id, folds, nulos explícitos, exclusión de clientes del grupo)
python3 -I scripts/03_limpiar.py salida/d_central salida/m_central
python3 -I scripts/03_limpiar.py salida/d_uni salida/m_uni
# 4. Modelo de P(reunión), métricas y techo del generador
python3 -I scripts/04_entrenar_modelo.py salida/m_central/empresas_modelo.csv salida/m_central/diccionario_empresas_modelo.csv \
        salida/r_central salida/d_central/notas_ciber_y_probabilidades.csv
# 5. (opcional) Importancia de variables con validación por folds
python3 -I scripts/05_importancia_variables.py data/synthetic/modelo/empresas_modelo_central.csv docs/diccionario_empresas_modelo.csv docs/importancia
# 6. Puntuar el universo con los 5 modelos entrenados solo con la base
python3 -I scripts/06_puntuar_universo.py salida/m_central/empresas_modelo.csv salida/m_central/diccionario_empresas_modelo.csv \
        salida/d_central/notas_ciber_y_probabilidades.csv salida/m_uni/empresas_modelo.csv \
        salida/d_uni/notas_ciber_y_probabilidades.csv salida/u_final pesimista
# 7. Las 6 tablas JSON del contrato, comprobadas contra docs/estructura_datos.json (v1.2)
python3 -I scripts/07_exportar_fullstack.py data/synthetic/universo salida/u_final/universo_puntuado.csv data/fullstack
```

Hemos comprobado (16/12/2026) que los pasos 2 a 7 reproducen exactamente las tablas de `data/fullstack/`.

## API

La API está pensada para que la consuma únicamente el backend de Full Stack, identificándose con un token de servicio. El contrato completo está en [`docs/contrato_api_v1.md`](docs/contrato_api_v1.md).

| Método | Ruta | Qué devuelve |
| --- | --- | --- |
| GET | `/health` | `{"estado":"ok"}` (sin token) |
| GET | `/api/v1/empresas` | Empresas paginadas (`limit` máx. 200, `offset`) |
| GET | `/api/v1/empresas/{dominio}` | Ficha: empresa, señales, puntuaciones, recomendación y avisos |
| GET | `/api/v1/potenciales` | Empresas en estado `llamar`, ordenadas por `lead_score` |
| GET | `/api/v1/mapa-calor` | Empresas a llamar por provincia y sector, por producto |
| GET | `/api/v1/avisos` | Avisos para el comercial |
| POST | `/api/v1/predecir` | Puntúa una empresa nueva a partir de señales ya calculadas |

Las listas devuelven `{total, limit, offset, datos}`. `/empresas` y `/potenciales` añaden además el alias `empresas` con el mismo contenido que `datos`.

**Cómo cuidamos el contrato:** para no romper el trabajo de Full Stack, nunca renombramos ni quitamos una columna. Los cambios que solo añaden campos se hacen en v1; si algún día hay que cambiar algo de forma incompatible, irá a `/api/v2`.

### Seguridad

- Autenticación con `Authorization: Bearer <token>`, comparado en tiempo constante (token de al menos 32 caracteres).
- `/docs` solo existe con `APP_ENV=development`. Sin CORS. Cabeceras de seguridad y errores genéricos.
- Límite de peticiones por IP (`RATE_LIMIT_POR_MINUTO`, 120 por defecto).
- La API no hace ninguna petición saliente (ni DNS ni HTTP) y no guarda ningún `.pkl` ni `.joblib`: el modelo se entrena al arrancar con la tabla sintética.
- Las seis tablas se validan contra el contrato al arrancar. Si una fila no lo cumple, la API no arranca: preferimos no servir nada antes que servir datos incorrectos.

### Variables de entorno

| Variable | Para qué |
| --- | --- |
| `DATA_API_TOKEN` | Token de servicio (generarlo con `python -c "import secrets; print(secrets.token_hex(32))"`) |
| `APP_ENV` | `production` (por defecto) o `development` (solo en local: abre `/docs`) |
| `DATA_DIR` | Carpeta con las 6 tablas (por defecto `data/fullstack`) |
| `RATE_LIMIT_POR_MINUTO` | Peticiones por minuto y por IP antes de responder 429 |
| `ESCENARIO` | Tasas del embudo para `/predecir`: `pesimista` (por defecto), `central` u `optimista` |
| `EINFORMA_*` | Credenciales de eInforma; solo el proceso por lotes de Data |

### Ejecutar en local

```bash
export DATA_API_TOKEN=$(python -c "import secrets; print(secrets.token_hex(32))")
export APP_ENV=development
uvicorn api.main:app --reload --port 8000
```

```bash
curl http://localhost:8000/health
curl -H "Authorization: Bearer $DATA_API_TOKEN" "http://localhost:8000/api/v1/potenciales?limit=5"
```

### Pruebas

```bash
pip install -r api/requirements-dev.txt
pytest api/tests
```

### Docker y despliegue

```bash
docker build --platform linux/amd64 -f api/Dockerfile -t data-api:v1 .
docker run --rm -p 8000:8000 -e DATA_API_TOKEN=<token> data-api:v1
```

La imagen incluye solo lo imprescindible: el código de la API, las seis tablas sintéticas y lo que el modelo necesita para entrenarse. Se ejecuta con un usuario sin privilegios y no contiene datos reales. El despliegue se hace en AWS (ECR + ECS) y el token se pasa como variable de entorno del servicio; nunca se escribe en el repositorio.

## Resultados (universo no visto, escenario pesimista para ordenar)

| Métrica | Valor |
| --- | --- |
| ROC-AUC ordenando solo por la nota de Ciber | 0,620 |
| ROC-AUC del modelo | 0,624 |
| Techo del generador (probabilidad verdadera) | 0,66 |
| Reuniones en el 20 % superior de la lista | 28,6 % (con solo 70 reuniones: dato ruidoso) |

Con datos simulados, el modelo apenas mejora a las reglas de Ciber, y es honesto reconocerlo: no podemos esperar más de lo que el generador permite (techo de 0,66). Su valor está en que queda preparado para aprender de las llamadas reales cuando existan.

## Cifras de referencia (datos del 14/12/2026)

904 empresas · 742 potenciales (`llamar`) · 149 en segmento alta · 111 avisos · mapa de calor con 265 celdas que suman 742.

## Cómo trabajamos

- **Ramas:** cada cambio parte de una rama `feature/*`, pasa por una PR a `develop` y, después, por otra a `main`. Cada PR necesita la aprobación de Ciber (según CODEOWNERS) y la de alguien de Data.
- **Seguridad automática:** el pipeline `security` (`.github/workflows/security.yml`) ejecuta gitleaks, semgrep, dependencias y trivy en cada PR.
- **Lo que nunca se sube:** `.env`, claves, volcados, modelos serializados ni datos reales (`data/private/`).
- **Si se cuela un secreto en un commit:** hay que rotarlo de inmediato. Borrarlo del historial no es suficiente.

## Equipo

Vertical **Data** del Desafío de Tripulaciones (reto Hornetsecurity), trabajando junto a Full Stack y Ciberseguridad.
