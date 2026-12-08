"""Compara el motor ESCO con el modelo financiero de Matho (ref/matho/) para un caso de prueba sintético.

Cómo:
1. Caso de prueba inventado (números redondos), corrido en el motor: una medida, %CSI plano, plazo 10.
2. El mismo caso se carga en una copia del Excel de Matho, SOLO en las celdas de entrada de 'Inputs'
   (las mismas que usa el script de la skill de Matho; si una celda de entrada trae una cuenta fija
   como =2256000/12 se reemplaza por el valor; una fórmula que mira otras celdas no se toca nunca):
   obra 1 mes (todo el CAPEX en el mes 1), ingresos desde el mes 2 durante 120 meses,
   ingreso mensual = retribución anual del motor / 12, OPEX mensual = OPEX anual / 12, rampa 0% en el
   mes de obra y 100% desde el mes 2 (la rampa de Matho cuenta desde el mes 1 de obra),
   y en 0 lo que el motor no tiene: IRAE, impuesto al patrimonio y deuda.
3. Excel (Microsoft Office, por COM desde PowerShell) abre la copia, escribe las entradas, recalcula
   todo y la guarda.
4. Se compara: (a) el flujo de cada año (suma de los 12 meses de Matho) contra el flujo anual del
   motor; (b) TIR y VAN sobre esos flujos anuales; (c) la TIR anualizada que muestra Matho, que es más
   alta porque cobra mes a mes y el motor al cierre del año.

Uso: python tests/locales/comparar_matho.py   (necesita ref/ y Excel; datos sintéticos)
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

from core.parametros import a_motor, cargar  # noqa: E402
from core.financiero._motor.esco_motor import Caso, Medida, calcular, irr, npv  # noqa: E402

PLANTILLA = RAIZ / "ref" / "matho" / "Modelo financiero ESCO - Francisco Matho (BIBLIA) - ejemplo AGOSTO2026.xlsx"
# Caso de prueba sintético (no es un cliente).
AHORRO, CAPEX, OPEX, PCT = 200_000.0, 500_000.0, 10_000.0, 0.65

RECALCULO_EXCEL = r"""
$ErrorActionPreference = 'Stop'
$celdas = Get-Content -Raw -Encoding UTF8 $args[1] | ConvertFrom-Json
$x = New-Object -ComObject Excel.Application
$x.Visible = $false; $x.DisplayAlerts = $false
try {
  $wb = $x.Workbooks.Open($args[0])
  $ws = $wb.Worksheets.Item('Inputs')
  foreach ($p in $celdas.PSObject.Properties) {
    $c = $ws.Range($p.Name)
    if ($c.HasFormula -and ($c.Formula -notmatch '^=[0-9.\s/*+\-()]+$')) { throw "la celda $($p.Name) tiene una formula del modelo: no se toca" }
    $ws.Range($p.Name).Value2 = [double]$p.Value
  }
  $x.CalculateFull()
  $wb.Save(); $wb.Close($false)
} finally {
  $x.Quit(); [System.Runtime.Interopservices.Marshal]::ReleaseComObject($x) | Out-Null
}
"""


def excel_disponible() -> bool:
    if not shutil.which("powershell"):
        return False
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "try { $x = New-Object -ComObject Excel.Application; $x.Quit(); 'ok' } catch { 'no' }"],
                       capture_output=True, text=True, timeout=120)
    return r.stdout.strip() == "ok"


def disponible() -> str:
    """'' si se puede comparar; si no, el motivo."""
    if not PLANTILLA.exists():
        return "falta ref/matho/ (solo en la PC)"
    if not excel_disponible():
        return "falta Excel (Microsoft Office)"
    return ""


def caso_motor() -> Caso:
    p = a_motor(cargar(), lectura_r7="literal")
    return Caso("prueba Matho (sintético)", [Medida("medida de prueba", "fisica", AHORRO, CAPEX, OPEX, 1, "sintético")],
                {"total": 1_000_000.0}, cliente_recupera_iva=True, pct_csi=PCT, base_reparto="neto", params=p)


def celdas_matho(res: dict) -> dict:
    retrib = res["filas"][0]["retribucion_csi"]
    plazo = len(res["filas"])
    return {"B5": 1, "B6": 2, "B7": 12 * plazo, "B11": res["capex_total"], "B17": retrib / 12,
            "B25": res["filas"][0]["opex"] / 12, "B26": 0, "B29": 0, "B31": 0.08, "B33": 8,
            "B38": 0, "B39": 0, "B40": 10, "B41": 0, "D41": 0,
            "B45": 1, "C45": 0, "B46": 2, "C46": 1, "B47": 3, "C47": 1, "B50": 0.35, "B52": 1, "B53": 0.15}


def cargar_y_recalcular(archivo: Path, celdas: dict, carpeta: Path) -> Path:
    """Excel escribe las entradas, recalcula y guarda el archivo en el lugar."""
    script, datos = carpeta / "recalcular.ps1", carpeta / "celdas.json"
    script.write_text(RECALCULO_EXCEL, encoding="utf-8")
    datos.write_text(json.dumps(celdas), encoding="utf-8")
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), str(archivo),
                        str(datos)], capture_output=True, text=True, timeout=300)
    if r.returncode:
        raise RuntimeError(f"Excel no pudo recalcular: {r.stderr.strip()[:500]}")
    return archivo


def comparar() -> dict:
    import openpyxl

    caso = caso_motor()
    res = calcular(caso)
    tasa = caso.params.tasa_descuento
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        copia = tmp / "matho_prueba.xlsx"
        shutil.copy(PLANTILLA, copia)
        wb = openpyxl.load_workbook(cargar_y_recalcular(copia, celdas_matho(res), tmp), data_only=True)
        iv = wb["Inputs"]
        meses = int(iv["B8"].value)
        fcf = [wb["Flujo"].cell(31, c).value or 0.0 for c in range(2, 2 + meses)]
        tir_matho = iv["G21"].value
    plazo = len(res["filas"])
    anual = [fcf[0]] + [sum(fcf[1 + 12 * (a - 1): 1 + 12 * a]) for a in range(1, plazo + 1)]
    tm = (1 + tasa) ** (1 / 12) - 1
    return dict(motor_flujo=res["flujo_csi"], matho_flujo_anual=anual,
                motor_tir=res["tir_csi"], matho_tir_anual=irr(anual),
                motor_van=res["van_csi"], matho_van_anual=npv(tasa, anual),
                matho_tir_mensual_anualizada=tir_matho, matho_van_mensual=npv(tm, fcf),
                meses=meses, celdas=celdas_matho(res))


if __name__ == "__main__":
    motivo = disponible()
    if motivo:
        print(f"No se puede comparar: {motivo}")
        sys.exit(1)
    r = comparar()
    print("Año | Motor flujo CSI | Matho (suma de 12 meses) | Diferencia")
    for a, (m, x) in enumerate(zip(r["motor_flujo"], r["matho_flujo_anual"])):
        print(f"{a:>3} | {m:>15,.2f} | {x:>24,.2f} | {x - m:,.2f}")
    print(f"TIR anual:  motor {r['motor_tir']:.6%}  Matho (flujos anuales) {r['matho_tir_anual']:.6%}")
    print(f"VAN 11%:    motor {r['motor_van']:,.2f}  Matho (flujos anuales) {r['matho_van_anual']:,.2f}")
    print(f"TIR que muestra Matho (mensual anualizada): {r['matho_tir_mensual_anualizada']:.4%}")
    print(f"VAN Matho descontando mes a mes: {r['matho_van_mensual']:,.2f}")
