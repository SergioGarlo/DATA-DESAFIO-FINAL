"""
recon_dominios.py — Nivel 0 (gratis): señales técnicas públicas de una lista de dominios.

Qué hace: para cada dominio consulta SOLO fuentes públicas y pasivas
(DNS, el endpoint público de Microsoft, certificados en crt.sh y la cabecera
HTTP de la web) y guarda una fila por dominio en un CSV.

No escanea puertos, no entra en sistemas y no guarda datos personales.

Uso:
    pip install dnspython requests pandas
    python recon_dominios.py dominios.csv senales.csv
    python recon_dominios.py dominios.csv senales.csv --sin-crtsh   (más rápido)

dominios.csv debe tener una columna llamada "dominio" (ej.: empresa.es).
"""

import argparse
import ipaddress
import re
import socket
import sys
import time
from datetime import datetime, timezone

import dns.resolver
import pandas as pd
import requests

# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------
PAUSA_ENTRE_DOMINIOS = 1.0      # segundos: ser buen ciudadano con los servicios públicos
TIMEOUT = 6                     # segundos por consulta
USER_AGENT = "TheBridge-Desafio-Tripulaciones/1.0 (proyecto educativo)"

# Regex de la guía de desarrollo seguro de Ciber
DOMAIN_RE = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")

# Pasarelas de seguridad de correo (competidores) reconocibles por el MX
PASARELAS = {
    "mimecast": ["mimecast.com", "mimecast.co.za"],
    "proofpoint": ["pphosted.com", "ppe-hosted.com", "proofpoint.com"],
    "hornetsecurity": ["hornetsecurity.com", "antispameurope.com", "hornetdrive.com"],
    "barracuda": ["barracudanetworks.com", "barracuda.com"],
    "cisco": ["iphmx.com"],
    "broadcom_symantec": ["messagelabs.com"],
    "trendmicro": ["trendmicro.com", "trendmicro.eu", "tmes.trendmicro.eu"],
    "sophos": ["sophos.com"],
    "forcepoint": ["mailcontrol.com"],
    "cloudflare_area1": ["area1security.com"],
    "spamexperts": ["spamexperts.com", "antispamcloud.com"],
    "libraesva": ["libraesva.com", "esvalabs.com"],
    "vadesecure": ["vadesecure.com", "vade.com"],
}
GRUPO_HORNET = {"hornetsecurity", "proofpoint"}   # Proofpoint compró Hornetsecurity


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------
def validar_dominio(raw):
    dominio = str(raw).strip().lower().rstrip(".")
    dominio = re.sub(r"^https?://", "", dominio).split("/")[0]
    if dominio.startswith("www."):
        dominio = dominio[4:]
    if not DOMAIN_RE.fullmatch(dominio):
        raise ValueError(f"Dominio no válido: {raw!r}")
    return dominio


def resolver_registros(nombre, tipo):
    """Devuelve una lista de strings; [] si no existe; None si falla la consulta."""
    try:
        respuesta = dns.resolver.resolve(nombre, tipo, lifetime=TIMEOUT)
        return [r.to_text() for r in respuesta]
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except Exception:
        return None


def resuelve_a_ip_publica(host):
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        return False
    return all(ipaddress.ip_address(i[4][0]).is_global for i in infos)


def txt_limpio(registro):
    # Los TXT llegan como '"v=spf1 ..." "resto"': se unen los trozos
    return "".join(re.findall(r'"([^"]*)"', registro)) or registro


# ---------------------------------------------------------------------------
# Señales
# ---------------------------------------------------------------------------
def clasificar_mx(mx_hosts):
    """mx_hosts: lista de hosts MX (ya en minúsculas, sin punto final)."""
    if not mx_hosts:
        return "sin_mx", None
    for host in mx_hosts:
        for nombre, sufijos in PASARELAS.items():
            if any(host.endswith(s) for s in sufijos):
                return "pasarela", nombre
    principal = mx_hosts[0]
    if principal.endswith("mail.protection.outlook.com"):
        return "m365", None
    if principal.endswith("google.com") or principal.endswith("googlemail.com"):
        return "google", None
    return "otro", None


def senales_mx(dominio):
    registros = resolver_registros(dominio, "MX")
    if registros is None:
        return {"mx_raw": None, "proveedor_correo": "error", "pasarela": None}
    pares = []
    for r in registros:
        prioridad, host = r.split()
        pares.append((int(prioridad), host.lower().rstrip(".")))
    hosts = [h for _, h in sorted(pares)]
    proveedor, pasarela = clasificar_mx(hosts)
    return {
        "mx_raw": hosts[0] if hosts else None,
        "proveedor_correo": proveedor,
        "pasarela": pasarela,
    }


def senales_txt(dominio):
    registros = resolver_registros(dominio, "TXT")
    salida = {"spf_raw": None, "spf_estricto": None, "spf_incluye_m365": None,
              "spf_incluye_google": None, "m365_verificado": None}
    if registros is None:
        return salida
    textos = [txt_limpio(r) for r in registros]
    spf = next((t for t in textos if t.lower().startswith("v=spf1")), None)
    salida["m365_verificado"] = any(t.startswith("MS=ms") for t in textos)
    if spf:
        s = spf.lower()
        salida["spf_raw"] = spf[:250]
        salida["spf_estricto"] = s.rstrip().endswith("-all")
        salida["spf_incluye_m365"] = "spf.protection.outlook.com" in s
        salida["spf_incluye_google"] = "_spf.google.com" in s
    return salida


