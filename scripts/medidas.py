"""Calcula un paquete de medidas y lo escribe en Markdown (con la planilla de referencia si el YAML la trae).

Uso:
    python scripts/medidas.py <medidas.yaml> <salida.md>

La salida tiene datos del cliente: guardarla en datos_locales/ (no se sube a GitHub).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.medidas.informe import markdown  # noqa: E402
from core.medidas.lector import leer_paquete  # noqa: E402
from core.medidas.paquete import calcular_paquete  # noqa: E402


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 1
    medidas, ctx, fijos, resto = leer_paquete(argv[1])
    r = calcular_paquete(medidas, ctx, fijos)
    Path(argv[2]).write_text(markdown(r, resto.get("referencia_planilla")), encoding="utf-8")
    print(f"{len(medidas)} medidas: CAPEX {r.capex.valor}, OPEX {r.opex.valor}, ahorro {r.ahorro.valor} -> {argv[2]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
