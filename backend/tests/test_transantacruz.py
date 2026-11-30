"""Facturación de Transantacruz: lector de Avansat, ingesta y reportes.

El libro de pruebas se construye en memoria con la misma forma que exporta
Avansat: filas de título y control, una fila de cabecera y una línea por
remesa. Las cifras son pequeñas para que las fórmulas se puedan verificar a
mano; los casos de borde son los del informe real: una reversión que repite
el número de factura, una factura fechada meses después de sus vecinas y un
hueco en el consecutivo.
"""

from __future__ import annotations

import io
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy.orm import Session

from app.application.services.tsc_ingesta_service import TscIngestaService, normalizar_placa
from app.application.services.tsc_reportes_service import TscReportesService
from app.core.deps import unidad_de_peticion
from app.core.errors import ErrorValidacion
from app.infrastructure.fuentes.avansat import leer_avansat
from app.main import app
from app.schemas.transantacruz import ParametrosAnioEntrada, VehiculoEntrada

CABECERA = (
    "Fecha",
    "Cliente",
    "NIT",
    "Tipo comprobante",
    "Comprobante",
    "Agencia",
    "Tipo documento",
    "Documento",
    "Detalle",
    "Saldo anterior",
    "Débito",
    "Crédito",
)


def _fila(
    fecha: date,
    cliente: str,
    nit: str,
    factura: str,
    remesa: str,
    credito: int = 0,
    debito: int = 0,
    tipo: str = "Comprobante de Facturacion",
) -> tuple[object, ...]:
    numero = factura.lstrip("FE")
    return (
        fecha,
        cliente,
        nit,
        tipo,
        numero,
        "TRANSANTACRUZ SAS (MALAMBO (Atla))",
        "Factura de Venta",
        factura,
        f"FACTURA NRO. {factura}, REMESA NRO. {remesa}",
        0,
        debito,
        credito,
    )


AGRO = ("AGROPECUARIA SANTACRUZ LTDA", "830505537")
CARNES = ("CARNES SANTACRUZ SAS", "900391505")

#: Netos por mes: ene 1 300 · feb 500 (800 − 300 revertidos) · mar 1 300 ·
#: sep 100 = 3 200. Agro 2 800 (87,5 %), Carnes 400.
LINEAS: list[tuple[object, ...]] = [
    _fila(date(2026, 1, 10), *AGRO, "FE100", "REM1", 600),
    _fila(date(2026, 1, 10), *AGRO, "FE100", "REM2", 400),
    _fila(date(2026, 1, 20), *CARNES, "FE101", "REM3", 300),
    # FE102 falta a propósito: hueco en el consecutivo.
    _fila(date(2026, 2, 5), *AGRO, "FE103", "REM4", 500),
    # Reversión de FE101: misma factura, importe en débito.
    _fila(date(2026, 2, 6), *CARNES, "FE101", "REM3", debito=300, tipo="REVERSION DE FACTURAS"),
    _fila(date(2026, 2, 12), *CARNES, "FE104", "REM5", 200),
    _fila(date(2026, 2, 20), *CARNES, "FE105", "REM6", 100),
    _fila(date(2026, 3, 15), *AGRO, "FE106", "REM7", 900),
    # Fechada en septiembre entre facturas de marzo: fuera de secuencia.
    _fila(date(2026, 9, 1), *CARNES, "FE107", "REM8", 100),
    _fila(date(2026, 3, 20), *AGRO, "FE108", "REM9", 100),
    _fila(date(2026, 3, 22), *AGRO, "FE109", "REM10", 100),
    _fila(date(2026, 3, 25), *AGRO, "FE110", "REM11", 100),
    _fila(date(2026, 3, 26), *AGRO, "FE111", "REM12", 100),
]
FACTURAS = 11
REMESAS = 12


