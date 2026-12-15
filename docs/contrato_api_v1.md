# API de Data · contrato v1

**Versión:** 1.0 · **Fecha:** 15/12/2026 · **Datos:** contrato de tablas v1.2 (`docs/estructura_datos.json`)

API que sirve al backend de Full Stack las 6 tablas que calcula Data (5 `GET` de solo lectura) y, además, puntúa con el modelo una empresa nueva a partir de sus señales (1 `POST`, `/predecir`). La llama **solo el backend**, por la red interna de Docker, en `http://data-api:8000`. Ni el navegador ni la app del comercial la llaman nunca.

## Reglas

1. **Las filas son las del contrato de tablas v1.2.** Cada objeto `empresa`, `senales`, `puntuacion`, `recomendacion` o `aviso` que devuelve la API tiene exactamente las columnas del contrato, con los mismos nombres y en el mismo orden. Los formatos también: fechas `AAAA-MM-DD`, vacíos `null`, listas como arrays.
2. **Lo que añade la API va fuera de las filas**, en un envoltorio: la paginación (`total`, `limit`, `offset`, `datos`), `nota_producto` en potenciales y las cifras del mapa de calor.
3. **Cambios futuros:** se pueden añadir endpoints, parámetros opcionales y campos al final de un envoltorio. Nunca se renombra ni se quita nada. Si alguna vez hubiera que romper algo, se publica `/api/v2` y `/api/v1` sigue igual.

4. **Alias `empresas`.** `GET /api/v1/empresas` y `GET /api/v1/potenciales` devuelven, al final del envoltorio, el campo `empresas` con **el mismo contenido que `datos`** (así encaja con el formato `{ empresas: [...] }` que usa Full Stack). Es un campo añadido al final, permitido por la regla 3; `datos` sigue igual. Las demás rutas no lo llevan.

## Autenticación

Todas las rutas de `/api/v1` piden la cabecera:

```
Authorization: Bearer <DATA_API_TOKEN>
```

El token lo genera Full Stack (mínimo 32 caracteres, por ejemplo `secrets.token_hex(32)`) y lo pasa al contenedor `data-api` por la variable de entorno `DATA_API_TOKEN`. Sin token, o con uno distinto, la respuesta es 401.

## Endpoints

Los 5 primeros son `GET`; `/predecir` es el único `POST`. En cualquier otra ruta, un método distinto da 405.

### `GET /api/v1/potenciales`

Lista de llamadas del comercial: empresas con `estado = llamar`, ordenadas por `lead_score` de mayor a menor (empate: por dominio).

| Parámetro | Tipo | Valores | Por defecto |
| --- | --- | --- | --- |
| `producto` | texto | Un código de producto que exista en `puntuaciones` (`total_protection`, `total_backup`, `dmarc_manager`, `security_awareness`, `permission_manager`, `vm_backup`) | — |
| `provincia` | texto | Una provincia que exista en `empresas` (nombre del INE, por ejemplo `Madrid` o `Alicante/Alacant`) | — |
| `sector` | texto | `B`, `C`, `D`, `E`, `G45`, `G46`, `G47`, `H`, `I`, `J`, `L`, `M`, `N`, `P`, `Q`, `R`, `S` | — |
| `segmento` | texto | `alta`, `media`, `baja` | — |
| `nota_min` | entero | 0 a 100 | 50 |
| `limit` | entero | 1 a 200 | 50 |
| `offset` | entero | 0 a 10000 | 0 |

`nota_min` se aplica a la nota de `producto` si se indica; si no, a la nota del producto `nba` de cada empresa.

Respuesta:

```json
{
  "total": 742,
  "limit": 1,
  "offset": 0,
  "datos": [
    {
      "empresa": {"dominio": "empresa-0100.example", "razon_social": null, "provincia": "Madrid", "sector": "C", "cnae": "1082", "forma_juridica": "Sociedad limitada unipersonal", "empleados": 285, "facturacion_eur": 142734000, "fuente_facturacion": "einforma", "crecimiento_ventas": 3.11, "resultado_eur": 6574000, "origen": "sintetico", "actualizado_en": "2026-12-14"},
      "recomendacion": {"dominio": "empresa-0100.example", "calculado_en": "2026-12-14", "escaneado_en": "2026-12-14", "estado": "llamar", "nba": "total_backup", "siguientes_productos": ["total_protection", "dmarc_manager", "security_awareness"], "plan_recomendado": "plan_4_compliance_awareness", "prob_venta": 0.01063, "lead_score": 100, "segmento": "alta", "version_modelo": "logistica-5folds-params-2026-12-14-sintetico", "escenario": "pesimista"},
      "nota_producto": 100
    }
  ]
}
```

