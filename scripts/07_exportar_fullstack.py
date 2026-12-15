"""exportar_fullstack.py - Las 6 tablas JSON para Full Stack, con la estructura de docs/estructura_datos.json (v1.2).

Uso: python3 -I exportar_fullstack.py CARPETA_UNIVERSO UNIVERSO_PUNTUADO.csv CARPETA_SALIDA
  CARPETA_UNIVERSO: empresas.csv y senales.csv del universo de la demo (data/synthetic/universo)
  UNIVERSO_PUNTUADO.csv: salida de puntuar_universo.py (prob_venta, lead_score, segmento)
Salida: empresas.json, senales.json, puntuaciones.json, recomendaciones.json, avisos.json, resultados_llamadas.json
Cada fila se comprueba contra el contrato: mismas columnas, mismo orden, valores permitidos y nulos solo donde se admiten.
Todos los datos son SINTETICOS (origen = sintetico). resultados_llamadas va vacia: la escribe Full Stack.
"""
import json
import os
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import reglas_ciber as R  # noqa: E402

UNI, PUNT, OUT = sys.argv[1:4]
with open(os.path.join(HERE, "parametros.json"), encoding="utf-8") as f:
    P = json.load(f)
with open(os.path.join(HERE, "..", "docs", "estructura_datos.json"), encoding="utf-8") as f:
    CONTRATO = json.load(f)
os.makedirs(OUT, exist_ok=True)

FECHA = "2026-12-14"          # escaneo simulado y cálculo
ESCENARIO = P["universo"]["escenario_para_ordenar"]["valor"]
VERSION_MODELO = f"logistica-nucleo-5folds-{P['version']}-sintetico"
PLANES = {1: "plan_1_business", 3: "plan_3_enterprise_backup", 4: "plan_4_compliance_awareness"}

e = pd.read_csv(os.path.join(UNI, "empresas.csv"), dtype={"cnae": str})
s = pd.read_csv(os.path.join(UNI, "senales.csv"))
u = pd.read_csv(PUNT).set_index("empresa_id")
m = e.merge(s, on="empresa_id")
assert len(m) == len(e) == len(u), "el universo y la puntuación no tienen las mismas empresas"


def nulo(v):
    return v is None or (isinstance(v, float) and pd.isna(v))


def entero(v):
    return None if nulo(v) else int(round(float(v)))


def booleano(v):
    return False if nulo(v) else bool(v)