def _libro(lineas: list[tuple[object, ...]] = LINEAS, *, basura: bool = False) -> bytes:
    libro = Workbook()
    hoja = libro.create_sheet("Actualizacion Avansat", 0)
    hoja.append(["ACTUALIZACIÓN DE FACTURACIÓN – MOVIMIENTO DE CUENTA 41450501"])
    hoja.append(["Fuente: Avansat | Cuenta 41450501"])
    hoja.append(["Registros detallados", len(lineas)])
    hoja.append([])
    hoja.append(list(CABECERA))
    for linea in lineas:
        hoja.append(list(linea))
    if basura:
        hoja.append(
            [
                "no es fecha",
                "X",
                "1",
                "Comprobante de Facturacion",
                "",
                "",
                "",
                "FE999",
                "sin remesa",
                0,
                0,
                10,
            ]
        )
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


# ── Lector ────────────────────────────────────────────────────────────────────


def test_el_lector_extrae_remesa_consecutivo_y_reversion() -> None:
    lectura = leer_avansat(_libro(basura=True))

    assert lectura.leidas == len(LINEAS) + 1
    assert len(lectura.lineas) == len(LINEAS)
    assert [r.campo for r in lectura.rechazos] == ["fecha"]
    primera = lectura.lineas[0]
    assert (primera.factura, primera.consecutivo, primera.remesa) == ("FE100", 100, "REM1")
    reversion = next(ln for ln in lectura.lineas if ln.es_reversion)
    assert (reversion.factura, reversion.debito, reversion.neto) == (
        "FE101",
        Decimal(300),
        Decimal(-300),
    )


def test_el_lector_rechaza_un_libro_sin_la_cabecera_de_avansat() -> None:
    libro = Workbook()
    libro.create_sheet("Otra", 0).append(["Mes", "Venta"])
    salida = io.BytesIO()
    libro.save(salida)
    with pytest.raises(ErrorValidacion):
        leer_avansat(salida.getvalue())


def test_normalizar_placa() -> None:
    assert normalizar_placa(" uqf 103 ") == "UQF103"
    assert normalizar_placa("Administrativo - Pri") == "Administrativo - Pri"
    assert normalizar_placa(None) == ""


# ── Ingesta ───────────────────────────────────────────────────────────────────


def test_la_ingesta_reemplaza_por_factura_y_conserva_las_que_el_archivo_no_trae(
    sesion: Session,
) -> None:
    servicio = TscIngestaService(sesion)
    primera = servicio.ingerir_archivo(_libro(), "avansat.xlsx")
    assert primera.estado == "COMPLETADA"
    assert (primera.aceptadas, primera.facturas) == (len(LINEAS), FACTURAS)
    assert (primera.desde, primera.hasta) == (date(2026, 1, 10), date(2026, 9, 1))

    # Un extracto parcial con FE100 corregida (una remesa menos) y nada más.
    parcial = [_fila(date(2026, 1, 10), *AGRO, "FE100", "REM1", 650)]
    segunda = servicio.ingerir_archivo(_libro(parcial), "parcial.xlsx")
    sesion.commit()

    assert segunda.facturas == 1
    assert servicio.total_lineas() == len(LINEAS) - 1
    facturas = TscReportesService(sesion).facturas(2026)
    fe100 = next(f for f in facturas.filas if f.factura == "FE100")
    assert (fe100.remesas, fe100.neto) == (1, Decimal(650))
    assert facturas.total == FACTURAS


def test_la_reversion_deja_la_factura_en_cero_sin_borrarla(sesion: Session) -> None:
    TscIngestaService(sesion).ingerir_archivo(_libro(), "avansat.xlsx")
    reportes = TscReportesService(sesion)

    fe101 = next(f for f in reportes.facturas(2026).filas if f.factura == "FE101")
    assert (fe101.credito, fe101.debito, fe101.neto, fe101.revertida) == (
        Decimal(300),
        Decimal(300),
        Decimal(0),
        True,
    )
    remesas = reportes.remesas_de_factura("FE101").filas
    assert [(r.remesa, r.es_reversion, r.neto) for r in remesas] == [
        ("REM3", False, Decimal(300)),
        ("REM3", True, Decimal(-300)),
    ]


