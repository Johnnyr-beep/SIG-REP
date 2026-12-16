"""Inteligencia gerencial financiera: reglas de lectura sobre fuentes simuladas."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import httpx
import pytest

from app.api.v1 import financiero as api_financiero
from app.application.services.inteligencia_financiera_service import (
    InteligenciaFinancieraService,
)
from app.core.deps import unidad_de_peticion
from app.domain.financiero import ClaseCuenta

D = Decimal


def _mes(ingresos: str, costos: str, gastos: str) -> dict[ClaseCuenta, Decimal]:
    return {
        ClaseCuenta.INGRESO: D(ingresos),
        ClaseCuenta.COSTO_VENTA: D(costos),
        ClaseCuenta.GASTO: D(gastos),
    }


def _serie_2026(cia: int, anio: int) -> list[dict[ClaseCuenta, Decimal]]:
    """Cía 3 gana todos los meses; cía 4 gana hasta febrero y pierde en marzo
    con gastos disparados. Abril en adelante sin movimiento."""
    vacio: dict[ClaseCuenta, Decimal] = {}
    if anio != 2026:
        return [vacio] * 12
    if cia == 3:
        meses = [_mes("1000", "600", "200"), _mes("1100", "650", "210"), _mes("1200", "700", "220")]
    else:
        meses = [_mes("500", "300", "100"), _mes("520", "310", "100"), _mes("480", "320", "250")]
    return meses + [vacio] * 9


def _cxc(fecha_corte: date) -> tuple[dict[str, str | None], ...]:
    return (
        {
            "compania": "3",
            "cliente_nit": "1",
            "razon_social": "Cliente A",
            "total_cop": "-1000",
            "total_corriente_cop": "-400",
            "total_vencido_cop": "-600",
            "vencido_mas_90": "-300",
        },
        {
            "compania": "4",
            "cliente_nit": "2",
            "razon_social": "Cliente B",
            "total_cop": "-1000",
            "total_corriente_cop": "-900",
            "total_vencido_cop": "-100",
            "vencido_mas_90": "0",
        },
    )


def _cxp(fecha_corte: date) -> tuple[dict[str, str | None], ...]:
    return (
        {
            "compania": "3",
            "clase_tercero": "Proveedor",
            "nit": "9",
            "razon_social": "Prov X",
            "total_cop": "-800",
            "total_vencido_cop": "-100",
        },
        {
            "compania": "3",
            "clase_tercero": "Proveedor",
            "nit": "8",
            "razon_social": "Prov Y",
            "total_cop": "-200",
            "total_vencido_cop": "0",
        },
        {
            "compania": "3",
            "clase_tercero": "Cliente",
            "nit": "1",
            "razon_social": "Cliente A",
            "total_cop": "-5000",
            "total_vencido_cop": "-5000",
        },
    )


def _servicio(hoy: date, **extra) -> InteligenciaFinancieraService:
    return InteligenciaFinancieraService(
        hoy=hoy,
        lector_serie=_serie_2026,
        lector_cxc=_cxc,
        lector_cxp=_cxp,
        lector_indicadores=lambda periodo: (D("0.8"), D("0.75")),
        companias={3: "Agro", 4: "Carnes"},
        **extra,
    )


def test_marzo_cerrado_detecta_perdida_gastos_cartera_y_proyecta_el_anio() -> None:
    r = _servicio(date(2026, 4, 20)).generar("202603")

    assert r.mes_en_curso is False
    assert r.fecha_corte == date(2026, 3, 31)
    # Grupo: 1200+480 − (700+320) − (220+250) = 190
    assert r.grupo.utilidad == D("190.00")
    assert r.grupo.mes_anterior is not None
    assert r.grupo.mes_anterior.periodo == "202602"
    assert r.grupo.mes_anterior.utilidad == D("350.00")
    assert r.grupo.promedio_tres_meses is not None
    assert len(r.grupo.serie) == 3 and not r.grupo.serie[-1].parcial

    por_cia = {c.cia: c for c in r.companias}
    assert [c.cia for c in r.companias] == [3, 4]  # mayor utilidad primero
    assert por_cia[3].semaforo == "VERDE"
    assert por_cia[4].semaforo == "ROJO"
    assert por_cia[4].utilidad == D("-90.00")
    assert por_cia[4].gastos_desbordados is True
    assert por_cia[3].participacion_ingresos == D("0.7143")

    tipos = {a.tipo for a in r.alertas}
    assert {
        "utilidad_negativa",
        "gastos_desbordados",
        "cartera_vencida",
        "cartera_mas_90",
        "liquidez",
        "endeudamiento",
    } <= tipos
    # La cartera se publica en magnitud: 700 vencido de 2000 = 35 %.
    assert r.salud.cartera is not None
    assert r.salud.cartera.total == D("2000.00")
    assert r.salud.cartera.porcentaje_vencido == D("0.3500")
    assert r.salud.cartera.porcentaje_mas_90 == D("0.1500")
    assert r.salud.cartera.top_vencidos[0].nombre == "Cliente A"
    # CxP excluye a los clientes del archivo de saldos abiertos.
    assert r.salud.cuentas_por_pagar is not None
    assert r.salud.cuentas_por_pagar.total == D("1000.00")
    assert r.salud.cuentas_por_pagar.proveedores == 2
    assert r.salud.cuentas_por_pagar.concentracion_top5 == D("1.0000")
    assert r.salud.liquidez_corriente == D("0.80")

    assert r.diagnostico.estado == "atencion"
    assert any("Carnes" in m for m in r.diagnostico.motivos)
    ambitos = [d.ambito for d in r.decisiones]
    assert ambitos[0] in ("companias", "cartera", "balance")
    assert "cartera" in ambitos and "companias" in ambitos
    assert any(d.ruta == "/resumen-financiero?periodo=202603&empresa=4" for d in r.decisiones)

    # Proyección: tres meses reales (grupo 1500, 1620, 1680 ingresos) + 9 al promedio 1600.
    p = r.proyeccion
    assert p.meses_reales == 3
    assert p.acumulado_ingresos == D("4800.00")
    assert p.promedio_mensual_ingresos == D("1600.00")
    assert p.cierre_ingresos == D("19200.00")
    assert len(p.meses) == 12
    assert p.meses[2].ingresos == D("1680.00") and p.meses[3].ingresos is None
    assert p.meses[3].ingresos_estimado == D("1600.00")


def test_mes_en_curso_cuenta_como_parcial_y_no_como_real() -> None:
    r = _servicio(date(2026, 3, 10)).generar("202603")

    assert r.mes_en_curso is True
    assert r.fecha_corte == date(2026, 3, 10)
    assert r.grupo.serie[-1].parcial is True
    assert r.proyeccion.meses_reales == 2
    assert r.proyeccion.acumulado_ingresos == D("3120.00")
    assert any("en curso" in n for n in r.notas)
    # Con mes en curso no se alerta caída de utilidad: la cifra está incompleta.
    assert "caida_utilidad" not in {a.tipo for a in r.alertas}


def test_enero_compara_con_diciembre_del_anio_anterior() -> None:
    def serie(cia: int, anio: int) -> list[dict[ClaseCuenta, Decimal]]:
        vacio: dict[ClaseCuenta, Decimal] = {}
        if anio == 2025:
            return [vacio] * 11 + [_mes("900", "500", "100")]
        return [_mes("1000", "600", "200")] + [vacio] * 11

    r = InteligenciaFinancieraService(
        hoy=date(2026, 2, 5),
        lector_serie=serie,
        lector_cxc=lambda f: (),
        lector_cxp=lambda f: (),
        lector_indicadores=lambda p: None,
        companias={3: "Agro"},
    ).generar("202601")

    assert r.grupo.mes_anterior is not None
    assert r.grupo.mes_anterior.periodo == "202512"
    assert r.grupo.mes_anterior.utilidad == D("300.00")
    assert r.grupo.mes_anterior.variacion_utilidad == D("-0.3333")
    assert r.companias[0].semaforo == "AMARILLO"  # cae más del 20 %
    assert r.salud.cartera is not None and r.salud.cartera.total == D("0.00")
    assert r.salud.liquidez_corriente is None


def test_fuente_caida_no_tumba_la_respuesta() -> None:
    def serie(cia: int, anio: int) -> list[dict[ClaseCuenta, Decimal]]:
        if cia == 4:
            raise RuntimeError("SIESA 502")
        return _serie_2026(cia, anio)

    def cxc_falla(fecha: date) -> tuple[dict[str, str | None], ...]:
        raise RuntimeError("timeout")

    r = InteligenciaFinancieraService(
        hoy=date(2026, 4, 1),
        lector_serie=serie,
        lector_cxc=cxc_falla,
        lector_cxp=_cxp,
        lector_indicadores=lambda p: None,
        companias={3: "Agro", 4: "Carnes"},
    ).generar("202603")

    carnes = next(c for c in r.companias if c.cia == 4)
    assert carnes.error is not None and carnes.semaforo == "SIN_DATOS"
    assert r.companias[-1].cia == 4  # las caídas van al final
    assert r.grupo.utilidad == D("280.00")  # solo Agro suma
    assert r.salud.cartera is None and r.salud.cartera_error is not None
    assert r.salud.cuentas_por_pagar is not None
    assert any("Carnes" in n for n in r.notas)
    assert any(a.tipo == "fuente" for a in r.alertas)


def test_mes_atipico_se_anota_y_la_perdida_se_describe_con_su_signo() -> None:
    def serie(cia: int, anio: int) -> list[dict[ClaseCuenta, Decimal]]:
        vacio: dict[ClaseCuenta, Decimal] = {}
        # Abril con egresos diez veces la mediana (cierre contable); mayo y junio en pérdida.
        return [
            _mes("1000", "600", "200"),
            _mes("1000", "600", "200"),
            _mes("1000", "600", "200"),
            _mes("1000", "6000", "2000"),
            _mes("1000", "900", "300"),
            _mes("1000", "800", "300"),
        ] + [vacio] * 6

    r = InteligenciaFinancieraService(
        hoy=date(2026, 7, 2),
        lector_serie=serie,
        lector_cxc=lambda f: (),
        lector_cxp=lambda f: (),
        lector_indicadores=lambda p: None,
        companias={4: "Carnes"},
    ).generar("202606")

    assert any("Carnes: Abril" in n and "fuera del patrón" in n for n in r.notas)
    assert r.grupo.utilidad == D("-100.00")
    assert any("La pérdida se reduce 50,0 %" in m for m in r.diagnostico.motivos)


def test_indicadores_locales_negativos_no_alertan_y_se_anotan() -> None:
    r = _servicio(date(2026, 4, 20)).generar("202603")
    assert "liquidez" in {a.tipo for a in r.alertas}

    negativo = InteligenciaFinancieraService(
        hoy=date(2026, 4, 20),
        lector_serie=_serie_2026,
        lector_cxc=lambda f: (),
        lector_cxp=lambda f: (),
        lector_indicadores=lambda p: (D("-3.4"), D("-0.92")),
        companias={3: "Agro"},
    ).generar("202603")
    assert negativo.salud.liquidez_corriente == D("-3.40")
    assert {"liquidez", "endeudamiento"}.isdisjoint({a.tipo for a in negativo.alertas})
    assert any("signo negativo" in n for n in negativo.notas)


def test_sin_movimientos_publica_sin_datos() -> None:
    r = InteligenciaFinancieraService(
        hoy=date(2026, 4, 1),
        lector_serie=lambda c, a: [{}] * 12,
        lector_cxc=lambda f: (),
        lector_cxp=lambda f: (),
        lector_indicadores=lambda p: None,
        companias={3: "Agro"},
    ).generar("202603")
    assert r.diagnostico.estado == "sin_datos"
    assert r.proyeccion.cierre_ingresos is None
    assert r.decisiones[0].titulo == "Mantener el rumbo"


def test_api_inteligencia_financiera_exige_grupo_santacruz(
    cliente_http: httpx.Client, admin: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    ruta = "/api/v1/financiero/inteligencia-gerencial?periodo=202603"
    assert cliente_http.get(ruta).status_code == 401
    assert cliente_http.get(ruta, headers=admin).status_code == 403

    monkeypatch.setitem(
        cliente_http.app.dependency_overrides, unidad_de_peticion, lambda: "grupo-santacruz"
    )
    monkeypatch.setattr(
        api_financiero,
        "InteligenciaFinancieraService",
        lambda sesion: _servicio(date(2026, 4, 20)),
    )
    respuesta = cliente_http.get(ruta, headers=admin)
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["periodo"] == "202603"
    assert cuerpo["diagnostico"]["estado"] == "atencion"
    assert cuerpo["grupo"]["utilidad"] == "190.00"
    assert [c["cia"] for c in cuerpo["companias"]] == [3, 4]
    assert cuerpo["salud"]["cartera"]["porcentaje_vencido"] == "0.3500"
