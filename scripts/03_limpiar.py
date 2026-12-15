"""limpiar.py (v2, 14/12/2026) - Construye empresas_modelo.csv a partir de empresas + senales + compras.

Uso:  python3 -I limpiar.py CARPETA_ENTRADA CARPETA_SALIDA
Entrada: empresas.csv, senales.csv, embudo.csv (NO usa variables_ocultas.csv: nunca entra al modelo).
Salida:  empresas_modelo.csv, diccionario_empresas_modelo.csv, informe_limpieza.csv

Cambios respecto a la v1 (11/12):
  - Plan 4 sigue la regla de Ciber: TP + Backup + (Awareness o Permission o DMARC). Antes no exigia Backup.
  - Nombres normalizados como en el JSON (sin_dmarc, managed, federated, unknown, desconocido).
  - dmarc_pct queda VACIO cuando no hay DMARC (antes 0, que se confundia con "DMARC al 0 %").
  - empleados y facturacion_por_empleado pasan a HIPOTESIS y salen de las variables del modelo.
  - sharepoint_posible sale del modelo (decision del equipo, decisiones.md).
Para las etiquetas nuevas (reglas de Ciber x tasa, resultados_llamadas simulados) solo cambia el paso 7.

Cambios v3 (14/12):
  - Columnas nuevas desde notas_ciber_y_probabilidades.csv: nota_ciber_nba y llamar.
  - rol 'feature' = las 3 del nucleo; las otras senales pasan a 'feature_amplia' (ver README).
"""
import sys, os
import numpy as np, pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

IN, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
log = []
def reg(paso, detalle, n=""): log.append({"paso": paso, "detalle": detalle, "filas_afectadas": n})

e = pd.read_csv(os.path.join(IN, "empresas.csv"), dtype={"cnae": str})
s = pd.read_csv(os.path.join(IN, "senales.csv"))
c = pd.read_csv(os.path.join(IN, "embudo.csv"))
# Solo notas y estado: p_reunion/p_oportunidad/p_ganada son la probabilidad VERDADERA del generador (FUGA).
nc = pd.read_csv(os.path.join(IN, "notas_ciber_y_probabilidades.csv"))
nc = nc[["empresa_id", "estado"] + [x for x in nc.columns if x.startswith("nota_")]]
assert e.empresa_id.is_unique and s.empresa_id.is_unique and c.empresa_id.is_unique and nc.empresa_id.is_unique
assert set(e.empresa_id) == set(s.empresa_id) == set(c.empresa_id) == set(nc.empresa_id)

# 1. PERFIL TECNICO (sobre las senales originales, antes de limpiar).
#    Las senales se copian de ~270 empresas reales: muchas filas tienen el MISMO perfil. Si una cae en train y otra en
#    test, el modelo "ve" en train lo que evalua. perfil_id permite repartir por perfil.
cols_sig = [x for x in s.columns if x != "empresa_id"]
firma = s[cols_sig].fillna("NA").astype(str).apply("|".join, axis=1)
s["perfil_id"] = firma.factorize()[0] + 1
reg("1 perfil_id", "una id por combinacion unica de las 21 senales tecnicas", s.perfil_id.nunique())

# 2. CNAE como texto de 4 cifras (como entero perdia el cero inicial: 0700 -> 700) + division
e["cnae"] = e.cnae.str.zfill(4)
e["cnae_division"] = e.cnae.str[:2]
reg("2 cnae", "texto de 4 cifras con ceros + division", int((e.cnae.str[0] == "0").sum()))

# 3. Sectores con <20 filas -> 'otros' (un fold puede quedarse con todos y no se aprende nada)
cnt = e.sector.value_counts()
raros = cnt[cnt < 20].index.tolist()
e["sector_agrupado"] = e.sector.where(~e.sector.isin(raros), "otros")
reg("3 sectores raros", f"{raros} -> 'otros' (<20 filas)", int(e.sector.isin(raros).sum()))

# 4. NORMALIZAR NOMBRES como en el JSON hacia Full Stack (skill del equipo)
n = int((s.proveedor_correo == "error").sum())
s["proveedor_correo"] = s.proveedor_correo.replace({"error": "desconocido"})
reg("4a proveedor_correo", "'error' -> 'desconocido' (fallo de consulta DNS)", n)
n = int((s.dmarc_politica == "missing").sum())
s["dmarc_politica"] = s.dmarc_politica.replace({"missing": "sin_dmarc"})
reg("4b dmarc_politica", "'missing' -> 'sin_dmarc'", n)
s["tenant_tipo"] = s.tenant_tipo.str.lower()
reg("4c tenant_tipo", "Managed/Federated/Unknown -> managed/federated/unknown", len(s))

