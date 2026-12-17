# Informe de uso de la IA - Hornet Leads (Data)

## Qué herramienta usamos y cómo

En la parte de Data del reto Hornetsecurity hemos usado **Claude** (Anthropic) como asistente de trabajo, en conversación y con acceso a un entorno aislado donde podía ejecutar código y leer el repositorio. No lo usamos como una fuente de respuestas que se copian, sino como un compañero al que se le piden borradores, cálculos y revisiones que luego comprobamos entre nosotros.

Lo hemos usado a lo largo de todo el proyecto, desde la primera idea hasta la preparación de la presentación. Una parte importante del código, de la documentación y de los cálculos tiene su origen en un borrador de la IA, y por eso queremos dejar claro en este informe qué hizo ella y qué hicimos nosotros.

## Dónde nos ayudó y qué hicimos nosotros

La tabla separa, área por área, lo que hizo la IA y lo que hicimos nosotros. Donde ponemos \[completar\] falta que el equipo añada su parte concreta, porque solo nosotros sabemos exactamente quién hizo qué.

| Área | Qué hizo la IA | Qué hicimos nosotros |
| --- | --- | --- |
| Datos sintéticos y universo | Escribió los primeros borradores de los scripts que generan el universo de 904 empresas y dejó cada parámetro con su fuente en `parametros.json`. | Decidimos qué empresas entran (sin CNAE 62, 63 y 84), qué es dato real y qué es hipótesis, y Catalin cambió parámetros y regeneró los datos. |
| Análisis y modelo | Propuso el análisis exploratorio, la regresión logística con validación por perfil técnico y las métricas; comparó los datos regenerados con las 300 empresas reales. | Revisamos los resultados, aceptamos que el modelo apenas mejora a las reglas de Ciber y decidimos presentarlo así, sin maquillarlo. \[completar\] |
| API | Redactó el borrador de la API integrada en FastAPI, sus 49 pruebas y el cambio del alias `empresas` para encajar con Full Stack. | Víctor escribió la guía y el primer paquete de la API; revisamos las PR; decidimos que Data se adaptara a Full Stack y no al revés, y que no hubiera una v2. |
| Despliegue en AWS | Explicó los pasos y ayudó a diagnosticar errores de Docker, ECR y ECS. No ejecutó nada en nuestra cuenta. | Nico hizo el primer despliegue; después uno de nosotros ejecutó los comandos en su terminal, subió la imagen y redesplegó el servicio manteniendo la misma URL y el mismo token. |
| Coordinación con Ciber y Full Stack | Ayudó a entender la revisión de Ciber (que se refería a una versión anterior), a localizar la diferencia de formato con Full Stack y a redactar mensajes. | Hablamos con los equipos, decidimos qué ajustar y enviamos nosotros los mensajes y las PR. |
| Documentación | Escribió borradores del README, de las guías para Full Stack y del contrato de la API. | Los revisamos contra el repositorio y los adaptamos a cómo trabaja el equipo. \[completar\] |
| Negocio | Preparó la hoja del ROI (con fuentes de precios y sueldos), el guion de 15 minutos y la batería de preguntas. | Corregimos los supuestos con datos reales, decidimos qué mostrar y qué reconocer como hipótesis, y ensayaremos el discurso con nuestras palabras. |

## Cómo lo controlamos

No dimos por bueno nada solo porque lo propusiera la IA. Estas fueron nuestras reglas:

- **Pruebas antes de aceptar código.** La API se aceptó con sus 49 pruebas automáticas en verde, y comprobamos que los pasos del pipeline reproducen exactamente las tablas del repositorio.
- **Revisión humana en el repositorio.** Todo cambio pasó por una PR con la revisión de Data y la de Ciberseguridad, como en el resto de verticales.
- **Las acciones importantes las hicimos nosotros.** Los comandos de git, Docker y AWS, la subida a producción y el envío de mensajes a otros equipos los ejecutamos nosotros, no la IA.
- **Nada sensible en el chat.** No compartimos el token de la API, credenciales ni datos reales de empresas; el token se gestiona como variable de entorno del servicio.
- **Fuentes para las cifras.** Los precios de AWS, los sueldos y las cotizaciones del ROI se contrastaron con fuentes públicas y quedaron citados en la hoja.

## Errores y límites que encontramos

La IA se equivocó y también nos obligaron a corregirla. Lo contamos porque es parte de usarla bien.

- **Un parámetro mal nombrado.** En unas instrucciones de prueba de la API usaba `limite` cuando el contrato dice `limit`; la API lo ignoraba sin avisar. Se detectó al probar y se corrigió.
- **Cifras del ROI que no eran reales.** La primera versión estimaba el coste de AWS con la tarifa de Estados Unidos y los sueldos eran supuestos. Preguntamos de dónde salían, y se rehizo con la tarifa de Estocolmo y con sueldos de mercado, lo que empeoró el resultado. La hoja definitiva presenta ahora tres escenarios (pesimista, central y optimista), y en el pesimista la inversión no se recupera.
- **No puede verlo todo.** No podía llamar a nuestra API en AWS ni ver el código de Full Stack, así que su diagnóstico de la integración era una hipótesis que hubo que comprobar con ellos.
- **No sustituye a los datos reales.** Los resultados de las llamadas y las tasas del embudo siguen siendo hipótesis simuladas, y así lo decimos en la presentación.

## Qué aprendimos

La IA nos ahorró mucho tiempo en borradores, código repetitivo y documentación, y nos ayudó a ver problemas que se nos escapaban, como que la revisión de Ciber se refería a una versión antigua. Pero también aprendimos que quien firma el trabajo es el equipo: hay que entender lo que se entrega, probarlo, decidir qué se acepta y poder explicarlo sin ayuda.

Por eso, para la presentación, cada uno de nosotros se ha preparado para defender su parte con sus propias palabras. \[completar: qué parte defiende cada persona y qué ha aprendido\]