def senales_dmarc(dominio):
    registros = resolver_registros(f"_dmarc.{dominio}", "TXT")
    if registros is None:
        return {"dmarc_politica": "error"}
    for r in registros:
        t = txt_limpio(r).lower().replace(" ", "")
        if t.startswith("v=dmarc1"):
            m = re.search(r"(?:^|;)p=(none|quarantine|reject)", t)
            return {"dmarc_politica": m.group(1) if m else "invalida"}
    return {"dmarc_politica": "missing"}


def apunta_a(nombre, sufijo):
    """True si el CNAME de `nombre` termina en `sufijo`; False si no existe; None si error."""
    registros = resolver_registros(nombre, "CNAME")
    if registros is None:
        return None
    return any(r.lower().rstrip(".").endswith(sufijo) for r in registros)


def senales_cname(dominio):
    autodiscover_m365 = apunta_a(f"autodiscover.{dominio}", "outlook.com")
    if autodiscover_m365:
        autodiscover = "m365"
    else:
        a = resolver_registros(f"autodiscover.{dominio}", "A")
        autodiscover = "propio" if a else ("error" if a is None else "no_existe")
    return {
        "intune": apunta_a(f"enterpriseenrollment.{dominio}", "manage.microsoft.com"),
        "teams": apunta_a(f"lyncdiscover.{dominio}", "lync.com"),
        "autodiscover": autodiscover,
    }


def senal_tenant(dominio, sesion):
    """Endpoint público de Microsoft: dice si el dominio tiene un tenant de Entra ID."""
    url = "https://login.microsoftonline.com/getuserrealm.srf"
    try:
        r = sesion.get(url, params={"login": f"usuario@{dominio}", "json": 1},
                       timeout=TIMEOUT, allow_redirects=False)
        tipo = r.json().get("NameSpaceType", "Unknown")
        return {"tenant_tipo": tipo}   # Managed, Federated o Unknown
    except Exception:
        return {"tenant_tipo": "error"}


def senales_crtsh(dominio, sesion):
    """Subdominios vistos en certificados públicos (crt.sh). Puede ser lento."""
    try:
        r = sesion.get("https://crt.sh/", params={"q": f"%.{dominio}", "output": "json"},
                       timeout=20)
        nombres = set()
        for cert in r.json():
            for n in cert.get("name_value", "").split("\n"):
                nombres.add(n.strip().lower())
    except Exception:
        return {"adfs": None, "owa": None, "n_subdominios": None}
    return {
        "adfs": any(n.startswith(("adfs.", "sts.", "fs.")) for n in nombres),
        "owa": any(n.startswith(("owa.", "webmail.", "exchange.", "mail.")) for n in nombres),
        "n_subdominios": len(nombres),
    }


def senal_servidor_web(dominio, sesion):
    if not resuelve_a_ip_publica(dominio):
        return {"servidor_web": None}
    try:
        r = sesion.head(f"https://{dominio}", timeout=TIMEOUT, allow_redirects=False)
        return {"servidor_web": (r.headers.get("Server") or "")[:60] or None}
    except Exception:
        return {"servidor_web": "error"}


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------
def analizar(dominio, sesion, usar_crtsh=True):
    fila = {"dominio": dominio,
            "fecha_consulta": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    fila.update(senales_mx(dominio))
    fila.update(senales_txt(dominio))
    fila.update(senales_dmarc(dominio))
    fila.update(senales_cname(dominio))
    fila.update(senal_tenant(dominio, sesion))
    if usar_crtsh:
        fila.update(senales_crtsh(dominio, sesion))
    fila.update(senal_servidor_web(dominio, sesion))
    fila["grupo_hornet"] = fila.get("pasarela") in GRUPO_HORNET
    return fila


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("entrada", help="CSV con una columna 'dominio'")
    parser.add_argument("salida", help="CSV de salida con las señales")
    parser.add_argument("--sin-crtsh", action="store_true", help="no consultar crt.sh")
    args = parser.parse_args()

    dominios = pd.read_csv(args.entrada)["dominio"].dropna().tolist()
    sesion = requests.Session()
    sesion.headers["User-Agent"] = USER_AGENT

    filas = []
    for i, raw in enumerate(dominios, 1):
        try:
            dominio = validar_dominio(raw)
        except ValueError as e:
            print(f"[{i}/{len(dominios)}] {e}", file=sys.stderr)
            continue
        print(f"[{i}/{len(dominios)}] {dominio}")
        filas.append(analizar(dominio, sesion, usar_crtsh=not args.sin_crtsh))
        # Pausa de cortesía intencionada: no saturar los servicios públicos que se consultan
        time.sleep(PAUSA_ENTRE_DOMINIOS)

    pd.DataFrame(filas).to_csv(args.salida, index=False)
    print(f"\nGuardado: {args.salida} ({len(filas)} dominios)")


if __name__ == "__main__":
    main()
