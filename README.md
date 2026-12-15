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

Opcional, para justificar la elección del modelo (no hace falta para la demo):

```bash
# Banco de pruebas: 45 modelos x 2 conjuntos de variables x 10 simulaciones del embudo
python3 -I 08_comparar_modelos.py ../data/synthetic/base ../data/synthetic/universo ../salida/comparacion 10 central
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
| `docs/diccionario_empresas_modelo.csv` | Cada variable de la tabla del modelo y su rol (feature, feature_amplia, objetivo, NO_USAR…) |
| `scripts/08_comparar_modelos.py` | Banco de pruebas: 45 modelos de ML sobre 10 simulaciones, con comparación pareada |
| `docs/comparacion_modelos/` | Resultado del banco de pruebas: ranking, comparación pareada y resumen |

## Resultados (universo no visto, escenario pesimista para ordenar)

| Métrica | Valor |
| --- | --- |
| ROC-AUC ordenando solo por la nota de Ciber | 0,620 |
| ROC-AUC del modelo (núcleo, v3) | 0,634 (antes 0,624) |
| Techo observable (fórmula del generador sin la variable oculta `canal_msp`) | 0,638 |
| Techo del generador (probabilidad verdadera, incluye `canal_msp`) | 0,66 |
| Reuniones en el 20 % superior de la lista | 28,6 % (con solo 70 reuniones: dato ruidoso) |

**Modelo núcleo (v3).** Logística con 3 variables (`nota_ciber_nba`, `facturacion`, `obligacion_normativa`), entrenada solo con las empresas que Ciber manda llamar (fuera de «llamar», P(reunión) = 0). Las otras 23 señales siguen en la tabla con rol `feature_amplia` para reentrenar el modelo amplio cuando haya llamadas reales.

Con una sola simulación el AUC es ruidoso (±0,02). Comparado en 10 simulaciones del embudo con semillas distintas:

| ROC-AUC (media de 10) | Modelo anterior (25 variables) | Modelo núcleo | Techo observable |
| --- | --- | --- | --- |
| Base, validación cruzada | 0,573 | 0,621 (mejora en 10/10) | 0,628 |
| Universo no visto | 0,601 | 0,645 (mejora en 9/10) | 0,649 |

El modelo queda a menos de 0,01 del techo observable: con estos datos no se puede ordenar mejor. Llegar al 0,66 solo sería posible si `canal_msp` fuera observable, y eso es una hipótesis nueva de datos (decisión del equipo con Ciber), no una mejora del modelo. Con datos simulados el núcleo gana casi por construcción (el generador usa esas variables); con llamadas reales hay que volver a comparar núcleo y modelo amplio.

### Por qué una logística y no un modelo más potente

`scripts/08_comparar_modelos.py` compara **45 modelos × 2 conjuntos de variables × 10 simulaciones** (930 evaluaciones) con el mismo protocolo: lineales (L1, L2, ElasticNet, Ridge, SGD), LDA, QDA, Naive Bayes, kNN, SVM (rbf, lineal, polinómico), árbol, Random Forest, Extra Trees, Gradient Boosting, HistGradientBoosting, AdaBoost, XGBoost, LightGBM, bagging, redes neuronales, Voting, Stacking, calibrados y balanceo de clases (`class_weight`, `scale_pos_weight`, SMOTE, over y under sampling). Resultados en `docs/comparacion_modelos/`.

| Resultado | Valor |
| --- | --- |
| Modelos mejores que la logística **con significación** (t > 2) | **ninguno** |
| Mejor diferencia encontrada | +0,0001 (gana en 6 de 10 simulaciones) |
| Hueco de la logística hasta el techo observable | 0,007 |
| Ruido entre simulaciones (desviación) | 0,021 |

Tres conclusiones: los 13 primeros del ranking son **todos lineales** (el generador suma efectos de forma lineal, así que no hay curvas que capturar); el **balanceo de clases no cambia el orden** de la lista (corrige el nivel de la probabilidad, no el ranking, que es lo que usa el lead_score); y el conjunto **amplio pierde ~0,035** frente al núcleo en todos los modelos, lo que respalda el rol `feature_amplia`.

CatBoost no se ha podido probar: no tiene versión para Python 3.15. XGBoost, LightGBM e `imbalanced-learn` no están en `requirements.txt`; si no se instalan, el script salta esas familias y lo anota en `resumen.json`.

## Reglas del repo

- Nada de datos reales, claves ni `.env` (ver `.gitignore`). `variables_ocultas` mueve el embudo simulado pero **nunca** entra al modelo.
- Rama `feature/<tarea>` desde `develop` → PR a `develop` con 1 aprobación de Data → PR `develop → main` con 2 aprobaciones: Data y Ciber.
- Si cambian las reglas de Ciber, se edita solo `reglas_ciber.py` y se repite desde el paso 2.
