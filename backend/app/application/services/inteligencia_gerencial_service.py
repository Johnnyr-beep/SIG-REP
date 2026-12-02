"""Inteligencia gerencial de Agropecuaria: las entradas del motor común.

No calcula ninguna regla: compone los reportes que ya existen —resumen por
eje, costos y margen, serie mensual— y una consulta histórica por día
(`AgroReportesService.agregar_rango`), que pasa por el mismo `WHERE` que todo
lo demás: sin impuesto y con los filtros de pantalla. Las reglas viven en
`inteligencia_gerencial_motor`, una sola vez para las dos unidades.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.services.agro_reportes_service import (
    AgroReportesService,
    FiltrosAgro,
    TotalesAgro,
)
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
from app.domain.enums import Medida
from app.infrastructure.models.agro_dimensiones import AgroDimension
from app.infrastructure.models.agro_venta import AgroVentaLinea
from app.infrastructure.models.agro_vocabulario import EjeResumen, TipoDimension, sin_acentos
from app.schemas.agro import FilaCostoAgro, FilaResumenAgro, IndicadoresAgro
from app.schemas.inteligencia_gerencial import (
    FilaRentabilidad,
    IndicadoresGerencial,
    RespuestaInteligenciaGerencial,
)

CERO = Decimal("0")

#: Ejes que se revisan buscando incumplimientos, en este orden.
EJES_INCUMPLIMIENTO: tuple[EjeResumen, ...] = (
    EjeResumen.CENTRO_OPERACION,
    EjeResumen.ESPECIE,
    EjeResumen.TIPO_COMERCIAL,
    EjeResumen.VENDEDOR,
)

#: El **nombre** del tipo de ítem de los servicios. La clave es otra cosa: en
#: producción es `0002` (`TipoItem_Id` de SIESA), en pruebas coincide con el
#: nombre. Filtrar por el nombre como si fuera clave dejaba la lista de
#: servicios vacía y la regla de frecuencia nunca disparaba.
ETIQUETA_SERVICIOS = "SERVICIOS"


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


class InteligenciaGerencialService:
    """Arma `GET /agro/inteligencia-gerencial`."""

    def __init__(self, sesion: Session) -> None:
        self._sesion = sesion
        self._reportes = AgroReportesService(sesion)

    def analizar(self, filtros: FiltrosAgro) -> RespuestaInteligenciaGerencial:
        # Siempre en pesos y siempre por período: el margen y el presupuesto
        # son conceptos monetarios, y el pronóstico es del mes.
        filtros = replace(filtros, medida=Medida.VALOR, desde=None)

        resumenes = {
            eje: self._reportes.resumen(filtros, eje)
            for eje in (*EJES_INCUMPLIMIENTO, EjeResumen.CLIENTE)
        }
        principal = resumenes[EjeResumen.CENTRO_OPERACION]
        corte = principal.fecha_corte
        anio, mes = parsear_periodo(principal.periodo)
        costos = self._reportes.costos_margen(filtros)
        desde_base, _ = rango_base(anio, mes)
        clave_servicios = self._clave_tipo_item(ETIQUETA_SERVICIOS)

        consulta = f"?periodo={principal.periodo}"
        if filtros.centros:
            consulta += "&centro=" + ",".join(filtros.centros)

        entradas = EntradasGerencial(
            unidad="agropecuaria",
            periodo=principal.periodo,
            corte=corte,
            indicadores=_indicadores(principal.consolidado),
            historia=self._historia_diaria(filtros, anio, mes, corte),
            ejes=[
                EjeGerencial(
                    codigo=eje.value,
                    filas=[
                        _fila(eje, f) for f in resumenes[eje].filas if f.presupuesto is not None
                    ],
                    con_presupuesto=any(f.presupuesto is not None for f in resumenes[eje].filas),
                )
                for eje in EJES_INCUMPLIMIENTO
            ],
            productos=[_producto(f) for f in costos.productos],
            clientes=self._series(
                filtros, desde_base, corte, AgroVentaLinea.cliente_id, TipoDimension.CLIENTE
            ),
            items_frecuencia=self._series(
                replace(filtros, tipos_item=(clave_servicios,)),
                desde_base,
                corte,
                AgroVentaLinea.item_id,
                TipoDimension.ITEM,
            ),
            rentabilidad=[
                ("producto", [_rentabilidad(f) for f in costos.productos]),
                ("centro_operacion", [_rentabilidad(f) for f in costos.centros]),
                *(
                    (
                        eje.value,
                        [
                            FilaRentabilidad(
                                clave=f.clave,
                                nombre=f.nombre,
                                venta=f.venta_valor,
                                kilos=f.kilos,
                                margen_valor=f.margen_valor,
                                margen_porcentaje=f.margen_porcentaje,
                                participacion=f.participacion,
                            )
                            for f in resumenes[eje].filas
                        ],
                    )
                    for eje in (EjeResumen.CLIENTE, EjeResumen.VENDEDOR)
                ),
            ],
            presupuestos_mensuales=self._presupuestos_mensuales(filtros, anio, mes, corte),
            rutas=RutasGerencial(
                cumplimiento=f"/agro{consulta}",
                costos=f"/agro/costos-margen{consulta}",
                clientes=f"/agro/inteligencia{consulta}",
                frecuencia=f"/agro/reportes-ventas{consulta}&tipo_item={clave_servicios}",
            ),
            etiquetas=EtiquetasGerencial(
                item_frecuencia="Servicio", costo_referencia="último costo de ingreso"
            ),
            filtros={
                "centro": ",".join(filtros.centros) if filtros.centros else None,
                "tipo_item": ",".join(filtros.tipos_item) if filtros.tipos_item else None,
                "especie": ",".join(filtros.especies) if filtros.especies else None,
                "tipo_comercial": (
                    ",".join(filtros.tipos_comerciales) if filtros.tipos_comerciales else None
                ),
            },
        )
        return armar_inteligencia(entradas)

    # ── Consultas ─────────────────────────────────────────────────────────────

    def _historia_diaria(
        self, filtros: FiltrosAgro, anio: int, mes: int, corte: date
    ) -> dict[date, TotalesAgro]:
        """La venta por día de los últimos quince meses, en una consulta."""
        agregados = self._reportes.agregar_rango(
            filtros, inicio_historia(anio, mes), corte, [AgroVentaLinea.fecha]
        )
        return {_fecha(fecha): totales for (fecha,), totales in agregados.items()}

    def _clave_tipo_item(self, nombre: str) -> str:
        """La clave del tipo de ítem que se llama `nombre`, para filtrar por él.

        Si el catálogo no lo tiene todavía, devuelve el nombre: el filtro no
        casará con nada, que es lo correcto cuando no hay servicios cargados.
        """
        objetivo = sin_acentos(nombre).strip().upper()
        for clave, etiqueta in self._sesion.execute(
            select(AgroDimension.clave, AgroDimension.nombre).where(
                AgroDimension.tipo == TipoDimension.TIPO_ITEM.value
            )
        ):
            if sin_acentos(str(etiqueta)).strip().upper() == objetivo:
                return str(clave)
        return nombre

    def _series(
        self,
        filtros: FiltrosAgro,
        desde: date,
        hasta: date,
        columna: object,
        tipo: TipoDimension,
    ) -> list[SerieMiembro]:
        """Los movimientos por día de cada miembro de una dimensión."""
        agregados = self._reportes.agregar_rango(
            filtros,
            desde,
            hasta,
            [columna, AgroVentaLinea.fecha],  # type: ignore[list-item]
        )
        por_miembro: defaultdict[int, list[Movimiento]] = defaultdict(list)
        for (miembro_id, fecha), totales in agregados.items():
            assert isinstance(miembro_id, int)
            por_miembro[miembro_id].append(Movimiento(_fecha(fecha), totales.valor))
        nombres = {
            int(i): (clave, nombre)
            for i, clave, nombre in self._sesion.execute(
                select(AgroDimension.id, AgroDimension.clave, AgroDimension.nombre).where(
                    AgroDimension.tipo == tipo.value
                )
            )
        }
        return [
            SerieMiembro(
                clave=nombres.get(i, (str(i), str(i)))[0],
                nombre=nombres.get(i, (str(i), str(i)))[1],
                movimientos=movimientos,
            )
            for i, movimientos in por_miembro.items()
        ]

    def _presupuestos_mensuales(
        self, filtros: FiltrosAgro, anio: int, mes: int, corte: date
    ) -> dict[str, Decimal]:
        """El presupuesto de cada mes del rango, cuando se puede proyectar.

        Sale de la serie mensual por centro, que es la única que reparte la meta
        por meses. Con un filtro de catálogo activo no se publica: la serie no
        lo entiende y enseñar la meta de la compañía al lado de la venta de una
        especie sería comparar peras con la meta de las manzanas.
        """
        if filtros.tipos_item or filtros.especies or filtros.tipos_comerciales:
            return {}
        anios = {
            anio,
            mes_relativo(anio, mes, -11)[0],
            mes_relativo(anio, mes, MESES_PRONOSTICO)[0],
        }
        presupuestos: dict[str, Decimal] = {}
        for a in sorted(anios):
            serie = self._reportes.serie_mensual(
                a, EjeResumen.CENTRO_OPERACION, centros=filtros.centros, hasta=corte
            )
            for punto in serie.totales.meses:
                meta = _d(punto.presupuesto)
                if meta is not None:
                    presupuestos[punto.periodo] = meta
        return presupuestos


def _indicadores(consolidado: IndicadoresAgro) -> IndicadoresGerencial:
    return IndicadoresGerencial(
        venta=consolidado.venta_valor,
        kilos=consolidado.kilos,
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


def _fila(eje: EjeResumen, fila: FilaResumenAgro):  # type: ignore[no-untyped-def]
    return fila_incumplimiento(
        eje.value,
        fila.clave,
        fila.nombre,
        venta=_d0(fila.venta_valor),
        presupuesto=_d0(fila.presupuesto),
        cumplimiento=_d(fila.cumplimiento),
        ideal=_d(fila.ideal),
        brecha=_d(fila.brecha),
        proyeccion=_d(fila.proyeccion),
        cumplimiento_proyectado=_d(fila.cumplimiento_proyectado),
        venta_diaria_requerida=_d(fila.venta_diaria_requerida),
        semaforo=fila.semaforo,
    )


def _producto(fila: FilaCostoAgro) -> ProductoGerencial:
    return ProductoGerencial(
        clave=fila.clave,
        nombre=fila.nombre,
        venta=_d0(fila.venta),
        kilos=_d0(fila.kilos),
        venta_por_kilo=_d(fila.venta_por_kilo),
        costo=_d(fila.costo),
        margen_valor=_d(fila.margen_valor),
        margen_porcentaje=_d(fila.margen_porcentaje),
        costo_referencia_kilo=_d(fila.ultimo_costo_kilo),
        fecha_costo=fila.ultimo_costo_fecha,
        unidad="und" if fila.unidad_medida == "UND" else "kg",
        cantidad=_d0(fila.cantidad),
    )


def _rentabilidad(fila: FilaCostoAgro) -> FilaRentabilidad:
    return FilaRentabilidad(
        clave=fila.clave,
        nombre=fila.nombre,
        venta=fila.venta,
        kilos=fila.kilos,
        unidad_medida=fila.unidad_medida,
        cantidad=fila.cantidad,
        margen_valor=fila.margen_valor,
        margen_porcentaje=fila.margen_porcentaje,
    )
