"""Lee facturas UTE cargadas a mano o transcriptas en una planilla CSV.

Columnas: id, cuenta, tarifa, tension_v, periodo_ini, periodo_fin (AAAA-MM-DD),
pc_<tramo>, pmax_<tramo>, kwh_punta, kwh_llano, kwh_valle, kvarh_q1, kvarh_q4,
c_<concepto>_cantidad, c_<concepto>_precio, c_<concepto>_importe,
total_conceptos_energeticos, otros_conceptos, otros_conceptos_cuenta, otros_conceptos_cuenta_detalle.
Una celda vacía es "no impreso" (None), nunca cero.
"""
from __future__ import annotations

import csv
import datetime as dt
import re
from pathlib import Path
from typing import List, Optional

from core.tarifa.factura_ute import Concepto, FacturaUTE

_NUMERICAS = ("pc_", "pmax_", "kwh_", "c_")
_CONCEPTO = re.compile(r"^c_(.+)_(cantidad|precio|importe)$")


def _num(s: Optional[str]) -> Optional[float]:
    s = (s or "").strip()
    return float(s) if s else None


def leer_facturas_csv(ruta: Path | str, origen: str = "foto transcripta") -> List[FacturaUTE]:
    ruta = Path(ruta)
    facturas = []
    with open(ruta, encoding="utf-8-sig", newline="") as f:
        for fila in csv.DictReader(f):
            pc, pmax, kwh, partes = {}, {}, {}, {}
            for col, valor in fila.items():
                if not col.startswith(_NUMERICAS):
                    continue
                v = _num(valor)
                if col.startswith("pc_") and v is not None:
                    pc[col[3:]] = v
                elif col.startswith("pmax_") and v is not None:
                    pmax[col[5:]] = v
                elif col.startswith("kwh_") and col != "kwh_total_impreso" and v is not None:
                    kwh[col[4:]] = v
                m = _CONCEPTO.match(col)
                if m and v is not None:
                    partes.setdefault(m.group(1), {})[m.group(2)] = v
            conceptos = {k: Concepto(importe=d["importe"], cantidad=d.get("cantidad"), precio=d.get("precio"))
                         for k, d in partes.items() if "importe" in d}
            otros = {}
            if _num(fila.get("otros_conceptos")):
                otros["otros conceptos"] = _num(fila["otros_conceptos"])
            if _num(fila.get("otros_conceptos_cuenta")):
                otros[(fila.get("otros_conceptos_cuenta_detalle") or "otros de la cuenta").strip()] = \
                    _num(fila["otros_conceptos_cuenta"])
            facturas.append(FacturaUTE(
                id=fila["id"], cuenta=fila["cuenta"], tarifa=fila["tarifa"].strip(),
                periodo_ini=dt.date.fromisoformat(fila["periodo_ini"]),
                periodo_fin=dt.date.fromisoformat(fila["periodo_fin"]),
                pc=pc, pmax=pmax, kwh=kwh,
                kvarh_q1=_num(fila.get("kvarh_q1")), kvarh_q4=_num(fila.get("kvarh_q4")),
                conceptos=conceptos, total_conceptos=_num(fila.get("total_conceptos_energeticos")),
                origen=origen, fuente=ruta.name, tension_v=_num(fila.get("tension_v")), otros=otros,
            ))
    return facturas
