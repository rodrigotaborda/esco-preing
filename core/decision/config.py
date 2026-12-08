"""Lectura de config/decision.yaml (umbrales y rangos; null = [A CONFIRMAR])."""
from __future__ import annotations

from pathlib import Path

import yaml

from core.parametros import RAIZ

ARCHIVO_DECISION = RAIZ / "config" / "decision.yaml"
NIVELES = ("N1", "N2", "N3", "N4")
ESFUERZOS = ("bajo", "medio", "alto")


def cargar_decision(ruta: Path | str = ARCHIVO_DECISION) -> dict:
    with open(ruta, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    for n in NIVELES:
        for d in cfg["niveles"][n]["requiere"]:
            if d not in cfg["datos"]:
                raise ValueError(f"config/decision.yaml: el nivel {n} requiere '{d}', que no está en 'datos'")
    for k, d in cfg["datos"].items():
        if d["esfuerzo"] not in ESFUERZOS:
            raise ValueError(f"config/decision.yaml: esfuerzo de '{k}' debe ser {ESFUERZOS}")
    return cfg
