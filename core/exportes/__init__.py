"""Exportes: Excel con formato CSI y Word de pre-análisis, desde el resumen guardado de una estimación.
Antes de guardar, todo texto pasa por el validador (R11): con un término prohibido no se genera nada."""
from __future__ import annotations

from typing import Iterable, List, Tuple

from core.textos.validador import TEXTO_CORRECTO, TextoProhibido, buscar_prohibidos


def validar_textos(textos: Iterable[Tuple[str, str]]) -> None:
    """textos: (ubicación, texto). Da error con cada ubicación que tiene un término prohibido."""
    hallados: List[str] = []
    for donde, t in textos:
        if isinstance(t, str):
            for termino in buscar_prohibidos(t):
                hallados.append(f"{donde}: '{termino}'")
    if hallados:
        raise TextoProhibido("No se genera el archivo. Términos prohibidos (R11): " + "; ".join(hallados) +
                             f". Usar: \"{TEXTO_CORRECTO}\".")
