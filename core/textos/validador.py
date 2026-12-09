"""Validador de textos de salida (R11, regla 13 de CLAUDE.md).

Ningún entregable puede contener "M&V", "IPMVP", "medición y verificación" ni
"estándares internacionales de verificación". Se dice: "metodología de cálculo del ahorro acordada con el cliente".
"""
from __future__ import annotations

import re
import unicodedata
from typing import List

TEXTO_CORRECTO = "metodología de cálculo del ahorro acordada con el cliente"

# Se comparan sin tildes y sin mayúsculas, con cualquier cantidad de espacios, con variantes de conector
# (y, e, &, +, /, "and"), en los dos órdenes, con puntos o espacios entre letras y en inglés.
_Y = r"\s*(?:y|e|&|\+|/|and)\s*"
_PROHIBIDOS = {
    "M&V": r"\bm" + _Y + r"v\b",
    "IPMVP": r"\bi\W{0,2}p\W{0,2}m\W{0,2}v\W{0,2}p\b",
    "medición y verificación": (r"\bmedicion(?:es)?" + _Y + r"verificacion(?:es)?\b"
                                r"|\bverificacion(?:es)?" + _Y + r"medicion(?:es)?\b"
                                r"|\bmeasurements?" + _Y + r"verification\b"),
    "estándares internacionales de verificación": r"\bestandar(?:es)?\s+internacional(?:es)?\s+de\s+verificacion\b",
}


class TextoProhibido(ValueError):
    """El texto tiene un término prohibido por R11."""


def _normalizar(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    return sin_tildes.lower()


def buscar_prohibidos(texto: str) -> List[str]:
    """Devuelve los términos prohibidos que aparecen en el texto (vacío si está limpio)."""
    t = _normalizar(texto)
    return [nombre for nombre, patron in _PROHIBIDOS.items() if re.search(patron, t)]


def validar(texto: str) -> None:
    """Da error si el texto tiene algún término prohibido."""
    hallados = buscar_prohibidos(texto)
    if hallados:
        raise TextoProhibido(f"Términos prohibidos (R11): {', '.join(hallados)}. Usar: \"{TEXTO_CORRECTO}\".")
