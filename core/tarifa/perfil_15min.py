"""Curva de carga que entrega UTE (CSV cada 15 min u horario).

Portado de ref/preing_esco/scripts/perfil_15min.py.
Formato (separador ;): Fecha Hora;Energia Activa Entrante kWh;Tipo;Energia Reactiva - Q1 kVArh;Tipo;
Energia Reactiva - Q4 kVArh;Tipo, con fecha "dd-mm-aaaa hh:mm:ss".
El intervalo se detecta por archivo; potencia media del intervalo = kWh / horas.
Si dos archivos se superponen (UTE a veces manda bimensuales), los intervalos repetidos se cuentan una vez.
Tramos (pliego MC/GC): Punta 18-22, Valle 0-7, Llano el resto, todos los días.
"""
from __future__ import annotations

import csv
import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Tuple

FORMATO_FECHA = "%d-%m-%Y %H:%M:%S"


@dataclass(frozen=True)
class Intervalo:
    inicio: dt.datetime
    horas: float
    kwh: float
    q1: float
    q4: float

    @property
    def kw(self) -> float:
        return self.kwh / self.horas


def tramo(ts: dt.datetime, tramos_horarios: dict) -> str:
    """Tramo horario según el pliego (tramos_horarios del JSON: punta [18, 22], valle [0, 7])."""
    h = ts.hour
    if tramos_horarios["valle"][0] <= h < tramos_horarios["valle"][1]:
        return "valle"
    if tramos_horarios["punta"][0] <= h < tramos_horarios["punta"][1]:
        return "punta"
    return "llano"


def leer_archivo(ruta: Path | str) -> List[Intervalo]:
    with open(ruta, encoding="utf-8-sig", newline="") as f:
        filas = [x for x in csv.reader(f, delimiter=";")][1:]
    validas: List[Tuple[dt.datetime, float, float, float]] = []
    for x in filas:
        if len(x) < 6:
            continue
        try:
            validas.append((dt.datetime.strptime(x[0].strip(), FORMATO_FECHA),
                            float(x[1].replace(",", ".")), float(x[3].replace(",", ".")),
                            float(x[5].replace(",", "."))))
        except ValueError:
            continue
    if len(validas) < 2:
        return []
    horas = (validas[1][0] - validas[0][0]).total_seconds() / 3600
    if horas <= 0:
        raise ValueError(f"{Path(ruta).name}: no se puede detectar el intervalo de medida")
    return [Intervalo(ts, horas, kwh, q1, q4) for ts, kwh, q1, q4 in validas]


def leer_curva(rutas: Iterable[Path | str]) -> Tuple[List[Intervalo], int]:
    """Intervalos ordenados y sin repetir, y cuántos repetidos se descartaron."""
    todos = sorted((i for r in rutas for i in leer_archivo(r)), key=lambda i: i.inicio)
    vistos, unicos = set(), []
    for i in todos:
        if i.inicio not in vistos:
            vistos.add(i.inicio)
            unicos.append(i)
    return unicos, len(todos) - len(unicos)


def resumen_mensual(intervalos: Sequence[Intervalo], tramos_horarios: dict) -> Dict[str, dict]:
    """Por mes "AAAA-MM": kWh y kW máximo por tramo, QI y QIV (lo que UTE factura)."""
    meses: Dict[str, dict] = {}
    for i in intervalos:
        clave = f"{i.inicio.year}-{i.inicio.month:02d}"
        m = meses.setdefault(clave, {"kwh": {"punta": 0.0, "llano": 0.0, "valle": 0.0},
                                     "kw_max": {"punta": 0.0, "llano": 0.0, "valle": 0.0},
                                     "q1": 0.0, "q4": 0.0, "n": 0})
        tr = tramo(i.inicio, tramos_horarios)
        m["kwh"][tr] += i.kwh
        m["kw_max"][tr] = max(m["kw_max"][tr], i.kw)
        m["q1"] += i.q1
        m["q4"] += i.q4
        m["n"] += 1
    return meses


def maximos_tramo_potencia(kw_max: Dict[str, float], tramos_potencia: Sequence[str]) -> Dict[str, float]:
    """Pasa máximos por tramo horario a tramos de potencia de la tarifa (MC1: punta_llano = max(punta, llano))."""
    return {tp: max(kw_max[t] for t in tp.split("_")) for tp in tramos_potencia}
