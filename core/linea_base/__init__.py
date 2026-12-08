"""Línea base del sitio: datos generales, consumos por energético e indicadores de normalización."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from core.origen import Dato
from core.linea_base.consumos import LineaBaseEnergetico, RegistroConsumo, linea_base_energetico
from core.linea_base.energeticos import Energetico, cargar_energeticos
from core.linea_base.indicadores import calcular_indicadores
from core.linea_base.sitio import Sitio


@dataclass
class LineaBaseSitio:
    sitio: Sitio
    energeticos: Dict[str, LineaBaseEnergetico]
    indicadores: Dict[str, Dato]
    no_informados: List[str]
    avisos: List[str] = field(default_factory=list)


def calcular_linea_base(sitio: Sitio, registros: Sequence[RegistroConsumo], tipo_cambio: float,
                        catalogo: Optional[Dict[str, Energetico]] = None) -> LineaBaseSitio:
    """Energéticos con registros: línea base según su regla. Declarados "no usa": cero real.
    Los demás quedan como no informados (no se suponen en cero)."""
    catalogo = catalogo or cargar_energeticos()
    desconocidos = {r.energetico for r in registros} - set(catalogo)
    if desconocidos:
        raise ValueError(f"Energéticos sin definir en config/energeticos.yaml: {sorted(desconocidos)}")
    con_datos = {r.energetico for r in registros}
    contradicen = con_datos & set(sitio.no_usa)
    if contradicen:
        raise ValueError(f"El sitio declara no usar {sorted(contradicen)} pero hay consumos cargados")
    lineas: Dict[str, LineaBaseEnergetico] = {}
    for clave, e in catalogo.items():
        if clave in con_datos:
            lineas[clave] = linea_base_energetico(registros, e)
        elif clave in sitio.no_usa:
            cero = "declarado por el cliente: no usa"
            lineas[clave] = LineaBaseEnergetico(e, Dato(0.0, f"{e.unidad}/año", "real", "media", cero),
                                                Dato(0.0, "$/año", "real", "media", cero), "-")
    no_informados = [c for c in catalogo if c not in lineas]
    avisos = [a for lb in lineas.values() for a in lb.avisos]
    if sitio.iva_aplica is None:
        avisos.append("[A CONFIRMAR] si el cliente recupera IVA (iva_aplica)")
    return LineaBaseSitio(sitio, lineas, calcular_indicadores(lineas, sitio.datos, tipo_cambio), no_informados, avisos)
