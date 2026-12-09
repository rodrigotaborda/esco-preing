"""Excel de pre-ingeniería con formato CSI (skill excel-csi-ciemsi): Aptos, barra de sección gris,
datos en verde claro, cifras clave en verde, notas y fuentes en gris en una columna lejana a la derecha.
Lleva valores calculados por core/ (no fórmulas): la lógica va en los encabezados."""
from __future__ import annotations

from io import BytesIO
from typing import List, Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from core.exportes import origen, validar_textos

FONT = "Aptos"
C_SECTION, C_DATA_BG, C_KEY_TX, C_NOTE_TX, C_BODY_TX = "424242", "E8F5E9", "2E7D32", "757575", "212121"
C_INPUT_BG, C_INPUT_TX = "E3F2FD", "1565C0"
USD, PCT, NUM1 = '#,##0;[Red]-#,##0', '0.0%', '#,##0.0'
COL_NOTA = 12       # columna L: notas y fuentes, lejos de los números
A_CONFIRMAR = "[A CONFIRMAR]"


class Hoja:
    def __init__(self, wb: Workbook, titulo: str, anchos: List[int], primera: bool = False):
        self.ws = wb.active if primera else wb.create_sheet()
        self.ws.title = titulo
        self.ws.sheet_view.showGridLines = False
        for i, w in enumerate(anchos, 1):
            self.ws.column_dimensions[chr(64 + i)].width = w
        self.ws.column_dimensions[chr(64 + COL_NOTA)].width = 70
        self.fila = 1

    def titulo(self, texto: str):
        c = self.ws.cell(self.fila, 1, texto)
        c.font = Font(name=FONT, size=13, bold=True, color=C_BODY_TX)
        self.fila += 2

    def seccion(self, texto: str, ancho: int = 8):
        self.ws.merge_cells(start_row=self.fila, start_column=1, end_row=self.fila, end_column=ancho)
        c = self.ws.cell(self.fila, 1, texto)
        c.font = Font(name=FONT, size=10, bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=C_SECTION)
        self.fila += 1

    def encabezado(self, cols: List[str]):
        for i, t in enumerate(cols, 1):
            c = self.ws.cell(self.fila, i, t)
            c.font = Font(name=FONT, size=8, bold=True, color=C_BODY_TX)
            c.alignment = Alignment(wrap_text=True, vertical="bottom")
        self.fila += 1

    def fila_datos(self, valores: list, formatos: Optional[List[Optional[str]]] = None, nota: str = "",
                   clave: bool = False, entrada: bool = False):
        formatos = formatos or [None] * len(valores)
        for i, (v, fmt) in enumerate(zip(valores, formatos), 1):
            if v is None and fmt:
                v = A_CONFIRMAR
            c = self.ws.cell(self.fila, i, v)
            numero = isinstance(v, (int, float)) and not isinstance(v, bool)
            color = C_KEY_TX if clave and numero else (C_INPUT_TX if entrada and numero else C_BODY_TX)
            c.font = Font(name=FONT, size=9, bold=clave and numero, color=color)
            if numero:
                c.fill = PatternFill("solid", fgColor=C_INPUT_BG if entrada else C_DATA_BG)
                c.alignment = Alignment(horizontal="right")
                if fmt:
                    c.number_format = fmt
        if nota:
            self.nota(nota)
        self.fila += 1

    def nota(self, texto: str, fila: Optional[int] = None):
        c = self.ws.cell(fila or self.fila, COL_NOTA, texto)
        c.font = Font(name=FONT, size=8, color=C_NOTE_TX)

    def salto(self, n: int = 1):
        self.fila += n


def _v(d: Optional[dict]):
    return None if not d else d.get("valor")


def _nota(d: Optional[dict]) -> str:
    if not d:
        return ""
    if d.get("valor") is None:
        return f"{A_CONFIRMAR} {d.get('fuente', '')}".strip()
    return f"{d['origen']}, confianza {d['confianza']}" + (f". {d['fuente']}" if d.get("fuente") else "")


