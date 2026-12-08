"""Nivel, regla de certeza v1, datos faltantes y semáforo con datos sintéticos (números inventados)."""
import copy
import datetime as dt

import pytest

from core.origen import Dato
from core.parametros import cargar
from core.medidas.base import Contexto
from core.medidas.ficha import Riesgo
from core.medidas.fisicas import Declarada, MedidaR7
from core.medidas.tarifarias import PotenciaContratada, Reactiva
from core.decision.config import cargar_decision
from core.decision.evaluacion import evaluar
from core.decision.informe import markdown
from core.decision.niveles import datos_presentes, nivel
from tests.fabrica_facturas import serie_gc2

P = cargar()
CFG = cargar_decision()
FECHA = dt.date(2026, 12, 8)


def d(v, u="$/año"):
    return Dato(float(v), u, "real", "alta", "sintético")


def ctx(facturas=(), iva_aplica=False, parametros=P):
    return Contexto(fecha=FECHA, parametros=parametros, iva_aplica=iva_aplica, tarifa_ute="GC2",
                    facturas=list(facturas))


def declarada(id, ahorro_usd, capex_usd, opex_usd=0, **kw):
    """Medida física con ficha completa; ahorro en USD/año (se pasa a $ con el TC del parámetro)."""
    return Declarada(id=id, nombre=id, ahorro_declarado=d(ahorro_usd * P.tipo_cambio), capex=d(capex_usd, "USD"),
                     opex=d(opex_usd, "USD/año"), riesgo=Riesgo("uso", "cliente"), verificable_por_cliente=True,
                     linea_base="consumo", linea_base_cerrada=True, tope=d(ahorro_usd * P.tipo_cambio * 2),
                     variables_ajuste=["clima"], **kw)


def con_rango_fisico(rango):
    cfg = copy.deepcopy(CFG)
    cfg["rangos"]["fisica_datos"]["rango"] = rango
    return cfg


# ---------- niveles ----------

def test_niveles_segun_datos():
    assert nivel(datos_presentes([], ["combustibles", "curva_15min"]), CFG) is None
    assert nivel(datos_presentes(serie_gc2()), CFG) == "N1"
    assert nivel(datos_presentes(serie_gc2(n=11)), CFG) is None
    assert nivel(datos_presentes(serie_gc2(), ["combustibles", "curva_15min"]), CFG) == "N2"
    assert nivel(datos_presentes(serie_gc2(), ["combustibles"]), CFG) == "N1"
    todo = ["combustibles", "curva_15min", "equipos", "mantenimiento", "planos_fotos", "relevamiento"]
    assert nivel(datos_presentes(serie_gc2(), todo), CFG) == "N4"


def test_declarar_facturas_no_alcanza_hay_que_cargarlas():
    assert "facturas_12" not in datos_presentes([], ["facturas_12"])


def test_config_rechaza_un_nivel_con_un_dato_desconocido(tmp_path):
    import yaml
    from core.decision.config import ARCHIVO_DECISION
    cfg = yaml.safe_load(ARCHIVO_DECISION.read_text(encoding="utf-8"))
    cfg["niveles"]["N2"]["requiere"].append("inventado")
    ruta = tmp_path / "decision.yaml"
    ruta.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ValueError, match="inventado"):
        cargar_decision(ruta)


# ---------- aceptación H4 ----------

def test_sitio_con_solo_facturas_sale_en_n1_con_rango():
    dec = evaluar([PotenciaContratada(id="P"), Reactiva(id="Q", capex=d(1000, "USD"), opex=d(0, "USD/año"))],
                  ctx(serie_gc2(pmax=100, pc=200)))
    assert dec.nivel == "N1"
    assert not dec.ahorro_min.falta and not dec.ahorro_max.falta
    assert 0 < dec.ahorro_min.valor < dec.ahorro_max.valor
    assert dec.ahorro_min.valor <= dec.paquete.ahorro.valor <= dec.ahorro_max.valor
    assert dec.rangos["P"].tipo == "tarifaria_facturas"


def test_sitio_sin_facturas_no_estima_potencia_y_pide_facturas():
    dec = evaluar([PotenciaContratada(id="P"), Reactiva(id="Q", capex=d(1000, "USD"), opex=d(0, "USD/año"))],
                  ctx([]), otros_datos=["datos_generales", "combustibles"])
    assert dec.nivel is None
    assert dec.paquete.ahorro.valor == 0
    assert dec.rangos["P"].tipo == "tarifaria_sin_facturas"
    assert (dec.ahorro_min.valor, dec.ahorro_max.valor) == (0, 0)
    assert dec.faltantes[0].clave == "facturas_12" and dec.faltantes[0].sube_a == "N1"
    assert dec.semaforo.color == "amarillo"                     # nunca rojo sin facturas
    assert "12 facturas" in dec.semaforo.accion


# ---------- regla de certeza v1 ----------

def test_r7_usa_el_rango_de_parametros():
    dec = evaluar([MedidaR7(id="R", nombre="r", ahorro_estimado=d(10000 * P.tipo_cambio))], ctx(serie_gc2()))
    rmin, rmax = P.r7.rango_ahorro
    r = dec.rangos["R"]
    assert r.tipo == "r7"
    assert r.minimo.valor == pytest.approx(10000 * (1 + rmin))
    assert r.maximo.valor == pytest.approx(10000 * (1 + rmax))


