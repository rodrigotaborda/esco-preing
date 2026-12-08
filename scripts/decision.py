"""Evalúa un sitio (paquete de medidas, nivel, rangos, datos faltantes y semáforo) y lo escribe en Markdown.

Uso:
    python scripts/decision.py <medidas.yaml> <salida.md>

En el YAML, 'datos_presentes' lista lo que el cliente ya mandó (claves de config/decision.yaml,
p. ej. [datos_generales, combustibles]); las 12 facturas se comprueban solas. Con el bloque
'financiero' corre además el motor ESCO, los controles C1-C12 y la sensibilidad.
La salida tiene datos del cliente: guardarla en datos_locales/ (no se sube a GitHub).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.decision.evaluacion import evaluar  # noqa: E402
from core.decision.informe import markdown  # noqa: E402
from core.financiero.lector import opciones_financiero  # noqa: E402
from core.medidas.lector import leer_paquete  # noqa: E402


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 1
    medidas, ctx, fijos, resto = leer_paquete(argv[1])
    d = evaluar(medidas, ctx, fijos, resto.get("datos_presentes", []),
                financiero=opciones_financiero(resto, ctx.parametros))
    Path(argv[2]).write_text(markdown(d), encoding="utf-8")
    print(f"Nivel {d.nivel or '-'}, semáforo {d.semaforo.color}: {d.semaforo.accion} -> {argv[2]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
