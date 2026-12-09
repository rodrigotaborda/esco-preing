"""Pantallas de la app (Streamlit). Solo muestra y manda datos a la API: no hace ninguna cuenta (regla 1).

Correr (con la API andando):  .venv\\Scripts\\python.exe -m streamlit run ui/app.py
"""
from __future__ import annotations

import datetime as dt
import os

import httpx
import pandas as pd
import streamlit as st
import yaml

API = os.environ.get("ESCO_API", "http://127.0.0.1:8000")
COLOR = {"verde": "#2E7D32", "amarillo": "#F9A825", "rojo": "#C62828"}
IVA = {"No (el ahorro va con IVA)": True, "Sí (el ahorro va sin IVA)": False, "No sé": None}

st.set_page_config(page_title="Pre-ingeniería ESCO", layout="wide")


def api(metodo: str, ruta: str, **kw):
    try:
        r = httpx.request(metodo, API + ruta, timeout=120, **kw)
    except httpx.HTTPError as e:
        st.error(f"No hay conexión con la API ({API}): {e}")
        st.stop()
    if r.status_code >= 400:
        try:
            detalle = r.json().get("detail", r.text)
        except ValueError:
            detalle = r.text
        st.error(f"{detalle}")
        return None
    return r


def usd(x):
    return "[A CONFIRMAR]" if x is None else f"{x:,.0f}".replace(",", ".")


def pct(x):
    return "-" if x is None else f"{x:.1%}"


def v(d):
    return None if not d else d.get("valor")


def origen(d):
    """'origen, confianza' del dato (regla 11); [A CONFIRMAR] si no tiene valor."""
    return "[A CONFIRMAR]" if not d or d.get("valor") is None else f"{d['origen']}, {d['confianza']}"


def k(nombre: str) -> str:
    """Clave de widget atada al sitio elegido: al cambiar de sitio, cada casillero arranca con los datos del nuevo."""
    return f"s{st.session_state.get('sitio_id')}_{nombre}"


def editor_dato(clave: str, actual: dict | None, unidad: str, cat: dict, ayuda: str = "") -> dict | None:
    """Número con origen, confianza y fuente; 'no sé' lo deja vacío ([A CONFIRMAR])."""
    actual = actual or {}
    c1, c2, c3, c4, c5 = st.columns([2, 1, 1, 1, 3])
    no_se = c2.checkbox("no sé", value=actual.get("valor") is None, key=k(f"ns_{clave}"))
    valor = c1.number_input(f"{clave} ({unidad})" if unidad else clave, value=float(actual.get("valor") or 0.0),
                            disabled=no_se, key=k(f"v_{clave}"), help=ayuda or None, format="%.4g")
    origen = c3.selectbox("origen", cat["origenes"], key=k(f"o_{clave}"),
                          index=cat["origenes"].index(actual.get("origen", "estimado")))
    conf = c4.selectbox("confianza", cat["confianzas"], key=k(f"c_{clave}"),
                        index=cat["confianzas"].index(actual.get("confianza", "baja")))
    fuente = c5.text_input("fuente", value=actual.get("fuente", ""), key=k(f"f_{clave}"))
    if no_se:
        return {"valor": None, "origen": "estimado", "confianza": "baja", "fuente": fuente or "no sé (cliente)"}
    return {"valor": valor, "origen": origen, "confianza": conf, "fuente": fuente}


# ------------------------------------------------------------------ barra lateral: sitio
cat = api("GET", "/catalogo").json()
st.sidebar.title("Pre-ingeniería ESCO")
sitios = api("GET", "/sitios").json()
with st.sidebar.form("nuevo"):
    nombre_nuevo = st.text_input("Nuevo sitio")
    if st.form_submit_button("Dar de alta") and nombre_nuevo.strip():
        r = api("POST", "/sitios", json={"nombre": nombre_nuevo})
        if r:
            st.session_state["sitio_id"] = r.json()["id"]
            st.rerun()
if not sitios:
    st.info("Dar de alta un sitio en la barra lateral para empezar.")
    st.stop()
ids = [s["id"] for s in sitios]
if st.session_state.get("sitio_id") not in ids:
    st.session_state["sitio_id"] = ids[-1]
# clave fija: el selector recuerda el sitio elegido y k() arma las claves de los demás casilleros con él
elegido = st.sidebar.selectbox("Sitio", ids, format_func=lambda i: next(s["nombre"] for s in sitios if s["id"] == i),
                               key="sitio_id")
