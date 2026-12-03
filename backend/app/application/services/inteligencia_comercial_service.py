"""Alertas y oportunidades explicables para Agropecuaria.

Compara el período pedido con el mes anterior **al mismo día del mes**:
diciembre 1-3 contra noviembre 1-3. Comparar un mes corrido contra uno
completo marcaba en caída a todo el mundo durante tres semanas.

Cada alerta trae, además de la señal, lo que hace falta para actuar: el
vendedor del cliente, su última compra, cada cuántos días compraba y los
productos que dejó de llevar o que más cayeron. La «acción sugerida» se
redacta con esos datos; no es una frase genérica.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from itertools import pairwise
from statistics import median

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.application.services.periodos import (
    buscar_periodo,
    fecha_corte_efectiva,
    parsear_periodo,
)
from app.domain.calendario import dias_del_mes
from app.infrastructure.models.agro_dimensiones import AgroDimension
from app.infrastructure.models.agro_venta import AgroVentaLinea
from app.schemas.inteligencia import (
    AlertaComercial,
    OportunidadComercial,
    ProductoAfectado,
    RecomendacionComercial,
    RespuestaInteligencia,
)

CERO = Decimal("0")
UMBRAL_DISMINUCION = Decimal("0.80")
LIMITE = 100
#: Productos que se listan por alerta: los de mayor impacto.
PRODUCTOS_POR_ALERTA = 3
#: Meses hacia atrás (sin contar el actual) con que se mide el ritmo de compra.
MESES_RITMO = 3


def _mes_anterior(codigo: str) -> str:
    anio, mes = parsear_periodo(codigo)
    return f"{anio - 1:04d}-12" if mes == 1 else f"{anio:04d}-{mes - 1:02d}"


def _pesos(valor: Decimal) -> str:
    signo = "-" if valor < 0 else ""
    return f"{signo}${abs(valor):,.0f}".replace(",", ".")


def _pct(valor: Decimal) -> str:
    return f"{valor * 100:,.0f} %".replace(",", ".")


@dataclass
class _Cliente:
    """Lo que se sabe de un cliente en los cortes comparados y en su historia."""

    actual: Decimal = CERO
    anterior: Decimal = CERO
    por_producto_actual: dict[int, Decimal] = field(default_factory=dict)
    por_producto_anterior: dict[int, Decimal] = field(default_factory=dict)
    #: Días distintos con compra en la historia (tres meses previos + actual).
    dias_compra: set[date] = field(default_factory=set)
    vendedor_id: int | None = None


class InteligenciaComercialService:
    """Compara meses cargados y devuelve señales accionables."""

    def __init__(self, sesion: Session) -> None:
        self._sesion = sesion

    def analizar(self, codigo_periodo: str, hasta: date | None = None) -> RespuestaInteligencia:
        anterior = _mes_anterior(codigo_periodo)
        actual = buscar_periodo(self._sesion, codigo_periodo)
        previo = buscar_periodo(self._sesion, anterior)
        if actual is None or previo is None:
            return RespuestaInteligencia(
                periodo=codigo_periodo,
                periodo_anterior=anterior,
                disponible=False,
                mensaje=(f"No hay datos cargados para comparar {codigo_periodo} con {anterior}."),
                alertas=[],
                productos_no_solicitados=[],
                oportunidades=[],
                recomendaciones=[
                    RecomendacionComercial(
                        prioridad="alta",
                        titulo="Cargar dos meses de venta",
                        detalle=(
                            "La comparación mensual se activa cuando existen ventas "
                            "del período actual y del anterior."
                        ),
                    )
                ],
            )

        corte = fecha_corte_efectiva(actual, hasta)
        corte_anterior = date(
            previo.anio, previo.mes, min(corte.day, dias_del_mes(previo.anio, previo.mes))
        )
        catalogo = {
            fila.id: fila.nombre for fila in self._sesion.execute(select(AgroDimension)).scalars()
        }

        actual_data = self._agregados(actual.primer_dia, corte)
        previo_data = self._agregados(previo.primer_dia, corte_anterior)
        clientes = self._clientes(actual_data, previo_data, actual.primer_dia, corte)

        alertas: list[AlertaComercial] = []
        for cliente_id, datos in clientes.items():
            if datos.anterior <= CERO:
                continue
            alerta = self._alerta(cliente_id, datos, catalogo, corte, corte_anterior)
            if alerta is not None:
                alertas.append(alerta)
        orden = {"devolucion_neta": 0, "suspendio": 1, "disminuyo": 2}
        alertas.sort(key=lambda a: (orden.get(a.tipo, 9), -Decimal(a.venta_anterior)))

        productos: list[AlertaComercial] = []
        for (cliente_id, producto_id), venta_anterior in previo_data.items():
            if venta_anterior <= CERO or actual_data.get((cliente_id, producto_id), CERO) != 0:
                continue
            datos = clientes[cliente_id]
            productos.append(
                AlertaComercial(
                    tipo="producto_no_solicitado",
                    cliente=catalogo.get(cliente_id, str(cliente_id)),
                    producto=catalogo.get(producto_id, str(producto_id)),
                    venta_anterior=venta_anterior,
                    venta_actual=CERO,
                    detalle=(
                        f"Lo compró por {_pesos(venta_anterior)} hasta el día "
                        f"{corte_anterior.day} del mes pasado y no lo ha pedido este mes."
                    ),
                    accion=(
                        "Ofrecerlo en el próximo pedido"
                        + (
                            "; el cliente sigue comprando otras cosas."
                            if datos.actual > CERO
                            else "; el cliente no ha comprado nada este mes."
                        )
                    ),
                    vendedor=catalogo.get(datos.vendedor_id) if datos.vendedor_id else None,
                )
            )
        productos.sort(key=lambda f: Decimal(f.venta_anterior), reverse=True)

        demanda_productos: defaultdict[int, Decimal] = defaultdict(Decimal)
        for (_cliente_id, producto_id), venta in actual_data.items():
            demanda_productos[producto_id] += venta
        clientes_con_venta = {c for c, d in clientes.items() if d.actual > CERO}
        oportunidades: list[OportunidadComercial] = []
        for producto_id, venta_producto in sorted(
            demanda_productos.items(), key=lambda item: item[1], reverse=True
        )[:20]:
            for cliente_id in sorted(clientes_con_venta):
                if (cliente_id, producto_id) in actual_data:
                    continue
                oportunidades.append(
                    OportunidadComercial(
                        cliente=catalogo.get(cliente_id, str(cliente_id)),
                        producto=catalogo.get(producto_id, str(producto_id)),
                        venta_producto=venta_producto,
                        detalle=(
                            "Producto con demanda en otros clientes; sugerirlo "
                            "en la próxima gestión."
                        ),
                    )
                )
                if len(oportunidades) >= LIMITE:
                    break
            if len(oportunidades) >= LIMITE:
                break

        suspendidos = sum(1 for a in alertas if a.tipo == "suspendio")
        devoluciones = sum(1 for a in alertas if a.tipo == "devolucion_neta")
        conteo = {
            "devolucion_neta": devoluciones,
            "suspendio": suspendidos,
            "disminuyo": len(alertas) - suspendidos - devoluciones,
            "producto_no_solicitado": len(productos),
        }
        recomendaciones = [
            RecomendacionComercial(
                prioridad="alta",
                titulo="Contactar clientes suspendidos",
                detalle=(
                    f"Priorizar {suspendidos} clientes que compraron hasta el día "
                    f"{corte_anterior.day} del mes pasado y no han comprado este mes."
                ),
            ),
            RecomendacionComercial(
                prioridad="media",
                titulo="Recuperar productos no solicitados",
                detalle=(
                    f"Revisar {len(productos)} combinaciones cliente-producto en la próxima visita."
                ),
            ),
        ]
        if devoluciones:
            recomendaciones.insert(
                0,
                RecomendacionComercial(
                    prioridad="alta",
                    titulo="Revisar devoluciones",
                    detalle=(
                        f"{devoluciones} cliente(s) devolvieron más de lo que compraron en el "
                        "corte: confirmar el motivo con calidad y despacho."
                    ),
                ),
            )
        return RespuestaInteligencia(
            periodo=codigo_periodo,
            periodo_anterior=anterior,
            fecha_corte=corte,
            fecha_corte_anterior=corte_anterior,
            disponible=True,
            mensaje=None,
            conteo_alertas=conteo,
            alertas=alertas[:LIMITE],
            productos_no_solicitados=productos[:LIMITE],
            oportunidades=oportunidades,
            recomendaciones=recomendaciones,
        )

    # ── Señal por cliente ─────────────────────────────────────────────────────

    def _alerta(
        self,
        cliente_id: int,
        datos: _Cliente,
        catalogo: dict[int, str],
        corte: date,
        corte_anterior: date,
    ) -> AlertaComercial | None:
        nombre = catalogo.get(cliente_id, str(cliente_id))
        vendedor = catalogo.get(datos.vendedor_id) if datos.vendedor_id else None
        quien = f" ({vendedor})" if vendedor else ""
        ultima = max(datos.dias_compra, default=None)
        dias_sin = (corte - ultima).days if ultima else None
        ritmo = _ritmo(datos.dias_compra, corte)
        variacion = (datos.actual / datos.anterior) - 1

        if datos.actual < CERO:
            tipo = "devolucion_neta"
            detalle = (
                f"Al día {corte.day} las devoluciones superan la venta: neto "
                f"{_pesos(datos.actual)} frente a {_pesos(datos.anterior)} al mismo día del mes "
                "pasado."
            )
            accion = (
                f"Revisar con calidad y despacho qué se devolvió y por qué{quien}; "
                "confirmar si el cliente sigue activo."
            )
            afectados = _mas_caidos(datos, catalogo)
        elif datos.actual == CERO:
            tipo = "suspendio"
            detalle = (
                f"Compró {_pesos(datos.anterior)} hasta el día {corte_anterior.day} del mes "
                f"pasado y nada este mes"
                + (f"; última compra el {ultima.isoformat()}." if ultima else ".")
            )
            if ritmo is not None and dias_sin is not None and dias_sin > ritmo:
                cada = "a diario" if ritmo == 1 else f"cada {ritmo} días"
                urgencia = f"Compraba {cada} y lleva {dias_sin}: llamar esta semana{quien}"
            elif dias_sin is not None:
                urgencia = f"Lleva {dias_sin} días sin pedido: llamar{quien}"
            else:
                urgencia = f"Llamar{quien}"
            dejo = _mas_caidos(datos, catalogo)
            accion = urgencia + (
                ". Dejó de llevar: " + ", ".join(p.producto for p in dejo) + "." if dejo else "."
            )
            afectados = dejo
        elif datos.actual < datos.anterior * UMBRAL_DISMINUCION:
            tipo = "disminuyo"
            detalle = (
                f"Al día {corte.day} lleva {_pesos(datos.actual)} frente a "
                f"{_pesos(datos.anterior)} al mismo día del mes pasado ({_pct(variacion)})."
            )
            caidos = _mas_caidos(datos, catalogo)
            principal = caidos[0] if caidos else None
            if principal:
                caida = Decimal(principal.venta_actual) - Decimal(principal.venta_anterior)
                mencion = f"; lo que más cayó: {principal.producto} ({_pesos(caida)})"
            else:
                mencion = ""
            accion = f"Confirmar si cambió de proveedor o si falta facturación{mencion}{quien}."
            afectados = caidos
        else:
            return None

        return AlertaComercial(
            tipo=tipo,
            cliente=nombre,
            venta_anterior=datos.anterior,
            venta_actual=datos.actual,
            variacion=variacion,
            detalle=detalle,
            accion=accion,
            vendedor=vendedor,
            ultima_compra=ultima,
            dias_sin_comprar=dias_sin,
            ritmo_dias=ritmo,
            productos=afectados,
        )

    # ── Consultas ─────────────────────────────────────────────────────────────

    def _agregados(self, desde: date, hasta: date) -> dict[tuple[int, int], Decimal]:
        consulta = (
            select(
                AgroVentaLinea.cliente_id,
                AgroVentaLinea.item_id,
                func.sum(AgroVentaLinea.valor_subtotal),
            )
            .where(
                AgroVentaLinea.fecha >= desde,
                AgroVentaLinea.fecha <= hasta,
                ~AgroVentaLinea.es_impuesto,
            )
            .group_by(AgroVentaLinea.cliente_id, AgroVentaLinea.item_id)
        )
        return {
            (cliente, producto): Decimal(total or 0)
            for cliente, producto, total in self._sesion.execute(consulta)
        }

    def _clientes(
        self,
        actual: dict[tuple[int, int], Decimal],
        previo: dict[tuple[int, int], Decimal],
        primer_dia_actual: date,
        corte: date,
    ) -> dict[int, _Cliente]:
        clientes: defaultdict[int, _Cliente] = defaultdict(_Cliente)
        for (cliente_id, producto_id), venta in previo.items():
            clientes[cliente_id].anterior += venta
            clientes[cliente_id].por_producto_anterior[producto_id] = venta
        for (cliente_id, producto_id), venta in actual.items():
            clientes[cliente_id].actual += venta
            clientes[cliente_id].por_producto_actual[producto_id] = venta

        # Días de compra y vendedor: tres meses hacia atrás desde el inicio del
        # mes actual, más el mes actual hasta el corte.
        anio, mes = primer_dia_actual.year, primer_dia_actual.month
        indice = anio * 12 + (mes - 1) - MESES_RITMO
        desde_ritmo = date(indice // 12, indice % 12 + 1, 1)
        consulta = (
            select(
                AgroVentaLinea.cliente_id,
                AgroVentaLinea.fecha,
                AgroVentaLinea.vendedor_id,
                func.sum(AgroVentaLinea.valor_subtotal),
            )
            .where(
                AgroVentaLinea.fecha >= desde_ritmo,
                AgroVentaLinea.fecha <= corte,
                ~AgroVentaLinea.es_impuesto,
                AgroVentaLinea.cliente_id.in_(list(clientes) or [-1]),
            )
            .group_by(AgroVentaLinea.cliente_id, AgroVentaLinea.fecha, AgroVentaLinea.vendedor_id)
            .order_by(AgroVentaLinea.fecha)
        )
        for cliente_id, fecha, vendedor_id, venta in self._sesion.execute(consulta):
            if Decimal(venta or 0) <= CERO:
                continue
            datos = clientes[cliente_id]
            datos.dias_compra.add(fecha if isinstance(fecha, date) else date.fromisoformat(fecha))
            # El vendedor vigente es el de la compra más reciente (orden ascendente).
            datos.vendedor_id = vendedor_id
        return dict(clientes)


def _ritmo(dias: set[date], corte: date) -> int | None:
    """Cada cuántos días compra: mediana de los intervalos entre compras."""
    ordenados = sorted(d for d in dias if d <= corte)
    if len(ordenados) < 3:
        return None
    intervalos = [(b - a).days for a, b in pairwise(ordenados)]
    return max(1, round(median(intervalos)))


def _mas_caidos(datos: _Cliente, catalogo: dict[int, str]) -> list[ProductoAfectado]:
    """Los productos con mayor caída entre los dos cortes, de mayor a menor."""
    ids = set(datos.por_producto_anterior) | set(datos.por_producto_actual)
    filas = []
    for producto_id in ids:
        anterior = datos.por_producto_anterior.get(producto_id, CERO)
        actual = datos.por_producto_actual.get(producto_id, CERO)
        if actual - anterior >= CERO:
            continue
        filas.append((actual - anterior, producto_id, anterior, actual))
    filas.sort()
    return [
        ProductoAfectado(
            producto=catalogo.get(producto_id, str(producto_id)),
            venta_anterior=anterior,
            venta_actual=actual,
        )
        for _caida, producto_id, anterior, actual in filas[:PRODUCTOS_POR_ALERTA]
    ]