def test_las_placas_se_asignan_por_remesa_y_sobreviven_a_la_recarga(sesion: Session) -> None:
    ingesta = TscIngestaService(sesion)
    reportes = TscReportesService(sesion)
    ingesta.ingerir_archivo(_libro(), "avansat.xlsx")
    camion = reportes.guardar_vehiculo(VehiculoEntrada(placa="uqf 103"))
    assert camion.placa == "UQF103"
    assert ingesta.asignar_remesas(["REM1", "rem2"], camion.id) == 2

    ingesta.ingerir_archivo(_libro(), "avansat.xlsx")
    por_placa = reportes.vehiculos(2026)
    asignado = next(f for f in por_placa.filas if f.placa == "UQF103")
    assert (asignado.remesas, asignado.facturacion_neta) == (2, Decimal(1000))
    assert por_placa.remesas_sin_placa == REMESAS - 2
    pendientes = {r.remesa for r in reportes.remesas_sin_placa(2026)}
    assert "REM1" not in pendientes and "REM3" in pendientes

    assert ingesta.asignar_remesas(["REM1"], None) == 1
    assert reportes.vehiculos(2026).remesas_sin_placa == REMESAS - 1


# ── Reportes ──────────────────────────────────────────────────────────────────


def test_el_dashboard_calcula_meta_proporcional_escenarios_y_tendencia(sesion: Session) -> None:
    TscIngestaService(sesion).ingerir_archivo(_libro(), "avansat.xlsx")
    reportes = TscReportesService(sesion)
    reportes.guardar_parametros(2026, ParametrosAnioEntrada(meta_anual=Decimal(12000)), None)

    tablero = reportes.dashboard(2026, hoy=date(2026, 4, 10))
    resumen = tablero.resumen

    assert resumen.facturacion_neta == Decimal(3200)
    assert (resumen.facturacion_bruta, resumen.reversiones) == (Decimal(3500), Decimal(300))
    assert resumen.facturas == FACTURAS
    assert resumen.meta_mensual == Decimal(1000)
    assert resumen.dias_transcurridos == 100
    assert resumen.meta_proporcional == (Decimal(12000) * 100 / 365).quantize(Decimal("0.01"))
    assert resumen.brecha_vs_proporcional == resumen.facturacion_neta - resumen.meta_proporcional
    assert resumen.cumplimiento_anual == Decimal("0.266667")

    meses = {m.mes: m for m in tablero.meses}
    assert meses[1].cumplimiento == Decimal("1.3")
    assert meses[2].variacion_vs_anterior == Decimal("-0.615385")
    assert meses[3].acumulado == Decimal(3100)
    assert meses[3].meta_acumulada == Decimal(3000)
    assert meses[4].parcial is True and meses[4].cumplimiento is None
    assert meses[12].tendencia_lineal is None

    # Meses cerrados: ene, feb, mar → promedio 1 033,33; abr–dic se proyectan (9).
    estadistica = tablero.estadistica
    assert estadistica.meses_cerrados == 3
    assert estadistica.promedio_mensual == Decimal("1033.33")
    assert estadistica.participacion_cliente_principal == Decimal("0.875")
    proyeccion = tablero.proyeccion
    assert proyeccion.meses_por_proyectar == 9
    base = next(e for e in proyeccion.escenarios if e.clave == "base")
    assert base.cierre_proyectado == Decimal("12400.00")
    conservador = next(e for e in proyeccion.escenarios if e.clave == "conservador")
    assert conservador.cierre_proyectado is not None and base.cierre_proyectado is not None
    assert conservador.cierre_proyectado < base.cierre_proyectado
    assert proyeccion.promedio_requerido == ((Decimal(12000) - 3100) / 9).quantize(Decimal("0.01"))


