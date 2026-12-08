"""Configuración común de los tests."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
REF = RAIZ / "ref"


def cargar_de_ref(ruta_relativa: str, nombre: str):
    """Carga un script de ref/ usando el motor copiado en core/ (no el de ref/).

    Si el archivo no está (por ejemplo en GitHub, donde ref/ no existe), saltea el test.
    """
    ruta = REF / ruta_relativa
    if not ruta.exists():
        pytest.skip(f"Necesita {ruta_relativa} en ref/ (datos reales: solo en la PC)")
    from core.financiero._motor import esco_motor

    sys.modules["esco_motor"] = esco_motor  # así 'from esco_motor import *' usa la copia de core/
    spec = importlib.util.spec_from_file_location(nombre, ruta)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
