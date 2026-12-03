"""Señales explicables de compra entre meses de Agropecuaria."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.application.services.inteligencia_comercial_service import InteligenciaComercialService
from app.application.services.periodos import obtener_o_crear_periodo
from app.infrastructure.models.agro_dimensiones import AgroDimension
from app.infrastructure.models.agro_venta import AgroVentaLinea
from app.infrastructure.models.agro_vocabulario import TipoDimension


def _miembro(sesion: Session, tipo: TipoDimension, clave: str) -> AgroDimension:
    fila = AgroDimension(tipo=tipo.value, clave=clave, nombre=clave)
    sesion.add(fila)
    sesion.flush()
    return fila


def _venta(
    sesion: Session,
    periodo: str,
    cliente: AgroDimension,
    producto: AgroDimension,
    importe: str,
    dia: int = 1,
    vendedor: AgroDimension | None = None,
) -> None:
    registro = obtener_o_crear_periodo(sesion, periodo)
    sufijo = f"{periodo}-{dia}-{cliente.id}-{producto.id}"
    fijo = _miembro(sesion, TipoDimension.CENTRO_OPERACION, f"C-{sufijo}")
    accesorios = {
        tipo: _miembro(sesion, tipo, f"{tipo.value}-{sufijo}")
        for tipo in (
            TipoDimension.TIPO_ITEM,
            TipoDimension.ESPECIE,
            TipoDimension.TIPO_COMERCIAL,
            TipoDimension.GRUPO,
            TipoDimension.VENDEDOR,
        )
    }
    sesion.add(
        AgroVentaLinea(
            periodo_id=registro.id,
            fecha=date(registro.anio, registro.mes, dia),
            centro_id=fijo.id,
            tipo_item_id=accesorios[TipoDimension.TIPO_ITEM].id,
            especie_id=accesorios[TipoDimension.ESPECIE].id,
            tipo_comercial_id=accesorios[TipoDimension.TIPO_COMERCIAL].id,
            grupo_id=accesorios[TipoDimension.GRUPO].id,
            vendedor_id=(vendedor or accesorios[TipoDimension.VENDEDOR]).id,
            cliente_id=cliente.id,
            item_id=producto.id,
            cantidad_inv=Decimal("1"),
            kilos_total=Decimal("1"),
            valor_bruto=Decimal(importe),
            descuentos=Decimal("0"),
            valor_subtotal=Decimal(importe),
            total_neto=Decimal(importe),
            lineas_facturadas=1,
            es_impuesto=False,
        )
    )


def test_detecta_cliente_suspendido_y_producto_no_solicitado(sesion: Session) -> None:
    cliente = _miembro(sesion, TipoDimension.CLIENTE, "CLIENTE A")
    producto = _miembro(sesion, TipoDimension.ITEM, "PRODUCTO A")
    _venta(sesion, "2026-07", cliente, producto, "100")
    _venta(sesion, "2026-08", _miembro(sesion, TipoDimension.CLIENTE, "CLIENTE B"), producto, "50")
    sesion.flush()

    respuesta = InteligenciaComercialService(sesion).analizar("2026-08", date(2026, 8, 1))

    assert respuesta.disponible is True
    assert respuesta.fecha_corte == date(2026, 8, 1)
    assert respuesta.fecha_corte_anterior == date(2026, 7, 1)
    assert respuesta.alertas[0].tipo == "suspendio"
    assert respuesta.alertas[0].cliente == "CLIENTE A"
    assert respuesta.alertas[0].productos[0].producto == "PRODUCTO A"
    assert "Dejó de llevar: PRODUCTO A" in respuesta.alertas[0].accion
    assert respuesta.productos_no_solicitados[0].producto == "PRODUCTO A"


def test_compara_al_mismo_dia_del_mes_anterior(sesion: Session) -> None:
    """Lo vendido después del día de corte en el mes pasado no cuenta."""
    cliente = _miembro(sesion, TipoDimension.CLIENTE, "CLIENTE A")
    producto = _miembro(sesion, TipoDimension.ITEM, "PRODUCTO A")
    _venta(sesion, "2026-07", cliente, producto, "100", dia=3)
    _venta(sesion, "2026-07", cliente, producto, "900", dia=20)
    _venta(sesion, "2026-08", cliente, producto, "100", dia=2)
    sesion.flush()

    respuesta = InteligenciaComercialService(sesion).analizar("2026-08", date(2026, 8, 5))

    assert respuesta.fecha_corte_anterior == date(2026, 7, 5)
    assert respuesta.alertas == []
    assert respuesta.productos_no_solicitados == []


def test_devolucion_neta_y_accion_con_vendedor(sesion: Session) -> None:
    cliente = _miembro(sesion, TipoDimension.CLIENTE, "CLIENTE A")
    producto = _miembro(sesion, TipoDimension.ITEM, "PRODUCTO A")
    vendedor = _miembro(sesion, TipoDimension.VENDEDOR, "VENDEDOR X")
    _venta(sesion, "2026-07", cliente, producto, "100", dia=2, vendedor=vendedor)
    _venta(sesion, "2026-08", cliente, producto, "-40", dia=2, vendedor=vendedor)
    sesion.flush()

    respuesta = InteligenciaComercialService(sesion).analizar("2026-08", date(2026, 8, 10))

    alerta = respuesta.alertas[0]
    assert alerta.tipo == "devolucion_neta"
    assert alerta.venta_actual == Decimal("-40")
    assert alerta.vendedor == "VENDEDOR X"
    assert "VENDEDOR X" in alerta.accion
    assert alerta.productos[0].producto == "PRODUCTO A"
    assert respuesta.conteo_alertas["devolucion_neta"] == 1
    assert respuesta.recomendaciones[0].titulo == "Revisar devoluciones"


def test_disminuyo_indica_dias_sin_comprar_y_producto_que_mas_cayo(sesion: Session) -> None:
    cliente = _miembro(sesion, TipoDimension.CLIENTE, "CLIENTE A")
    producto_a = _miembro(sesion, TipoDimension.ITEM, "PRODUCTO A")
    producto_b = _miembro(sesion, TipoDimension.ITEM, "PRODUCTO B")
    _venta(sesion, "2026-07", cliente, producto_a, "100", dia=1)
    _venta(sesion, "2026-07", cliente, producto_b, "100", dia=1)
    _venta(sesion, "2026-08", cliente, producto_a, "90", dia=1)
    _venta(sesion, "2026-08", cliente, producto_b, "10", dia=1)
    sesion.flush()

    respuesta = InteligenciaComercialService(sesion).analizar("2026-08", date(2026, 8, 10))

    alerta = respuesta.alertas[0]
    assert alerta.tipo == "disminuyo"
    assert alerta.ultima_compra == date(2026, 8, 1)
    assert alerta.dias_sin_comprar == 9
    assert alerta.productos[0].producto == "PRODUCTO B"
    assert "PRODUCTO B" in alerta.accion
