"""
generar_sinteticos_v2.py — Dataset sintético del universo de empresas de 250-300 empleados.

Cambios respecto a la v1 (ver 'Metodología y trazabilidad de los datos'):
  - Tamaño: 883 empresas (estimación del universo a partir del INE), no 5.000.
  - Sector: reparto del INE (DIRCE 2024, empresas de 250-999 asalariados), no el de la muestra.
  - Muestra real: solo empresas cuya facturación cae en el rango de su sector (≈250-300 empleados).
  - Antigüedad: eliminada; su cifra de partida no tenía fuente verificada (dato de pago, nivel 2).

Uso (desde la raíz del repo): python3 -I scripts/generar_sinteticos_v2.py N [SEMILLA]
  3.000 filas, semilla 42   -> data/synthetic/base      (entrenamiento)
  1.000 filas, semilla 2026 -> universo de la demo (se quitan CNAE 62/63/84 y se toman 904)

Entradas:
  data/private/muestra_real_v2.csv         empresas reales en rango, con señales técnicas (NO se sube: datos reales)
  data/fuentes_publicas/ (INE, se sube):
  ine_dirce_2024_provincia_estrato.csv     INE: empresas por provincia y tramo
  ine_dirce_2024_250a999_por_division.csv  INE: empresas de 250-999 por división CNAE
  ine_facturacion_por_ocupado_2023.csv     INE: ventas por ocupado y rango por sector

Cada decisión está marcada como DATO, ESTIMACIÓN, DECISIÓN o HIPÓTESIS.
"""

import os

import numpy as np
import pandas as pd

import sys

SEMILLA = int(sys.argv[2]) if len(sys.argv) > 2 else 42
# ESTIMACIÓN: universo de empresas de 250-299 asalariados (ley de potencia sobre el DIRCE 2024) = 883.
# Con un argumento se genera otro tamaño para entrenar (p. ej. 3000): mismos repartos, más filas.
N = int(sys.argv[1]) if len(sys.argv) > 1 else 883
SALIDA = f"data/synthetic/generado_n{N}_s{SEMILLA}"
rng = np.random.default_rng(SEMILLA)
F = "data/fuentes_publicas/"

real = pd.read_csv("data/private/muestra_real_v2.csv", dtype={"cnae": str})
prov = pd.read_csv(F + "ine_dirce_2024_provincia_estrato.csv", sep=";", dtype={"cod": str})
div = pd.read_csv(F + "ine_dirce_2024_250a999_por_division.csv")
rangos = pd.read_csv(F + "ine_facturacion_por_ocupado_2023.csv")
rangos["sec"] = rangos.seccion.str.split().str[0]

# Secciones con rango de facturación calculable (A, F, K, L quedan fuera: DECISIÓN documentada)
SECCIONES = [s for s in rangos.sec if s in set(div.seccion)]

# ---------------------------------------------------------------------------
# 1. EMPRESAS
# ---------------------------------------------------------------------------
# DATO (INE): provincia, según empresas de 200-999 asalariados
prov["peso"] = prov.de_200_a_249 + prov.de_250_a_999
provincia = rng.choice(prov.provincia, size=N, p=prov.peso / prov.peso.sum())

# DATO (INE): sector, según empresas de 250-999 asalariados por sección
peso_sec = div[div.seccion.isin(SECCIONES)].groupby("seccion").n.sum()
sector = rng.choice(peso_sec.index, size=N, p=peso_sec / peso_sec.sum())

# DATO (muestra real): CNAE concreto dentro de cada sección; si no hay empresas reales, una división del INE
cnae = []
for s in sector:
    pool = real.loc[real.sec == s, "cnae"]
    if len(pool):
        cnae.append(rng.choice(pool.values))
    else:
        d = div[div.seccion == s]
        cnae.append(f"{int(rng.choice(d.division, p=d.n / d.n.sum())):02d}00")

# HIPÓTESIS: plantilla uniforme 250-300 (el dato real es de pago, nivel 2)
empleados = rng.integers(250, 301, size=N)

# ESTIMACIÓN: facturación = empleados x ventas por ocupado del sector (INE) x factor de la muestra real.
# El factor (log-normal) sale de comparar la facturación real de la muestra con la esperada por el INE.
vpo = rangos.set_index("sec")["eur_por_ocupado_250mas"]
ratio = np.log(real.facturacion_estimada / (vpo.reindex(real.sec).values * 275))
ratio = ratio[np.isfinite(ratio)]
base = empleados * vpo.reindex(sector).values
facturacion = base * np.exp(rng.normal(ratio.mean(), ratio.std(), N))
# DECISIÓN: la facturación debe caer en la ventana del sector (misma regla que define "en rango" en la muestra
# real); los valores fuera se vuelven a sortear, sin recortar, para no crear picos en los límites.
fmin = rangos.set_index("sec")["fact_min_Meur"].reindex(sector).values * 1e6
fmax = rangos.set_index("sec")["fact_max_Meur"].reindex(sector).values * 1e6
fuera = (facturacion < fmin) | (facturacion > fmax)
while fuera.any():
    facturacion[fuera] = base[fuera] * np.exp(rng.normal(ratio.mean(), ratio.std(), fuera.sum()))
    fuera = (facturacion < fmin) | (facturacion > fmax)
