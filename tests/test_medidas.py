"""Medidas y paquete con datos sintéticos (números inventados)."""
import dataclasses
import datetime as dt

import pytest

from core.origen import Dato
from core.parametros import cargar
from core.linea_base.energeticos import cargar_energeticos
from core.medidas.base import Contexto, Interacciones
from core.medidas.capex import Partida, Rubrado, capex_medida, r7
from core.medidas.ficha import Ficha, Riesgo
from core.medidas.fisicas import FV, LED, BombaCalor, Declarada, MedidaR7, OsmosisPozo, Variadores
from core.medidas.informe import comparar, markdown
from core.medidas.lector import dato
from core.medidas.paquete import CostoFijo, calcular_paquete
from core.medidas.tarifarias import OfertasOportunidad, PotenciaContratada, Reactiva
from tests.fabrica_facturas import serie_gc2

P = cargar()
FECHA = dt.date(2026, 12, 8)


def d(v, u="$/año", origen="real", conf="alta"):
    return Dato(float(v), u, origen, conf, "sintético")


def ctx(facturas=(), iva_aplica=True, **kw):
    return Contexto(fecha=FECHA, parametros=kw.pop("parametros", P), iva_aplica=iva_aplica,
                    tarifa_ute="GC2", facturas=list(facturas), **kw)


def declarada(id, ahorro, capex=1000, opex=10, grupo=None):
    return Declarada(id=id, nombre=id, ahorro_declarado=d(ahorro), capex=d(capex, "USD"), opex=d(opex, "USD/año"),
                     grupo_no_suma=grupo, riesgo=Riesgo("uso", "cliente"), verificable_por_cliente=True,
                     linea_base="consumo", linea_base_cerrada=True, tope=d(ahorro * 2), variables_ajuste=["clima"])


# ---------- ficha ----------

def test_ficha_completa_no_tiene_faltantes():
    r = declarada("X", 100).calcular(ctx(), Interacciones())
    assert r.ficha.campos_faltantes() == []
    assert r.ficha.cobro_sin_piso


def test_ficha_incompleta_lista_lo_que_falta():
    r = Declarada(id="Y", nombre="y", ahorro_declarado=d(1), capex=d(1, "USD")).calcular(ctx(), Interacciones())
    falta = r.ficha.campos_faltantes()
    for campo in ("verificable_por_cliente", "linea_base_cerrada", "tope", "variables_ajuste", "opex",
                  "riesgo_dominante"):
        assert campo in falta


def test_ficha_con_piso_no_se_puede_crear():
    with pytest.raises(ValueError, match="R4"):
        Ficha("Z", "directa", "a", "b", True, "lb", True, "f", {}, None, [], d(1, "USD"), d(0, "USD/año"),
              False, None)


# ---------- CAPEX ----------

def test_r7_sin_lectura_elegida_queda_a_confirmar():
    capex, opex, rango = r7(d(1000, "USD/año"), dataclasses.replace(P, r7=dataclasses.replace(P.r7, lectura_por_defecto=None)))
    assert capex.falta and opex.falta
    assert rango == P.r7.rango_ahorro


@pytest.mark.parametrize("lectura", ["literal", "homogenea_iva"])
def test_r7_lecturas(lectura):
    factor = 1.0 if lectura == "literal" else 1 + P.iva
    capex, opex, _ = r7(d(1000, "USD/año"), P, lectura)
    assert capex.valor == pytest.approx(1000 * P.r7.capex_sobre_ahorro * factor)
    assert opex.valor == pytest.approx(1000 * P.r7.opex_sobre_ahorro * factor)


def test_rubrado_suma_imprevistos_por_seccion():
    rb = Rubrado(activos_fijos=[Partida("equipos", "bomba", "u", 2, 100)],
                 obra_civil=[Partida("obra", "base", "gl", 1, 50)], imprevistos=0.1)
    assert rb.total == pytest.approx(250 * 1.1)
    assert capex_medida(None, rb).valor == pytest.approx(275)
    assert capex_medida(d(999, "USD"), rb).valor == 999          # la cotización manda
    assert capex_medida(None, None).falta


def test_medida_r7_rango():
    p = dataclasses.replace(P, r7=dataclasses.replace(P.r7, lectura_por_defecto="literal"))
    r = MedidaR7(id="R", nombre="r", ahorro_estimado=d(41000)).calcular(ctx(parametros=p), Interacciones())
    rmin, rmax = P.r7.rango_ahorro
    assert r.ahorro_min.valor == pytest.approx(41000 * (1 + rmin))
    assert r.ahorro_max.valor == pytest.approx(41000 * (1 + rmax))
    assert r.ficha.capex.valor == pytest.approx(41000 / P.tipo_cambio * P.r7.capex_sobre_ahorro)


# ---------- físicas ----------