sitio = api("GET", f"/sitios/{elegido}").json()
carga = sitio["carga"]
st.sidebar.caption("Los datos quedan en datos_locales/app/ (no se suben a GitHub).")


def guardar(c: dict):
    if api("PUT", f"/sitios/{elegido}", json=c):
        st.success("Guardado")


t_sitio, t_arch, t_med, t_fin, t_res, t_exp, t_base = st.tabs(
    ["1. Sitio", "2. Facturas y archivos", "3. Medidas", "4. Financiero", "5. Resultado", "6. Exportes",
     "7. Base de sitios"])

# ------------------------------------------------------------------ 1. sitio
with t_sitio:
    s = carga["sitio"]
    st.subheader("Datos generales")
    s["nombre"] = st.text_input("Nombre", s["nombre"], key=k("nombre"))
    segs = [None] + list(cat["segmentos"])
    s["segmento"] = st.selectbox("Segmento", segs, index=segs.index(s.get("segmento")),
                                 format_func=lambda x: "no sé" if x is None else x, key=k("segmento"))
    iva_label = next(k for k, val in IVA.items() if val == s.get("iva_aplica"))
    s["iva_aplica"] = IVA[st.radio("¿El cliente recupera el IVA?", list(IVA), index=list(IVA).index(iva_label),
                                   horizontal=True, key=k("iva"))]
    c1, c2 = st.columns(2)
    fp = carga.get("fecha_pliego")
    carga["fecha_pliego"] = c1.date_input("Fecha del pliego UTE con que se valoriza",
                                          dt.date.fromisoformat(fp) if fp else dt.date.today(), key=k("fecha_pliego")).isoformat()
    carga["tarifa_ute"] = c2.text_input("Tarifa UTE del sitio (vacío si cada cuenta trae la suya)",
                                        carga.get("tarifa_ute") or "", key=k("tarifa_ute")) or None
    st.markdown("**Datos del sitio** (cada uno con origen y confianza; \"no sé\" lo deja [A CONFIRMAR])")
    datos = s.setdefault("datos", {})
    for campo, unidad in cat["campos_sitio"].items():
        datos[campo] = editor_dato(campo, datos.get(campo), unidad, cat)
    s["no_usa"] = st.multiselect("Energéticos que el sitio NO usa", list(cat["energeticos"]), s.get("no_usa") or [],
                                 format_func=lambda e: cat["energeticos"][e], key=k("no_usa"))
    carga["datos_presentes"] = st.multiselect(
        "Lo que el cliente ya mandó (las 12 facturas se verifican solas)", list(cat["datos"]),
        [d for d in carga.get("datos_presentes") or [] if d in cat["datos"]], format_func=lambda d: cat["datos"][d],
        key=k("datos_presentes"))
    if st.button("Guardar datos del sitio", key=k("guardar_sitio")):
        guardar(carga)

# ------------------------------------------------------------------ 2. archivos
with t_arch:
    st.subheader("Facturas UTE, consumos y otros archivos")
    st.caption("Facturas: planilla CSV de core/tarifa/lector_csv.py. Consumos: CSV de core/linea_base/lectores.py. "
               "Otros (PDF, Excel, fotos, planos): quedan guardados con el sitio.")
    origenes_f = ["pdf", "foto transcripta", "manual"]
    carga["facturas_origen"] = st.selectbox("Origen de las facturas", origenes_f,
                                            index=origenes_f.index(carga.get("facturas_origen") or "manual"), key=k("facturas_origen"))
    for tipo, etiqueta in (("facturas_csv", "Planilla de facturas UTE (CSV)"), ("consumos_csv", "Consumos (CSV)"),
                           ("otro", "Otro archivo")):
        f = st.file_uploader(etiqueta, key=k(f"up_{tipo}"))
        if f is not None and st.button(f"Subir {etiqueta.lower()}", key=k(f"b_{tipo}")):
            if api("POST", f"/sitios/{elegido}/archivos", data={"tipo": tipo},
                   files={"archivo": (f.name, f.getvalue())}):
                st.success(f"Subido {f.name}")
                st.rerun()
    if st.button("Guardar origen de las facturas", key=k("guardar_origen")):
        guardar(carga)
    arch = api("GET", f"/sitios/{elegido}/archivos").json()
    if arch:
        st.dataframe(pd.DataFrame(arch)[["nombre", "tipo", "subido"]], hide_index=True)

