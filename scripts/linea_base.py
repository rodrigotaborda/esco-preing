"""Calcula la línea base de un sitio y la escribe en Markdown.

Uso:
    python scripts/linea_base.py <sitio.yaml> <salida.md>

La salida tiene datos del cliente: guardarla en datos_locales/ (no se sube a GitHub).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.linea_base import calcular_linea_base  # noqa: E402
from core.linea_base.informe import markdown  # noqa: E402
from core.linea_base.lectores import leer_sitio  # noqa: E402
from core.parametros import cargar  # noqa: E402


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 1
    sitio, registros = leer_sitio(argv[1])
    lb = calcular_linea_base(sitio, registros, cargar().tipo_cambio)
    Path(argv[2]).write_text(markdown(lb), encoding="utf-8")
    print(f"{sitio.nombre}: {len(lb.energeticos)} energéticos, {len(sitio.faltantes())} datos del sitio "
          f"[A CONFIRMAR] -> {argv[2]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
