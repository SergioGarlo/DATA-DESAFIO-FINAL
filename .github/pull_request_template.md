## Qué cambia

<!-- Una o dos frases. Enlaza la tarea si existe. -->

**Vertical:** Full Stack / Data / Ciber
**Tipo:** feature / fix / docs / infra

## Cómo probarlo

<!-- Pasos para que el revisor lo compruebe. -->

## Checklist de seguridad (lo rellena quien abre la PR)

Ver la [guía de desarrollo seguro](https://github.com/papaya1477/hornet-leads/blob/main/docs/GUIA_SEGURIDAD.md). Ciber no aprueba si falta algo sin justificar.

- [ ] No hay credenciales, API keys, tokens, `.env`, volcados de BD ni datos personales reales.
- [ ] La entrada del usuario se valida en el servidor (`express-validator`, `zod` o `pydantic`).
- [ ] Las consultas a BD están parametrizadas o usan ORM (sin concatenar strings).
- [ ] Los endpoints nuevos comprueban autenticación **y** que el usuario puede acceder a ese recurso (anti-IDOR).
- [ ] Nada de `dangerouslySetInnerHTML`, `eval` ni `innerHTML` con datos del usuario.
- [ ] Si el código hace peticiones salientes a partir de datos del usuario, aplica las reglas anti-SSRF de la guía.
- [ ] Cookies/JWT según la guía (HttpOnly, Secure, SameSite, firma y expiración).
- [ ] Los errores devuelven mensajes genéricos (sin stack traces, rutas ni versiones).
- [ ] Las dependencias nuevas son necesarias y no tienen CVE altas o críticas.
- [ ] El pipeline `security` está en verde.

## Revisiones (hacen falta las dos)

Añade en *Reviewers* a un compañero de tu vertical; ciber se añade solo.

**Vertical** (alguien del equipo que no sea quien abre la PR): revisa que el código funciona y hace lo que debe.
- [ ] Aprobada por: @

**Ciberseguridad** (una sola aprobación de ciber por PR): revisa la seguridad según la guía.
- [ ] Aprobada por: @
- [ ] Cambios solicitados → motivo, riesgo, severidad y corrección en los comentarios