# ------------------------------------------------------------------ 3. medidas
with t_med:
    st.subheader("Medidas del paquete")
    meds = carga.setdefault("medidas", [])
    if meds:
        for i, m in enumerate(meds):
            c1, c2 = st.columns([6, 1])
            c1.code(yaml.safe_dump(m, allow_unicode=True, sort_keys=False), language="yaml")
            if c2.button("Quitar", key=k(f"del_{i}")):
                meds.pop(i)
                guardar(carga)
                st.rerun()
    else:
        st.info("Sin medidas. Con solo facturas, cargar potencia y reactiva (una por cuenta si hay varias).")
    st.markdown("**Agregar medida**")
    tipo = st.selectbox("Tipo", list(cat["medidas"]), format_func=lambda t: f"{t}: {cat['medidas'][t]['descripcion']}",
                        key=k("tipo_medida"))
    usados = {m.get("id") for m in meds}
    libre = next(f"{tipo}-{i}" for i in range(1, len(meds) + 2) if f"{tipo}-{i}" not in usados)
    nueva = {"tipo": tipo, "id": st.text_input("Id de la medida", libre, key=k(f"id_{tipo}_{len(meds)}"))}
    for campo in cat["medidas"][tipo]["campos"]:
        n, unidad = campo["nombre"], campo["unidad"]
        if unidad or n in ("capex", "opex"):
            if st.checkbox(f"Cargar {n}", key=k(f"use_{tipo}_{n}")):
                nueva[n] = editor_dato(f"{tipo}_{n}", None, unidad or ("USD" if n == "capex" else "USD/año"), cat)
                nueva[n] = {**nueva[n], "valor": nueva[n]["valor"]}
        elif n == "cuenta":
            # texto tal cual: leída como YAML, 7301234000 sería un número y 0012345670 un octal
            txt = st.text_input("cuenta UTE (como figura en la factura; vacío = todas las facturas)",
                                key=k(f"t_{tipo}_{n}"))
            if txt.strip():
                nueva[n] = txt.strip()
        else:
            txt = st.text_input(f"{n} (YAML, vacío = no se carga)", key=k(f"t_{tipo}_{n}"))
            if txt.strip():
                nueva[n] = yaml.safe_load(txt)
    if st.button("Agregar medida", key=k("agregar_medida")):
        if nueva["id"] in usados:
            st.error(f"Ya hay una medida con id {nueva['id']}: cada medida necesita un id distinto")
            st.stop()
        meds.append(nueva)
        guardar(carga)
        st.rerun()
    st.markdown("**Costos fijos del proyecto** (ingeniería, instrumentos, ingeniero, mantenimiento)")
    fijos = carga.setdefault("costos_fijos", [])
    for c in fijos:
        st.markdown(f"- {c['nombre']}: CAPEX {usd(v(c['capex']))}, OPEX {usd(v(c['opex']))}")
    # sin st.form: dentro de un formulario, destildar "no sé" no habilita el número hasta enviar
    nom = st.text_input("Nombre del costo", key=k("fijo_nombre"))
    st.caption("\"no sé\" deja el valor [A CONFIRMAR]: nunca se guarda 0 por no saber")
    cap = editor_dato("fijo_capex", None, "USD", cat)
    opx = editor_dato("fijo_opex", None, "USD/año", cat)
    if st.button("Agregar costo fijo", key=k("agregar_fijo")) and nom.strip():
        fijos.append({"nombre": nom.strip(), "capex": cap, "opex": opx})
        guardar(carga)
        for campo in ("fijo_nombre",) + tuple(f"{p}_fijo_{x}" for p in ("ns", "v", "o", "c", "f")
                                               for x in ("capex", "opex")):
            st.session_state.pop(k(campo), None)
        st.rerun()