def test_sin_meta_los_indicadores_de_cumplimiento_viajan_vacios(sesion: Session) -> None:
    TscIngestaService(sesion).ingerir_archivo(_libro(), "avansat.xlsx")
    tablero = TscReportesService(sesion).dashboard(2026, hoy=date(2026, 4, 10))

    assert tablero.parametros.definido is False
    assert tablero.resumen.cumplimiento_anual is None
    assert tablero.resumen.meta_proporcional is None
    assert all(m.meta_mensual is None for m in tablero.meses)


def test_clientes_pareto_y_hhi(sesion: Session) -> None:
    TscIngestaService(sesion).ingerir_archivo(_libro(), "avansat.xlsx")
    respuesta = TscReportesService(sesion).clientes(2026)

    assert [c.nombre for c in respuesta.clientes] == [
        "AGROPECUARIA SANTACRUZ LTDA",
        "CARNES SANTACRUZ SAS",
    ]
    agro, carnes = respuesta.clientes
    assert (agro.facturacion_neta, carnes.facturacion_neta) == (Decimal(2800), Decimal(400))
    assert agro.participacion_acumulada == agro.participacion
    assert carnes.participacion_acumulada == Decimal(1)
    assert agro.por_mes[0] == Decimal(1000)
    assert (carnes.por_mes[0], carnes.por_mes[1]) == (Decimal(300), Decimal(0))
    # HHI = 87,5² + 12,5² = 7 812,5.
    assert respuesta.hhi == Decimal("7812.5")


def test_control_detecta_hueco_reversion_y_fecha_fuera_de_secuencia(sesion: Session) -> None:
    TscIngestaService(sesion).ingerir_archivo(_libro(), "avansat.xlsx")
    hallazgos = {h.clave: h for h in TscReportesService(sesion).control(2026).hallazgos}

    assert hallazgos["consecutivos"].ejemplos == ["FE102"]
    assert hallazgos["reversiones"].cantidad == 1
    assert hallazgos["fechas_secuencia"].cantidad == 1
    assert hallazgos["fechas_secuencia"].ejemplos[0].startswith("FE107 (2026-09-01")
    assert hallazgos["concentracion"].severidad == "critico"
    assert hallazgos["sin_placa"].cantidad == REMESAS


# ── API ───────────────────────────────────────────────────────────────────────


def test_la_api_solo_responde_en_la_instancia_transantacruz(
    cliente_http: TestClient, admin: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    ruta = "/api/v1/transantacruz/dashboard?anio=2026"
    assert cliente_http.get(ruta).status_code == 401
    assert cliente_http.get(ruta, headers=admin).status_code == 403

    monkeypatch.setitem(app.dependency_overrides, unidad_de_peticion, lambda: "transantacruz")
    respuesta = cliente_http.get(ruta, headers=admin)
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["parametros"]["definido"] is False


def test_la_api_carga_el_archivo_y_publica_la_corrida(
    cliente_http: TestClient, analista: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(app.dependency_overrides, unidad_de_peticion, lambda: "transantacruz")
    respuesta = cliente_http.post(
        "/api/v1/transantacruz/ingesta/archivo",
        files={"archivo": ("avansat.xlsx", _libro(), "application/octet-stream")},
        headers=analista,
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert (cuerpo["estado"], cuerpo["aceptadas"], cuerpo["facturas"]) == (
        "COMPLETADA",
        len(LINEAS),
        FACTURAS,
    )

    corridas = cliente_http.get("/api/v1/transantacruz/ingesta/corridas", headers=analista)
    assert corridas.status_code == 200
    assert corridas.json()[0]["id"] == cuerpo["id"]

    meta = cliente_http.put(
        "/api/v1/transantacruz/parametros?anio=2026",
        json={"meta_anual": "12000"},
        headers=analista,
    )
    assert meta.status_code == 200, meta.text
    assert meta.json()["meta_anual"] == "12000"
    tablero = cliente_http.get("/api/v1/transantacruz/dashboard?anio=2026", headers=analista).json()
    assert tablero["resumen"]["facturacion_neta"] == "3200.00"
