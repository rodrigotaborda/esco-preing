"""Factura UTE como dato: lo que está impreso, sin interpretar.

Nombres de conceptos (claves de FacturaUTE.conceptos):
  cargo_fijo, potencia_<tramo>, excedente_<tramo>, energia_<tramo>,
  reactiva_k1 (sobre energía punta), reactiva_k2_<tramo> (sobre potencia medida),
  reactiva_k2 (total, cuando la fuente no lo trae por tramo).
En reactiva, "cantidad" es el K en % y "precio" es la base en $ sobre la que se aplica.
Lo que no es concepto energético (alumbrado, multas, recargos, descuentos comerciales)
va en FacturaUTE.otros y no entra en la reconstrucción.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Dict, Optional

ORIGENES_FACTURA = ("pdf", "foto transcripta", "manual")


@dataclass(frozen=True)
class Concepto:
    importe: float
    cantidad: Optional[float] = None
    precio: Optional[float] = None


def normalizar_cuenta(cuenta) -> Optional[str]:
    """Cuenta UTE como texto, sin espacios. Un número (p. ej. leído de YAML o JSON) pasa a texto tal cual:
    si perdió los ceros iniciales no se inventan; el emparejamiento con las facturas lo resuelve y lo avisa."""
    if cuenta is None:
        return None
    if isinstance(cuenta, bool):
        raise ValueError(f"cuenta UTE no válida: {cuenta!r}")
    if isinstance(cuenta, float):
        if not cuenta.is_integer():
            raise ValueError(f"cuenta UTE no válida: {cuenta!r}")
        cuenta = int(cuenta)
    texto = "".join(str(cuenta).split())
    return texto or None


@dataclass
class FacturaUTE:
    id: str
    cuenta: str
    tarifa: str                      # código del pliego: MC1, GC2, ...
    periodo_ini: dt.date
    periodo_fin: dt.date
    pc: Dict[str, float]             # potencia contratada por tramo de potencia (kW)
    pmax: Dict[str, float]           # potencia máxima medida por tramo de potencia (kW)
    kwh: Dict[str, float]            # energía activa por tramo (punta, llano, valle)
    kvarh_q1: Optional[float]
    kvarh_q4: Optional[float]
    conceptos: Dict[str, Concepto]
    total_conceptos: Optional[float]  # "Total de conceptos energéticos" impreso
    origen: str
    fuente: str = ""
    tension_v: Optional[float] = None
    otros: Dict[str, float] = field(default_factory=dict)

    def __post_init__(self):
        self.cuenta = normalizar_cuenta(self.cuenta) or ""
        if self.origen not in ORIGENES_FACTURA:
            raise ValueError(f"origen de factura '{self.origen}' no válido; opciones: {ORIGENES_FACTURA}")

    @property
    def kwh_total(self) -> float:
        return sum(self.kwh.values())
