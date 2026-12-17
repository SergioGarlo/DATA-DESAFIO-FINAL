# Informe de datos reales y sintéticos - Hornet Leads (Data)

## Qué es real y qué es sintético, dicho sin rodeos

Desde el primer día sabemos que Hornetsecurity no nos iba a dar datos propios, y eso nos obligaba a construir el proyecto con lo que sí podíamos conseguir: datos públicos, una muestra real pequeña que escaneamos nosotros y datos que generamos. Preferimos contarlo con claridad antes de que nadie tenga que preguntarlo.

Si hubiera que quedarse con una sola idea, sería ésta: **las señales técnicas tienen base real, pero las empresas y todo lo que pasa en las llamadas son sintéticos.**

Esta tabla resume dónde está cada cosa.

| Pieza | Tipo | De dónde sale |
| --- | --- | --- |
| Número de empresas (904) | Real | eInforma: 990 empresas de 250 a 300 empleados con web, menos 39 de Administración Pública y 47 de IT |
| Reparto por sector y provincia | Real, público | Estadísticas del INE (DIRCE 2024) |
| Señales técnicas (correo, SPF, DMARC, Microsoft 365) | Real en origen | 300 empresas reales que escaneamos el 10/12/2026 |
| Las 904 empresas del universo | Sintética | Generadas por nosotros, con señales copiadas de perfiles reales |
| Base de entrenamiento (3.000 empresas) | Sintética | Generada con el mismo método |
| Reglas de nota, estado y plan | Acordadas con Ciber | Los pesos que les pusimos son hipótesis |
| Resultados de las llamadas | Sintética | Simulados en tres escenarios |
| Variables ocultas del simulador | Sintética | Inventadas; el modelo no las ve |
| Modelo de probabilidad de reunión | Real como método | Aprende de etiquetas simuladas |
| Precios de los planes | Real, público | Precios de lista de Hornetsecurity |
| Ingresos del ROI | Hipótesis | Dependen de las tasas simuladas del embudo |

## Lo que es real

Hay cinco cosas en las que nos hemos apoyado y que no son inventadas.

La primera es **el tamaño del mercado**. Las 904 empresas salen de un dato real de eInforma: 990 empresas de 250 a 300 empleados con web. De ahí quitamos 39 de Administración Pública (CNAE 84) y 47 de IT (CNAE 62 y 63), una decisión nuestra que queda anotada en `parametros.json`.

La segunda es **la forma del mercado**. El reparto por provincia, sector y facturación lo calibramos con estadísticas públicas del INE, que están en `data/fuentes_publicas/`.

La tercera, y la que más valor tiene, son **las señales técnicas**. El 10 de diciembre escaneamos 300 empresas reales, solo con consultas pasivas y públicas (DNS, el punto público de Microsoft y las cabeceras de la web). No entramos en ningún sistema ni guardamos datos personales. De ese escaneo salieron unos 243 perfiles técnicos distintos, que son los que reutilizamos.

La cuarta son **las reglas de producto**. La nota por producto, el estado y el plan recomendado siguen lo que acordamos con Ciberseguridad, y están en un solo fichero (`reglas_ciber.py`). Ojo con esto: las reglas son reales, pero los pesos que les dimos son hipótesis.

La quinta son **los precios**. Los de los planes de Hornetsecurity que usamos en el ROI son precios de lista públicos.

Una aclaración importante: la muestra de las 300 empresas **no está en el repositorio**. Está en `data/private/`, que git ignora, y solo la compartimos dentro del equipo.

## Lo que es sintético

Aquí está la parte que tenemos que reconocer: todo lo que ocurre después del escaneo lo hemos simulado nosotros.

Empezando por **las empresas**. Los 904 registros del universo y los 3.000 de la base de entrenamiento no son empresas reales. Los generamos con el reparto del INE y con semillas fijas (42 y 2026), así que cualquiera del equipo puede reproducirlos. Sus señales técnicas son perfiles copiados de la muestra real, por eso parecen creíbles, pero cada empresa es inventada. Tampoco se han escaneado de verdad: la fecha de escaneo que ven en la API (14/12/2026) es simulada.

Luego está **el embudo de ventas**. Quién consigue una reunión, abre una oportunidad o cierra una venta lo simulamos a partir de las reglas de Ciber y de unas tasas por escenario (pesimista, central y optimista). Esas tasas son hipótesis nuestras. Hornetsecurity no nos ha dado ninguna tasa real, y por eso nunca presentamos un número de ventas como si fuera una previsión.

También inventamos **cuatro variables ocultas** (canal, incidente, presupuesto de TI y madurez) para dar vida al simulador. Las mantuvimos fuera del modelo a propósito: en la realidad no se conocen, y no queremos que aprenda de algo que no tendrá en producción.

La tabla `resultados_llamadas` la entregamos vacía, porque la rellenarán los comerciales cuando haya llamadas de verdad. Y descartamos la antigüedad de las empresas porque su cifra de partida no tenía fuente, y dejamos empleados y facturación por empleado como hipótesis fuera del modelo.

Las tablas que enviamos a Full Stack marcan su origen como "sintético", y todos los ficheros de `data/synthetic/` y `data/fullstack/` lo son.

## Qué podemos afirmar y qué no

Con estos datos podemos demostrar que el sistema funciona de principio a fin. Lo que no podemos hacer es prometer resultados de ventas, y así lo vamos a decir en la presentación.

| Podemos afirmar | No podemos afirmar |
| --- | --- |
| Que el universo tiene el tamaño y la estructura de un mercado real: 904 empresas calibradas con el INE. | Que esas 904 empresas existan o las hayamos analizado. |
| Que las reglas dan una nota y un motivo para cada empresa. | Que esas notas, por sí solas, predigan una compra. |
| Que el pipeline, la API y sus 49 pruebas funcionan y reproducen las tablas. | Que el modelo acierte con llamadas reales: su ROC-AUC es 0,624 sobre datos simulados, con un techo de 0,66 que marca el propio simulador. |
| Que el coste de operar la app sale de precios reales de AWS y sueldos de mercado. | Que los ingresos del ROI sean una previsión: dependen de tasas del embudo que son hipótesis. |

Hay algo más que nos parece justo decir en voz alta. Como las etiquetas son simuladas, la importancia que el modelo da a cada variable refleja lo que nosotros pusimos en el generador, no un descubrimiento sobre el mercado.

## Cómo lo haríamos con datos reales

Lo diseñamos pensando en que cada pieza sintética se pudiera cambiar por una real sin rehacer el sistema. En orden, sería así:

1. Cargar las empresas desde la API de Marketing de eInforma, en lugar de las 904 generadas.
2. Ejecutar `recon_dominios.py` sobre cada dominio para sacar las señales de verdad, siempre con consultas pasivas y públicas.
3. Pedir a los comerciales que registren cada llamada en `resultados_llamadas` y reentrenar el modelo con ellas.
4. Pedir a Hornetsecurity las tasas reales del embudo (reunión, oportunidad y venta) y recalcular el ROI.
5. Cruzar con su lista de clientes actuales para excluirlos con exactitud.

Hasta que eso ocurra, cualquier cifra de ventas que mostremos es un escenario y no una previsión. Preferimos enseñar un rango honesto a una cifra bonita que no podamos defender.
