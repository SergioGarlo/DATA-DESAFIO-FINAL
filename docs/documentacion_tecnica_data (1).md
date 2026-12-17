# Documentacion tecnica de Data - Hornet Leads

## Qué hemos construido

En el reto de Hornetsecurity nos tocaba a Data resolver un problema muy concreto: un comercial tiene cientos de empresas a las que podría llamar y no sabe por cuál empezar. Nuestro trabajo ha sido convertir las señales técnicas públicas de una empresa (su correo, su SPF, su DMARC, si usa Microsoft 365) en una lista ordenada de llamadas, con el producto que conviene ofrecerle y el motivo.

Lo hemos dividido en dos piezas que se apoyan una en otra. La primera es un **pipeline** de scripts que genera los datos, aplica las reglas que acordamos con Ciberseguridad, entrena un modelo de probabilidad de reunión y puntúa el universo. La segunda es una **API** que sirve esos resultados al backend de Full Stack y puntúa empresas nuevas.

El recorrido completo es éste:

```text
señales DNS → reglas de Ciber → embudo simulado → modelo de P(reunión)
   → prob_venta y lead_score → 6 tablas JSON → API → backend de Full Stack
```

Para cada empresa del universo la herramienta devuelve cuatro cosas: una nota por producto, un estado (llamar, nutrir, excluir o sin datos), la siguiente mejor acción con el plan recomendado, y la probabilidad de venta con su puesto en la lista. Con los datos actuales son **904 empresas, de las que 742 son llamables y 149 caen en el segmento de alta prioridad**.

Una cosa que queremos dejar clara desde el principio: todos los datos del repositorio son sintéticos, y las etapas del embudo (reunión, oportunidad y venta) son hipótesis nuestras, no datos de Hornetsecurity. Lo explicamos con detalle en la siguiente sección.

## Los datos: qué es real y qué es sintético

Hornetsecurity no nos dio datos propios, así que construimos el proyecto con tres tipos de material. Lo contamos aquí en corto; el detalle está en nuestro informe de datos reales y sintéticos.

**Lo que es real.** El tamaño del mercado: 990 empresas de 250 a 300 empleados con web según eInforma, de las que quitamos 39 de Administración Pública y 47 de IT, y de ahí salen las 904. La estructura por provincia, sector y facturación, que calibramos con estadísticas del INE. Y las señales técnicas, que sacamos escaneando 300 empresas reales el 10 de diciembre con consultas pasivas y públicas.

**Lo que es sintético.** Las propias empresas (los 904 registros del universo y los 3.000 de entrenamiento), que generamos con semillas fijas para que cualquiera pueda reproducirlas. Sus señales son perfiles copiados de la muestra real. Y, sobre todo, lo que ocurre en las llamadas: quién da una reunión, abre una oportunidad o compra lo simulamos nosotros.

**Lo que es una hipótesis.** Las tasas del embudo y los pesos de las reglas. Están recogidos en `parametros.json`, cada uno con su fuente. Por eso trabajamos siempre con tres escenarios (pesimista, central y optimista) y no con una sola cifra.

La muestra real de las 300 empresas no está en el repositorio. Está en `data/private/`, que git ignora, y solo la compartimos dentro del equipo.

## El pipeline y el modelo

### Los pasos

El pipeline son ocho scripts numerados en `scripts/`, que se ejecutan en orden desde la raíz del repositorio.

| Paso | Script | Qué hace |
| --- | --- | --- |
| 0 | `00_generar_sinteticos.py` | Genera las empresas sintéticas con el reparto del INE |
| 1 | `01_seleccionar_universo.py` | Quita los CNAE excluidos y se queda con 904 empresas |
| 2 | `02_generar_embudo.py` | Aplica las reglas de Ciber y simula el embudo según el escenario |
| 3 | `03_limpiar.py` | Construye la tabla del modelo, con folds por perfil técnico |
| 4 | `04_entrenar_modelo.py` | Entrena y valida el modelo de probabilidad de reunión |
| 5 | `05_importancia_variables.py` | Mide la importancia de las variables con validación por folds |
| 6 | `06_puntuar_universo.py` | Puntúa el universo con cinco modelos entrenados solo con la base |
| 7 | `07_exportar_fullstack.py` | Genera las seis tablas JSON y las comprueba contra el contrato |