facturacion = np.round(facturacion, -3)

# DATO (fichas): crecimiento y signo del resultado, remuestreados con ruido. Recorte -50/+120 %: DECISIÓN
crec = real.var_ventas_2025.dropna().clip(-50, 120).values
crecimiento = np.round(rng.choice(crec, N) + rng.normal(0, 2, N), 2)
resultado_positivo = rng.random(N) < (real.resultado_signo == "positivo").mean()
margen = (real.resultado_eur / real.facturacion_estimada).dropna()
margen = margen[margen.abs() < 0.5].abs().values
resultado = np.round(np.where(resultado_positivo, 1, -1) * rng.choice(margen, N) * facturacion, -3)

forma = rng.choice(real.forma_juridica.dropna().values, N)  # DATO (fichas)

empresas = pd.DataFrame({
    "empresa_id": np.arange(1, N + 1),
    "dominio": [f"empresa-{i:04d}.example" for i in range(1, N + 1)],
    "provincia": provincia, "sector": sector, "cnae": cnae, "forma_juridica": forma,
    "empleados": empleados, "facturacion": facturacion,
    "crecimiento_ventas": crecimiento, "resultado_ejercicio": resultado,
})
empresas["facturacion_por_empleado"] = (empresas.facturacion / empresas.empleados).round(0)

# ---------------------------------------------------------------------------
# 2. SEÑALES: perfil técnico real remuestreado
# ---------------------------------------------------------------------------
COLS = ["proveedor_correo", "pasarela", "grupo_hornet", "spf_existe", "spf_estricto", "spf_incluye_m365",
        "spf_incluye_google", "m365_verificado", "dmarc_politica", "autodiscover", "intune", "teams", "tenant_tipo",
        # Añadidas el 10/12/2026 (al final, sin tocar las anteriores)
        "adfs", "sharepoint_posible", "dmarc_pct", "spf_n_servicios", "spf_servicios_seguridad",
        "grupo_hornet_spf", "competidor_awareness", "competidor_dmarc"]
perf = real.dropna(subset=["proveedor_correo"])
glob = perf.proveedor_correo.value_counts(normalize=True)
filas = []
for s in sector:
    loc = perf.loc[perf.sec == s, "proveedor_correo"].value_counts()
    p = loc.reindex(glob.index, fill_value=0) + 3 * glob  # DECISIÓN: peso 3 del reparto global
    pv = rng.choice(p.index, p=p / p.sum())
    cand = perf[perf.proveedor_correo == pv]
    filas.append(cand.iloc[int(rng.integers(len(cand)))][COLS])  # DATO: perfil de una empresa real
senales = pd.DataFrame(filas).reset_index(drop=True)
senales.insert(0, "empresa_id", empresas.empresa_id)
for c in ["grupo_hornet", "spf_existe", "spf_estricto", "spf_incluye_m365", "spf_incluye_google",
          "m365_verificado", "intune", "teams", "adfs", "sharepoint_posible", "grupo_hornet_spf",
          "competidor_awareness", "competidor_dmarc"]:
    senales[c] = senales[c].map({True: True, False: False, "True": True, "False": False,
                                 "true": True, "false": False})

# ---------------------------------------------------------------------------
# 3. VARIABLES OCULTAS (HIPÓTESIS): mueven el embudo simulado, nunca entran al modelo
# ---------------------------------------------------------------------------
z = lambda x: (x - np.mean(x)) / np.std(x)
sig = lambda x: 1 / (1 + np.exp(-np.asarray(x, dtype=float)))
b = lambda c: senales[c].fillna(False).astype(float)

presupuesto_ti = 0.5 * z(np.log(facturacion)) + 0.3 * z(crecimiento) + 0.4 * resultado_positivo + rng.normal(0, 0.6, N)
madurez = 0.6 * senales.dmarc_politica.isin(["reject", "quarantine"]) + 0.3 * b("spf_estricto") \
    + 0.5 * (senales.proveedor_correo == "pasarela") + rng.normal(0, 0.5, N)
# Las compras de la v2 (logit con coeficientes a mano) se sustituyen por el embudo de generar_embudo.py (reglas de Ciber x tasas).

ocultas = pd.DataFrame({"empresa_id": empresas.empresa_id,
                        "presupuesto_ti": np.round(presupuesto_ti, 3), "madurez_seguridad": np.round(madurez, 3)})

os.makedirs(SALIDA, exist_ok=True)
empresas.to_csv(f"{SALIDA}/empresas.csv", index=False)
senales.to_csv(f"{SALIDA}/senales.csv", index=False)
ocultas.to_csv(f"{SALIDA}/variables_ocultas.csv", index=False)
print("Generadas", N, "empresas | muestra real usada:", len(real))
