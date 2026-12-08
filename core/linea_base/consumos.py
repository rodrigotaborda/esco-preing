"""Consumos por energético y su línea base anual.

Cada registro es un período (una factura, una compra del mes o un total anual) de un suministro.
Cantidad e importe son independientes: si el cliente solo da el gasto en pesos, la cantidad queda
[A CONFIRMAR] y el importe igual entra en la línea base.

Meses de un registro: si el período dura más de 45 días, todos los meses que cubre; si no, el mes
de la fecha de fin (las facturas UTE van del último día de un mes al último del siguiente).

Línea base anual (regla por energético en config/energeticos.yaml):
  ultimos_12_meses: los 12 meses que terminan en el último mes con dato, completos para cada
                    suministro. Si falta alguno, [A CONFIRMAR] y se dice cuántos faltan.
  promedio_anios_completos: promedio de los años calendario con los 12 meses informados.
"""
from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from core.origen import CONFIANZAS, ORIGENES, Dato
from core.linea_base.energeticos import Energetico

DIAS_REGISTRO_MENSUAL = 45
Mes = Tuple[int, int]


@dataclass(frozen=True)
class RegistroConsumo:
    suministro: str
    energetico: str
    periodo_ini: dt.date
    periodo_fin: dt.date
    cantidad: Optional[float]
    importe: Optional[float]          # $ tal como lo informa la fuente
    con_iva: Optional[bool]           # None = no se sabe si el importe incluye IVA
    origen: str
    confianza: str
    fuente: str = ""

    def __post_init__(self):
        if self.origen not in ORIGENES or self.confianza not in CONFIANZAS:
            raise ValueError(f"Registro {self.energetico} {self.periodo_fin}: origen o confianza no válidos")
        if self.periodo_fin < self.periodo_ini:
            raise ValueError(f"Registro {self.energetico}: período al revés")

    def meses(self) -> List[Mes]:
        if (self.periodo_fin - self.periodo_ini).days <= DIAS_REGISTRO_MENSUAL:
            return [(self.periodo_fin.year, self.periodo_fin.month)]
        ini = self.periodo_ini + dt.timedelta(days=1)
        out, (a, m) = [], (ini.year, ini.month)
        while (a, m) <= (self.periodo_fin.year, self.periodo_fin.month):
            out.append((a, m))
            a, m = (a + 1, 1) if m == 12 else (a, m + 1)
        return out


def _confianza_min(confianzas: Iterable[str]) -> str:
    orden = {c: i for i, c in enumerate(CONFIANZAS)}   # alta, media, baja
    return max(confianzas, key=lambda c: orden[c], default="baja")


def _resumir(fuentes: List[str], maximo: int = 3) -> str:
    if len(fuentes) <= maximo:
        return "; ".join(fuentes)
    return "; ".join(fuentes[:maximo]) + f"; y {len(fuentes) - maximo} fuentes más"