Las reglas de producto (nota, estado y plan) viven en un único fichero, `reglas_ciber.py`, para que si Ciber las cambia solo haya que tocar un sitio. Hemos comprobado que los pasos 2 a 7 reproducen exactamente las tablas que entregamos.

### El modelo

Estimamos la **probabilidad de conseguir una reunión** con una regresión logística. La elegimos a propósito: con poca señal un modelo complejo no aporta, y la logística se puede explicar. La comparamos con un boosting y con un boosting calibrado, y salió mejor (ROC-AUC de 0,610 frente a 0,594 y 0,564 en validación).

Tomamos tres decisiones que importan: no remuestrear (el remuestreo distorsiona unas probabilidades que luego multiplicamos), validar con folds agrupados por perfil técnico para que un perfil nunca esté a la vez en entrenamiento y en test, y entrenar solo con las empresas en estado "llamar". Los cinco modelos (uno por fold) puntúan el universo, y usamos `p_ajustada = media − desviación`, un criterio conservador que penaliza a las empresas en las que los modelos discrepan.

De ahí al resultado final: `prob_venta = P(reunión) × P(oportunidad) × P(ganar)`, la esperanza es `prob_venta × importe`, el `lead_score` es el percentil de esa esperanza y el segmento es alta, media o baja (20, 30 y 50% de la lista).

### Qué resultados da

Sobre un universo que el modelo no había visto:

| Métrica | Valor |
| --- | --- |
| ROC-AUC solo con la nota de Ciber | 0,620 |
| ROC-AUC del modelo | 0,624 |
| Techo del generador (probabilidad verdadera) | 0,66 |
| Reuniones en el 20% superior de la lista | 28,6% |

Es un resultado modesto, y lo decimos tal cual: con datos simulados, el modelo apenas mejora a las reglas de Ciber, y ningún modelo puede pasar del techo que marca el propio simulador. El 28,6% se basa en solo 70 reuniones, así que es orientativo. Lo que sí conseguimos es un sistema listo para aprender en cuanto haya llamadas reales.

Además, comprobamos que el modelo encuentra patrones reales y no se los inventa, de tres formas. Primera, en 256 empresas reales los clientes actuales del grupo tienen un perfil técnico reconocible (AUC 0,72, p < 0,005). Segunda, un control: sin patrón en los datos el modelo no encuentra ninguno (AUC 0,50), y cuando lo hay lo recupera casi entero. Tercera, en las 742 empresas que no vio al entrenar el AUC es 0,62, frente a 0,50 del azar. El AUC mide la capacidad de separar dos grupos: 0,50 es azar y 1 es perfecto. Los resultados de las llamadas siguen siendo simulados, porque solo los tiene Hornetsecurity.

## La API y su despliegue

La API es lo que conecta nuestro trabajo con el de Full Stack. Está hecha con FastAPI, vive en la carpeta `api/` y su contrato está escrito en `docs/contrato_api_v1.md`. Es de solo lectura y la llama únicamente el backend de Full Stack.

| Método | Ruta | Qué devuelve |
| --- | --- | --- |
| GET | `/health` | Estado del servicio (sin token) |
| GET | `/api/v1/empresas` | Empresas paginadas (`limit` máximo 200 y `offset`) |
| GET | `/api/v1/empresas/{dominio}` | Ficha con señales, puntuaciones, recomendación y avisos |
| GET | `/api/v1/potenciales` | Empresas en estado "llamar", ordenadas por `lead_score` |
| GET | `/api/v1/mapa-calor` | Empresas a llamar por provincia y sector, por producto |
| GET | `/api/v1/avisos` | Avisos para el comercial |
| POST | `/api/v1/predecir` | Puntúa una empresa nueva a partir de señales ya calculadas |

