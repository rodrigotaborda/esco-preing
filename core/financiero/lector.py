"""Opciones del financiero desde el bloque 'financiero' del YAML de medidas (core/medidas/lector.py)."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from core.origen import Dato
from core.parametros import Parametros
from core.linea_base import calcular_linea_base
from core.linea_base.lectores import leer_sitio
from core.financiero.entrada import gasto_base_usd


def opciones_financiero(resto: dict, p: Parametros) -> Optional[dict]:
    """dict para core.decision.evaluacion.evaluar(financiero=...), o None si el YAML no trae el bloque."""
    d = resto.get("financiero")
    if d is None:
        return None
    carpeta = Path(resto.get("_carpeta", "."))
    if d.get("linea_base"):
        s, regs = leer_sitio(carpeta / d["linea_base"])
        gasto = gasto_base_usd(calcular_linea_base(s, regs, p.tipo_cambio), p)
    else:
        gasto = {k: (Dato.a_confirmar("USD/año", v.get("fuente", "")) if v.get("valor") is None else
                     Dato(float(v["valor"]), "USD/año", v["origen"], v["confianza"], v.get("fuente", "")))
                 for k, v in (d.get("gasto_base") or {}).items()}
    opc = {"gasto_base": gasto}
    for k in ("pct_csi", "anio_inicio", "plazo", "pct_iva_incluido", "lectura_r7"):
        if d.get(k) is not None:
            opc[k] = d[k]
    return opc