def _mes_menos(mes: Mes, n: int) -> Mes:
    k = mes[0] * 12 + mes[1] - 1 - n
    return (k // 12, k % 12 + 1)


@dataclass
class LineaBaseEnergetico:
    energetico: Energetico
    cantidad: Dato           # por año
    importe: Dato            # $ por año
    periodo: str
    detalle: Dict[str, float] = field(default_factory=dict)   # total por año o ventana usada
    avisos: List[str] = field(default_factory=list)
    importe_con_iva: Optional[bool] = False   # None: [A CONFIRMAR] si los importes incluyen IVA

    @property
    def kwh(self) -> Dato:
        """Energía final por año (cantidad x poder calorífico)."""
        e = self.energetico
        if not e.es_energia:
            return Dato(0.0, "kWh/año", "calculado", "alta", "no es un energético")
        if self.cantidad.falta:
            return Dato.a_confirmar("kWh/año", f"falta la cantidad de {e.nombre}")
        if e.kwh_por_unidad is None:
            return Dato.a_confirmar("kWh/año", f"falta el poder calorífico de {e.nombre}")
        origen = self.cantidad.origen if e.kwh_por_unidad == 1.0 else "calculado"
        return Dato(self.cantidad.valor * e.kwh_por_unidad, "kWh/año", origen, self.cantidad.confianza,
                    f"{self.cantidad.fuente}; PCI {e.fuente}")


def _base(regs: Sequence[RegistroConsumo], campo: str, e: Energetico, unidad: str) -> Tuple[Dato, str, Dict[str, float], List[str]]:
    con = [r for r in regs if getattr(r, campo) is not None]
    if not con:
        return Dato.a_confirmar(unidad, f"{campo} no informada" if campo == "cantidad" else f"{campo} no informado"), "", {}, []
    por_mes: Dict[Mes, float] = defaultdict(float)
    cubiertos: Dict[str, Set[Mes]] = defaultdict(set)
    for r in con:
        ms = r.meses()
        for m in ms:
            por_mes[m] += getattr(r, campo) / len(ms)   # un registro anual se reparte parejo entre sus meses
            cubiertos[r.suministro].add(m)
    suministros = sorted(cubiertos)
    origen = "real" if all(r.origen == "real" for r in con) else "calculado"
    conf = _confianza_min(r.confianza for r in con)
    fuentes = _resumir(sorted({r.fuente for r in con if r.fuente}))
    iva = {r.con_iva for r in con if campo == "importe"}
    avisos = []
    if campo == "importe" and iva != {False}:
        avisos.append(f"{e.nombre}: importe con IVA" if iva == {True}
                      else f"{e.nombre}: [A CONFIRMAR] si los importes incluyen IVA")

    if e.base_anual == "ultimos_12_meses":
        ultimo = max(por_mes)
        ventana = [_mes_menos(ultimo, n) for n in range(11, -1, -1)]
        faltan = {s: [m for m in ventana if m not in cubiertos[s]] for s in suministros}
        n_faltan = max(len(v) for v in faltan.values())
        periodo = f"{ventana[0][1]:02d}/{ventana[0][0]} a {ultimo[1]:02d}/{ultimo[0]}"
        if n_faltan:
            tiene = 12 - n_faltan
            motivo = f"hay {tiene} meses, faltan {n_faltan} para 12"
            parcial = {f"{m[1]:02d}/{m[0]}": round(por_mes[m], 2) for m in ventana if m in por_mes}
            return Dato.a_confirmar(unidad, motivo), periodo, parcial, [f"{e.nombre} ({campo}): {motivo}"]
        total = sum(por_mes[m] for m in ventana)
        return Dato(round(total, 2), unidad, origen, conf, fuentes), periodo, {periodo: round(total, 2)}, avisos

    anios = sorted({m[0] for m in por_mes})
    completos = [a for a in anios if all((a, mes) in cubiertos[s] for s in suministros for mes in range(1, 13))]
    if not completos:
        motivo = "ningún año calendario completo"
        return Dato.a_confirmar(unidad, motivo), "", {}, [f"{e.nombre} ({campo}): {motivo}"]
    totales = {str(a): round(sum(v for m, v in por_mes.items() if m[0] == a), 2) for a in completos}
    promedio = sum(totales.values()) / len(totales)
    periodo = f"promedio {completos[0]}-{completos[-1]}" if len(completos) > 1 else str(completos[0])
    origen = "real" if len(completos) == 1 and origen == "real" else "calculado"
    return (Dato(round(promedio, 2), unidad, origen, conf, f"{fuentes}; {periodo}"), periodo, totales, avisos)


def linea_base_energetico(registros: Sequence[RegistroConsumo], e: Energetico) -> LineaBaseEnergetico:
    regs = [r for r in registros if r.energetico == e.clave]
    cant, per_c, det_c, av_c = _base(regs, "cantidad", e, f"{e.unidad}/año")
    imp, per_i, det_i, av_i = _base(regs, "importe", e, "$/año")
    periodo = per_c if per_c == per_i or not per_i else (f"cantidad {per_c}; importe {per_i}" if per_c else f"importe {per_i}")
    iva = {r.con_iva for r in regs if r.importe is not None}
    con_iva = True if iva == {True} else (False if iva <= {False} else None)
    return LineaBaseEnergetico(e, cant, imp, periodo, det_c or det_i, av_c + av_i, con_iva)


def registros_desde_facturas_ute(facturas) -> List[RegistroConsumo]:
    """Electricidad desde las facturas de core/tarifa: kWh y total de conceptos energéticos (sin IVA)."""
    origen_conf = {"pdf": "alta", "foto transcripta": "media", "manual": "media"}
    return [RegistroConsumo(f.cuenta, "electricidad", f.periodo_ini, f.periodo_fin, f.kwh_total, f.total_conceptos,
                            False if f.total_conceptos is not None else None, "real", origen_conf[f.origen],
                            f"factura UTE ({f.origen})") for f in facturas]
