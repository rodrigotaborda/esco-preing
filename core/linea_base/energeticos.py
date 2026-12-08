"""Catálogo de energéticos (config/energeticos.yaml): unidad, poder calorífico y regla de base anual."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

import yaml

from core.parametros import RAIZ

ARCHIVO_ENERGETICOS = RAIZ / "config" / "energeticos.yaml"
BASES_ANUALES = ("ultimos_12_meses", "promedio_anios_completos")


@dataclass(frozen=True)
class Energetico:
    clave: str
    nombre: str
    unidad: str
    base_anual: str
    kwh_por_unidad: Optional[float]   # None: poder calorífico [A CONFIRMAR] o no es energía (agua)
    es_energia: bool
    fuente: str


def cargar_energeticos(ruta: Path | str = ARCHIVO_ENERGETICOS) -> Dict[str, Energetico]:
    with open(ruta, encoding="utf-8") as f:
        d = yaml.safe_load(f)
    kcal_kwh = float(d["kcal_por_kwh"])
    out = {}
    for clave, e in d["energeticos"].items():
        if e["base_anual"] not in BASES_ANUALES:
            raise ValueError(f"{clave}: base_anual '{e['base_anual']}' no válida; opciones {BASES_ANUALES}")
        es_energia = e.get("energetico", True)
        if "kwh_por_unidad" in e:
            kwh, fuente = float(e["kwh_por_unidad"]), "definición"
        elif e.get("pci_kcal_por_unidad"):
            kwh, fuente = float(e["pci_kcal_por_unidad"]) / kcal_kwh, d["fuente_pci"]
        else:
            kwh, fuente = None, ("no es energía" if not es_energia else "[A CONFIRMAR] poder calorífico")
        out[clave] = Energetico(clave, e.get("nombre", clave.replace("_", " ")), e["unidad"], e["base_anual"],
                                kwh, es_energia, fuente)
    return out
