"""Word de pre-análisis: la explicación en prosa de lo que muestra el Excel (skill excel-csi-ciemsi:
las explicaciones van en el Word). Mismos números, desde el resumen guardado de la estimación."""
from __future__ import annotations

from io import BytesIO
from typing import Optional

from docx import Document
from docx.shared import Pt, RGBColor

from core.exportes import origen, validar_textos
from core.textos.validador import TEXTO_CORRECTO

A_CONFIRMAR = "[A CONFIRMAR]"


def _usd(x: Optional[float]) -> str:
    return A_CONFIRMAR if x is None else f"{x:,.0f}".replace(",", ".") + " USD"


def _pct(x: Optional[float]) -> str:
    return A_CONFIRMAR if x is None else f"{x:.1%}".replace(".", ",")


def _casos_sensibilidad(escenarios) -> str:
    """'Ahorro realizado: 100% a 50%; CAPEX: +10% a +30%; ...' con los casos que corrió el motor."""
    grupos: dict = {}
    for e in escenarios:
        grupos.setdefault(e["grupo"], []).append(e["nombre"])
    return "; ".join(f"{g}: {n[0]}" + (f" a {n[-1]}" if len(n) > 1 else "") for g, n in grupos.items()) or "ningún caso"


def _v(d: Optional[dict]):
    return None if not d else d.get("valor")


