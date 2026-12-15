"""Carga de las 6 tablas del contrato (data/fullstack/*.json) en memoria al arrancar, con indices por dominio.
No hay base de datos ni consultas: todo se filtra en Python, asi que no hay nada que inyectar (guia de Ciber, 3.1).
Si una fila no cumple el contrato la API no arranca: mejor no servir nada que servir datos rotos."""
import json
from pathlib import Path

from .esquemas import TABLAS


def _clave_senal(fila):
    return fila.escaneado_en


def _clave_reco(fila):
    return fila.calculado_en


def _clave_aviso(fila):
    return (fila.fecha, fila.id)


class Almacen:
    def __init__(self, carpeta: Path):
        self.tablas = {}
        for nombre, modelo in TABLAS.items():
            with open(Path(carpeta) / f"{nombre}.json", encoding="utf-8") as fh:
                filas = json.load(fh)
            self.tablas[nombre] = [modelo(**f) for f in filas]

        self.empresas = {e.dominio: e for e in self.tablas["empresas"]}

        # "Dato actual" segun el contrato: la fila mas reciente de cada dominio
        self.senal_actual = {}
        for s in sorted(self.tablas["senales"], key=_clave_senal):
            self.senal_actual[s.dominio] = s
        self.recomendacion_actual = {}
        for r in sorted(self.tablas["recomendaciones"], key=_clave_reco):
            self.recomendacion_actual[r.dominio] = r

        ultimo = {}
        for p in self.tablas["puntuaciones"]:
            if p.dominio not in ultimo or p.calculado_en > ultimo[p.dominio]:
                ultimo[p.dominio] = p.calculado_en
        self.puntuaciones_actuales = {}
        for p in self.tablas["puntuaciones"]:
            if p.calculado_en == ultimo[p.dominio]:
                self.puntuaciones_actuales.setdefault(p.dominio, {})[p.producto] = p

        self.avisos_por_dominio = {}
        for a in sorted(self.tablas["avisos"], key=_clave_aviso, reverse=True):
            self.avisos_por_dominio.setdefault(a.dominio, []).append(a)

    # Listas de valores que existen en los datos: sirven de lista blanca para validar los filtros
    def provincias(self):
        return {e.provincia for e in self.empresas.values()}

    def productos(self):
        return {p.producto for p in self.tablas["puntuaciones"]}

    def tipos_aviso(self):
        return {a.tipo for a in self.tablas["avisos"]}

    def formas_juridicas(self):
        return {e.forma_juridica for e in self.empresas.values()}
