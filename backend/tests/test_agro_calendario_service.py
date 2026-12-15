"""Calendario agropecuario visible desde la primera ingesta."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.application.services.agro_calendario_service import AgroCalendarioService
from app.application.services.periodos import obtener_o_crear_periodo
from app.infrastructure.models.agro_dimensiones import AgroDimension
from app.infrastructure.models.agro_venta import AgroVentaLinea
from app.infrastructure.models.agro_vocabulario import TipoDimension


def test_listar_muestra_centros_sin_calendario_con_dias_por_defecto(
    sesion: Session,
) -> None:
    periodo = obtener_o_crear_periodo(sesion, "2026-08")
    sesion.add_all(
        [
            AgroDimension(
                tipo=TipoDimension.CENTRO_OPERACION.value,
                clave="301",
                nombre="AGROPECUARIA SANTACRUZ LTDA",
            ),
            AgroDimension(
                tipo=TipoDimension.CENTRO_OPERACION.value,
                clave="302",
                nombre="DISTRIBUCION SANTACRUZ MONTERIA",
            ),
        ]
    )
    sesion.flush()

    resultado = AgroCalendarioService(sesion).listar("2026-08")

    assert [fila.centro for fila in resultado] == ["301", "302"]
    # Agosto 2026: 31 días, festivos 7 (viernes) y 17 (lunes, Asunción).
    # Planta abre toda la semana: 31 − 2 = 29. Montería no abre domingos (5): 24.
    assert [fila.dias_habiles for fila in resultado] == [Decimal("29"), Decimal("24")]
    assert [fila.dias_habiles_sugeridos for fila in resultado] == [Decimal("29"), Decimal("24")]
    assert all(fila.derivado for fila in resultado)
    assert sesion.query(AgroDimension).count() == 2
    assert periodo.id is not None


def _linea(
    periodo_id: int, dia: date, centro: AgroDimension, otras: dict[TipoDimension, AgroDimension]
) -> AgroVentaLinea:
    return AgroVentaLinea(
        periodo_id=periodo_id,
        fecha=dia,
        centro_id=centro.id,
        tipo_item_id=otras[TipoDimension.TIPO_ITEM].id,
        especie_id=otras[TipoDimension.ESPECIE].id,
        tipo_comercial_id=otras[TipoDimension.TIPO_COMERCIAL].id,
        grupo_id=otras[TipoDimension.GRUPO].id,
        vendedor_id=otras[TipoDimension.VENDEDOR].id,
        cliente_id=otras[TipoDimension.CLIENTE].id,
        item_id=otras[TipoDimension.ITEM].id,
        valor_bruto=Decimal("10"),
        descuentos=Decimal("0"),
        valor_subtotal=Decimal("10"),
        total_neto=Decimal("10"),
        total_costo=Decimal("0"),
        kilos_total=Decimal("1"),
        cantidad_inv=Decimal("1"),
        lineas_facturadas=1,
        es_impuesto=False,
    )


def test_los_dias_trabajados_derivados_son_los_dias_con_venta_hasta_el_corte(
    sesion: Session,
) -> None:
    """Una captura olvidada no debe mandar: si el centro facturó, ese día abrió."""
    periodo = obtener_o_crear_periodo(sesion, "2026-12")
    otras = {}
    for tipo in (
        TipoDimension.TIPO_ITEM,
        TipoDimension.ESPECIE,
        TipoDimension.TIPO_COMERCIAL,
        TipoDimension.GRUPO,
        TipoDimension.VENDEDOR,
        TipoDimension.CLIENTE,
        TipoDimension.ITEM,
    ):
        otras[tipo] = AgroDimension(tipo=tipo.value, clave="x", nombre="X")
        sesion.add(otras[tipo])
    planta = AgroDimension(tipo=TipoDimension.CENTRO_OPERACION.value, clave="301", nombre="PLANTA")
    monteria = AgroDimension(
        tipo=TipoDimension.CENTRO_OPERACION.value, clave="302", nombre="MONTERIA"
    )
    sesion.add_all([planta, monteria])
    sesion.flush()
    # Planta vendió 5 días distintos hasta el 10 (dos líneas el día 3) y uno después del corte.
    for dia in (1, 2, 3, 3, 7, 9, 12):
        sesion.add(_linea(periodo.id, date(2026, 12, dia), planta, otras))
    sesion.flush()

    servicio = AgroCalendarioService(sesion)
    servicio.actualizar("301", "2026-12", Decimal("22"), None)
    servicio.actualizar("302", "2026-12", Decimal("22"), None)
    por_centro = {
        fila.centro: fila for fila in servicio.listar("2026-12", hasta=date(2026, 12, 10))
    }

    assert por_centro["301"].dias_trabajados == Decimal("5")
    assert por_centro["301"].derivado is True
    # Montería no ha vendido: estimación proporcional (22 × 10/31).
    assert por_centro["302"].dias_trabajados == Decimal("7.1")

    # Nunca por encima de los hábiles del mes.
    servicio.actualizar("301", "2026-12", Decimal("3"), None)
    assert {
        f.centro: f.dias_trabajados for f in servicio.listar("2026-12", hasta=date(2026, 12, 10))
    }["301"] == Decimal("3")

    # Lo escrito a mano sigue mandando.
    servicio.actualizar("301", "2026-12", Decimal("22"), Decimal("4"))
    assert {
        f.centro: f.dias_trabajados for f in servicio.listar("2026-12", hasta=date(2026, 12, 10))
    }["301"] == Decimal("4")
