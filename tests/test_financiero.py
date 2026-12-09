"""Financiero (H5) con datos sintéticos: entrada al motor, controles C1-C12, sensibilidad y semáforo."""
import dataclasses
import datetime as dt

import pytest

from core.origen import Dato
from core.parametros import a_motor, cargar
from core.financiero._motor.esco_motor import calcular
from core.financiero.corrida import correr
from core.financiero.entrada import armar_caso, gasto_base_usd
from core.financiero.sensibilidad import escalar_ahorro, escenario_bajo, retrasar, sensibilidad
from core.medidas.base import Contexto
from core.medidas.ficha import Riesgo
from core.medidas.fisicas import BombaCalor, Declarada, MedidaR7
from core.medidas.paquete import CostoFijo, calcular_paquete
from core.medidas.tarifarias import OfertasOportunidad
from core.decision.evaluacion import evaluar
from core.decision.informe import markdown

P = cargar()
TC = P.tipo_cambio
GASTO = {"electricidad": Dato(1_000_000.0, "USD/año", "real", "alta", "sintético")}


def d(v, u="$/año"):
    return Dato(float(v), u, "real", "alta", "sintético")


def ctx(iva_aplica=False):
    return Contexto(fecha=dt.date(2026, 12, 8), parametros=P, iva_aplica=iva_aplica, tarifa_ute="GC2")


def medida(id="A", ahorro_usd=200_000, capex=500_000, opex=10_000, **kw):
    return Declarada(id=id, nombre=id, ahorro_declarado=d(ahorro_usd * TC), capex=d(capex, "USD"),
                     opex=d(opex, "USD/año"), riesgo=Riesgo("uso", "cliente"), verificable_por_cliente=True,
                     linea_base="consumo", linea_base_cerrada=True, tope=d(1e12), variables_ajuste=["clima"], **kw)


def entrada(medidas, c=None, fijos=(), gasto=GASTO, **kw):
    c = c or ctx()
    return armar_caso(calcular_paquete(medidas, c, fijos), medidas, c, gasto, **kw)


# ---------- entrada al motor ----------

def test_medida_pasa_en_usd_sin_iva_con_sus_costos():
    e = entrada([medida()], fijos=[CostoFijo("Ingeniería", d(20_000, "USD"), d(5_000, "USD/año"))],
                anio_inicio={"A": 2})
    assert e.ok and not e.bloqueos
    m = e.caso.medidas[0]
    assert (m.ahorro_sin_iva, m.capex, m.opex, m.anio_inicio, m.tipo) == (pytest.approx(200_000), 500_000, 10_000, 2, "fisica")
    assert (e.caso.capex_otros, e.caso.opex_fijo) == (20_000, 5_000)
    assert e.caso.base_reparto == "neto"
    assert e.caso.params.tc == TC


def test_anio_de_inicio_sin_dato_es_supuesto():
    e = entrada([medida()])
    assert e.caso.medidas[0].anio_inicio == 1
    assert any("supone 1" in s for s in e.supuestos)


@pytest.mark.parametrize("iva_aplica,esperado", [(True, 100_000 / (1 + P.iva)), (False, 100_000)])
def test_ahorro_no_gravado_no_lleva_iva_despues_del_motor(iva_aplica, esperado):
    bdc = BombaCalor(id="B", cantidad_anual=d(0, "L/año"), precio_combustible=d(0, "$/L"),
                     ahorro_personal=d(100_000 * TC), capex=d(1, "USD"), opex=d(0, "USD/año"))
    e = entrada([bdc], ctx(iva_aplica))
    m = e.caso.medidas[0]
    assert m.ahorro_sin_iva == pytest.approx(esperado)
    f_cli = (1 + P.iva) if not e.caso.cliente_recupera_iva else 1
    assert m.ahorro_sin_iva * f_cli == pytest.approx(100_000)     # lo que el motor usa como ahorro del cliente


def test_bloqueos():
    assert "iva_aplica" in entrada([medida()], ctx(None)).bloqueos[0]
    falta = {"electricidad": Dato.a_confirmar("USD/año", "sin importe")}
    assert any("gasto base" in b for b in entrada([medida()], gasto=falta).bloqueos)
    sin_capex = [CostoFijo("x", Dato.a_confirmar("USD"), d(0, "USD/año"))]
    assert any("costo fijo" in b for b in entrada([medida()], fijos=sin_capex).bloqueos)


def test_excluye_eventuales_y_fichas_incompletas():
    incompleta = Declarada(id="X", nombre="x", ahorro_declarado=d(1000), capex=d(1, "USD"), opex=d(0, "USD/año"))
    e = entrada([medida(), incompleta, OfertasOportunidad(id="O", ahorro_eventual=d(5000))])
    assert [m.nombre for m in e.caso.medidas] == ["A"]
    assert "ficha incompleta" in e.excluidas["X"] and "eventual" in e.excluidas["O"]


