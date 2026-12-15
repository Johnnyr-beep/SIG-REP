"""Calendario de días hábiles por centro de operación (§3.2 aplicado a agro).

Resuelve la pregunta de la que cuelga todo el reporte: ¿cuántos días hábiles
tiene el mes en este centro y cuántos van corridos al corte?

La diferencia con carnes es la unidad. Allí son dieciséis puntos de venta
repartidos en zonas, y la zona existe porque varios puntos comparten calendario.
Aquí son **dos centros de operación** —301 Planta y 302 Montería— y no hay nada
que agrupar: el centro *es* la unidad de calendario. Inventar una tabla de zonas
con dos filas de una fila cada una sería la clase de simetría con carnes que no
aporta nada y hay que mantener para siempre.

Lo que sí se reutiliza tal cual, porque es puro y está probado, es
`app.domain.calendario`: `derivar_dias_trabajados` reparte los días hábiles en
proporción a los días transcurridos, y una sobreescritura del usuario manda
sobre la derivación porque el negocio sabe cosas que el calendario no.

**En agro los días trabajados derivados son los días con venta.** Aquí hay dos
centros y la venta llega a diario, así que el dato real está en la base: si el
centro facturó un día, ese día abrió. La proporción por días transcurridos
queda solo como estimación mientras el mes no tiene venta. Antes de esto el
ideal, el promedio diario y la proyección dependían de que alguien actualizara
la captura cada día, y una captura olvidada en «4» a mitad de mes proyectaba
un cierre del 168 % con pinta de cierto.

**Un centro sin fila de calendario aparece con los días hábiles sugeridos por
su patrón** (`app.domain.calendario_agro`: Planta lunes a domingo, Montería
lunes a sábado, sin festivos de Colombia). La sugerencia es visible en pantalla
y no se persiste hasta que el usuario la guarda. Así la ingesta puede poblar el
catálogo y la pantalla puede parametrizarlo de inmediato sin crear filas
silenciosamente.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.application.services.periodos import fecha_corte_efectiva, obtener_o_crear_periodo
from app.core.errors import ErrorNoEncontrado
from app.domain.calendario import derivar_dias_trabajados
from app.domain.calendario_agro import dias_habiles_sugeridos
from app.domain.indicadores import ideal
from app.infrastructure.models.agro_dimensiones import AgroDimension
from app.infrastructure.models.agro_presupuesto import AgroCalendario
from app.infrastructure.models.agro_venta import AgroVentaLinea
from app.infrastructure.models.agro_vocabulario import TipoDimension, normalizar_clave
from app.infrastructure.models.periodo import Periodo
from app.schemas.agro import CalendarioAgroSalida


@dataclass(frozen=True, slots=True)
class DiasCentro:
    """Los dos números de un centro al corte, ya resueltos.

    `derivado` distingue lo que calculó el sistema de lo que escribió el
    usuario. La pantalla lo muestra porque no es lo mismo un ideal derivado de
    una regla proporcional que uno que alguien afirmó a mano.
    """

    centro_id: int
    dias_habiles: Decimal
    dias_trabajados: Decimal | None
    derivado: bool


class AgroCalendarioService:
    """Lectura y parametrización del calendario agropecuario."""

    def __init__(self, sesion: Session) -> None:
        self._sesion = sesion

    # ── Consulta ──────────────────────────────────────────────────────────────

    def dias_con_venta(self, periodo: Periodo, fecha_corte: date) -> dict[int, int]:
        """Días distintos con venta de cada centro, del día 1 al corte.

        Es el dato real de «cuántos días lleva trabajados» un centro: si
        facturó, abrió. Excluye el impuesto y los obsequios como todo reporte,
        y un centro sin ninguna venta en el mes no aparece.
        """
        consulta = (
            select(AgroVentaLinea.centro_id, func.count(func.distinct(AgroVentaLinea.fecha)))
            .where(
                AgroVentaLinea.periodo_id == periodo.id,
                AgroVentaLinea.fecha <= fecha_corte,
                AgroVentaLinea.es_impuesto.is_(False),
                AgroVentaLinea.es_obsequio.is_(False),
            )
            .group_by(AgroVentaLinea.centro_id)
        )
        return {int(centro): int(dias) for centro, dias in self._sesion.execute(consulta)}

    def derivar(
        self,
        dias_habiles: Decimal,
        periodo: Periodo,
        fecha_corte: date,
        dias_con_venta: int | None,
    ) -> Decimal | None:
        """Días trabajados cuando nadie los escribió a mano.

        Manda el hecho: los días con venta hasta el corte, acotados a los
        hábiles del mes (un domingo que facturó cuenta, pero nunca por encima
        del total parametrizado). Solo si el mes aún no tiene venta se cae a la
        proporción por días transcurridos, que es la única estimación posible
        antes de que haya datos. Con esto el ideal, el promedio diario y la
        proyección dejan de depender de que alguien actualice la captura.
        """
        if dias_con_venta:
            return min(Decimal(dias_con_venta), dias_habiles)
        return derivar_dias_trabajados(dias_habiles, periodo.anio, periodo.mes, fecha_corte)

    def dias_por_centro(self, periodo: Periodo, fecha_corte: date) -> dict[int, DiasCentro]:
        """Días hábiles y trabajados de cada centro con calendario en el período."""
        filas = self._sesion.execute(
            select(AgroCalendario).where(AgroCalendario.periodo_id == periodo.id)
        ).scalars()
        con_venta = self.dias_con_venta(periodo, fecha_corte)

        resultado: dict[int, DiasCentro] = {}
        for fila in filas:
            explicito = fila.dias_trabajados is not None
            trabajados = (
                fila.dias_trabajados
                if explicito
                else self.derivar(
                    fila.dias_habiles, periodo, fecha_corte, con_venta.get(fila.centro_id)
                )
            )
            resultado[fila.centro_id] = DiasCentro(
                centro_id=fila.centro_id,
                dias_habiles=fila.dias_habiles,
                dias_trabajados=trabajados,
                derivado=not explicito,
            )
        return resultado

    def listar(self, codigo_periodo: str, hasta: date | None = None) -> list[CalendarioAgroSalida]:
        """Calendario de todos los centros del catálogo.

        Una ingesta crea el catálogo antes de que el usuario configure el
        calendario. Por eso un centro nuevo debe aparecer de inmediato con el
        supuesto de días hábiles por defecto, aunque todavía no tenga fila
        persistida para el período. La fila se crea solo cuando el usuario la
        guarda explícitamente.
        """
        periodo = obtener_o_crear_periodo(self._sesion, codigo_periodo)
        corte = fecha_corte_efectiva(periodo, hasta)
        dias = self.dias_por_centro(periodo, corte)
        con_venta = self.dias_con_venta(periodo, corte)

        centros = self._centros()
        salida: list[CalendarioAgroSalida] = []
        for centro in sorted(centros.values(), key=lambda c: c.clave):
            datos = dias.get(centro.id)
            sugeridos = dias_habiles_sugeridos(centro.clave, periodo.anio, periodo.mes)
            if datos is None:
                # Sin captura, manda la sugerencia del patrón del centro: no es
                # un número de nadie, pero sí es el del calendario real.
                dias_habiles = sugeridos
                dias_trabajados = self.derivar(
                    dias_habiles, periodo, corte, con_venta.get(centro.id)
                )
                derivado = True
            else:
                dias_habiles = datos.dias_habiles
                dias_trabajados = datos.dias_trabajados
                derivado = datos.derivado
            salida.append(
                CalendarioAgroSalida(
                    centro=centro.clave,
                    nombre=centro.nombre,
                    dias_habiles=dias_habiles,
                    dias_trabajados=dias_trabajados,
                    ideal=ideal(dias_trabajados, dias_habiles),
                    fecha_corte=corte,
                    derivado=derivado,
                    dias_habiles_sugeridos=sugeridos,
                )
            )
        return salida

    # ── Parametrización ───────────────────────────────────────────────────────

    def actualizar(
        self,
        codigo_centro: str,
        codigo_periodo: str,
        dias_habiles: Decimal,
        dias_trabajados: Decimal | None,
        *,
        usuario_id: int | None = None,
        hasta: date | None = None,
    ) -> CalendarioAgroSalida:
        """Fija los días de un centro.

        `dias_trabajados = None` devuelve el centro al cálculo derivado. El
        calendario **no** se bloquea con el cierre de período: cerrar congela el
        presupuesto (§7), y corregir a posteriori los días hábiles de un mes ya
        cerrado es justamente lo que permite recalcular un ideal mal puesto sin
        tocar un solo peso de presupuesto.

        El centro tiene que existir en el catálogo, y ahí no hay forma de
        evitarlo: el calendario se cuelga de una fila concreta de
        `agro_dimensiones` y el catálogo lo puebla la ingesta. Parametrizar el
        calendario de un centro que nunca facturó no tiene sentido —no tendría
        venta que medir— y el mensaje lo dice en lugar de crear una fila
        fantasma.
        """
        clave = normalizar_clave(TipoDimension.CENTRO_OPERACION, codigo_centro)
        centro = self._sesion.execute(
            select(AgroDimension).where(
                AgroDimension.tipo == TipoDimension.CENTRO_OPERACION.value,
                AgroDimension.clave == clave,
            )
        ).scalar_one_or_none()
        if centro is None:
            raise ErrorNoEncontrado(
                f"No existe el centro de operación {codigo_centro!r} en el catálogo "
                "agropecuario. Los centros los da de alta la ingesta con la primera venta "
                "que traen; ejecute la carga del rango antes de parametrizar su calendario."
            )

        periodo = obtener_o_crear_periodo(self._sesion, codigo_periodo)
        corte = fecha_corte_efectiva(periodo, hasta)

        fila = self._sesion.execute(
            select(AgroCalendario).where(
                AgroCalendario.periodo_id == periodo.id,
                AgroCalendario.centro_id == centro.id,
            )
        ).scalar_one_or_none()

        if fila is None:
            fila = AgroCalendario(periodo_id=periodo.id, centro_id=centro.id)
            self._sesion.add(fila)

        fila.dias_habiles = dias_habiles
        fila.dias_trabajados = dias_trabajados
        fila.fecha_corte = corte if dias_trabajados is not None else None
        fila.actualizado_por_id = usuario_id
        self._sesion.flush()

        efectivos = (
            dias_trabajados
            if dias_trabajados is not None
            else self.derivar(
                dias_habiles, periodo, corte, self.dias_con_venta(periodo, corte).get(centro.id)
            )
        )
        return CalendarioAgroSalida(
            centro=centro.clave,
            nombre=centro.nombre,
            dias_habiles=dias_habiles,
            dias_trabajados=efectivos,
            ideal=ideal(efectivos, dias_habiles),
            fecha_corte=corte,
            derivado=dias_trabajados is None,
            dias_habiles_sugeridos=dias_habiles_sugeridos(centro.clave, periodo.anio, periodo.mes),
        )

    # ── Interno ───────────────────────────────────────────────────────────────

    def _centros(self) -> dict[int, AgroDimension]:
        return {
            centro.id: centro
            for centro in self._sesion.execute(
                select(AgroDimension).where(
                    AgroDimension.tipo == TipoDimension.CENTRO_OPERACION.value
                )
            ).scalars()
        }
