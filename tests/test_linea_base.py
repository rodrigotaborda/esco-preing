"""Línea base del sitio con datos sintéticos."""
import datetime as dt

import pytest

from core.linea_base import calcular_linea_base
from core.linea_base.consumos import RegistroConsumo, linea_base_energetico
from core.linea_base.energeticos import cargar_energeticos
from core.linea_base.lectores import leer_sitio
from core.linea_base.sitio import CAMPOS_SITIO, Sitio
from core.origen import Dato
from core.parametros import cargar

CAT = cargar_energeticos()
TC = cargar().tipo_cambio


def fin_de_mes(anio, mes):
    return (dt.date(anio + mes // 12, mes % 12 + 1, 1) - dt.timedelta(days=1))


def mensuales(energetico, anio, mes, n, cantidad, importe=None, suministro="s1", confianza="alta"):
    out = []
    for i in range(n):
        k = mes - 1 + i
        a, m = anio + k // 12, k % 12 + 1
        out.append(RegistroConsumo(suministro, energetico, dt.date(a, m, 1), fin_de_mes(a, m),
                                   cantidad(i) if callable(cantidad) else cantidad, importe, False, "real", confianza))
    return out


def sitio(**datos):
    return Sitio("Sintético", "mutualista", True, {k: Dato(v, CAMPOS_SITIO[k], "real", "alta") for k, v in datos.items()})


def test_catalogo_con_pci_del_ine_y_gas_natural_a_confirmar():
    assert CAT["fuel_oil"].kwh_por_unidad == pytest.approx(9239 / 860)
    assert CAT["supergas"].unidad == "kg"
    assert CAT["gas_natural"].kwh_por_unidad is None
    assert not CAT["agua"].es_energia


def test_electricidad_ultimos_12_meses():
    regs = mensuales("electricidad", 2025, 2, 14, lambda i: 1000 + i, importe=5000.0)
    lb = linea_base_energetico(regs, CAT["electricidad"])
    assert lb.cantidad.valor == sum(1000 + i for i in range(2, 14))   # abr-2025 a mar-2026
    assert lb.importe.valor == 12 * 5000.0
    assert lb.periodo == "04/2025 a 03/2026"
    assert lb.cantidad.origen == "real"


def test_factura_ute_del_ultimo_dia_al_ultimo_dia_cuenta_como_un_mes():
    r = RegistroConsumo("A", "electricidad", dt.date(2025, 12, 31), dt.date(2026, 1, 31), 1, None, None, "real", "alta")
    assert r.meses() == [(2026, 1)]
    anual = RegistroConsumo("A", "gas_natural", dt.date(2024, 12, 31), dt.date(2025, 12, 31), None, 12.0, None,
                            "real", "alta")
    assert len(anual.meses()) == 12 and anual.meses()[0] == (2025, 1)


def test_con_menos_de_12_meses_queda_a_confirmar_sin_extrapolar():
    regs = mensuales("electricidad", 2025, 11, 4, 1000.0, importe=5000.0)
    lb = linea_base_energetico(regs, CAT["electricidad"])
    assert lb.cantidad.falta and lb.importe.falta
    assert "faltan 8" in lb.cantidad.fuente
    assert len(lb.detalle) == 4                     # los 4 meses reales se muestran igual


def test_doce_meses_por_suministro():
    regs = mensuales("electricidad", 2025, 1, 12, 100.0) + mensuales("electricidad", 2025, 2, 11, 50.0, suministro="s2")
    lb = linea_base_energetico(regs, CAT["electricidad"])
    assert lb.cantidad.falta and "faltan 1" in lb.cantidad.fuente


def test_combustible_promedio_de_anios_completos():
    regs = (mensuales("fuel_oil", 2023, 1, 12, lambda i: 1000.0 if i % 2 else 0.0, importe=None)
            + mensuales("fuel_oil", 2024, 1, 12, lambda i: 1200.0 if i % 2 else 0.0)
            + mensuales("fuel_oil", 2025, 1, 6, 999.0))           # 2025 incompleto: no entra
    lb = linea_base_energetico(regs, CAT["fuel_oil"])
    assert lb.detalle == {"2023": 6000.0, "2024": 7200.0}
    assert lb.cantidad.valor == 6600.0
    assert lb.cantidad.origen == "calculado" and lb.periodo == "promedio 2023-2024"
    assert lb.kwh.valor == pytest.approx(6600 * 9239 / 860)


def test_solo_importe_sin_cantidad():
    regs = [RegistroConsumo("g", "gas_natural", dt.date(2024, 12, 31), dt.date(2025, 12, 31), None, 1000.0, None,
                            "real", "media", "gasto anual")]
    lb = linea_base_energetico(regs, CAT["gas_natural"])
    assert lb.cantidad.falta and lb.importe.valor == 1000.0
    assert lb.kwh.falta
    assert any("IVA" in a for a in lb.avisos)


def test_indicadores():
    s = sitio(superficie_m2=1000, camas=50)
    regs = (mensuales("electricidad", 2025, 1, 12, 1000.0, importe=6000.0)
            + mensuales("fuel_oil", 2025, 1, 12, 100.0, importe=3000.0, confianza="media")
            + mensuales("agua", 2025, 1, 12, 10.0, importe=999.0))
    lb = calcular_linea_base(s, regs, TC)
    ind = lb.indicadores
    assert ind["kwh_electrico_m2"].valor == 12.0
    assert ind["kwh_electrico_cama"].valor == 240.0
    assert ind["gasto_energetico"].valor == 12 * 9000.0         # el agua no entra
    assert ind["usd_m2"].valor == pytest.approx(12 * 9000.0 / TC / 1000)
    assert ind["peso_costo_electricidad"].valor == pytest.approx(2 / 3)
    kwh_fuel = 1200 * 9239 / 860
    assert ind["peso_energia_fuel_oil"].valor == pytest.approx(kwh_fuel / (kwh_fuel + 12000))
    assert ind["peso_energia_fuel_oil"].confianza == "media"      # la del dato más débil
    assert ind["kwh_electrico_m2"].origen == "calculado"


def test_sin_m2_o_con_gas_sin_cantidad_el_indicador_queda_a_confirmar():
    regs = (mensuales("electricidad", 2025, 1, 12, 1000.0, importe=6000.0)
            + [RegistroConsumo("g", "gas_natural", dt.date(2024, 12, 31), dt.date(2025, 12, 31), None, 1000.0,
                               None, "real", "media")])
    lb = calcular_linea_base(sitio(camas=10), regs, TC)
    assert lb.indicadores["kwh_electrico_m2"].falta
    assert lb.indicadores["kwh_electrico_cama"].valor == 1200.0
    assert lb.indicadores["kwh_total_m2"].falta
    assert lb.indicadores["peso_costo_gas_natural"].valor == pytest.approx(1000 / 73000)


def test_no_usa_es_cero_y_no_informado_no_se_supone_cero():
    s = sitio(superficie_m2=100)
    s.no_usa.append("supergas")
    lb = calcular_linea_base(s, mensuales("electricidad", 2025, 1, 12, 10.0), TC)
    assert lb.energeticos["supergas"].cantidad.valor == 0.0
    assert "gas_oil" in lb.no_informados and "gas_oil" not in lb.energeticos


def test_contradiccion_no_usa_con_consumos():
    s = sitio()
    s.no_usa.append("electricidad")
    with pytest.raises(ValueError):
        calcular_linea_base(s, mensuales("electricidad", 2025, 1, 12, 10.0), TC)


def test_datos_del_sitio_que_faltan_quedan_a_confirmar():
    s = sitio(superficie_m2=100)
    assert s.datos["camas"].falta and s.datos["camas"].etiqueta == "[A CONFIRMAR]"
    assert "camas" in s.faltantes() and "superficie_m2" not in s.faltantes()
    with pytest.raises(ValueError):
        Sitio("x", "otro", None, {})
    with pytest.raises(ValueError):
        Sitio("x", None, None, {"pileta": Dato(1.0, "u", "real", "alta")})


def test_lector_yaml_y_csv(tmp_path):
    (tmp_path / "consumos.csv").write_text(
        "suministro,energetico,periodo_ini,periodo_fin,cantidad,importe,con_iva,origen,confianza,fuente\n"
        "t,fuel_oil,2025-01-01,2025-01-31,500,,si,real,media,planilla\n", encoding="utf-8")
    (tmp_path / "sitio.yaml").write_text(
        "nombre: Prueba\nsegmento: privado\niva_aplica: false\n"
        "datos:\n  superficie_m2: {valor: 2000, origen: estimado, confianza: baja, fuente: plano}\n  camas: null\n"
        "horarios:\n  - {area: general, texto: '24/7', origen: real, confianza: alta}\n"
        "no_usa: [supergas]\nconsumos: consumos.csv\n", encoding="utf-8")
    s, regs = leer_sitio(tmp_path / "sitio.yaml")
    assert s.datos["superficie_m2"].valor == 2000 and s.datos["superficie_m2"].origen == "estimado"
    assert s.datos["camas"].falta
    assert s.horarios[0].texto == "24/7" and s.no_usa == ["supergas"]
    assert regs[0].cantidad == 500 and regs[0].importe is None and regs[0].con_iva is True