def documento(res: dict, sitio: str, fecha: str, versiones: dict) -> Document:
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name, st.font.size = "Aptos", Pt(10)
    p, sem = res["paquete"], res["semaforo"]

    doc.add_heading(f"Pre-análisis ESCO - {sitio}", 0)
    doc.add_paragraph(f"Fecha: {fecha}. Documento preliminar, hecho a distancia con la información que mandó el "
                      "cliente. Cada cifra lleva su rango; lo que falta se marca [A CONFIRMAR].")

    doc.add_heading("1. Recomendación", 1)
    par = doc.add_paragraph()
    r = par.add_run(f"Semáforo {sem['color'].upper()}: {sem['accion']}.")
    r.bold = True
    r.font.color.rgb = RGBColor(0x2E, 0x7D, 0x32) if sem["color"] == "verde" else RGBColor(0x42, 0x42, 0x42)
    doc.add_paragraph(f"Nivel de información: {res['nivel'] or 'no llega a N1 (faltan las 12 facturas UTE)'}.")
    for c in sem["criterios"]:
        doc.add_paragraph(f"{c['nombre']}: {c['color'] or 'no decide'}. {c['detalle']}", style="List Bullet")

    doc.add_heading("2. Ahorro, CAPEX y OPEX del paquete", 1)
    doc.add_paragraph(f"Ahorro bruto esperado: {_usd(_v(p['ahorro']))} por año ({p['base_iva']}), con un rango de "
                      f"{_usd(_v(p['ahorro_min']))} a {_usd(_v(p['ahorro_max']))}. CAPEX {_usd(_v(p['capex']))}; "
                      f"OPEX {_usd(_v(p['opex']))} por año, solo caja. El paquete se calcula junto: las medidas se "
                      "afectan entre sí (por ejemplo, la bomba de calor suma potencia).")
    doc.add_paragraph("Origen y confianza de los totales: " + "; ".join(
        f"{n}: {origen(p[x]).replace(', ', ', confianza ')}" for n, x in (("ahorro", "ahorro"), ("CAPEX", "capex"), ("OPEX", "opex"))) + ".")
    t = doc.add_table(rows=1, cols=6)
    t.style = "Light Grid Accent 1"
    for i, h in enumerate(["Medida", "Mínimo", "Esperado", "Máximo", "Estimación", "Origen y confianza"]):
        t.rows[0].cells[i].text = h
    for m in res["medidas"]:
        fila = t.add_row().cells
        fila[0].text = f"{m['id']}: {m['driver']}" + (f" (cuenta UTE {m['cuenta_ute']})" if m.get("cuenta_ute") else "")
        fila[1].text, fila[2].text, fila[3].text = _usd(_v(m["minimo"])), _usd(_v(m["ahorro"])), _usd(_v(m["maximo"]))
        fila[4].text = (m["estimacion"] or "-") + ("" if m["suma"] else f" ({m['motivo']})")
        fila[5].text = "; ".join(f"{n} {origen(m[x]).replace(', ', ', confianza ')}"
                                 for n, x in (("ahorro", "ahorro"), ("CAPEX", "capex"), ("OPEX", "opex")))
    con_notas = [m for m in res["medidas"] if m.get("notas")]
    if con_notas:
        doc.add_paragraph("Notas por medida:")
        for m in con_notas:
            doc.add_paragraph(f"{m['id']}: " + "; ".join(dict.fromkeys(m["notas"])) + ".", style="List Bullet")
    doc.add_paragraph(f"El ahorro de cada medida se calcula según la {TEXTO_CORRECTO}.")

    fin = res.get("financiero")
    doc.add_heading("3. Financiero", 1)
    if fin and fin["no_cierra"]:
        doc.add_paragraph().add_run(fin["no_cierra"] + ".").bold = True
    if not fin:
        doc.add_paragraph("No se corrió el financiero: faltan datos para el motor ESCO.")
    elif not fin["ok"]:
        doc.add_paragraph("El financiero no muestra números: " + ("; ".join(fin["bloqueos"]) or
                                                                  "falla un control C1-C12") + ".")
    else:
        if fin["no_cierra"]:
            origen_pct = " (el tope: con ese %CSI no se llega a la TIR objetivo)"
        elif fin["pct_buscado"]:
            origen_pct = " (el mínimo que da la TIR objetivo, dentro del tope)"
        else:
            origen_pct = ""
        doc.add_paragraph(f"Con un %CSI de {_pct(fin['pct_csi'])}{origen_pct} y un plazo "
                          f"de {fin['plazo']} años, la TIR de CSI es {_pct(fin['tir'])}, el VAN al "
                          f"{fin['tasa']:.0%} es {_usd(fin['van'])} y el payback es "
                          f"{'mayor al plazo' if fin['payback'] is None else str(round(fin['payback'], 1)).replace('.', ',') + ' años'}. "
                          "La retribución es un porcentaje del ahorro neto, sin piso ni cuota fija: el costo para el "
                          "cliente nunca supera su ahorro. Todos los controles C1-C12 dan OK.")
        peor = [e for e in res["sensibilidad"] if e["cliente_peor"]]
        doc.add_paragraph("Sensibilidad: se corrieron " + _casos_sensibilidad(res["sensibilidad"]) + ". "
                          + ("En ningún escenario el cliente queda peor que hoy." if not peor else
                             f"En {len(peor)} escenarios el cliente quedaría peor: revisar."))
        for s in fin["supuestos"]:
            doc.add_paragraph(s, style="List Bullet")

    doc.add_heading("4. Qué falta para afinar la estimación", 1)
    if not res["faltantes"]:
        doc.add_paragraph("No hay datos pendientes del cliente.")
    for f in res["faltantes"]:
        extra = f" (sube a {f['sube_a']})" if f["sube_a"] else ""
        doc.add_paragraph(f"{f['nombre']}{extra}.", style="List Number")

    avisos = list(dict.fromkeys(sem["avisos"] + p["avisos"]))
    if avisos:
        doc.add_heading("5. Avisos", 1)
        for a in avisos:
            doc.add_paragraph(a, style="List Bullet")

    doc.add_heading("Versiones de la configuración", 2)
    doc.add_paragraph(", ".join(f"{k} {v}" for k, v in versiones.items() if not k.startswith("sha:")))
    return doc


def textos_del_documento(doc: Document):
    for i, par in enumerate(doc.paragraphs, 1):
        yield f"Word, párrafo {i}", par.text
    for ti, t in enumerate(doc.tables, 1):
        for ri, row in enumerate(t.rows, 1):
            for ci, cell in enumerate(row.cells, 1):
                yield f"Word, tabla {ti} fila {ri} columna {ci}", cell.text


def word_bytes(res: dict, sitio: str, fecha: str, versiones: dict) -> bytes:
    """Arma el Word, lo valida (R11) y recién ahí lo devuelve."""
    doc = documento(res, sitio, fecha, versiones)
    validar_textos(textos_del_documento(doc))
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()
