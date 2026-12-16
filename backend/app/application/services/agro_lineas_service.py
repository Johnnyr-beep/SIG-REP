"""Cumplimiento por línea de negocio: la tabla ejecutiva del negocio, en vivo.

Gerencia lleva una hoja que reparte el presupuesto y la venta del mes en
líneas que no son ninguna de las cuatro dimensiones del presupuesto:

| Línea                | Qué venta entra                                              |
|----------------------|--------------------------------------------------------------|
| Gerencia comercial   | Bienes de Planta de los vendedores del equipo comercial      |
| Oficina              | Bienes de Planta de Agropecuaria, Belkys e Inversiones Serrano |
| Servicios            | Todo servicio de Planta, sea quien sea el vendedor           |
| Negocios especiales  | Bienes de Planta de Juan Sierra (Éxito, PriceSmart…)         |
| Montería             | Toda la facturación del centro 302                           |

Distribución = Gerencia + Oficina; Gran total = Distribución + Servicios;
Total Planta = Gran total + Negocios especiales; Gran total compañía = Total
Planta + Montería. El presupuesto de cada línea es la captura ejecutiva de
`agro_ppto_mensual_ejecutivo`; la venta sale de `agro_venta_lineas` clasificada
por vendedor, tipo de ítem y centro; la proyección es la del negocio: venta
÷ días trabajados × días hábiles, con el calendario del centro de la línea.

Comprobado contra la hoja de diciembre de 2026 (corte 16): Servicios y
Montería coinciden al peso; Oficina y Gerencia, a la fecha de la hoja. Los
vendedores y el centro son configuración (`SIGREP_AGRO_LINEAS_*`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.application.services.agro_calendario_service import AgroCalendarioService, DiasCentro
from app.application.services.agro_presupuesto_mensual_service import (
    AgroPresupuestoMensualService,
)
from app.application.services.periodos import fecha_corte_efectiva, obtener_periodo
from app.core.config import Settings, obtener_settings
from app.domain.indicadores import redondear_porcentaje
from app.domain.normalizacion import sin_acentos
from app.infrastructure.models.agro_dimensiones import AgroDimension
from app.infrastructure.models.agro_venta import AgroVentaLinea, solo_venta
from app.infrastructure.models.agro_vocabulario import TipoDimension, normalizar_clave
from app.schemas.agro_lineas import (
    ClaveLinea,
    CumplimientoLineasSalida,
    EstadoLinea,
    LineaNegocioSalida,
)

CERO = Decimal("0")
CENTAVO = Decimal("0.01")

#: Las líneas en el orden de la hoja del negocio: (clave, nombre, descripción,
#: es_total, enlace). Los totales se calculan; las demás se clasifican.
LINEAS: tuple[tuple[ClaveLinea, str, str, bool, str | None], ...] = (
    (
        "gerencia_comercial",
        "Gerencia comercial",
        "Bienes de Planta del equipo comercial (sin Agropecuaria, Belkys ni Inversiones Serrano)",
        False,
        "/agro?por=vendedor",
    ),
    (
        "oficina",
        "Oficina",
        "Bienes de Planta de los vendedores Agropecuaria, Belkys e Inversiones Serrano",
        False,
        "/agro?por=vendedor",
    ),
    ("distribucion", "Total distribución", "Gerencia comercial + Oficina", True, None),
    (
        "servicios",
        "Servicios",
        "Ítems de tipo servicio de Planta (sacrificio, transporte, almacenamiento…)",
        False,
        "/agro/reportes-ventas",
    ),
    ("gran_total", "Gran total", "Distribución + Servicios", True, None),
    (
        "negocios_especiales",
        "Negocios especiales",
        "Bienes de Planta del vendedor Juan Sierra (Éxito, PriceSmart, Sodexo, Inversisa…)",
        False,
        "/agro/cruce",
    ),
    ("total_planta", "Total Planta", "Gran total + Negocios especiales", True, None),
    (
        "monteria",
        "Montería",
        "Toda la facturación del centro de operación 302",
        False,
        "/agro/monteria",
    ),
    ("gran_total_compania", "Gran total compañía", "Total Planta + Montería", True, None),
)

#: De qué líneas base se compone cada total.
COMPONENTES: dict[str, tuple[str, ...]] = {
    "distribucion": ("gerencia_comercial", "oficina"),
    "gran_total": ("gerencia_comercial", "oficina", "servicios"),
    "total_planta": ("gerencia_comercial", "oficina", "servicios", "negocios_especiales"),
    "gran_total_compania": (
        "gerencia_comercial",
        "oficina",
        "servicios",
        "negocios_especiales",
        "monteria",
    ),
}


def _palabras(texto: str | None) -> frozenset[str]:
    return frozenset(sin_acentos(texto or "").upper().split())


def _patrones(configuracion: str) -> tuple[frozenset[str], ...]:
    return tuple(_palabras(trozo) for trozo in configuracion.split(";") if _palabras(trozo))


def coincide_vendedor(nombre: str | None, patrones: tuple[frozenset[str], ...]) -> bool:
    """`True` si todas las palabras de algún patrón están en el nombre."""
    palabras = _palabras(nombre)
    return any(patron <= palabras for patron in patrones)


def _dividir(numerador: Decimal | None, denominador: Decimal | None) -> Decimal | None:
    if numerador is None or not denominador:
        return None
    return numerador / denominador


@dataclass(slots=True)
class _Cuenta:
    presupuesto: Decimal = CERO
    venta: Decimal = CERO
    proyeccion: Decimal | None = None
    #: Para los totales: si algún componente no pudo proyectar, el total tampoco.
    componentes_sin_proyeccion: list[str] = field(default_factory=list)


class AgroLineasNegocioService:
    def __init__(self, sesion: Session, settings: Settings | None = None) -> None:
        self._sesion = sesion
        self._settings = settings or obtener_settings()

    def cumplimiento(self, codigo_periodo: str, hasta: date | None) -> CumplimientoLineasSalida:
        periodo = obtener_periodo(self._sesion, codigo_periodo)
        corte = fecha_corte_efectiva(periodo, hasta)
        catalogo = {
            fila.id: fila
            for fila in self._sesion.execute(
                select(AgroDimension).where(
                    AgroDimension.tipo.in_(
                        (
                            TipoDimension.VENDEDOR.value,
                            TipoDimension.CENTRO_OPERACION.value,
                            TipoDimension.TIPO_ITEM.value,
                        )
                    )
                )
            ).scalars()
        }
        clave_monteria = normalizar_clave(
            TipoDimension.CENTRO_OPERACION, self._settings.agro_lineas_centro_monteria
        )
        centros = {
            fila.clave: fila.id
            for fila in catalogo.values()
            if fila.tipo == TipoDimension.CENTRO_OPERACION.value
        }
        id_monteria = centros.get(clave_monteria)
        oficina = _patrones(self._settings.agro_lineas_vendedores_oficina)
        especiales = _patrones(self._settings.agro_lineas_vendedores_especiales)

        venta_por_linea, sin_clasificar = self._clasificar_venta(
            periodo.id, corte, catalogo, id_monteria, oficina, especiales
        )

        dias = AgroCalendarioService(self._sesion).dias_por_centro(periodo, corte)
        dias_planta = self._dias_planta(dias, id_monteria)
        dias_monteria = dias.get(id_monteria) if id_monteria is not None else None

        ejecutivo = AgroPresupuestoMensualService(self._sesion).resumen(periodo.codigo)
        resumen = ejecutivo.resumen_ejecutivo
        presupuesto_base: dict[str, Decimal] = {
            "gerencia_comercial": Decimal(resumen.gerencia_comercial),
            "oficina": Decimal(resumen.oficina),
            "servicios": Decimal(resumen.servicios),
            "negocios_especiales": Decimal(resumen.negocios_especiales),
            "monteria": Decimal(resumen.monteria),
        }

        cuentas: dict[str, _Cuenta] = {}
        for clave in presupuesto_base:
            venta = venta_por_linea.get(clave, CERO)
            calendario = dias_monteria if clave == "monteria" else dias_planta
            cuentas[clave] = _Cuenta(
                presupuesto=presupuesto_base[clave],
                venta=venta,
                proyeccion=self._proyectar(venta, calendario),
            )
        for clave, componentes in COMPONENTES.items():
            total = _Cuenta()
            for componente in componentes:
                parcial = cuentas[componente]
                total.presupuesto += parcial.presupuesto
                total.venta += parcial.venta
                if parcial.proyeccion is None:
                    total.componentes_sin_proyeccion.append(componente)
                else:
                    total.proyeccion = (total.proyeccion or CERO) + parcial.proyeccion
            if total.componentes_sin_proyeccion:
                total.proyeccion = None
            cuentas[clave] = total

        umbral_meta = Decimal(str(self._settings.agro_lineas_umbral_meta))
        umbral_riesgo = Decimal(str(self._settings.agro_lineas_umbral_riesgo))
        lineas = [
            self._linea(
                clave,
                nombre,
                descripcion,
                es_total,
                enlace,
                cuentas[clave],
                umbral_meta,
                umbral_riesgo,
            )
            for clave, nombre, descripcion, es_total, enlace in LINEAS
        ]
        return CumplimientoLineasSalida(
            periodo=periodo.codigo,
            fecha_corte=corte,
            dias_habiles=dias_planta.dias_habiles if dias_planta else None,
            dias_trabajados=dias_planta.dias_trabajados if dias_planta else None,
            ideal=self._ideal(dias_planta),
            dias_habiles_monteria=dias_monteria.dias_habiles if dias_monteria else None,
            dias_trabajados_monteria=dias_monteria.dias_trabajados if dias_monteria else None,
            lineas=lineas,
            venta_sin_clasificar=sin_clasificar.quantize(CENTAVO),
            umbral_meta=umbral_meta,
            umbral_riesgo=umbral_riesgo,
        )

    def _clasificar_venta(
        self,
        periodo_id: int,
        corte: date,
        catalogo: dict[int, AgroDimension],
        id_monteria: int | None,
        oficina: tuple[frozenset[str], ...],
        especiales: tuple[frozenset[str], ...],
    ) -> tuple[dict[str, Decimal], Decimal]:
        """Venta sin IVA del corte por línea base, más lo que no cae en ninguna.

        El orden de las reglas importa y es el de la hoja: primero el centro
        (Montería se lleva todo lo suyo), luego el tipo de ítem (servicio),
        luego el vendedor (oficina, especiales) y el resto de bienes es
        Gerencia comercial. Lo que no es bien ni servicio queda sin clasificar.
        """
        consulta = (
            select(
                AgroVentaLinea.centro_id,
                AgroVentaLinea.tipo_item_id,
                AgroVentaLinea.vendedor_id,
                func.sum(AgroVentaLinea.valor_subtotal),
            )
            .where(
                AgroVentaLinea.periodo_id == periodo_id,
                AgroVentaLinea.fecha <= corte,
                solo_venta(),
            )
            .group_by(
                AgroVentaLinea.centro_id, AgroVentaLinea.tipo_item_id, AgroVentaLinea.vendedor_id
            )
        )
        venta: dict[str, Decimal] = {}
        sin_clasificar = CERO
        for centro_id, tipo_item_id, vendedor_id, total in self._sesion.execute(consulta):
            monto = Decimal(total or 0)
            if id_monteria is not None and centro_id == id_monteria:
                clave: str | None = "monteria"
            else:
                clave = self._clasificar_planta(
                    catalogo.get(tipo_item_id), catalogo.get(vendedor_id), oficina, especiales
                )
            if clave is None:
                sin_clasificar += monto
                continue
            venta[clave] = venta.get(clave, CERO) + monto
        return venta, sin_clasificar

    @staticmethod
    def _clasificar_planta(
        tipo_item: AgroDimension | None,
        vendedor: AgroDimension | None,
        oficina: tuple[frozenset[str], ...],
        especiales: tuple[frozenset[str], ...],
    ) -> str | None:
        nombre_tipo = sin_acentos(tipo_item.nombre if tipo_item else "").upper()
        if "SERVICIO" in nombre_tipo:
            return "servicios"
        if "BIEN" not in nombre_tipo:
            return None
        nombre_vendedor = vendedor.nombre if vendedor else None
        if coincide_vendedor(nombre_vendedor, especiales):
            return "negocios_especiales"
        if coincide_vendedor(nombre_vendedor, oficina):
            return "oficina"
        return "gerencia_comercial"

    @staticmethod
    def _dias_planta(dias: dict[int, DiasCentro], id_monteria: int | None) -> DiasCentro | None:
        """El calendario de Planta: el del centro con calendario que no es Montería."""
        for centro_id, datos in dias.items():
            if centro_id != id_monteria:
                return datos
        return None

    @staticmethod
    def _proyectar(venta: Decimal, calendario: DiasCentro | None) -> Decimal | None:
        if calendario is None or not calendario.dias_trabajados:
            return None
        return venta / calendario.dias_trabajados * calendario.dias_habiles

    @staticmethod
    def _ideal(calendario: DiasCentro | None) -> Decimal | None:
        if calendario is None or calendario.dias_trabajados is None or not calendario.dias_habiles:
            return None
        return redondear_porcentaje(calendario.dias_trabajados / calendario.dias_habiles)

    @staticmethod
    def _linea(
        clave: ClaveLinea,
        nombre: str,
        descripcion: str,
        es_total: bool,
        enlace: str | None,
        cuenta: _Cuenta,
        umbral_meta: Decimal,
        umbral_riesgo: Decimal,
    ) -> LineaNegocioSalida:
        cumplimiento = _dividir(cuenta.venta, cuenta.presupuesto)
        proyeccion_pct = _dividir(cuenta.proyeccion, cuenta.presupuesto)
        estado: EstadoLinea
        if proyeccion_pct is None:
            estado = "sin_presupuesto"
        elif proyeccion_pct >= umbral_meta:
            estado = "en_meta"
        elif proyeccion_pct >= umbral_riesgo:
            estado = "en_riesgo"
        else:
            estado = "atrasado"
        return LineaNegocioSalida(
            clave=clave,
            nombre=nombre,
            descripcion=descripcion,
            es_total=es_total,
            presupuesto=cuenta.presupuesto.quantize(CENTAVO),
            venta=cuenta.venta.quantize(CENTAVO),
            cumplimiento=redondear_porcentaje(cumplimiento) if cumplimiento is not None else None,
            proyeccion=cuenta.proyeccion.quantize(CENTAVO)
            if cuenta.proyeccion is not None
            else None,
            proyeccion_porcentaje=(
                redondear_porcentaje(proyeccion_pct) if proyeccion_pct is not None else None
            ),
            estado=estado,
            enlace=enlace,
        )
