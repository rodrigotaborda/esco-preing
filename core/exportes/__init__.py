"""Exportes: Excel con formato CSI y Word de pre-análisis, desde el resumen guardado de una estimación.
Antes de guardar, todo texto pasa por el validador (R11): con un término prohibido no se genera nada."""
from __future__ import annotations

from typing import Iterable, List, Optional, Tuple

from core.textos.validador import TEXTO_CORRECTO, TextoProhibido, buscar_prohibidos


def origen(d: Optional[dict]) -> str:
    """'origen, confianza' de un dato del resumen (regla 11); [A CONFIRMAR] si no tiene valor."""
    if not d or d.get("valor") is None:
        return "[A CONFIRMAR]"
    return f"{d['origen']}, {d['confianza']}"


def textos_de(obj, donde: str = "resultado") -> Iterable[Tuple[str, str]]:
    """Todos los textos de un resultado (dicts y listas anidadas), con su ubicación, para validarlos."""
    if isinstance(obj, str):
        yield donde, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from textos_de(v, f"{donde}.{k}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            yield from textos_de(v, f"{donde}[{i}]")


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