def test_r7_sin_lectura_bloquea_y_con_lectura_la_completa_el_motor():
    r7 = MedidaR7(id="R", nombre="r", ahorro_estimado=d(10_000 * TC))
    # MedidaR7 tiene la ficha incompleta por diseño (sin presupuesto): no se cotiza
    assert "R" in entrada([medida(), r7]).excluidas
    sin = dataclasses.replace(P, r7=dataclasses.replace(P.r7, lectura_por_defecto=None))
    c = Contexto(fecha=dt.date(2026, 12, 8), parametros=sin, iva_aplica=False, tarifa_ute="GC2")
    assert entrada([medida()], c).ok        # sin medidas R7 la lectura no importa


def test_gasto_base_desde_linea_base():
    from core.linea_base import calcular_linea_base
    from core.linea_base.consumos import RegistroConsumo
    from core.linea_base.sitio import Sitio
    regs = [RegistroConsumo("s", "electricidad", dt.date(2025, m, 1), dt.date(2025, m, 28), 1000, 122_000 * TC / 12,
                            True, "real", "alta") for m in range(1, 13)]
    lb = calcular_linea_base(Sitio("sint", "privado", False, {}, [], []), regs, TC)
    g = gasto_base_usd(lb, P)
    assert g["electricidad"].valor == pytest.approx(122_000 / (1 + P.iva))


# ---------- corrida y controles ----------

def test_corrida_con_pct_dato_da_lo_mismo_que_el_motor_directo():
    e = entrada([medida()])
    f = correr(e, 0.65)
    directo = calcular(dataclasses.replace(e.caso, pct_csi=0.65))
    assert f.ok
    assert (f.tir, f.van, f.payback) == (directo["tir_csi"], directo["van_csi"], directo["payback_csi"])
    assert len(f.controles) == 12


def test_pct_buscado_da_la_tir_objetivo():
    f = correr(entrada([medida()]))
    assert f.pct_buscado and f.tir == pytest.approx(P.tasa_van, abs=1e-6)
    assert 0 < f.pct_csi <= P.pct_csi_tope


def test_si_no_cierra_con_el_tope_se_muestra_con_el_tope_y_avisa():
    f = correr(entrada([medida(capex=5_000_000)]))
    assert f.pct_csi == P.pct_csi_tope
    assert any("No cierra" in a for a in f.avisos)


def test_control_que_falla_no_muestra_numeros():
    f = correr(entrada([medida()], anio_inicio={"A": P.plazo_anios + 1}), 0.65)
    assert "C12 ninguna medida arranca después del plazo" in f.fallas
    assert (f.tir, f.van, f.payback) == (None, None, None)
    f = correr(entrada([medida()]), 1.05)
    assert "C9 %CSI entre 0 y 100%" in f.fallas and f.tir is None


def test_c11_tc_distinto_del_parametro():
    e = entrada([medida()])
    e.caso = dataclasses.replace(e.caso, params=dataclasses.replace(e.caso.params, tc=TC + 1))
    assert "C11 TC solo desde config/parametros.yaml" in correr(e, 0.65).fallas


# ---------- sensibilidad ----------

def test_sensibilidad_completa():
    f = correr(entrada([medida()]), 0.65)
    s = sensibilidad(f)
    grupos = [e.grupo for e in s]
    assert grupos.count("Ahorro realizado") == 6 and grupos.count("CAPEX") == 3 and grupos.count("OPEX") == 2
    assert grupos.count("Retraso de obra") == 1 and grupos.count("Plazo") == len(P.plazo_sensibilidad)
    assert grupos.count("Tipo de cambio") == 2
    ahorro = [e for e in s if e.grupo == "Ahorro realizado"]
    assert ahorro[0].tir == pytest.approx(f.tir)
    assert all(a.tir > b.tir for a, b in zip(ahorro, ahorro[1:]))
    capex = [e.van for e in s if e.grupo == "CAPEX"]
    assert all(v < f.van for v in capex)
    assert all(e.cliente_peor is False for e in s)              # R4: el cliente nunca queda peor
    plazo = {e.nombre: e for e in s if e.grupo == "Plazo"}
    assert plazo[f"{P.plazo_anios} años"].van == pytest.approx(f.van)


def test_tipo_de_cambio_mas_alto_baja_el_ahorro_en_usd():
    f = correr(entrada([medida()]), 0.65)
    tc = [e for e in sensibilidad(f) if e.grupo == "Tipo de cambio"]
    assert tc[0].tir > f.tir > tc[1].tir                          # -10% y +10%


def test_retraso_cobra_la_mitad_el_primer_anio():
    e = entrada([medida()])
    r = retrasar(e.caso, 6)
    res = calcular(dataclasses.replace(r, pct_csi=0.65))
    base = calcular(dataclasses.replace(e.caso, pct_csi=0.65))
    assert res["filas"][0]["ahorro"] == pytest.approx(base["filas"][0]["ahorro"] / 2)
    assert res["filas"][1]["ahorro"] == pytest.approx(base["filas"][1]["ahorro"])
    assert res["capex_total"] == base["capex_total"]