# 5. NULOS ESTRUCTURALES: el nulo SIGNIFICA algo; imputar con media o moda mentiria.
n = int(s.pasarela.isna().sum()); s["pasarela"] = s.pasarela.fillna("ninguna")
reg("5a pasarela", "nulo = no tiene filtro de seguridad -> 'ninguna'", n)
n = int(s.spf_servicios_seguridad.isna().sum()); s["spf_servicios_seguridad"] = s.spf_servicios_seguridad.fillna("ninguno")
reg("5b spf_servicios_seguridad", "nulo = ningun proveedor de seguridad en el SPF -> 'ninguno'", n)
# dmarc_pct: se DEJA vacio cuando no hay DMARC. Un 0 se confundiria con "DMARC aplicado al 0 % del correo".
n = int(s.dmarc_pct.isna().sum())
assert (s.dmarc_pct.isna() == (s.dmarc_politica == "sin_dmarc")).all()
reg("5c dmarc_pct", "vacio cuando dmarc_politica = sin_dmarc (se mantiene el nulo)", n)
n = int(s.spf_estricto.isna().sum())
for col in ["spf_estricto", "spf_incluye_m365", "spf_incluye_google"]:
    s[col] = s[col].map({True: True, False: False, "True": True, "False": False}).fillna(False).astype(bool)
reg("5d spf_*", "nulo = no tiene SPF -> False", n)
s["spf_n_servicios"] = s.spf_n_servicios.fillna(0)

# 6. CLIENTES YA EXISTENTES del grupo (Hornetsecurity/Proofpoint). El generador les pone compras=0, asi que
#    serian "negativos falsos". Se marcan (no se borran: la app debe poder decir "ya es cliente del grupo").
grp = lambda x: x.astype(str).str.contains("proofpoint|hornetsecurity", case=False)
crit = {"grupo_hornet (MX)": s.grupo_hornet.astype(bool), "grupo_hornet_spf (SPF)": s.grupo_hornet_spf.astype(bool),
        "pasarela hornet/proofpoint": grp(s.pasarela), "spf_servicios_seguridad hornet/proofpoint": grp(s.spf_servicios_seguridad)}
excl = np.zeros(len(s), bool)
for k, v in crit.items():
    reg("6 exclusion", f"criterio: {k}", int(v.sum())); excl |= v.values
s["excluir_entrenamiento"] = excl
s["motivo_exclusion"] = np.where(excl, "ya usa Hornet/Proofpoint", "")
reg("6 exclusion", "TOTAL excluidas del entrenamiento (union de criterios)", int(excl.sum()))

# 7. ETIQUETAS = embudo de llamadas SIMULADO (embudo.csv, generado por generar_embudo.py: reglas de Ciber x tasas, HIPOTESIS).
#    Objetivo del modelo: reunion_conseguida. El resto del embudo (oportunidad, venta, plan, importe) NO es variable del modelo:
#    se usa despues para prob_venta = P(reunion) x P(oportunidad) x P(ganar) y para el valor esperado.
assert set(c.columns) >= {"reunion_conseguida", "oportunidad_abierta", "venta_ganada", "plan_vendido", "importe_relativo", "etapa_final"}
assert (c.oportunidad_abierta <= c.reunion_conseguida).all() and (c.venta_ganada <= c.oportunidad_abierta).all(), "embudo incoherente"
reg("7 etiquetas", "reunion_conseguida / oportunidad_abierta / venta_ganada (simuladas)", int(c.reunion_conseguida.sum()))

# 7b. Variable observable derivada del sector (NIS2/ENS): obligacion_normativa (misma definicion de 'sector sensible' que Ciber)
e["obligacion_normativa"] = (e.sector.isin(["Q", "P"]) | e.cnae.str.zfill(4).str[:2].isin(["64", "65", "66", "69"])).astype(bool)
reg("7b obligacion_normativa", "True si sector Q/P o CNAE 64/65/66/69 (HIPOTESIS: NIS2/ENS)", int(e.obligacion_normativa.sum()))
assert not e.cnae.str.zfill(4).str[:2].isin(["62", "63", "84"]).any(), "el sector IT y la AAPP (CNAE 62/63/84) deben haberse quitado antes (generar_embudo.py)"

# 7c. Nota del NBA (la maxima de las 6) y si Ciber manda llamar.
notas = [x for x in nc.columns if x.startswith("nota_")]
nc["nota_ciber_nba"] = nc[notas].max(axis=1).astype(int)
nc["llamar"] = nc.estado == "llamar"
reg("7c notas Ciber", "nota_ciber_nba = maxima de las 6 notas (la del NBA); llamar = estado 'llamar'", int(nc.llamar.sum()))

# 8. UNION de las tablas (una fila por empresa)
m = e.merge(s, on="empresa_id").merge(c, on="empresa_id").merge(nc[["empresa_id", "nota_ciber_nba", "llamar"]], on="empresa_id")
assert len(m) == len(e)