# ------------------------------------------------------------------ 4. financiero
with t_fin:
    st.subheader("Opciones del financiero (motor ESCO)")
    usar = st.checkbox("Correr el financiero", value=carga.get("financiero") is not None, key=k("usar_fin"))
    if usar:
        f = carga.get("financiero") or {}
        par = cat["parametros"]                       # de config/parametros.yaml, vía la API
        buscar = st.checkbox(f"%CSI: no sé (lo busca el motor, tope {par['pct_csi_tope']:.0%})",
                             value=f.get("pct_csi") is None, key=k("buscar_pct"))
        if buscar:
            f["pct_csi"] = None
        else:
            # sin valor inicial: un %CSI que no cargó nadie no se inventa (regla 14)
            f["pct_csi"] = st.number_input("%CSI (fracción, p. ej. 0,6 = 60%)", 0.0, par["pct_csi_tope"],
                                           f.get("pct_csi"), key=k("pct_csi"))
            if f["pct_csi"] is None:
                st.caption("Sin %CSI cargado: lo busca el motor.")
        f["plazo"] = st.number_input("Plazo (años)", 1, 20, int(f.get("plazo") or par["plazo_anios"]), key=k("plazo"))
        f["pct_iva_incluido"] = st.checkbox("El % pactado incluye IVA", value=bool(f.get("pct_iva_incluido")), key=k("pct_iva"))
        txt = st.text_input("Año de inicio por medida (YAML, p. ej. {M1: 1, M2: 2}; vacío = año 1, supuesto)",
                            yaml.safe_dump(f["anio_inicio"]).strip() if f.get("anio_inicio") else "", key=k("anio_inicio"))
        f["anio_inicio"] = yaml.safe_load(txt) if txt.strip() else None
        st.caption("El gasto base sale de la línea base (facturas y consumos cargados).")
        carga["financiero"] = f
    else:
        carga["financiero"] = None
    if st.button("Guardar opciones del financiero", key=k("guardar_fin")):
        guardar(carga)

# ------------------------------------------------------------------ 5. resultado
with t_res:
    if st.button("Calcular y guardar estimación", type="primary", key=k("calcular")):
        guardar(carga)
        api("POST", f"/sitios/{elegido}/evaluar")
    propias = api("GET", "/estimaciones", params={"sitio_id": elegido}).json()
    ult = api("GET", f"/estimaciones/{propias[-1]['id']}").json() if propias else None
    if ult is None:
        st.info("Todavía no hay estimación para este sitio.")
    else:
        st.caption(f"Última estimación guardada de este sitio: #{ult['id']} del {ult['fecha']} "
                   f"(parámetros {ult['versiones'].get('parametros', '-')}).")
        if not ult["versiones_actuales_iguales"]:
            st.warning("Esta estimación se calculó con otra versión de parámetros, pliegos o motor. "
                       "Volver a calcular para usar la vigente.")
        res = ult["resultado"]
        sem = res["semaforo"]
        st.markdown(f"<div style='padding:12px;border-radius:6px;background:{COLOR[sem['color']]};color:white'>"
                    f"<b>Semáforo {sem['color'].upper()}</b>: {sem['accion']}</div>", unsafe_allow_html=True)
        p = res["paquete"]
        c = st.columns(4)
        c[0].metric("Nivel", res["nivel"] or "no llega a N1")
        c[1].metric(f"Ahorro USD/año ({p['base_iva']})", usd(v(p["ahorro"])))
        c[2].metric("Rango", f"{usd(v(p['ahorro_min']))} a {usd(v(p['ahorro_max']))}")
        c[3].metric("CAPEX USD", usd(v(p["capex"])))
        st.markdown("**Criterios**")
        st.dataframe(pd.DataFrame(sem["criterios"])[["nombre", "color", "detalle", "fuente"]], hide_index=True)
        st.markdown("**Medidas (rango y certeza)**")
        st.dataframe(pd.DataFrame([{"medida": m["id"], "estimación": m["estimacion"], "mínimo": usd(v(m["minimo"])),
                                    "esperado": usd(v(m["ahorro"])), "máximo": usd(v(m["maximo"])),
                                    "origen ahorro": origen(m["ahorro"]),
                                    "CAPEX": usd(v(m["capex"])), "origen CAPEX": origen(m["capex"]),
                                    "OPEX": usd(v(m["opex"])), "origen OPEX": origen(m["opex"]),
                                    "cuenta UTE": m["cuenta_ute"] or "-",
                                    "suma": "sí" if m["suma"] else m["motivo"],
                                    "faltan": ", ".join(m["faltan"]),
                                    "notas": "; ".join(dict.fromkeys(m.get("notas") or []))}
                                   for m in res["medidas"]]), hide_index=True)
        fin = res.get("financiero")
        if fin:
            st.markdown("**Financiero**")
            if fin["no_cierra"]:
                st.error(fin["no_cierra"])
            if fin["ok"]:
                c = st.columns(4)
                c[0].metric("%CSI", pct(fin["pct_csi"]))
                c[1].metric("TIR CSI", pct(fin["tir"]))
                c[2].metric("VAN CSI USD", usd(fin["van"]))
                c[3].metric("Payback", "-" if fin["payback"] is None else f"{fin['payback']:.1f} años")
                st.dataframe(pd.DataFrame([{"escenario": e["grupo"], "caso": e["nombre"], "TIR": pct(e["tir"]),
                                            "VAN": usd(e["van"]) if not e["fallas"] else "no se muestra",
                                            "¿cliente peor?": {None: "-", True: "sí", False: "no"}[e["cliente_peor"]]}
                                           for e in res["sensibilidad"]]), hide_index=True)
            else:
                st.warning("Sin financiero: " + ("; ".join(fin["bloqueos"]) or "falla un control C1-C12"))
            with st.expander("Controles C1-C12"):
                st.write({k: "OK" if val else "FALLA" for k, val in fin["controles"].items()})
        st.markdown("**Datos faltantes, en orden**")
        st.dataframe(pd.DataFrame(res["faltantes"])[["nombre", "sube_a", "medidas", "ahorro_usd", "esfuerzo"]]
                     if res["faltantes"] else pd.DataFrame(), hide_index=True)
        for a in dict.fromkeys(sem["avisos"] + p["avisos"]):
            st.caption(a)