Las listas devuelven `total`, `limit`, `offset` y `datos`. Cuando Full Stack nos dijo que su código esperaba una clave `empresas`, decidimos adaptarnos nosotros y no pedirles que cambiaran el suyo: añadimos `empresas` al final de las respuestas de `/empresas` y `/potenciales`, con el mismo contenido que `datos`. Fue un cambio que solo añade, así que se quedó en la v1 sin romper nada.

Nuestra regla del contrato es sencilla: nunca renombramos ni quitamos una columna, y lo que añadimos va al final. Si algún día hubiera un cambio incompatible, iría a `/api/v2`.

### Pruebas

La API tiene 49 pruebas automáticas con `pytest`, que cubren los endpoints, la seguridad y la predicción.

### Despliegue

La API corre en un contenedor Docker, construido desde la raíz del repositorio con `api/Dockerfile`, y está desplegada en AWS: la imagen en ECR y el servicio en ECS (modo Express, sobre Fargate y un balanceador de carga) en la región de Estocolmo. Una sola tarea de 1 vCPU y 2 GB. El primer despliegue lo hizo Nico y el segundo, con el alias `empresas`, lo hicimos nosotros manteniendo la misma URL y el mismo token para no molestar a Full Stack.

La imagen lleva solo lo imprescindible: el código de la API, las seis tablas sintéticas y lo que el modelo necesita para entrenarse al arrancar. No guardamos el modelo en un `.pkl` ni un `.joblib` porque el pipeline de Ciber los bloquea; la API lo entrena en unos segundos al iniciarse.

## Seguridad

Diseñamos la API siguiendo la guía de desarrollo seguro de Ciberseguridad, y pensando en que si algo no hace falta, mejor que no exista.

- **Acceso:** token de servicio en la cabecera `Authorization: Bearer`, de al menos 32 caracteres y comparado en tiempo constante.
- **Exposición mínima:** sin CORS, `/docs` cerrado salvo en desarrollo, cabeceras de seguridad y errores genéricos, con el detalle solo en el log.
- **Límites:** peticiones por minuto y por IP (120 por defecto y 600 en AWS) y un cuerpo máximo de 20 KB.
- **Datos:** las seis tablas se validan contra el contrato al arrancar y, si una fila no lo cumple, la API no arranca. Todos los datos son sintéticos y no hay datos personales.
- **Sin salidas:** la API no hace ninguna petición a internet por su cuenta. El escaneo de dominios nuevos queda fuera de ella.
- **Contenedor:** corre con un usuario sin privilegios y no incluye datos reales, claves ni modelos serializados.
- **Secretos:** el token es una variable de entorno del servicio y nunca se escribe en el repositorio.

En el repositorio hay un pipeline de seguridad de Ciber que ejecuta gitleaks, semgrep, auditoría de dependencias y trivy en cada PR, con las acciones fijadas por SHA, y cada cambio necesita la aprobación de Ciber y la de alguien de Data. Antes de entregar, hemos pasado en local la auditoría de dependencias y el análisis estático de Python.

Hay mejoras que sabemos que faltan: mover el token a un gestor de secretos, usar un usuario de AWS con permisos mínimos en vez de la cuenta raíz, y un limitador de peticiones que funcione con varias réplicas.

## Coste y ROI

Queremos que el ROI se pueda defender. Compara llamar sin criterio con llamar con WaspGuard, con las mismas 130 horas de trabajo del equipo comercial. La hoja del ROI trabaja con tres escenarios, según cuánto mejora la tasa de reunión: pesimista (1,2×, una hipótesis), central (1,43×) y optimista (1,86×). Los dos últimos salen de la curva de ganancia del MVP, con datos sintéticos: el central, del primer 20 % de la lista, y el optimista, del primer 10 %. Las diapositivas de resultado e inversión muestran el escenario optimista, y aquí damos los tres para que se vea el rango completo. Los ingresos salen de una simulación con tasas del embudo que son hipótesis nuestras, y los costes son una estimación.

### Cuánto cuesta