### `GET /api/v1/empresas/{dominio}`

Ficha de una empresa. El dominio se pasa a minúsculas y se valida con la expresión regular de la guía de Ciber; un dominio con forma incorrecta (una IP, una URL, una ruta) da 400 y uno que no está en los datos da 404.

Respuesta: `empresa` (fila de `empresas`), `senales` (último escaneo), `puntuaciones` (una fila por producto del último cálculo, de mayor a menor nota, con sus `motivos`), `recomendacion` (última) y `avisos` (del más nuevo al más antiguo).

```json
{
  "empresa": {"dominio": "empresa-0100.example", "...": "..."},
  "senales": {"dominio": "empresa-0100.example", "escaneado_en": "2026-12-14", "proveedor_correo": "m365", "pasarela": null, "...": "..."},
  "puntuaciones": [
    {"dominio": "empresa-0100.example", "calculado_en": "2026-12-14", "escaneado_en": "2026-12-14", "producto": "total_backup", "nota": 100, "motivos": ["+40 correo en Microsoft 365", "+20 usa Teams", "+20 usa Intune", "+20 autodiscover en Microsoft 365"], "version_reglas": "acordadas-ciber-2026-12-11"}
  ],
  "recomendacion": {"dominio": "empresa-0100.example", "estado": "llamar", "nba": "total_backup", "...": "..."},
  "avisos": []
}
```

(En la respuesta real cada objeto lleva todas sus columnas; aquí se recortan con `"..."`.)

### `GET /api/v1/mapa-calor`

Una celda por combinación de provincia y sector con al menos una empresa a la que llamar.

| Parámetro | Tipo | Valores | Por defecto |
| --- | --- | --- | --- |
| `producto` | texto | Como en potenciales | — |

Sin `producto`, cuenta las empresas `llamar` (su `nba` siempre tiene 50 o más). Con `producto`, cuenta las empresas `llamar` cuya nota en ese producto es 50 o más.

```json
{
  "producto": null,
  "datos": [
    {"provincia": "Albacete", "sector": "C", "empresas_llamar": 1, "segmento_alta": 0, "nota_media": 80.0}
  ]
}
```

- `empresas_llamar`: número de empresas de la celda.
- `segmento_alta`: cuántas de ellas están en el segmento `alta`.
- `nota_media`: media de la nota (del producto pedido o de su `nba`), con un decimal.

### `GET /api/v1/avisos`

| Parámetro | Tipo | Valores | Por defecto |
| --- | --- | --- | --- |
| `desde` | fecha | `AAAA-MM-DD`; devuelve avisos con `fecha` igual o posterior | — |
| `tipo` | texto | Un tipo que exista en los datos (hoy `cliente_grupo` y `competidor_detectado`) | — |
| `limit` | entero | 1 a 200 | 50 |
| `offset` | entero | 0 a 10000 | 0 |

Respuesta: `{"total", "limit", "offset", "datos": [filas de avisos]}`, del más nuevo al más antiguo.

### `GET /api/v1/empresas`

| Parámetro | Tipo | Valores | Por defecto |
| --- | --- | --- | --- |
| `provincia` | texto | Como en potenciales | — |
| `sector` | texto | Como en potenciales | — |
| `estado` | texto | `sin_datos`, `excluir_grupo`, `llamar`, `nutrir` | — |
| `limit` | entero | 1 a 200 | 50 |
| `offset` | entero | 0 a 10000 | 0 |

Respuesta: `{"total", "limit", "offset", "datos": [filas de empresas]}`, ordenadas por dominio.

### `POST /api/v1/predecir`

Puntúa con las reglas de Ciber y el modelo **una empresa que no está en el universo**, a partir de sus señales ya calculadas. **No escanea nada ni hace ninguna petición saliente**: las señales las aporta quien llama (hoy Full Stack; en la segunda fase, `recon-api` de Ciber). No guarda nada.