T = {k: [] for k in CONTRATO["tablas"]}
for r in m.itertuples():
    N, M, estado, plan = R.detalle(r)
    p = u.loc[r.empresa_id]
    assert p.estado == estado, f"estado distinto en {r.dominio}: {p.estado} / {estado}"
    prov = r.proveedor_correo
    T["empresas"].append({
        "dominio": r.dominio, "razon_social": None, "provincia": r.provincia, "sector": r.sector,
        "cnae": str(r.cnae).zfill(4), "forma_juridica": r.forma_juridica, "empleados": entero(r.empleados),
        "facturacion_eur": entero(r.facturacion), "fuente_facturacion": "einforma",
        "crecimiento_ventas": None if nulo(r.crecimiento_ventas) else float(r.crecimiento_ventas),
        "resultado_eur": entero(r.resultado_ejercicio), "origen": "sintetico", "actualizado_en": FECHA})
    T["senales"].append({
        "dominio": r.dominio, "escaneado_en": FECHA,
        "proveedor_correo": "desconocido" if (nulo(prov) or prov == "error") else prov,
        "pasarela": None if nulo(r.pasarela) else r.pasarela, "mx_principal": None,
        "grupo_hornet": booleano(r.grupo_hornet), "grupo_hornet_spf": booleano(r.grupo_hornet_spf),
        "spf_existe": booleano(r.spf_existe), "spf_estricto": booleano(r.spf_estricto),
        "spf_incluye_m365": booleano(r.spf_incluye_m365), "spf_incluye_google": booleano(r.spf_incluye_google),
        "spf_n_servicios": entero(r.spf_n_servicios) or 0,
        "spf_servicios_seguridad": [] if nulo(r.spf_servicios_seguridad) else str(r.spf_servicios_seguridad).split(),
        "dmarc_politica": "sin_dmarc" if r.dmarc_politica == "missing" else r.dmarc_politica,
        "dmarc_pct": None if r.dmarc_politica == "missing" else entero(r.dmarc_pct),
        "m365_verificado": booleano(r.m365_verificado), "tenant_tipo": str(r.tenant_tipo).lower(),
        "autodiscover": r.autodiscover, "intune": booleano(r.intune), "teams": booleano(r.teams), "adfs": booleano(r.adfs),
        "competidor_awareness": booleano(r.competidor_awareness), "competidor_dmarc": booleano(r.competidor_dmarc)})
    for prod in R.PRIORIDAD:
        T["puntuaciones"].append({"dominio": r.dominio, "calculado_en": FECHA, "escaneado_en": FECHA, "producto": prod,
                                  "nota": int(N[prod]), "motivos": M[prod], "version_reglas": R.VERSION_REGLAS})
    orden = sorted(R.PRIORIDAD, key=lambda x: (-N[x], R.PRIORIDAD.index(x)))
    llamar = estado == "llamar"
    T["recomendaciones"].append({
        "dominio": r.dominio, "calculado_en": FECHA, "escaneado_en": FECHA, "estado": estado,
        "nba": orden[0] if llamar else None,
        "siguientes_productos": [x for x in orden[1:] if N[x] >= R.UMBRAL] if llamar else [],
        "plan_recomendado": PLANES.get(plan) if llamar else None,
        "prob_venta": round(float(p.prob_venta), 6) if llamar else None,
        "lead_score": entero(p.lead_score) if llamar else None,
        "segmento": p.segmento if llamar else None,
        "version_modelo": VERSION_MODELO if llamar else None,
        "escenario": ESCENARIO if llamar else None})
    if estado == "excluir_grupo":
        T["avisos"].append({"id": None, "dominio": r.dominio, "fecha": FECHA, "tipo": "cliente_grupo",
                            "detalle": "Ya usa Hornetsecurity o Proofpoint (" + ("MX" if booleano(r.grupo_hornet) else "solo en el SPF")
                                       + "): no es lead; posible venta cruzada", "nota_antes": None, "nota_despues": None})
    if booleano(r.competidor_awareness):
        T["avisos"].append({"id": None, "dominio": r.dominio, "fecha": FECHA, "tipo": "competidor_detectado",
                            "detalle": "Usa KnowBe4: Security Awareness sería desplazamiento de un competidor",
                            "nota_antes": None, "nota_despues": None})
    if booleano(r.competidor_dmarc):
        T["avisos"].append({"id": None, "dominio": r.dominio, "fecha": FECHA, "tipo": "competidor_detectado",
                            "detalle": "Usa otro gestor de DMARC: DMARC Manager sería desplazamiento de un competidor",
                            "nota_antes": None, "nota_despues": None})
for i, a in enumerate(T["avisos"], start=1):
    a["id"] = i


# ---- comprobación contra el contrato
def comprobar(tabla, filas):
    cols = CONTRATO["tablas"][tabla]["columnas"]
    for f in filas:
        assert list(f) == list(cols), f"{tabla}: columnas distintas del contrato"
        for c, d in cols.items():
            v = f[c]
            if nulo(v):
                assert d.get("nulo"), f"{tabla}.{c} no admite null ({f.get('dominio')})"
            elif d.get("valores"):
                vals = v if isinstance(v, list) else [v]
                assert all(x in d["valores"] for x in vals), f"{tabla}.{c}: valor no permitido {v}"
    clave = CONTRATO["tablas"][tabla].get("clave", [])
    if filas and clave:
        assert len({tuple(f[k] for k in clave) for f in filas}) == len(filas), f"{tabla}: clave repetida"


for tabla, filas in T.items():
    comprobar(tabla, filas)
    with open(os.path.join(OUT, f"{tabla}.json"), "w", encoding="utf-8") as f:
        json.dump(filas, f, ensure_ascii=False, indent=1)
    print(f"{tabla}: {len(filas)} filas")
rec = pd.DataFrame(T["recomendaciones"])
print("estados:", rec.estado.value_counts().to_dict(), "| segmentos:", rec.segmento.value_counts().to_dict(),
      "| planes:", rec.plan_recomendado.value_counts().to_dict())