| Concepto | Importe | Cómo sale |
| --- | --- | --- |
| Puesta en marcha (una sola vez) | 27.206 € | 3 meses de data engineer, 3 de desarrollador full stack y medio mes de revisión de ciberseguridad, a 38.341 € brutos al año × 1,31 de Seguridad Social (Indeed España; hipótesis) |
| Mantenimiento | 10.045 € al año | Un día a la semana de un data engineer (20 %; hipótesis) |
| Datos de eInforma | 6.612 € al año | 23.700 empresas × 0,279 € por empresa (presupuesto recibido con descuentos) |
| Suscripción a la API de Marketing | 576 € al año | Desde 48 € al mes |
| Servidor, base de datos y copias | 300 € al año | Hipótesis: un servidor pequeño más copias |
| **Operación total** | **17.534 € al año** | Suma de las cuatro líneas anteriores |

A tres años el coste total es de 79.807 €, y a cinco, de 114.874 €. La hoja supone 300 € al año de servidor. Con la tarifa real de AWS en Estocolmo (una tarea de 1 vCPU y 2 GB en Fargate, balanceador, tres IPv4 y logs) el despliegue actual cuesta unos 69 € al mes, 831 € al año; la diferencia es pequeña frente al total.

Por unidad, con los objetivos de Hornetsecurity (200 reuniones y 12 ventas al año), cada reunión cuesta 88 € de herramienta y cada venta, 1.461 €; contando la puesta en marcha repartida en tres años, 133 € y 2.217 €. Los 47 € por reunión y 786 € por venta de la diapositiva corresponden al escenario optimista (372 reuniones y 22 ventas al año).

### Qué puede producir

Comparamos las mismas 130 horas llamando al azar y con WaspGuard, a unos 25 € por hora de agente (un SDR en España, 32.496 € brutos × 1,31 ÷ unas 1.700 horas). Las 2,6 horas por reunión al azar salen de una cuenta de 24 empresas: 65 llamadas (59 sin respuesta de 1,5 minutos y 6 conversaciones de 7,5 minutos) más 24 fichas de 1 minuto, con tasas de Belkins (contesta el 9,9 % de las llamadas) y Abstrakt (el 17 % de las conversaciones acaba en reunión). Cada venta vale 7.337 € al año: 101 usuarios × 6,73 € al mes × 12, menos un 10 % de descuento.

|  | Llamar al azar | Pesimista (1,2×) | Central (1,43×) | Optimista (1,86×, diapositivas) |
| --- | --- | --- | --- | --- |
| Horas por reunión | 2,6 | 2,2 | 1,8 | 1,4 |
| Horas para 50 reuniones | 130 | 108 | 91 | 70 |
| Coste del agente para 50 reuniones | 3.250 € | 2.708 € | 2.273 € | 1.747 € |
| Reuniones cada 3 meses (130 horas) | 50 | 60 | 71,5 | 93 |
| Ventas al año | 12 | 14,4 | 17,2 | 22,3 |
| Ingreso anual de esos clientes | 88.042 € | 105.650 € | 125.900 € | 163.758 € |
| Ingreso extra frente al azar | — | +17.608 € | +37.858 € | +75.716 € |
| Beneficio extra, tras pagar la herramienta (17.534 €) | — | −4.327 € | +10.860 € | +39.253 € |
| Meses para recuperar los 27.206 € | — | no se recupera | 30 | 8,3 |
| ROI a 3 años | — | −50 % | +7 % | +113 % |
| ROI a 5 años | — | −43 % | +24 % | +147 % |

El beneficio extra es el ingreso extra por el 75 % de margen bruto (hipótesis, no conocemos el margen de Hornetsecurity) menos el coste anual. El ROI usa el mismo método que la diapositiva y es prudente: no suma los clientes que siguen pagando años después. Si se suman, con un abandono anual del 9 %, el ROI a cinco años del escenario central sube al 94 %.

### Cómo lo leemos