# 9. VALIDACION POR PERFIL: StratifiedGroupKFold. Un perfil_id va siempre al mismo fold.
m["fold"] = -1
ok = ~m.excluir_entrenamiento
sk = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
idx = np.where(ok)[0]
for k, (_, te) in enumerate(sk.split(idx, m.loc[ok, "reunion_conseguida"], m.loc[ok, "perfil_id"])):
    m.loc[idx[te], "fold"] = k
assert m[ok].groupby("perfil_id").fold.nunique().max() == 1, "un perfil aparece en mas de un fold"
reg("9 folds", "5 folds agrupados por perfil_id; ningun perfil esta en 2 folds", int(ok.sum()))

# 10. Orden de columnas y comprobaciones
orden = ["empresa_id", "dominio", "perfil_id", "fold", "excluir_entrenamiento", "motivo_exclusion",
         "provincia", "sector", "sector_agrupado", "cnae", "cnae_division", "forma_juridica", "empleados", "facturacion",
         "crecimiento_ventas", "resultado_ejercicio", "facturacion_por_empleado",
         "proveedor_correo", "pasarela", "spf_existe", "spf_estricto", "spf_incluye_m365", "spf_incluye_google",
         "m365_verificado", "dmarc_politica", "dmarc_pct", "autodiscover", "intune", "teams", "tenant_tipo", "adfs",
         "sharepoint_posible", "spf_n_servicios", "spf_servicios_seguridad", "competidor_awareness", "competidor_dmarc",
         "grupo_hornet", "grupo_hornet_spf",
         "obligacion_normativa", "nota_ciber_nba", "llamar",
         "reunion_conseguida", "oportunidad_abierta", "venta_ganada", "plan_vendido", "importe_relativo", "etapa_final"]
m = m[orden]
assert m.drop(columns=["motivo_exclusion", "dmarc_pct"]).isna().sum().sum() == 0, "quedan nulos inesperados"
assert m.dmarc_pct.isna().sum() == (m.dmarc_politica == "sin_dmarc").sum()
m.to_csv(os.path.join(OUT, "empresas_modelo.csv"), index=False)
pd.DataFrame(log).to_csv(os.path.join(OUT, "informe_limpieza.csv"), index=False)

