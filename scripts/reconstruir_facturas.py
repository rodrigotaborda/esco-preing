"""Reconstruye facturas UTE contra el pliego y escribe la tabla factura por factura.

Uso:
    python scripts/reconstruir_facturas.py <facturas.csv | facturas.json | carpeta con PDFs> <salida.md>

  .csv  : planilla de carga manual o transcripción (core/tarifa/lector_csv.py)
  .json : salida del script original parse_facturas_ute.py
  carpeta: e-Facturas en PDF (necesita pdftotext)

La salida tiene datos del cliente: guardarla en datos_locales/ (no se sube a GitHub).
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.tarifa import informe  # noqa: E402
from core.tarifa.ahorro import analizar_potencia, analizar_reactiva  # noqa: E402
from core.tarifa.lector_csv import leer_facturas_csv  # noqa: E402
from core.tarifa.lector_pdf import factura_desde_dict, leer_pdf  # noqa: E402
from core.tarifa.reconstruccion import reconstruir  # noqa: E402


def leer(origen: Path):
    if origen.is_dir():
        return [leer_pdf(p) for p in sorted(origen.glob("*.pdf"))]
    if origen.suffix.lower() == ".json":
        return [factura_desde_dict(d) for d in json.loads(origen.read_text(encoding="utf-8"))]
    return leer_facturas_csv(origen)


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 1
    facturas = sorted(leer(Path(argv[1])), key=lambda f: (f.cuenta, f.periodo_fin))
    recs = [reconstruir(f) for f in facturas]
    partes = ["# Reconstrucción de facturas UTE contra el pliego", "",
              f"Fuente: {Path(argv[1]).name}. Diferencia = real - reconstruido. "
              "No se ajustó ningún valor para que cierre.", "", "## Resumen", "", informe.resumen(recs), "",
              "## Detalle por factura", ""]
    for r in recs:
        partes += [informe.detalle(r), ""]
    por_cuenta = defaultdict(list)
    for f in facturas:
        por_cuenta[f.cuenta].append(f)
    partes += ["## Potencia contratada y reactiva (R6)", ""]
    for fs in por_cuenta.values():
        partes += [informe.potencia_y_reactiva(analizar_potencia(fs), analizar_reactiva(fs)), ""]
    Path(argv[2]).write_text("\n".join(partes), encoding="utf-8")
    cierran = sum(r.cierra for r in recs)
    print(f"{len(recs)} facturas, {cierran} cierran al centésimo -> {argv[2]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