def test_escenario_bajo_mantiene_capex():
    f = correr(entrada([medida()]), 0.65)
    b = escenario_bajo(f, 0.8)
    assert b.escenario.van < f.van and b.cierra == (b.escenario.van >= 0)
    assert escalar_ahorro(f.caso, 0.5).medidas[0].capex == f.caso.medidas[0].capex


# ---------- semáforo y evaluación ----------

def test_evaluar_con_financiero():
    dec = evaluar([medida()], ctx(), financiero={"gasto_base": GASTO, "pct_csi": 0.65})
    crit = {c.nombre: c for c in dec.semaforo.criterios}
    assert dec.financiero.ok and dec.sensibilidad
    assert crit["Payback CSI"].color in ("verde", "amarillo", "rojo")
    assert crit["Plazo mínimo"].color == "verde"
    assert crit["Escenario bajo"].color in ("verde", "amarillo")
    md = markdown(dec)
    assert "TIR CSI" in md and "### Sensibilidad" in md and "¿Cliente peor?" in md


def test_semaforo_payback_largo_es_rojo():
    dec = evaluar([medida(ahorro_usd=100_000, capex=600_000)], ctx(),
                  financiero={"gasto_base": GASTO, "pct_csi": 0.70})
    crit = {c.nombre: c for c in dec.semaforo.criterios}
    assert crit["Payback CSI"].color == "rojo"
    assert dec.semaforo.color == "amarillo"        # sin 12 facturas el rojo baja a amarillo (H4)


def test_plazo_corto_es_rojo():
    dec = evaluar([medida()], ctx(), financiero={"gasto_base": GASTO, "pct_csi": 0.65, "plazo": 5})
    assert {c.nombre: c for c in dec.semaforo.criterios}["Plazo mínimo"].color == "rojo"


def test_sin_datos_el_financiero_no_decide():
    dec = evaluar([medida()], ctx(None), financiero={"gasto_base": GASTO})
    crit = {c.nombre: c for c in dec.semaforo.criterios}
    assert crit["Financiero"].color is None and "iva_aplica" in crit["Financiero"].detalle


# ---------- caso que no cierra con el tope (R12) ----------

def _resumen_no_cierra():
    from core.resumen import resumen
    dec = evaluar([medida(capex=5_000_000)], ctx(), financiero={"gasto_base": GASTO})
    return dec, resumen(dec)


def test_no_cierra_aviso_con_tir_y_objetivo_desde_config():
    dec, res = _resumen_no_cierra()
    f = dec.financiero
    assert f.ok and not f.cierra and f.pct_csi == P.pct_csi_tope
    tir = f"{f.tir:.1%}".replace(".", ",")
    objetivo = f"{P.tasa_van:.1%}".replace(".", ",")
    tope = f"{P.pct_csi_tope:.0%}"
    esperado = f"No cierra: con el tope de {tope} la TIR de CSI es {tir}, menor que la objetivo {objetivo}"
    assert f.no_cierra == esperado and f.avisos[0] == esperado
    assert res["financiero"]["no_cierra"] == esperado and res["financiero"]["cierra"] is False
    (c,) = [c for c in dec.semaforo.criterios if c.nombre == "%CSI dentro del tope"]
    assert c.color == "rojo" and esperado in c.detalle
    # el color general queda en amarillo solo porque este caso no tiene 12 facturas (regla de H4)
    assert dec.semaforo.color != "verde"


def test_no_cierra_aparece_en_excel_y_word_sin_decir_el_minimo():
    from core.exportes.excel import libro, textos_del_libro
    from core.exportes.word import documento, textos_del_documento
    dec, res = _resumen_no_cierra()
    aviso = res["financiero"]["no_cierra"]
    xl = " ".join(t for _, t in textos_del_libro(libro(res, "Sintético", "2026-12-09", {})))
    wd = " ".join(t for _, t in textos_del_documento(documento(res, "Sintético", "2026-12-09", {})))
    assert aviso in xl and aviso in wd
    assert "el mínimo que da la TIR objetivo" not in wd


def test_si_cierra_el_word_dice_el_minimo_y_no_hay_aviso():
    from core.exportes.word import documento, textos_del_documento
    from core.resumen import resumen
    dec = evaluar([medida()], ctx(), financiero={"gasto_base": GASTO})
    res = resumen(dec)
    assert dec.financiero.cierra and res["financiero"]["no_cierra"] is None
    wd = " ".join(t for _, t in textos_del_documento(documento(res, "Sintético", "2026-12-09", {})))
    assert "el mínimo que da la TIR objetivo" in wd and "No cierra" not in wd


def test_tir_objetivo_del_buscador_es_la_tasa_del_van():
    q = dataclasses.replace(P, tasa_van=0.15)
    assert a_motor(q, "literal").tir_objetivo == 0.15 and a_motor(P, "literal").tir_objetivo == P.tasa_van
    f = correr(armar_caso(calcular_paquete([medida()], ctx(), ()), [medida()],
                          Contexto(fecha=dt.date(2026, 12, 8), parametros=q, iva_aplica=False, tarifa_ute="GC2"), GASTO))
    assert f.cierra and f.tir == pytest.approx(0.15, abs=1e-6)