# 11. DICCIONARIO (rol: id | validacion | exclusion | filtro | feature | feature_amplia | feature_alt | hipotesis |
#     NO_USAR | objetivo | auxiliar)
D = [
 ("empresa_id","entero","id","Identificador de fila","-"),
 ("dominio","texto","id","Dominio de la empresa. En el sintetico es ficticio (.example)","-"),
 ("perfil_id","entero","validacion","Id del perfil tecnico (empresas con las mismas senales comparten id)","NO es variable del modelo; solo para repartir train/test"),
 ("fold","entero","validacion","Fold 0-4; -1 = excluida del entrenamiento","NO es variable del modelo"),
 ("excluir_entrenamiento","booleano","exclusion","True si ya usa Hornet/Proofpoint","Filtrar antes de entrenar"),
 ("motivo_exclusion","texto","exclusion","Motivo de la exclusion (vacio si no se excluye)","-"),
 ("provincia","categoria","feature_amplia","Provincia de la sede","one-hot o codificacion ordinal con minimo de frecuencia"),
 ("sector","categoria","feature_alt","Seccion CNAE original","Usar sector_agrupado"),
 ("sector_agrupado","categoria","feature_amplia","Seccion CNAE; B, D y L agrupados en 'otros'","one-hot"),
 ("cnae","texto","auxiliar","CNAE de 4 cifras (texto)","Demasiado fino; usar cnae_division"),
 ("cnae_division","texto","feature_amplia","2 primeras cifras del CNAE","agrupar las poco frecuentes"),
 ("forma_juridica","categoria","feature_amplia","SA, SL, cooperativa...","agrupar las poco frecuentes"),
 ("empleados","entero","hipotesis","HIPOTESIS: uniforme 250-300 en el sintetico (el dato real es de pago)","Fuera del modelo salvo que el generador lo use"),
 ("facturacion","numero","feature","Ventas anuales en euros","aplicar log"),
 ("crecimiento_ventas","numero","feature_amplia","% de variacion de ventas","numerica"),
 ("resultado_ejercicio","numero","feature_amplia","Beneficio/perdida en euros","usar el signo (resultado_positivo)"),
 ("facturacion_por_empleado","numero","hipotesis","HIPOTESIS: facturacion / empleados inventados; corr 0,998 con facturacion (en log)","Fuera del modelo: no aporta informacion real"),
 ("proveedor_correo","categoria","feature_amplia","m365 / google / pasarela / otro / sin_mx / desconocido","one-hot"),
 ("pasarela","categoria","feature_amplia","Filtro de seguridad de correo o 'ninguna'","Las filas proofpoint/hornetsecurity estan excluidas"),
 ("spf_existe","booleano","feature_amplia","Tiene registro SPF","-"),
 ("spf_estricto","booleano","feature_amplia","SPF termina en -all (False si no hay SPF)","-"),
 ("spf_incluye_m365","booleano","feature_amplia","SPF autoriza a Microsoft","-"),
 ("spf_incluye_google","booleano","feature_amplia","SPF autoriza a Google","-"),
 ("m365_verificado","booleano","feature_amplia","Dominio verificado en Microsoft 365","-"),
 ("dmarc_politica","categoria","feature_amplia","sin_dmarc / none / quarantine / reject","one-hot u ordinal"),
 ("dmarc_pct","numero","feature_amplia","% de correo al que aplica DMARC; VACIO si sin_dmarc","en el modelo: rellenar con 0 junto a dmarc_politica"),
 ("autodiscover","categoria","feature_amplia","m365 / propio / no_existe","one-hot"),
 ("intune","booleano","feature_amplia","Gestiona equipos con Intune","-"),
 ("teams","booleano","feature_amplia","Usa Teams/Skype empresarial","-"),
 ("tenant_tipo","categoria","feature_amplia","managed / federated / unknown","one-hot"),
 ("adfs","booleano","feature_amplia","Tiene ADFS (identidad en sus instalaciones)","-"),
 ("sharepoint_posible","booleano","NO_USAR","Posible sitio SharePoint (aproximado)","Descartada del modelo (decisiones.md)"),
 ("spf_n_servicios","entero","feature_amplia","N de servicios autorizados en el SPF","-"),
 ("spf_servicios_seguridad","texto","feature_alt","Proveedor de seguridad en el SPF o 'ninguno'","Derivar una booleana 'usa_otro_proveedor_seguridad'"),
 ("competidor_awareness","booleano","feature_amplia","Usa KnowBe4 (pocos casos)","-"),
 ("competidor_dmarc","booleano","feature_amplia","Usa Valimail/OnDMARC (pocos casos)","-"),
 ("grupo_hornet","booleano","NO_USAR","MX por Hornet/Proofpoint (ya cliente)","FUGA: define la exclusion"),
 ("grupo_hornet_spf","booleano","NO_USAR","Hornet/Proofpoint en el SPF","FUGA: define la exclusion"),
 ("obligacion_normativa","booleano","feature","Sector con obligacion normativa (NIS2/ENS): Q, P o CNAE 64/65/66/69","HIPOTESIS derivada del sector; observable"),
 ("nota_ciber_nba","entero","feature","Nota de Ciber (0-100) del producto recomendado (NBA) = la maxima de las 6 (reglas_ciber.py)","numerica; nucleo del modelo"),
 ("llamar","booleano","filtro","True si Ciber manda llamar (estado = llamar)","Se entrena y se puntua SOLO con llamar = True; fuera, P(reunion) = 0"),
 ("reunion_conseguida","0/1","objetivo","1 si la llamada consigue reunion (objetivo del modelo). SIMULADA","HIPOTESIS: reglas de Ciber x tasa; con llamadas reales = resultado real"),
 ("oportunidad_abierta","0/1","auxiliar","1 si tras la reunion se abre oportunidad. SIMULADA","Para prob_venta; NO es variable del modelo"),
 ("venta_ganada","0/1","auxiliar","1 si la oportunidad se gana. SIMULADA","Para prob_venta; NO es variable del modelo"),
 ("plan_vendido","0/1/3/4","auxiliar","Plan de la regla de Ciber si se gana (0 = no vendido o producto suelto)","NO es variable del modelo"),
 ("importe_relativo","numero","auxiliar","Importe relativo de la venta (plan 1 = 1). HIPOTESIS: sin precios de Hornet","NO es variable del modelo"),
 ("etapa_final","texto","auxiliar","no_llamar / sin_reunion / reunion_sin_oportunidad / oportunidad_perdida / ganada","NO es variable del modelo"),
]
assert [d[0] for d in D] == list(m.columns), set(m.columns) ^ {d[0] for d in D}
pd.DataFrame(D, columns=["variable", "tipo", "rol", "descripcion", "tratamiento"]).to_csv(
    os.path.join(OUT, "diccionario_empresas_modelo.csv"), index=False)

print(pd.DataFrame(log).to_string())
print(m.shape)
print("embudo (no excluidas):", m[ok][["reunion_conseguida", "oportunidad_abierta", "venta_ganada"]].sum().to_dict(), "de", int(ok.sum()))
print("variables del modelo (rol=feature):", [d[0] for d in D if d[2] == "feature"], "| feature_amplia:", sum(1 for d in D if d[2] == "feature_amplia"))