# ------------------------------------------------------------------ 6. exportes
with t_exp:
    est = api("GET", "/estimaciones", params={"sitio_id": elegido}).json()
    if not est:
        st.info("Primero calcular una estimación (pestaña 5).")
    else:
        eid = st.selectbox("Estimación", [e["id"] for e in est][::-1],
                           format_func=lambda i: next(f"#{e['id']} {e['fecha']} ({e['semaforo']})" for e in est if e["id"] == i),
                           key=k("estimacion_exporte"))
        for fmt, etiqueta, mime in (("excel", "Excel CSI", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                                    ("word", "Word de pre-análisis",
                                     "application/vnd.openxmlformats-officedocument.wordprocessingml.document")):
            if st.button(f"Generar {etiqueta}", key=k(f"gen_{fmt}")):
                r = api("GET", f"/estimaciones/{eid}/{fmt}")
                if r:
                    nombre = r.headers["content-disposition"].split('filename="')[1].rstrip('"')
                    st.download_button(f"Descargar {nombre}", r.content, nombre, mime, key=k(f"dl_{fmt}"))

# ------------------------------------------------------------------ 7. base de sitios
with t_base:
    todas = api("GET", "/estimaciones").json()
    if not todas:
        st.info("Todavía no hay estimaciones guardadas.")
    else:
        st.dataframe(pd.DataFrame([{"id": e["id"], "sitio": e["sitio"], "fecha": e["fecha"], "nivel": e["nivel"],
                                    "semáforo": e["semaforo"], "ahorro USD/año": usd(e["ahorro"]),
                                    "parámetros": e["versiones"].get("parametros")} for e in todas]), hide_index=True)
        eid = st.selectbox("Estimación para cargar el relevamiento", [e["id"] for e in todas][::-1], key="rel_eid")
        e = api("GET", f"/estimaciones/{eid}").json()
        if not e["versiones_actuales_iguales"]:
            st.warning("Esta estimación se hizo con otra versión de la configuración (indicadores, pliegos o motor).")
        st.markdown("**Ahorro real medido en el relevamiento (USD/año, misma base de IVA)**")
        reales = {}
        for m in e["resultado"]["medidas"]:
            previo = e["relevamiento"].get(m["id"])
            if st.checkbox(f"{m['id']} (esperado {usd(v(m['ahorro']))})", value=previo is not None, key=f"r_{eid}_{m['id']}"):
                reales[m["id"]] = st.number_input(f"Real {m['id']}", value=float(previo or 0.0), key=f"rv_{eid}_{m['id']}")
        fuente = st.text_input("Fuente del relevamiento", "relevamiento in situ")
        if st.button("Guardar relevamiento"):   # lo destildado se borra
            if api("PUT", f"/estimaciones/{eid}/relevamiento", json={"reales": reales, "fuente": fuente}):
                st.success("Relevamiento guardado" if reales else "Relevamiento borrado")
        des = api("GET", f"/estimaciones/{eid}/desvio").json()
        if des:
            st.markdown("**Desvío por medida**")
            st.dataframe(pd.DataFrame([{"medida": d["id"], "esperado": usd(d["esperado"]), "real": usd(d["real"]),
                                        "desvío": usd(d["desvio"]), "desvío %": pct(d["desvio_pct"]),
                                        "¿dentro del rango?": {None: "sin rango", True: "sí", False: "no"}[d["dentro_rango"]]}
                                       for d in des]), hide_index=True)