def test_fv_valoriza_a_llano_y_genera_kwh():
    c = ctx()
    r = FV(id="F", generacion_kwh=d(1000, "kWh/año"), capex=d(10000, "USD")).calcular(c, Interacciones())
    assert r.ahorro.valor == pytest.approx(1000 * c.precio_energia("llano").valor)
    assert r.kwh_generado == {"llano": 1000}
    assert r.ficha.opex.valor == pytest.approx(10000 * c.config["fv"]["opex_sobre_capex"]["valor"])


def test_bomba_de_calor_resta_la_electricidad_y_suma_kw():
    c = ctx()
    cfg = c.config["bomba_calor"]
    cop, eta = cfg["cop"]["valor"], cfg["eficiencia_caldera"]["valor"]
    assert (cop, eta) == (2.5, 0.75)
    pci = cargar_energeticos()["fuel_oil"].kwh_por_unidad
    horas = {t: cfg["horas_operacion"].get(t, 0) for t in ("punta", "llano", "valle")}
    precio_e = c.precio_ponderado(horas).valor
    m = BombaCalor(id="B", cantidad_anual=d(1000, "L/año"), precio_combustible=d(50, "$/L"),
                   ahorro_personal=d(300), capex=d(5000, "USD"))
    r = m.calcular(c, Interacciones())
    ce = 1000 * pci * eta / cop
    assert r.ahorro.valor == pytest.approx(1000 * 50 - ce * precio_e)
    assert r.ahorro_no_gravado.valor == 300
    assert sum(r.kwh_adicional.values()) == pytest.approx(ce)
    assert r.kw_adicional and all(v > 0 for v in r.kw_adicional.values())
    assert "punta" not in r.kw_adicional                          # no opera en Punta
    assert r.ficha.tope.valor == pytest.approx(1000 * 50 + 300)


def test_led_y_variadores_respetan_el_tope():
    c = ctx()
    t_led = c.config["topes"]["iluminacion"]["valor"]
    r = LED(id="L", cantidad=d(10, "u"), w_actual=d(100, "W"), w_nuevo=d(10, "W"), horas={"llano": 1000},
            capex=d(1, "USD")).calcular(c, Interacciones())
    assert r.ahorro.valor == pytest.approx(100 * t_led * 10 / 1000 * 1000 * c.precio_energia("llano").valor)
    t_var = c.config["topes"]["variadores_bombas"]["valor"]
    r = Variadores(id="V", potencia_kw=d(10, "kW"), horas={"valle": 100}, reduccion=d(0.9, "fracción"),
                   capex=d(1, "USD")).calcular(c, Interacciones())
    assert r.ahorro.valor == pytest.approx(10 * 100 * t_var * c.precio_energia("valle").valor)
    assert any("topeada" in n for n in r.notas)


def test_osmosis_resta_energia_y_suma_kw():
    c = ctx()
    m = OsmosisPozo(id="O", volumen_m3=d(1000, "m3/año"), precio_ose=d(60, "$/m3"), saneamiento=d(20, "$/m3"),
                    costo_agua_tratada=d(10, "$/m3"), kwh_bombeo=d(2000, "kWh/año"), kw_bombeo=d(5, "kW"),
                    horas={"llano": 1})
    r = m.calcular(c, Interacciones())
    assert r.ahorro.valor == pytest.approx(1000 * 70 - 2000 * c.precio_energia("llano").valor)
    assert r.kw_adicional == {"llano": 5} and r.kwh_adicional == {"llano": 2000}


# ---------- tarifarias ----------

def test_potencia_sin_12_facturas_ahorra_cero():
    r = PotenciaContratada(id="P").calcular(ctx(serie_gc2(n=6)), Interacciones())
    assert r.ahorro.valor == 0


def test_potencia_baja_si_otra_medida_suma_kw():
    c = ctx(serie_gc2(pmax=100, pc=200))
    sola = PotenciaContratada(id="P").calcular(c, Interacciones()).ahorro.valor
    con_kw = PotenciaContratada(id="P").calcular(c, Interacciones(kw_adicional={"llano": 30, "valle": 30})).ahorro.valor
    assert sola > con_kw > 0


def test_potencia_respeta_la_reserva():
    c = ctx(serie_gc2(pmax=100, pc=200))
    sin = PotenciaContratada(id="P").calcular(c, Interacciones()).ahorro.valor
    con = PotenciaContratada(id="P", reserva_kw={"valle": 190}).calcular(c, Interacciones())
    assert con.ficha.constantes["pc_propuesta_valle"].valor >= 190
    assert con.ahorro.valor < sin


