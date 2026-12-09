"""Obsequios de Agropecuaria: agregados gerenciales sobre la fuente en vivo.

Agrupa lo que SIESA entrega por período, ítem, cliente y centro en las vistas
que pide la gerencia: por mes, por ítem, por cliente y por centro, con el
costo total obsequiado comparado contra la venta facturada del mismo rango
(`AgroVentaLinea`, subtotal sin impuestos). Las cantidades se separan por
unidad: `KG` suma a kilos, cualquier otra (`U`, `UN`) a unidades.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.application.services.periodos import parsear_periodo
from app.core.errors import ErrorValidacion
from app.domain.calendario import dias_del_mes
from app.infrastructure.fuentes.agro_obsequios import FuenteObsequios, LineaObsequio
from app.infrastructure.models.agro_dimensiones import AgroDimension
from app.infrastructure.models.agro_venta import AgroVentaLinea, solo_venta
from app.infrastructure.models.agro_vocabulario import TipoDimension
from app.schemas.agro_obsequios import (
    CentroObsequios,
    FilaObsequiosDetalle,
    FilaObsequiosMes,
    FilaObsequiosRanking,
    ResumenObsequios,
)

CERO = Decimal("0")
TOPE_RANKING = 15
UNIDADES_KILO = frozenset({"KG", "KGS", "KILO", "KILOS"})
#: Máximo de meses por consulta: dos años cubren cualquier comparación anual.
MAXIMO_MESES = 24


def _codigo(periodo: int) -> str:
    return f"{periodo // 100:04d}-{periodo % 100:02d}"


def _fraccion(parte: Decimal, total: Decimal | None) -> Decimal | None:
    if total is None or total == CERO:
        return None
    return (parte / total).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


@dataclass
class _Acumulado:
    costo: Decimal = CERO
    kilos: Decimal = CERO
    unidades: Decimal = CERO
    clientes: set[str] = field(default_factory=set)
    items: set[str] = field(default_factory=set)

    def sumar(self, linea: LineaObsequio) -> None:
        self.costo += linea.costo
        if linea.unidad in UNIDADES_KILO:
            self.kilos += linea.cantidad
        else:
            self.unidades += linea.cantidad
        self.clientes.add(linea.nit or linea.cliente)
        self.items.add(linea.item)


class AgroObsequiosService:
    def __init__(self, sesion: Session, fuente: FuenteObsequios | None = None) -> None:
        self._sesion = sesion
        self._fuente = fuente

    def resumen(
        self, periodo_inicio: str, periodo_fin: str, centro: str | None = None
    ) -> ResumenObsequios:
        inicio = self._periodo_entero(periodo_inicio)
        fin = self._periodo_entero(periodo_fin)
        if inicio > fin:
            raise ErrorValidacion("El período inicial no puede ser posterior al final.")
        meses = (fin // 100 - inicio // 100) * 12 + (fin % 100 - inicio % 100) + 1
        if meses > MAXIMO_MESES:
            raise ErrorValidacion(f"Consulte como máximo {MAXIMO_MESES} meses por vez.")

        centros = self._centros()
        centro_filtro = centro.strip() if centro else None
        if centro_filtro and centro_filtro not in centros:
            raise ErrorValidacion(f"El centro de operación {centro_filtro} no existe.")

        fuente = self._fuente or FuenteObsequios()
        try:
            todas = fuente.obtener(inicio, fin)
        finally:
            if self._fuente is None:
                fuente.cerrar()
        lineas = [
            fila
            for fila in todas
            if inicio <= fila.periodo <= fin
            and (centro_filtro is None or fila.centro == centro_filtro)
        ]
        ventas = self._ventas_por_mes(inicio, fin, centro_filtro)

        total = _Acumulado()
        por_mes: defaultdict[int, _Acumulado] = defaultdict(_Acumulado)
        por_item: defaultdict[str, _Acumulado] = defaultdict(_Acumulado)
        por_cliente: defaultdict[str, _Acumulado] = defaultdict(_Acumulado)
        por_centro: defaultdict[str, _Acumulado] = defaultdict(_Acumulado)
        nombres_item: dict[str, tuple[str, str]] = {}
        nombres_cliente: dict[str, str] = {}
        for fila in lineas:
            total.sumar(fila)
            por_mes[fila.periodo].sumar(fila)
            por_item[fila.item].sumar(fila)
            por_cliente[fila.nit or fila.cliente].sumar(fila)
            por_centro[fila.centro].sumar(fila)
            nombres_item.setdefault(fila.item, (fila.descripcion, fila.unidad))
            nombres_cliente.setdefault(fila.nit or fila.cliente, fila.cliente)

        venta_total = sum(ventas.values(), CERO) if ventas else None
        # El porcentaje total compara peras con peras: solo el costo de los
        # meses que tienen venta ingerida, para no inflarlo cuando falta un mes.
        costo_comparable = sum((por_mes[p].costo for p in ventas if p in por_mes), CERO)
        filas_mes = []
        periodo = inicio
        while periodo <= fin:
            acumulado = por_mes.get(periodo, _Acumulado())
            venta = ventas.get(periodo)
            filas_mes.append(
                FilaObsequiosMes(
                    periodo=_codigo(periodo),
                    costo=acumulado.costo,
                    kilos=acumulado.kilos,
                    unidades=acumulado.unidades,
                    clientes=len(acumulado.clientes),
                    items=len(acumulado.items),
                    venta=venta,
                    porcentaje_venta=_fraccion(acumulado.costo, venta),
                )
            )
            periodo = periodo + 89 if periodo % 100 == 12 else periodo + 1

        def ranking(
            grupos: dict[str, _Acumulado],
            nombre_de: dict[str, str],
            unidad_de: dict[str, str] | None,
            contraparte: str,
        ) -> list[FilaObsequiosRanking]:
            ordenados = sorted(grupos.items(), key=lambda par: par[1].costo, reverse=True)
            return [
                FilaObsequiosRanking(
                    clave=clave,
                    nombre=nombre_de.get(clave, clave),
                    unidad=unidad_de.get(clave) if unidad_de is not None else None,
                    costo=acumulado.costo,
                    kilos=acumulado.kilos,
                    unidades=acumulado.unidades,
                    contrapartes=len(
                        acumulado.clientes if contraparte == "clientes" else acumulado.items
                    ),
                    participacion=_fraccion(acumulado.costo, total.costo) or CERO,
                )
                for clave, acumulado in ordenados
            ]

        detalle = sorted(lineas, key=lambda fila: (-fila.costo, fila.periodo, fila.cliente))
        return ResumenObsequios(
            periodo_inicio=_codigo(inicio),
            periodo_fin=_codigo(fin),
            centro=centro_filtro,
            centros=[CentroObsequios(clave=c, nombre=n) for c, n in sorted(centros.items())],
            total_costo=total.costo,
            total_kilos=total.kilos,
            total_unidades=total.unidades,
            clientes=len(total.clientes),
            items=len(total.items),
            venta=venta_total,
            porcentaje_venta=_fraccion(costo_comparable, venta_total),
            meses_sin_venta=sum(1 for fila in filas_mes if fila.venta is None),
            por_mes=filas_mes,
            por_item=ranking(
                por_item,
                {k: v[0] for k, v in nombres_item.items()},
                {k: v[1] for k, v in nombres_item.items()},
                "clientes",
            )[:TOPE_RANKING],
            por_cliente=ranking(por_cliente, nombres_cliente, None, "items")[:TOPE_RANKING],
            por_centro=ranking(por_centro, centros, None, "clientes"),
            detalle=[
                FilaObsequiosDetalle(
                    periodo=_codigo(fila.periodo),
                    item=fila.item,
                    descripcion=fila.descripcion,
                    unidad=fila.unidad,
                    nit=fila.nit,
                    cliente=fila.cliente,
                    centro=fila.centro,
                    centro_nombre=centros.get(fila.centro, fila.centro),
                    cantidad=fila.cantidad,
                    costo=fila.costo,
                )
                for fila in detalle
            ],
        )

    @staticmethod
    def _periodo_entero(codigo: str) -> int:
        anio, mes = parsear_periodo(codigo)
        return anio * 100 + mes

    def _centros(self) -> dict[str, str]:
        filas = self._sesion.execute(
            select(AgroDimension.clave, AgroDimension.nombre).where(
                AgroDimension.tipo == TipoDimension.CENTRO_OPERACION.value
            )
        )
        return {str(clave): str(nombre) for clave, nombre in filas}

    def _ventas_por_mes(self, inicio: int, fin: int, centro: str | None) -> dict[int, Decimal]:
        """Venta facturada (subtotal sin impuestos) por mes del rango."""
        desde = date(inicio // 100, inicio % 100, 1)
        hasta = date(fin // 100, fin % 100, dias_del_mes(fin // 100, fin % 100))
        consulta = (
            select(AgroVentaLinea.fecha, func.sum(AgroVentaLinea.valor_subtotal))
            .where(
                AgroVentaLinea.fecha >= desde,
                AgroVentaLinea.fecha <= hasta,
                solo_venta(),
            )
            .group_by(AgroVentaLinea.fecha)
        )
        if centro:
            consulta = consulta.join(
                AgroDimension, AgroDimension.id == AgroVentaLinea.centro_id
            ).where(AgroDimension.clave == centro)
        ventas: defaultdict[int, Decimal] = defaultdict(Decimal)
        for fecha, total in self._sesion.execute(consulta):
            dia = fecha if isinstance(fecha, date) else date.fromisoformat(str(fecha))
            ventas[dia.year * 100 + dia.month] += Decimal(total or 0)
        return dict(ventas)