def libro(res: dict, sitio: str, fecha: str, versiones: dict) -> Workbook:
    wb = Workbook()
    p = res["paquete"]
    sem = res["semaforo"]

    h = Hoja(wb, "Resumen", [34, 16, 16, 16, 16, 16, 16, 16], primera=True)
    h.titulo(f"Pre-ingeniería ESCO - {sitio}")
    h.fila_datos(["Fecha", fecha])
    h.fila_datos(["Nivel de información", res["nivel"] or "no llega a N1"])
    h.fila_datos(["Semáforo", sem["color"].upper()])
    h.fila_datos(["Recomendación", sem["accion"]])
    h.fila_datos(["Base de IVA del ahorro", p["base_iva"]])
    h.salto()
    h.seccion("A) PAQUETE (USD)")
    h.encabezado(["Concepto", "Mínimo", "Esperado", "Máximo"])
    h.fila_datos(["Ahorro bruto anual", _v(p["ahorro_min"]), _v(p["ahorro"]), _v(p["ahorro_max"])],
                 [None, USD, USD, USD], clave=True, nota="Rango = suma de mínimos y máximos por medida (regla de certeza v1)")
    h.fila_datos(["CAPEX", None, _v(p["capex"]), None], [None, None, USD, None], nota=_nota(p["capex"]))
    h.fila_datos(["OPEX anual (solo caja, R2)", None, _v(p["opex"]), None], [None, None, USD, None], nota=_nota(p["opex"]))
    fin = res.get("financiero")
    if fin:
        h.salto()
        h.seccion("B) FINANCIERO CSI (motor ESCO)")
        if fin["no_cierra"]:
            h.fila_datos(["NO CIERRA", fin["no_cierra"]])
        if fin["ok"]:
            etiqueta = "%CSI" + ("" if not fin["pct_buscado"] else
                                 " (buscado)" if fin["cierra"] else " (tope: no cierra)")
            h.fila_datos([etiqueta, fin["pct_csi"]], [None, PCT])
            h.fila_datos(["TIR CSI", fin["tir"]], [None, PCT], clave=True)
            h.fila_datos([f"VAN CSI ({fin['tasa']:.0%})", fin["van"]], [None, USD], clave=True)
            h.fila_datos(["Payback CSI (años)", fin["payback"]], [None, NUM1])
            h.fila_datos(["Plazo (años)", fin["plazo"]], [None, "0"], entrada=True)
        else:
            h.fila_datos(["Sin número", "; ".join(fin["bloqueos"]) or "fallan controles"])
    h.salto()
    h.seccion("C) CRITERIOS DEL SEMÁFORO")
    h.encabezado(["Criterio", "Resultado", "Detalle"])
    for c in sem["criterios"]:
        h.fila_datos([c["nombre"], c["color"] or "-", c["detalle"]], nota=c["fuente"])
    if sem["avisos"] or p["avisos"] or (fin or {}).get("avisos"):
        h.salto()
        h.seccion("D) AVISOS")
        for a in dict.fromkeys(sem["avisos"] + p["avisos"] + list((fin or {}).get("avisos") or [])):
            h.fila_datos([a])

    h = Hoja(wb, "Medidas", [10, 34, 18, 13, 13, 13, 13, 13, 9, 34])
    h.titulo("Medidas: ahorro con rango (USD/año) y costos")
    h.encabezado(["Id", "Qué mueve el ahorro", "Tipo de estimación", "Mínimo", "Esperado", "Máximo", "CAPEX",
                  "OPEX", "¿Suma?", "Origen y confianza (ahorro / CAPEX / OPEX)"])
    for m in res["medidas"]:
        nota = "; ".join(dict.fromkeys(filter(None, [
            "cuenta UTE " + m["cuenta_ute"] if m.get("cuenta_ute") else "", m["motivo"],
            "faltan " + ", ".join(m["faltan"]) if m["faltan"] else "", *m.get("notas", []), _nota(m["ahorro"])])))
        h.fila_datos([m["id"], m["driver"], m["estimacion"] or "-", _v(m["minimo"]), _v(m["ahorro"]), _v(m["maximo"]),
                      _v(m["capex"]), _v(m["opex"]), "sí" if m["suma"] else "no",
                      " / ".join(origen(m[x]) for x in ("ahorro", "capex", "opex"))],
                     [None, None, None, USD, USD, USD, USD, USD, None, None], nota=nota)
    if p["costos_fijos"]:
        h.salto()
        h.seccion("COSTOS FIJOS DEL PROYECTO", 9)
        for c in p["costos_fijos"]:
            h.fila_datos(["", c["nombre"], "", None, None, None, _v(c["capex"]), _v(c["opex"]), ""],
                         [None, None, None, None, None, None, USD, USD, None], nota=_nota(c["capex"]))

    if fin and fin["filas"]:
        h = Hoja(wb, "Flujo", [7, 10, 14, 14, 16, 16, 14, 16])
        h.titulo("Flujo anual del motor ESCO (USD)")
        h.encabezado(["Año", "%CSI", "Ahorro bruto", "OPEX", "Retribución = %CSI x (bruto - OPEX)",
                      "Flujo CSI = retribución - OPEX - CAPEX", "CAPEX del año", "Hospital = bruto - costo cliente"])
        h.fila_datos([0, None, None, None, None, fin["flujo_csi"][0], None, None],
                     ["0", None, None, None, None, USD, None, None], nota="Año 0: CAPEX de las medidas del año 1 y costos fijos")
        for f in fin["filas"]:
            h.fila_datos([f["anio"], f["pct_csi"], f["ahorro"], f["opex"], f["retribucion_csi"], f["flujo_csi"],
                          f["capex_anio"], f["al_hospital"]], ["0", PCT, USD, USD, USD, USD, USD, USD])
        h.salto()
        h.seccion("CONTROLES C1-C12 (si uno falla, no se muestra el número)")
        for k, v in fin["controles"].items():
            h.fila_datos([k, "OK" if v else "FALLA"])

    if res.get("sensibilidad"):
        h = Hoja(wb, "Sensibilidad", [18, 26, 12, 14, 12, 16])
        h.titulo("Sensibilidad (cada fila es una corrida del motor)")
        h.encabezado(["Escenario", "Caso", "TIR CSI", "VAN CSI", "Payback", "¿Cliente peor que hoy?"])
        for e in res["sensibilidad"]:
            peor = "-" if e["cliente_peor"] is None else ("sí" if e["cliente_peor"] else "no")
            if e["fallas"]:
                h.fila_datos([e["grupo"], e["nombre"], "-", "-", "-", peor],
                             nota="No se muestra: falla " + ", ".join(e["fallas"]))
            else:
                h.fila_datos([e["grupo"], e["nombre"], e["tir"], e["van"], e["payback"], peor],
                             [None, None, PCT, USD, NUM1, None])

    h = Hoja(wb, "Datos faltantes", [5, 52, 9, 16, 16, 10])
    h.titulo("Datos faltantes, en orden (lo primero sube más la certeza)")
    h.encabezado(["#", "Dato", "Sube a", "Medidas", "Ahorro afectado (USD/año)", "Esfuerzo"])
    for i, f in enumerate(res["faltantes"], 1):
        h.fila_datos([i, f["nombre"], f["sube_a"] or "-", ", ".join(f["medidas"]) or "-", f["ahorro_usd"],
                      f["esfuerzo"]], [None, None, None, None, USD, None])

    h = Hoja(wb, "Supuestos", [42, 60])
    h.titulo("Supuestos, exclusiones y versiones")
    if fin:
        for s in fin["supuestos"]:
            h.fila_datos(["Supuesto", s])
        for k, v in fin["excluidas"].items():
            h.fila_datos([f"No entra al financiero: {k}", v])
    h.salto()
    h.seccion("VERSIONES DE LA CONFIGURACIÓN", 2)
    for k, v in versiones.items():
        h.fila_datos([k, v])
    return wb


def textos_del_libro(wb: Workbook):
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str):
                    yield f"Excel, hoja {ws.title}, celda {c.coordinate}", c.value


def excel_bytes(res: dict, sitio: str, fecha: str, versiones: dict) -> bytes:
    """Arma el Excel, lo valida (R11) y recién ahí lo devuelve."""
    wb = libro(res, sitio, fecha, versiones)
    validar_textos(textos_del_libro(wb))
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
