"""Logica de negocio COMPARTIDA por todas las versiones de la API. Los routers (api/routers/v1, v2...) solo validan la peticion HTTP,
llaman aqui y dan forma a la respuesta. Una version nueva reutiliza estas funciones y solo cambia lo que necesite."""
import re
from collections import defaultdict

from .esquemas import CeldaMapa, Potencial

# Regex de dominio de la guia de Ciber (apartado 3)
DOMAIN_RE = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


class EntradaNoValida(Exception):
    """Un valor no esta en la lista blanca o no tiene el formato esperado (la API responde 400 generico)."""


class NoEncontrado(Exception):
    """El recurso pedido no existe (la API responde 404 generico)."""


def en_lista(valor, permitidos):
    """Lista blanca: el texto libre solo vale si existe en los datos."""
    if valor is not None and valor not in permitidos:
        raise EntradaNoValida()


def pagina(filas, limit, offset):
    return {"total": len(filas), "limit": limit, "offset": offset, "datos": filas[offset:offset + limit]}


def nota_de(almacen, dominio, producto):
    """Nota del producto pedido o, si no se pide ninguno, la de su nba."""
    punt = almacen.puntuaciones_actuales.get(dominio, {})
    if producto is None:
        reco = almacen.recomendacion_actual.get(dominio)
        producto = reco.nba if reco else None
    p = punt.get(producto)
    return p.nota if p else None


def listar_empresas(almacen, provincia, sector, estado, limit, offset):
    en_lista(provincia, almacen.provincias())
    filas = []
    for dominio in sorted(almacen.empresas):
        e = almacen.empresas[dominio]
        reco = almacen.recomendacion_actual.get(dominio)
        if provincia and e.provincia != provincia:
            continue
        if sector and e.sector != sector:
            continue
        if estado and (reco is None or reco.estado != estado):
            continue
        filas.append(e)
    pag = pagina(filas, limit, offset)
    pag["empresas"] = pag["datos"]  # alias para Full Stack: mismo contenido, anadido al final
    return pag


def ficha(almacen, dominio):
    dominio = dominio.strip().lower().rstrip(".")
    if not DOMAIN_RE.fullmatch(dominio):
        raise EntradaNoValida()
    empresa = almacen.empresas.get(dominio)
    if empresa is None:
        raise NoEncontrado()
    punt = sorted(almacen.puntuaciones_actuales.get(dominio, {}).values(), key=_orden_nota)
    return {"empresa": empresa, "senales": almacen.senal_actual.get(dominio), "puntuaciones": punt,
            "recomendacion": almacen.recomendacion_actual.get(dominio), "avisos": almacen.avisos_por_dominio.get(dominio, [])}


def _orden_nota(p):
    return (-p.nota, p.producto)


def _filtrar_potenciales(a, producto, provincia, sector, segmento, nota_min):
    out = []
    for dominio, reco in a.recomendacion_actual.items():
        if reco.estado != "llamar":
            continue
        e = a.empresas.get(dominio)
        if e is None or (provincia and e.provincia != provincia) or (sector and e.sector != sector):
            continue
        if segmento and reco.segmento != segmento:
            continue
        nota = nota_de(a, dominio, producto)
        if nota is None or nota < nota_min:
            continue
        out.append((e, reco, nota))
    return out


def _orden_potencial(t):
    return (-(t[1].lead_score or 0), t[0].dominio)


def potenciales(almacen, producto, provincia, sector, segmento, nota_min, limit, offset):
    en_lista(producto, almacen.productos())
    en_lista(provincia, almacen.provincias())
    filas = sorted(_filtrar_potenciales(almacen, producto, provincia, sector, segmento, nota_min), key=_orden_potencial)
    datos = [Potencial(empresa=e, recomendacion=r, nota_producto=n) for e, r, n in filas[offset:offset + limit]]
    return {"total": len(filas), "limit": limit, "offset": offset, "datos": datos, "empresas": datos}


def mapa_calor(almacen, producto):
    en_lista(producto, almacen.productos())
    celdas = defaultdict(list)
    for e, reco, nota in _filtrar_potenciales(almacen, producto, None, None, None, 50):
        celdas[(e.provincia, e.sector)].append((reco, nota))
    datos = []
    for (prov, sec) in sorted(celdas):
        c = celdas[(prov, sec)]
        datos.append(CeldaMapa(provincia=prov, sector=sec, empresas_llamar=len(c),
                               segmento_alta=sum(1 for r, _ in c if r.segmento == "alta"),
                               nota_media=round(sum(n for _, n in c) / len(c), 1)))
    return {"producto": producto, "datos": datos}


def _orden_aviso(av):
    return (av.fecha, av.id)


def avisos(almacen, desde, tipo, limit, offset):
    en_lista(tipo, almacen.tipos_aviso())
    filas = [x for x in almacen.tablas["avisos"] if (desde is None or x.fecha >= desde) and (tipo is None or x.tipo == tipo)]
    filas.sort(key=_orden_aviso, reverse=True)
    return pagina(filas, limit, offset)


def predecir(almacen, predictor, datos):
    """Puntua con las reglas de Ciber y el modelo una empresa nueva, a partir de sus senales ya calculadas. Sin peticiones salientes."""
    empresa_in = datos.empresa.model_dump(exclude_none=True) if datos.empresa else {}
    en_lista(empresa_in.get("provincia"), almacen.provincias())
    en_lista(empresa_in.get("forma_juridica"), almacen.formas_juridicas())
    nombres = {"facturacion_eur": "facturacion", "resultado_eur": "resultado_ejercicio"}
    empresa = {nombres.get(k, k): v for k, v in empresa_in.items()}
    senales = datos.senales.model_dump(exclude_none=True)
    return predictor.puntuar(datos.dominio, senales, empresa)
