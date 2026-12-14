"""reglas_ciber.py - notas por producto segun las reglas aceptadas por Ciber (11/12/2026, version acordadas-ciber-2026-12-11).
Implementacion unica de las reglas (notas, motivos, estado y plan); da lo mismo que puntuar() de ejemplo_salida.py. Si Ciber cambia las
reglas, se cambia AQUI y se vuelve a ejecutar generar_embudo.py. Pesos = HIPOTESIS."""
import pandas as pd

VERSION_REGLAS = "acordadas-ciber-2026-12-11"
UMBRAL = 50
PRIORIDAD = ["total_protection", "total_backup", "dmarc_manager", "security_awareness", "permission_manager", "vm_backup"]


def bo(v):
    return bool(v) if not pd.isna(v) else False


def detalle(r):
    """r: fila con columnas de senales (nombres ORIGINALES: missing, Managed...) + sector + cnae.
    Devuelve (notas, motivos, estado, plan). Es la UNICA implementacion de las reglas: notas() la usa."""
    prov = r.proveedor_correo
    pas = prov == "pasarela"
    grupo = bo(r.grupo_hornet) or bo(r.grupo_hornet_spf)
    m365d = prov == "m365"
    m365_tras = pas and not bo(r.grupo_hornet) and (bo(r.spf_incluye_m365) or r.autodiscover == "m365")
    tenant = r.tenant_tipo in ("Managed", "Federated")
    dm = r.dmarc_politica
    pct = 100 if pd.isna(r.dmarc_pct) else r.dmarc_pct
    nserv = 0 if pd.isna(r.spf_n_servicios) else r.spf_n_servicios
    sens = r.sector in ("Q", "P") or str(r.cnae)[:2] in ("64", "65", "66", "69")
    nube = m365d or m365_tras or prov == "google"
    N = {p: 0 for p in PRIORIDAD}
    M = {p: [] for p in PRIORIDAD}

    def add(prod, pts, motivo, cond=True):
        if cond and pts > 0:
            N[prod] += pts
            M[prod].append(f"+{pts} {motivo}")

    # Total Protection: exige correo en Microsoft 365
    if m365d or m365_tras:
        add("total_protection", 70 if m365d else 50,
            "correo directo a Microsoft 365" if m365d else "M365 detrás de una pasarela de la competencia (desplazamiento)")
        add("total_protection", 15, "sector con datos sensibles", sens)
        add("total_protection", 15, "usa Intune", bo(r.intune))
    else:
        M["total_protection"].append("requisito no cumplido: el correo no está en Microsoft 365")
    # Total Backup y Permission Manager: exigen tenant de Microsoft 365
    if tenant:
        add("total_backup", 40, "correo en Microsoft 365", m365d)
        add("total_backup", 20, "usa Teams", bo(r.teams))
        add("total_backup", 20, "usa Intune", bo(r.intune))
        add("total_backup", 20, "autodiscover en Microsoft 365", r.autodiscover == "m365")
        add("permission_manager", 40, "usa Teams", bo(r.teams))
        add("permission_manager", 30, "sector con datos sensibles", sens)
        add("permission_manager", 30, "tenant federado", r.tenant_tipo == "Federated")
    else:
        M["total_backup"].append("requisito no cumplido: sin tenant de Microsoft 365")
        M["permission_manager"].append("requisito no cumplido: sin tenant de Microsoft 365")
    # DMARC Manager: exige servidor de correo
    if prov != "sin_mx":
        val = {"missing": 60, "none": 50}.get(dm, 30 if (dm == "quarantine" and pct < 100) else (10 if dm == "quarantine" else 0))
        txt = {"missing": "sin registro DMARC", "none": "DMARC en p=none"}.get(
            dm, f"DMARC en quarantine al {int(pct)} %" if dm == "quarantine" else "DMARC en reject")
        add("dmarc_manager", val, txt)
        add("dmarc_manager", 20, f"SPF con {int(nserv)} servicios autorizados", nserv >= 4)
        add("dmarc_manager", 20, "SPF no estricto (~all o ?all)", not bo(r.spf_estricto))
    add("security_awareness", 40, "sin pasarela de seguridad delante del correo", not pas)
    add("security_awareness", 30, "sector con datos sensibles", sens)
    add("security_awareness", 30, "correo en la nube (M365 o Google)", nube)
    add("vm_backup", 40, "tiene ADFS (servidores propios)", bo(r.adfs))
    add("vm_backup", 30, "autodiscover propio (Exchange en sus instalaciones)", r.autodiscover == "propio")
    add("vm_backup", 30, "correo en servidor propio", prov == "otro")
    if prov in ("sin_mx", "error", "desconocido") or pd.isna(prov):
        return N, M, "sin_datos", None
    if grupo:
        return N, M, "excluir_grupo", None
    top = max(PRIORIDAD, key=lambda p: (N[p], -PRIORIDAD.index(p)))
    if N[top] < UMBRAL:
        return N, M, "nutrir", None
    plan = None
    if N["total_protection"] >= UMBRAL:
        plan = 1
        if N["total_backup"] >= UMBRAL:
            plan = 3
            if max(N["security_awareness"], N["permission_manager"], N["dmarc_manager"]) >= UMBRAL:
                plan = 4
    return N, M, "llamar", plan


def notas(r):
    """Devuelve (notas, estado, plan). Misma interfaz que antes; las reglas viven en detalle()."""
    N, _, estado, plan = detalle(r)
    return N, estado, plan
