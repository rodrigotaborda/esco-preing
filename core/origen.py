"""Origen y confianza de cada dato (R12, regla 11 de CLAUDE.md).

Todo número que muestra la app viaja como un Dato: valor + unidad + de dónde sale + cuánto confiamos.
Lo que falta no se inventa: se marca [A CONFIRMAR] y el valor queda vacío.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

ORIGENES = ("real", "calculado", "externo", "estimado")
CONFIANZAS = ("alta", "media", "baja")
A_CONFIRMAR = "[A CONFIRMAR]"

ETIQUETA_POR_ORIGEN = {"real": "[Real]", "calculado": "[Calculado]", "externo": "[Externo]", "estimado": "[Estimado]"}


@dataclass(frozen=True)
class Dato:
    valor: Optional[float]
    unidad: str
    origen: str
    confianza: str
    fuente: str = ""

    def __post_init__(self):
        if self.origen not in ORIGENES:
            raise ValueError(f"origen debe ser uno de {ORIGENES}; vino {self.origen!r}")
        if self.confianza not in CONFIANZAS:
            raise ValueError(f"confianza debe ser una de {CONFIANZAS}; vino {self.confianza!r}")
        if self.origen == "externo" and not self.fuente.strip():
            raise ValueError("un dato externo tiene que decir su fuente")

    @property
    def falta(self) -> bool:
        return self.valor is None

    @property
    def etiqueta(self) -> str:
        return A_CONFIRMAR if self.falta else ETIQUETA_POR_ORIGEN[self.origen]

    @classmethod
    def a_confirmar(cls, unidad: str, fuente: str = "") -> "Dato":
        """Dato que todavía no tenemos: sin valor, confianza baja."""
        return cls(None, unidad, "estimado", "baja", fuente)
