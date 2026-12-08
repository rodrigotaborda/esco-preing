"""Ficha de cada medida: los 12 campos de ref/docs/requerimientos.md (modelo de datos, "Medida")
más tipo A/B/C, vida útil, ahorro mínimo-esperado-máximo y mes de inicio.

Si a una medida le falta uno de los 12 campos, no se cotiza.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from core.origen import Dato

CATEGORIAS = ("directa", "con incertidumbre")
TIPOS = ("A", "B", "C")   # ESCO-PROC-004: A sin inversión, B inversión baja, C inversión alta


@dataclass(frozen=True)
class Riesgo:
    descripcion: str
    duenio: str                       # quién lo asume: CIEMSI, cliente, compartido
    mitigacion: str = ""


@dataclass
class Ficha:
    # --- los 12 campos ---
    id: str
    categoria: str                    # 1-2: id y categoría (directa o con incertidumbre)
    driver: str                       # 3: qué mueve el ahorro
    driver_fuente: str                #    y de dónde sale
    verificable_por_cliente: Optional[bool]   # 4
    linea_base: str                   # 5: línea base
    linea_base_cerrada: Optional[bool]
    formula: str                      # 6
    constantes: Dict[str, Dato]       # 7: constantes con origen
    tope: Optional[Dato]              # 8
    variables_ajuste: List[str]       # 9
    capex: Dato                       # 10: CAPEX y OPEX separados (USD sin IVA)
    opex: Dato
    cobro_sin_piso: bool              # 11: R4, siempre True
    riesgo_dominante: Optional[Riesgo]  # 12: con dueño
    # --- adicionales ---
    tipo: Optional[str] = None
    vida_util: Dato = field(default_factory=lambda: Dato.a_confirmar("años", "vida útil sin fuente aprobada"))
    mes_inicio: Optional[int] = None  # None = [A CONFIRMAR]
    ahorro_min: Optional[Dato] = None
    ahorro_esperado: Optional[Dato] = None
    ahorro_max: Optional[Dato] = None

    def __post_init__(self):
        if self.categoria not in CATEGORIAS:
            raise ValueError(f"{self.id}: categoría '{self.categoria}' no válida; opciones {CATEGORIAS}")
        if self.tipo is not None and self.tipo not in TIPOS:
            raise ValueError(f"{self.id}: tipo '{self.tipo}' no válido; opciones {TIPOS}")
        if not self.cobro_sin_piso:
            raise ValueError(f"{self.id}: R4 prohíbe piso, cuota fija o ficto")

    def campos_faltantes(self) -> List[str]:
        """Campos de los 12 que faltan o están [A CONFIRMAR]."""
        faltan = []
        for nombre in ("id", "driver", "driver_fuente", "linea_base", "formula"):
            if not str(getattr(self, nombre) or "").strip():
                faltan.append(nombre)
        if self.verificable_por_cliente is None:
            faltan.append("verificable_por_cliente")
        if self.linea_base_cerrada is not True:
            faltan.append("linea_base_cerrada")
        if any(d.falta for d in self.constantes.values()):
            faltan.append("constantes")
        if self.tope is None or self.tope.falta:
            faltan.append("tope")
        if not self.variables_ajuste:
            faltan.append("variables_ajuste")
        if self.capex.falta:
            faltan.append("capex")
        if self.opex.falta:
            faltan.append("opex")
        if self.riesgo_dominante is None or not self.riesgo_dominante.duenio.strip():
            faltan.append("riesgo_dominante")
        return faltan

    @property
    def cotizable(self) -> bool:
        return not self.campos_faltantes()