def test_fisica_con_datos_sin_rango_definido_queda_a_confirmar():
    dec = evaluar([declarada("F", 10000, 5000)], ctx(serie_gc2()))
    assert not dec.rangos["F"].definido
    assert dec.ahorro_min.falta and "[A CONFIRMAR]" in dec.rangos["F"].minimo.fuente


def test_rango_del_paquete_es_suma_de_minimos_y_maximos():
    cfg = con_rango_fisico([-0.2, 0.1])
    dec = evaluar([declarada("A", 10000, 1), declarada("B", 30000, 1),
                   MedidaR7(id="R", nombre="r", ahorro_estimado=d(5000 * P.tipo_cambio))], ctx(serie_gc2()), cfg=cfg)
    rmin, rmax = P.r7.rango_ahorro
    assert dec.ahorro_min.valor == pytest.approx(40000 * 0.8 + 5000 * (1 + rmin))
    assert dec.ahorro_max.valor == pytest.approx(40000 * 1.1 + 5000 * (1 + rmax))


def test_rango_despues_de_grupos_que_no_se_suman():
    cfg = con_rango_fisico([-0.2, 0.1])
    dec = evaluar([declarada("A", 10000, 1, grupo_no_suma="g"), declarada("B", 30000, 1, grupo_no_suma="g")],
                  ctx(serie_gc2()), cfg=cfg)
    assert set(dec.rangos) == {"B"}
    assert dec.ahorro_max.valor == pytest.approx(30000 * 1.1)


def test_porcentaje_del_gasto_usa_el_rango_de_r7():
    dec = evaluar([declarada("G", 10000, 1, estimacion="porcentaje_gasto")], ctx(serie_gc2()))
    assert dec.rangos["G"].minimo.valor == pytest.approx(10000 * (1 + P.r7.rango_ahorro[0]))


# ---------- datos faltantes ----------

def test_faltantes_ordenados_nivel_siguiente_y_ahorro():
    cfg = con_rango_fisico(None)
    dec = evaluar([declarada("E", 50000, 1, ), MedidaR7(id="R", nombre="r", ahorro_estimado=d(1000))],
                  ctx(serie_gc2()), otros_datos=["datos_generales"], cfg=cfg)
    claves = [f.clave for f in dec.faltantes]
    # N1 alcanzado: primero lo que pide N2 (combustibles: esfuerzo bajo; curva: medio)
    assert claves[:2] == ["combustibles", "curva_15min"]
    # después, lo que más ahorro sin rango destraba: inventario de equipos (E) antes que cotización (R)
    assert claves.index("equipos") < claves.index("cotizacion")
    eq = next(f for f in dec.faltantes if f.clave == "equipos")
    assert eq.medidas == ["E"] and eq.ahorro_usd == pytest.approx(50000)
    assert "datos_generales" not in claves


# ---------- semáforo ----------

@pytest.mark.parametrize("capex,color", [(100000, "verde"), (180000, "amarillo"), (300000, "rojo")])
def test_semaforo_capex_sobre_ahorro(capex, color):
    dec = evaluar([declarada("A", 100000, capex)], ctx(serie_gc2()), cfg=con_rango_fisico([-0.2, 0.2]))
    crit = {c.nombre: c for c in dec.semaforo.criterios}
    assert crit["CAPEX / ahorro"].color == color
    assert dec.semaforo.color == color


def test_semaforo_ahorro_neto_minimo():
    dec = evaluar([declarada("A", 15000, 1000, opex_usd=1000)], ctx(serie_gc2()), cfg=con_rango_fisico([-0.2, 0.2]))
    assert dec.semaforo.color == "rojo"
    assert dec.semaforo.accion == "No relevar"


def test_semaforo_ahorro_creible_sin_rango_es_amarillo():
    dec = evaluar([declarada("A", 100000, 100000)], ctx(serie_gc2()))
    crit = {c.nombre: c for c in dec.semaforo.criterios}
    assert crit["Ahorro creíble"].color == "amarillo"
    assert dec.semaforo.color == "amarillo"


def test_umbral_null_no_decide():
    cfg = con_rango_fisico([-0.2, 0.2])
    cfg["semaforo"]["capex_sobre_ahorro"]["verde_hasta"] = None
    cfg["semaforo"]["ahorro_neto_minimo_usd"]["valor"] = None
    dec = evaluar([declarada("A", 100000, 900000)], ctx(serie_gc2()), cfg=cfg)
    crit = {c.nombre: c for c in dec.semaforo.criterios}
    assert crit["CAPEX / ahorro"].color is None and "[A CONFIRMAR]" in crit["CAPEX / ahorro"].detalle
    assert crit["Certeza mínima"].color is None
    assert dec.semaforo.color == "verde"


def test_concentracion_es_alerta_sin_cambiar_el_color():
    cfg = con_rango_fisico([-0.2, 0.2])
    dec = evaluar([declarada("A", 90000, 50000), declarada("B", 10000, 50000)], ctx(serie_gc2()), cfg=cfg)
    assert any(a.startswith("Concentración: A") for a in dec.semaforo.avisos)
    assert dec.semaforo.color == "verde"


def test_informe():
    dec = evaluar([PotenciaContratada(id="P")], ctx([]))
    md = markdown(dec)
    assert "AMARILLO" in md and "no llega a N1" in md and "| 1 | 12 facturas" in md