Cuerpo (JSON, máximo 20 KB). Los valores son los del contrato de `senales`; lo que falte se estima y se avisa en `campos_estimados`:

```json
{
  "dominio": "ejemplo.com",
  "senales": {"proveedor_correo": "m365", "dmarc_politica": "none", "pasarela": null, "spf_estricto": false,
              "spf_n_servicios": 3, "dmarc_pct": 100, "m365_verificado": true, "tenant_tipo": "managed",
              "autodiscover": "m365", "intune": false, "teams": true, "adfs": false},
  "empresa": {"sector": "Q", "cnae": "6419", "provincia": "Madrid", "forma_juridica": "Sociedad limitada",
              "facturacion_eur": 5000000, "crecimiento_ventas": 4.5, "resultado_eur": 200000}
}
```

- `senales.proveedor_correo` y `senales.dmarc_politica` son obligatorios; el resto, opcional (booleanos a `false` por defecto).
- `empresa` y `dominio` son opcionales. `provincia` y `forma_juridica` deben existir en los datos; `sector` y `cnae` (4 cifras) siguen el contrato; `facturacion_eur` ≥ 1.
- Cualquier campo desconocido o fuera de rango da 400.

Respuesta (mismos nombres que `puntuaciones` y `recomendaciones`; los campos de predicción son `null` si `estado` no es `llamar`):

```json
{"dominio": "ejemplo.com", "calculado_en": "2026-12-15", "estado": "llamar", "nba": "security_awareness",
 "siguientes_productos": ["total_protection", "dmarc_manager"], "plan_recomendado": "plan_4_compliance_awareness",
 "prob_venta": 0.002825, "lead_score": 82, "segmento": "alta",
 "puntuaciones": [{"producto": "total_protection", "nota": 85, "motivos": ["+70 correo directo a Microsoft 365"]}],
 "campos_estimados": ["spf_n_servicios", "competidor_awareness"], "version_reglas": "acordadas-ciber-2026-12-11",
 "version_modelo": "logistica-5folds-params-2026-12-14-sintetico", "escenario": "pesimista"}
```

`lead_score` es el percentil de la empresa frente a las 742 del universo (así es comparable con `/potenciales`). Si se pasan las señales y datos de una empresa del universo, `estado`, `puntuaciones`, `nba` y `plan_recomendado` salen idénticos a los guardados; `prob_venta` puede variar algunas milésimas en los sectores E, J y G45.

### `GET /health`

Sin token. Responde `{"estado": "ok"}`. Lo usa el `HEALTHCHECK` de Docker.

## Errores

Siempre un JSON con un código genérico, sin detalle:

| Código | Cuerpo | Cuándo |
| --- | --- | --- |
| 400 | `{"error": "peticion_no_valida"}` | Un parámetro no cumple su tipo, su rango o su lista de valores |
| 401 | `{"error": "no_autorizado"}` | Falta el token o no coincide |
| 404 | `{"error": "no_encontrado"}` | La ruta o el dominio no existen |
| 405 | `{"error": "metodo_no_permitido"}` | Método distinto de `GET` |
| 429 | `{"error": "demasiadas_peticiones"}` | Más de 120 peticiones por minuto desde la misma IP |
| 500 | `{"error": "error_interno"}` | Fallo no previsto (el detalle solo queda en el log del contenedor) |

## Cifras de referencia (datos del 14/12/2026)

| Llamada | Resultado |
| --- | --- |
| `/api/v1/empresas` | `total` 904 |
| `/api/v1/potenciales` | `total` 742 |
| `/api/v1/potenciales?producto=total_protection&provincia=Madrid` | `total` 117 |
| `/api/v1/mapa-calor` | 265 celdas; suma de `empresas_llamar` 742 |
| `/api/v1/mapa-calor?producto=dmarc_manager` | suma de `empresas_llamar` 373 |
| `/api/v1/avisos` | `total` 111 (88 `cliente_grupo`, 23 `competidor_detectado`) |

## Fuera de esta versión

- Escanear un dominio nuevo en directo: necesita peticiones salientes y lo hará `recon-api` (Ciber). `/predecir` recibe esas señales ya calculadas.
- `resultados_llamadas`: la escribe Full Stack en su base de datos; Data la leerá de ahí para reentrenar. La API no la sirve ni la recibe.