def test_reactiva_se_calcula_despues_de_la_fv():
    c = ctx(serie_gc2())
    sin = Reactiva(id="Q", capex=d(1, "USD")).calcular(c, Interacciones())
    con = Reactiva(id="Q", capex=d(1, "USD")).calcular(c, Interacciones(kwh_generado={"llano": 36000}))
    assert con.ahorro.valor >= sin.ahorro.valor
    assert any("FV" in n for n in con.notas)
    assert sin.ficha.opex.falta                                   # OPEX del banco: [A CONFIRMAR] si no se da


# ---------- paquete ----------

def test_paquete_ordena_por_fase_aunque_la_lista_venga_al_reves():
    c = ctx(serie_gc2(pmax=100, pc=200))
    bdc = BombaCalor(id="B", cantidad_anual=d(1000, "L/año"), precio_combustible=d(50, "$/L"),
                     kw_adicional={"llano": 30, "valle": 30}, capex=d(1, "USD"), opex=d(0, "USD/año"))
    pot = PotenciaContratada(id="P")
    r = calcular_paquete([pot, bdc], c)
    ahorro_pot = next(l for l in r.lineas if l.resultado.ficha.id == "P").resultado.ahorro.valor
    assert ahorro_pot == pytest.approx(
        PotenciaContratada(id="P").calcular(c, Interacciones(kw_adicional={"llano": 30, "valle": 30})).ahorro.valor)


def test_grupo_no_suma_cuenta_el_mayor_y_suma_los_capex():
    r = calcular_paquete([declarada("A", 4100, capex=100), declarada("B", 8200, capex=200, grupo="g"),
                          declarada("C", 41000, capex=300, grupo="g")], ctx())
    f = 1 + P.iva
    assert r.ahorro.valor == pytest.approx((4100 + 41000) * f / P.tipo_cambio)
    assert r.capex.valor == 600
    assert [l.cuenta for l in r.lineas] == [True, False, True]


def test_eventual_no_entra_al_ahorro():
    of = OfertasOportunidad(id="E", ahorro_eventual=d(41000))
    r = calcular_paquete([declarada("A", 4100), of], ctx(iva_aplica=False))
    assert r.ahorro.valor == pytest.approx(4100 / P.tipo_cambio)
    assert not r.lineas[1].cuenta


def test_iva_y_no_gravado():
    bdc = BombaCalor(id="B", cantidad_anual=d(1000, "L/año"), precio_combustible=d(50, "$/L"),
                     ahorro_personal=d(4100), capex=d(1, "USD"), opex=d(0, "USD/año"))
    c = ctx()
    grav = bdc.calcular(c, Interacciones()).ahorro.valor
    con = calcular_paquete([bdc], c).ahorro.valor
    sin = calcular_paquete([bdc], ctx(iva_aplica=False)).ahorro.valor
    assert con == pytest.approx((grav * (1 + P.iva) + 4100) / P.tipo_cambio)
    assert sin == pytest.approx((grav + 4100) / P.tipo_cambio)
    assert calcular_paquete([bdc], ctx(iva_aplica=None)).avisos[0].startswith("[A CONFIRMAR]")


def test_si_falta_un_numero_el_total_queda_a_confirmar():
    sin_capex = Declarada(id="X", nombre="x", ahorro_declarado=d(100), opex=d(1, "USD/año"))
    r = calcular_paquete([declarada("A", 100), sin_capex], ctx(), [CostoFijo("Ing", d(10, "USD"), d(0, "USD/año"))])
    assert r.capex.falta and not r.opex.falta
    assert "X" in r.no_cotizables


def test_avisos_de_concentracion_y_capex_sin_ahorro():
    r = calcular_paquete([declarada("A", 1000), declarada("B", 10), declarada("C", 0)], ctx())
    assert any("Concentración: A" in a for a in r.avisos)
    assert any("C: CAPEX sin ahorro" in a for a in r.avisos)


def test_informe_compara_contra_planilla():
    r = calcular_paquete([declarada("A", 4100)], ctx(iva_aplica=False), [CostoFijo("Ing", d(10, "USD"), d(5, "USD/año"))])
    ref = {"A": {"capex": 1000, "opex": 10, "ahorro": 90}, "total": {"capex": 1010, "opex": 15, "ahorro": 90}}
    filas = {f["id"]: f for f in comparar(r, ref)}
    assert filas["total"]["dif"]["capex"] == 0
    assert filas["A"]["dif"]["ahorro"] == pytest.approx(4100 / P.tipo_cambio - 90)
    assert "| A |" in markdown(r, ref)


def test_lector_pasa_usd_a_pesos_y_saca_iva():
    x = dato({"valor": 100, "moneda": "USD", "tc": 50, "con_iva": True, "origen": "real", "confianza": "alta"},
             "$/año", P)
    assert x.valor == pytest.approx(100 * 50 / (1 + P.iva))
    assert dato({"valor": None, "fuente": "f"}, "$/año", P).falta
