"""Regla de certeza v1 (ref/docs/requerimientos.md): rango del ahorro de cada medida según cómo se
estimó, y rango del paquete = suma de mínimos y de máximos después de interacciones.

Tipos: tarifaria_facturas, tarifaria_sin_facturas, fisica_datos, r7, porcentaje_gasto.
Rango en config/decision.yaml como fracción del esperado. null = [A CONFIRMAR], salvo en la
tarifaria con facturas, que usa el rango que calcula la propia medida.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Sequence

from core.origen import Dato
from core.parametros import Parametros
from core.medidas.base import Medida
from core.medidas.paquete import LineaPaquete, sumar_datos

TIPOS = ("tarifaria_facturas", "tarifaria_sin_facturas", "fisica_datos", "r7", "porcentaje_gasto")


@dataclass
class RangoMedida:
    id: str
    tipo: str
    esperado: Dato
    minimo: Dato
    maximo: Dato

    @property
    def definido(self) -> bool:
        return not (self.esperado.falta or self.minimo.falta or self.maximo.falta)


def tipo_estimacion(medida: Medida, linea: LineaPaquete) -> str:
    if medida.estimacion == "tarifaria":
        return "tarifaria_facturas" if linea.resultado.ficha.linea_base_cerrada else "tarifaria_sin_facturas"
    if medida.estimacion not in TIPOS:
        raise ValueError(f"{medida.id}: estimación '{medida.estimacion}' no válida; opciones {TIPOS}")
    return medida.estimacion


def rango_medida(medida: Medida, linea: LineaPaquete, cfg: dict, p: Parametros) -> RangoMedida:
    tipo = tipo_estimacion(medida, linea)
    regla = cfg["rangos"][tipo]
    r = tuple(p.r7.rango_ahorro) if regla["rango"] == "parametros" else regla["rango"]
    esp = linea.ahorro_usd
    fid = linea.resultado.ficha.id
    if esp.falta:
        falta = Dato.a_confirmar("USD/año", f"{fid}: sin ahorro esperado")
        return RangoMedida(fid, tipo, esp, falta, falta)
    if r is None:
        mn, mx = linea.ahorro_min_usd, linea.ahorro_max_usd
        if tipo == "tarifaria_facturas" and mn is not None and mx is not None and not (mn.falta or mx.falta):
            return RangoMedida(fid, tipo, esp, mn, mx)
        falta = Dato.a_confirmar("USD/año", f"{fid}: {regla['fuente']}")
        return RangoMedida(fid, tipo, esp, falta, falta)
    fuente = f"{fid}: {r[0]:+.0%} / {r[1]:+.0%} ({regla['fuente']})"
    return RangoMedida(fid, tipo, esp,
                       Dato(esp.valor * (1 + r[0]), "USD/año", "calculado", esp.confianza, fuente),
                       Dato(esp.valor * (1 + r[1]), "USD/año", "calculado", esp.confianza, fuente))


def rangos_paquete(medidas: Sequence[Medida], lineas: Sequence[LineaPaquete], cfg: dict,
                   p: Parametros) -> Dict[str, RangoMedida]:
    """Rango de cada medida que cuenta en el ahorro recurrente (las eventuales y las que no se suman quedan fuera)."""
    por_id = {m.id: m for m in medidas}
    return {l.resultado.ficha.id: rango_medida(por_id[l.resultado.ficha.id], l, cfg, p) for l in lineas if l.cuenta}


def suma_rango(rangos: Sequence[RangoMedida]):
    """(mínimo, máximo) del paquete: suma de mínimos y de máximos; [A CONFIRMAR] si falta alguno."""
    rs: List[RangoMedida] = list(rangos)
    return (sumar_datos([r.minimo for r in rs], "USD/año", "ahorro mínimo del paquete"),
            sumar_datos([r.maximo for r in rs], "USD/año", "ahorro máximo del paquete"))
