"""Inteligencia gerencial de Carnes Santacruz: las entradas del motor común.

Compone el tablero, el cumplimiento por punto de venta, los costos y el
reporte de clientes —los mismos que ya ve la gerencia— y una historia diaria
leída por `ReportesService.agregar_rango`, que respeta el perímetro del
reporte: grupo, puntos pedidos, categoría y el alcance del usuario. Las reglas
viven en `inteligencia_gerencial_motor`.

Dos diferencias con Agropecuaria, y las dos vienen del dato:

- **No hay último costo de ingreso.** La referencia de precio es el costo
  promedio de facturación por kilo, así que «vender bajo costo» y «margen
  negativo» serían la misma lista. Para no decir lo mismo dos veces, la alerta
  de precio solo señala los productos **al costo** (margen entre 0 y 5 %) y la
  de margen negativo los que pierden.
- **La frecuencia se vigila en todos los productos**, no solo en servicios: en
  un punto de venta, un corte que normalmente se vende a diario y deja de
  aparecer es la señal de un quiebre de inventario.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.application.services.inteligencia_gerencial_motor import (
    MESES_PRONOSTICO,
    EjeGerencial,
    EntradasGerencial,
    EtiquetasGerencial,
    Movimiento,
    ProductoGerencial,
    RutasGerencial,
    SerieMiembro,
    armar_inteligencia,
    fila_incumplimiento,
    inicio_historia,
    mes_relativo,
    rango_base,
)
from app.application.services.periodos import parsear_periodo
from app.application.services.reportes_service import FiltrosReporte, ReportesService, Totales
from app.domain.enums import AgrupacionClientes, Medida
from app.domain.indicadores import dividir
from app.infrastructure.models.venta import Cliente, VentaLinea
from app.schemas.inteligencia_gerencial import (
    FilaRentabilidad,
    IndicadoresGerencial,
    RespuestaInteligenciaGerencial,
)
from app.schemas.reportes import FilaClientes, FilaCostoProducto, FilaCostos, FilaIndicadores

CERO = Decimal("0")


def _d(valor: str | Decimal | None) -> Decimal | None:
    if valor is None:
        return None
    return valor if isinstance(valor, Decimal) else Decimal(valor)


def _d0(valor: str | Decimal | None) -> Decimal:
    return _d(valor) or CERO


def _fecha(valor: object) -> date:
    if isinstance(valor, str):
        return date.fromisoformat(valor)
    assert isinstance(valor, date)
    return valor


class InteligenciaGerencialCarnesService:
    """Arma `GET /reportes/inteligencia-gerencial`."""

    def __init__(self, sesion: Session) -> None:
        self._sesion = sesion
        self._reportes = ReportesService(sesion)

    def analizar(self, filtros: FiltrosReporte) -> RespuestaInteligenciaGerencial:
        filtros = replace(filtros, medida=Medida.VALOR, desde=None)

        tablero = self._reportes.tablero(filtros)
        cumplimiento = self._reportes.cumplimiento(filtros)
        costos = self._reportes.costos(filtros)
        clientes = self._reportes.clientes(filtros, AgrupacionClientes.CLIENTE)
        vendedores = self._reportes.clientes(filtros, AgrupacionClientes.VENDEDOR)
        corte = tablero.fecha_corte
        anio, mes = parsear_periodo(tablero.periodo)
        desde_base, _ = rango_base(anio, mes)

        consulta = f"?periodo={tablero.periodo}"
        if filtros.grupo:
            consulta += f"&grupo={filtros.grupo}"
        if filtros.puntos_venta:
            consulta += "&punto_venta=" + ",".join(filtros.puntos_venta)
        if filtros.categoria:
            consulta += f"&categoria={filtros.categoria}"

        entradas = EntradasGerencial(
            unidad="carnes",
            periodo=tablero.periodo,
            corte=corte,
            indicadores=_indicadores(tablero.consolidado, costos.consolidado),
            historia=self._historia_diaria(filtros, anio, mes, corte),
            ejes=[
                _eje(
                    "punto_venta",
                    [(f.punto_venta, f.nombre, f) for f in cumplimiento.filas],
                ),
                _eje("grupo", [(g.codigo, g.nombre, g) for g in tablero.grupos]),
            ],
            productos=[_producto(f) for f in costos.productos],
            clientes=self._clientes(filtros, desde_base, corte),
            items_frecuencia=self._productos_por_dia(filtros, desde_base, corte),
            rentabilidad=[
                (
                    "producto",
                    [
                        _rentabilidad(f.referencia or "SIN PRODUCTO", f.nombre, f)
                        for f in costos.productos
                    ],
                ),
                (
                    "punto_venta",
                    [_rentabilidad(f.punto_venta, f.nombre, f) for f in costos.puntos_venta],
                ),
                ("cliente", [_rentabilidad_cliente(f) for f in clientes.filas]),
                ("vendedor", [_rentabilidad_cliente(f) for f in vendedores.filas]),
            ],
            presupuestos_mensuales=self._reportes.presupuesto_por_periodo(
                filtros,
                inicio_historia(anio, mes),
                date(*mes_relativo(anio, mes, MESES_PRONOSTICO), 1),
            ),
            rutas=RutasGerencial(
                cumplimiento=f"/cumplimiento{consulta}",
                costos=f"/costos{consulta}",
                clientes=f"/clientes{consulta}",
                frecuencia=f"/costos{consulta}",
            ),
            etiquetas=EtiquetasGerencial(
                item_frecuencia="Producto", costo_referencia="costo promedio de facturación"
            ),
            filtros={
                "grupo": filtros.grupo,
                "punto_venta": ",".join(filtros.puntos_venta) if filtros.puntos_venta else None,
                "categoria": filtros.categoria,
            },
            # El tablero ya resolvió el año anterior con sus reglas (alcance,
            # «Venta del año anterior» manual solo donde no hay transacciones):
            # si la historia diaria no cubre ese mes, el motor usa esta cifra.
            venta_mes_anio_anterior=_d(tablero.consolidado.venta_anio_anterior),
        )
        return armar_inteligencia(entradas)

    # ── Consultas ─────────────────────────────────────────────────────────────

    def _historia_diaria(
        self, filtros: FiltrosReporte, anio: int, mes: int, corte: date
    ) -> dict[date, Totales]:
        agregados = self._reportes.agregar_rango(
            filtros, inicio_historia(anio, mes), corte, [VentaLinea.fecha]
        )
        return {_fecha(fecha): totales for (fecha,), totales in agregados.items()}

    def _clientes(self, filtros: FiltrosReporte, desde: date, hasta: date) -> list[SerieMiembro]:
        """Las compras por día de cada cliente identificado.

        Las líneas sin cliente —el consumidor final del mostrador— se dejan
        fuera: no hay a quién llamar.
        """
        agregados = self._reportes.agregar_rango(
            filtros, desde, hasta, [VentaLinea.cliente_id, VentaLinea.fecha]
        )
        por_cliente: defaultdict[int, list[Movimiento]] = defaultdict(list)
        for (cliente_id, fecha), totales in agregados.items():
            if cliente_id is None:
                continue
            assert isinstance(cliente_id, int)
            por_cliente[cliente_id].append(Movimiento(_fecha(fecha), totales.valor))
        if not por_cliente:
            return []
        nombres = {
            int(i): (nit or str(i), razon or nit or str(i))
            for i, nit, razon in self._sesion.execute(
                select(Cliente.id, Cliente.nit, Cliente.razon_social).where(
                    Cliente.id.in_(list(por_cliente))
                )
            )
        }
        return [
            SerieMiembro(
                clave=nombres.get(i, (str(i), str(i)))[0],
                nombre=nombres.get(i, (str(i), str(i)))[1],
                movimientos=movimientos,
            )
            for i, movimientos in por_cliente.items()
        ]

    def _productos_por_dia(
        self, filtros: FiltrosReporte, desde: date, hasta: date
    ) -> list[SerieMiembro]:
        """Las ventas por día de cada referencia, para vigilar su frecuencia."""
        agregados = self._reportes.agregar_rango(
            filtros, desde, hasta, [VentaLinea.referencia, VentaLinea.fecha]
        )
        por_referencia: defaultdict[str, list[Movimiento]] = defaultdict(list)
        for (referencia, fecha), totales in agregados.items():
            if referencia is None:
                continue
            por_referencia[str(referencia)].append(Movimiento(_fecha(fecha), totales.valor))
        if not por_referencia:
            return []
        nombres = {
            str(referencia): str(nombre or referencia)
            for referencia, nombre in self._sesion.execute(
                select(VentaLinea.referencia, func.max(VentaLinea.producto))
                .where(VentaLinea.referencia.in_(list(por_referencia)))
                .group_by(VentaLinea.referencia)
            )
        }
        return [
            SerieMiembro(clave=ref, nombre=nombres.get(ref, ref), movimientos=movimientos)
            for ref, movimientos in por_referencia.items()
        ]


def _indicadores(consolidado: FilaIndicadores, costos: FilaCostos) -> IndicadoresGerencial:
    return IndicadoresGerencial(
        venta=consolidado.venta,
        kilos=costos.kilos,
        presupuesto=consolidado.presupuesto,
        cumplimiento=consolidado.cumplimiento,
        ideal=consolidado.ideal,
        brecha=consolidado.brecha,
        semaforo=consolidado.semaforo,
        proyeccion=consolidado.proyeccion,
        cumplimiento_proyectado=consolidado.cumplimiento_proyectado,
        venta_diaria_promedio=consolidado.venta_diaria_promedio,
        venta_diaria_requerida=consolidado.venta_diaria_requerida,
        dias_habiles=consolidado.dias_habiles,
        dias_trabajados=consolidado.dias_trabajados,
        margen_valor=consolidado.margen_valor,
        margen_porcentaje=consolidado.margen_porcentaje,
    )


def _eje(codigo: str, filas: list[tuple[str, str, FilaIndicadores]]) -> EjeGerencial:
    con_meta = [(clave, nombre, f) for clave, nombre, f in filas if f.presupuesto is not None]
    return EjeGerencial(
        codigo=codigo,
        filas=[
            fila_incumplimiento(
                codigo,
                clave,
                nombre,
                venta=_d0(f.venta),
                presupuesto=_d0(f.presupuesto),
                cumplimiento=_d(f.cumplimiento),
                ideal=_d(f.ideal),
                brecha=_d(f.brecha),
                proyeccion=_d(f.proyeccion),
                cumplimiento_proyectado=_d(f.cumplimiento_proyectado),
                venta_diaria_requerida=_d(f.venta_diaria_requerida),
                semaforo=f.semaforo,
            )
            for clave, nombre, f in con_meta
        ],
        con_presupuesto=bool(con_meta),
    )


def _producto(fila: FilaCostoProducto) -> ProductoGerencial:
    margen = _d(fila.margen_valor)
    costo = _d(fila.costo)
    kilos = _d0(fila.kilos)
    # Solo con margen no negativo: los que pierden ya van en «margen negativo».
    referencia = (
        dividir(costo, kilos)
        if costo is not None and margen is not None and margen >= CERO
        else None
    )
    return ProductoGerencial(
        clave=fila.referencia or "SIN PRODUCTO",
        nombre=fila.nombre,
        venta=_d0(fila.venta),
        kilos=kilos,
        venta_por_kilo=_d(fila.venta_por_kilo),
        costo=costo,
        margen_valor=margen,
        margen_porcentaje=_d(fila.margen_porcentaje),
        costo_referencia_kilo=referencia,
    )


def _rentabilidad(clave: str, nombre: str, fila: FilaCostos) -> FilaRentabilidad:
    return FilaRentabilidad(
        clave=clave,
        nombre=nombre,
        venta=fila.venta,
        kilos=fila.kilos,
        margen_valor=fila.margen_valor,
        margen_porcentaje=fila.margen_porcentaje,
    )


def _rentabilidad_cliente(fila: FilaClientes) -> FilaRentabilidad:
    """El reporte de clientes publica el margen en porcentaje; el valor se deriva."""
    margen_pct = _d(fila.margen_porcentaje)
    return FilaRentabilidad(
        clave=fila.clave,
        nombre=fila.nombre,
        venta=fila.venta,
        kilos=fila.kilos,
        margen_valor=(
            (_d0(fila.venta) * margen_pct).quantize(Decimal("0.01"))
            if margen_pct is not None
            else None
        ),
        margen_porcentaje=fila.margen_porcentaje,
        participacion=fila.participacion,
    )