La herramienta se paga en el escenario optimista, que es el de las diapositivas: con las mismas horas pasa de unas 50 a unas 93 reuniones cada tres meses, deja unos 75.700 € más de ingreso al año y recupera la inversión en unos 8 meses. En el central, el que consideramos más cercano a los datos sintéticos, pasa de 50 a 71 reuniones, deja unos 10.900 € de beneficio extra al año y tarda unos 30 meses en recuperar la inversión. En el pesimista no se recupera. La mejora mínima para recuperar la inversión a tres años es de 1,39×, así que el central (1,43×) está justo por encima y el resultado es sensible a ella.

Recordamos que los ingresos dependen de las tasas del embudo, que son hipótesis, y que los resultados de las llamadas son simulados. No es una previsión de ventas. En cuanto Hornetsecurity nos dé tasas reales, o conectemos su CRM, el ROI se recalcula y el modelo aprende de sus patrones reales.

## Limitaciones y qué haríamos con datos reales

Queremos ser honestos con lo que este trabajo todavía no es.

- **Los resultados de las llamadas están simulados.** El modelo aprende de etiquetas que hemos generado nosotros, así que la importancia que da a cada variable refleja lo que pusimos en el simulador y no un hallazgo del mercado.
- **El modelo apenas mejora a las reglas de Ciber** (0,624 frente a 0,620), con un techo de 0,66 que marca el simulador. Con solo 70 reuniones en el universo no visto, las diferencias pequeñas son ruido.
- **El orden de la lista depende de un importe supuesto**, porque la esperanza multiplica por una cifra que no hemos medido. Se puede ordenar también solo por la probabilidad de reunión para ver cuánto cambia.
- **El plan 4 sale recomendado en la gran mayoría de las empresas** (401 de las 438 con plan), porque la regla acordada con Ciber encaja con casi todas las pymes en Microsoft 365. Habría que revisarla con Hornetsecurity.
- **Faltan cosas de producción:** reentrenamiento programado, monitorización de deriva y calibración, y logs de uso y auditoría. Hoy los logs solo recogen errores no previstos.
- **Fallos conocidos en el código.** `clasificar_mx` comprueba `endswith("google.com")` sin un punto delante, así que un dominio como `evilgoogle.com` coincidiría. Y el limitador de peticiones está en memoria y por proceso, así que no sirve con varias réplicas.

Con datos reales lo haríamos en este orden: cargar las empresas desde la API de Marketing de eInforma, escanear cada dominio con `recon_dominios.py`, pedir a los comerciales que registren cada llamada en `resultados_llamadas`, pedir a Hornetsecurity las tasas reales del embudo para sustituir nuestras hipótesis, y reentrenar y recalibrar el modelo midiendo su mejora frente al criterio actual de los comerciales.

## Cómo reproducirlo y dónde está el backup

Todo el código está en el repositorio de GitHub del equipo, en la rama `develop`, y de ahí pasa a `main` con la revisión de Ciber. Ese repositorio es el backup del código. \[Antes de entregar: confirmad que `main` y `develop` estén al día y adjuntad también un zip.\]

Para reproducir el trabajo:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env     # y rellenar DATA_API_TOKEN
```

Los pasos 2 a 7 del pipeline se lanzan desde la raíz con `python3 -I scripts/NN_nombre.py`, en el orden de la tabla de la sección del pipeline; los comandos exactos con sus argumentos están en el `README.md`. Los pasos 0 y 1 necesitan la muestra real, que no está en el repositorio, pero sus resultados ya están en `data/synthetic/`.

Para levantar la API en local y probarla:

```bash
export DATA_API_TOKEN=$(python -c "import secrets; print(secrets.token_hex(32))")
export APP_ENV=development
uvicorn api.main:app --reload --port 8000
pytest api/tests
```

Y para construir la imagen: `docker build --platform linux/amd64 -f api/Dockerfile -t data-api:v1 .`

Las cifras de referencia con los datos actuales son: 904 empresas, 742 potenciales, 149 en segmento alta, 111 avisos, y un mapa de calor de 265 celdas que suman 742.
