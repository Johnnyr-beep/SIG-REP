"""La inteligencia gerencial de Carnes: el mismo motor, las entradas del negocio de
puntos de venta.

Se prueba lo que es propio del adaptador —de dónde salen los ejes, los
productos, los clientes y la frecuencia— y que el perímetro del usuario
(alcance) se respeta también en la historia. Las reglas del motor ya están
probadas con Agropecuaria en `test_inteligencia_gerencial.py`.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.services.inteligencia_gerencial_carnes_service import (
    InteligenciaGerencialCarnesService,
)
from app.application.services.periodos import obtener_o_crear_periodo
from app.application.services.reportes_service import FiltrosReporte
from app.infrastructure.models.periodo import CalendarioZona
from app.infrastructure.models.venta import Cliente, VentaLinea
from app.schemas.inteligencia_gerencial import EstadoGeneral, TipoAlertaGerencial
from tests.conftest import (
    PERIODO,
    PUNTO_AJENO,
    PUNTO_PROPIO,
    dar_presupuesto,
    dar_venta,
    id_categoria,
    id_punto_venta,
)

D = Decimal
CORTE = date(2026, 8, 15)


def _calendario(sesion: Session, habiles: str, trabajados: str) -> None:
    for calendario in sesion.scalars(select(CalendarioZona)).all():
        calendario.dias_habiles = D(habiles)
        calendario.dias_trabajados = D(trabajados)
    sesion.commit()


def _linea(
    sesion: Session,
    codigo_co: str,
    fecha: date,
    valor: str,
    *,
    costo: str | None = "0",
    kilos: str = "10",
    referencia: str | None = None,
    producto: str | None = None,
    cliente_id: int | None = None,
) -> None:
    periodo = obtener_o_crear_periodo(sesion, f"{fecha.year:04d}-{fecha.month:02d}")
    sesion.add(
        VentaLinea(
            periodo_id=periodo.id,
            fecha=fecha,
            punto_venta_id=id_punto_venta(sesion, codigo_co),
            categoria_id=id_categoria(sesion, "RES"),
            cliente_id=cliente_id,
            valor_subtotal=D(valor),
            costo_promedio=D(costo) if costo is not None else None,
            cantidad_inv=D(kilos),
            referencia=referencia,
            producto=producto,
        )
    )
    sesion.commit()


def _analizar(sesion: Session, **extra: object):  # type: ignore[no-untyped-def]
    return InteligenciaGerencialCarnesService(sesion).analizar(
        FiltrosReporte(periodo=PERIODO, hasta=CORTE, **extra)  # type: ignore[arg-type]
    )


def test_un_punto_en_rojo_y_un_producto_al_costo_salen_con_sus_cifras(
    sesion: Session, estructura: None
) -> None:
    _calendario(sesion, "25", "10")
    dar_presupuesto(sesion, PUNTO_PROPIO, "RES", "10000000")
    # 100 000 de venta contra una meta de 10 M al 40 % del mes: rojo.
    dar_venta(sesion, PUNTO_PROPIO, "RES", 5, "100000", costo="60000", kilos="10")
    # LOMO: 20 kg a $20.000/kg con costo $19.600/kg → al costo (2 %).
    dar_venta(
        sesion,
        PUNTO_PROPIO,
        "RES",
        6,
        "400000",
        costo="392000",
        kilos="20",
        referencia="L1",
        producto="LOMO",
    )
    # BOTA: pierde dinero.
    dar_venta(
        sesion,
        PUNTO_PROPIO,
        "RES",
        6,
        "300000",
        costo="330000",
        kilos="15",
        referencia="B1",
        producto="BOTA",
    )

    respuesta = _analizar(sesion)

    assert respuesta.unidad == "carnes"
    assert respuesta.diagnostico.estado is EstadoGeneral.CRITICO
    assert respuesta.diagnostico.indicadores.kilos == D("45.000")
    filas = respuesta.incumplimientos.filas
    assert ("punto_venta", PUNTO_PROPIO) in [(f.eje, f.clave) for f in filas]
    assert respuesta.incumplimientos.ejes == ["punto_venta", "grupo"]
    # Esperado a la fecha: 10 M × 10/25 = 4 M; vendió 800 000.
    pdv = next(f for f in filas if f.eje == "punto_venta")
    assert pdv.faltante_a_la_fecha == D("3200000.00")

    al_costo = respuesta.alertas.precio_costo
    assert [(a.clave, a.tipo) for a in al_costo] == [("L1", TipoAlertaGerencial.PRECIO_CERCA_COSTO)]
    assert al_costo[0].valor == D("20000.00")
    assert al_costo[0].referencia == D("19600.00")
    assert [a.clave for a in respuesta.alertas.margen_negativo] == ["B1"]
    assert respuesta.alertas.margen_negativo[0].impacto == D("30000.00")
    assert respuesta.alertas.base["costo_referencia"] == "costo promedio de facturación"
    ejes = [r.eje for r in respuesta.rentabilidad]
    assert ejes == ["producto", "punto_venta", "cliente", "vendedor"]
    assert respuesta.decisiones[0].ruta is not None
    assert respuesta.decisiones[0].ruta.startswith("/cumplimiento?periodo=2026-08")


def test_la_frecuencia_vigila_productos_y_la_historia_respeta_el_alcance(
    sesion: Session, estructura: None
) -> None:
    """COSTILLA se vendía a diario en el punto propio y este mes no aparece.

    En el punto ajeno sigue vendiéndose cada día: con el alcance del JEFE_PDV
    la alerta tiene que dispararse igual, porque su historia no debe ver la
    venta del punto que no es suyo.
    """
    _calendario(sesion, "25", "10")
    inicio = date(2026, 5, 1)
    dia = inicio
    while dia <= CORTE:
        if dia.weekday() == 6:
            dia += timedelta(days=1)
            continue
        _linea(sesion, PUNTO_PROPIO, dia, "100000", referencia="R1", producto="RES PULPA")
        _linea(sesion, PUNTO_AJENO, dia, "90000", referencia="C1", producto="COSTILLA")
        if dia.month < 8:
            _linea(sesion, PUNTO_PROPIO, dia, "50000", referencia="C1", producto="COSTILLA")
        dia += timedelta(days=1)

    propio = id_punto_venta(sesion, PUNTO_PROPIO)
    respuesta = _analizar(sesion, alcance=[propio])

    frecuencia = respuesta.alertas.baja_frecuencia
    assert [a.clave for a in frecuencia] == ["C1"]
    assert frecuencia[0].nombre == "COSTILLA"
    assert frecuencia[0].valor == D("0")
    assert frecuencia[0].titulo.startswith("Producto")
    # Sin alcance, la costilla del punto ajeno se sigue vendiendo cada día y
    # la frecuencia conjunta no cae por debajo del umbral.
    assert _analizar(sesion).alertas.baja_frecuencia == []
    assert respuesta.pronostico.diario.base == ["2026-05", "2026-06", "2026-07"]
    assert respuesta.pronostico.diario.factor_nivel is not None


def test_el_cliente_que_deja_de_comprar_se_identifica_por_su_razon_social(
    sesion: Session, estructura: None
) -> None:
    _calendario(sesion, "25", "10")
    cliente = Cliente(nit="900123", razon_social="RESTAURANTE EL FOGON")
    sesion.add(cliente)
    sesion.commit()
    ultima = CORTE - timedelta(days=21)
    for k in range(6):
        _linea(
            sesion, PUNTO_PROPIO, ultima - timedelta(days=7 * k), "250000", cliente_id=cliente.id
        )
    # El mostrador (sin cliente) vende todos los días y no genera alerta.
    for k in range(10):
        _linea(sesion, PUNTO_PROPIO, CORTE - timedelta(days=k), "80000")

    respuesta = _analizar(sesion)

    riesgo = respuesta.alertas.clientes_en_riesgo
    assert [(a.clave, a.nombre) for a in riesgo] == [("900123", "RESTAURANTE EL FOGON")]
    assert riesgo[0].valor == D("21")
    assert riesgo[0].referencia == D("7")
    assert any(
        d.ambito == "clientes" and d.ruta == "/clientes?periodo=2026-08"
        for d in respuesta.decisiones
    )
