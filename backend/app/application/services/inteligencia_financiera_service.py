"""Inteligencia gerencial financiera — instancia Grupo Santacruz.

Responde las cuatro preguntas de siempre sobre el libro mayor, no sobre la
venta comercial:

1. **¿Cómo está el grupo?** Suma del estado de resultados en vivo de las
   compañías (`financiero_siesa`), comparada con el mes anterior y con el
   promedio de los tres meses anteriores. Sin presupuesto financiero, la
   referencia es el propio pasado.
2. **¿Qué compañía va mal?** Semáforo por compañía: utilidad negativa es rojo;
   margen por debajo de `MARGEN_MINIMO` o utilidad cayendo más de
   `CAIDA_UTILIDAD` frente al mes anterior es amarillo. Gastos creciendo más
   que los ingresos se marca aparte, porque es la señal que antecede al rojo.
3. **¿Qué puede pasar?** Cierre del año: meses reales más los restantes al
   promedio de los tres últimos meses completos. El mes en curso cuenta como
   estimado, no como real: su cifra está incompleta al corte.
4. **¿Qué decidimos?** Alertas de cartera vencida, cuentas por pagar, liquidez,
   endeudamiento y gastos, convertidas en decisiones con su pantalla destino.

Toda fuente externa es tolerante a fallo: una compañía o la cartera que no
responde queda anotada en `notas`/`error` y el resto se publica igual. Lo que
no se pudo leer va en `None`, nunca en cero.
"""

from __future__ import annotations

import calendar
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy.orm import Session

from app.core.logging import obtener_logger
from app.domain.financiero import ClaseCuenta
from app.domain.indicadores import redondear_no_nulo, redondear_porcentaje
from app.schemas.inteligencia_financiera import (
    AlertaFinanciera,
    ComparacionResultado,
    DecisionFinanciera,
    DiagnosticoFinanciero,
    ProyeccionAnual,
    PuntoProyeccionAnual,
    PuntoResultadoMensual,
    RespuestaInteligenciaFinanciera,
    ResultadoCompania,
    ResultadoGrupo,
    SaludCartera,
    SaludCuentasPorPagar,
    SaludFinanciera,
    TerceroSaldo,
)
from app.schemas.inteligencia_gerencial import EstadoGeneral, Severidad

logger = obtener_logger(__name__)

CERO = Decimal(0)
CENTAVO = Decimal("0.01")

#: Compañías con estado de resultados en vivo (ver `api.v1.financiero.CIAS_EN_VIVO`).
COMPANIAS: dict[int, str] = {
    3: "Agropecuaria Santacruz",
    4: "Carnes Santacruz",
    6: "Cristian Serrano",
    7: "Serueda",
    8: "Inversiones Serrano Millán",
}

#: Umbrales de lectura. Son reglas de negocio explícitas, no magia: cualquiera
#: de ellos se puede discutir con gerencia y cambiar aquí.
MARGEN_MINIMO = Decimal("0.03")
CAIDA_UTILIDAD = Decimal("-0.20")
EXCESO_GASTOS_PUNTOS = Decimal("0.05")
CARTERA_VENCIDA_ALTA = Decimal("0.30")
CARTERA_VENCIDA_MEDIA = Decimal("0.15")
CARTERA_MAS_90_ALTA = Decimal("0.10")
CXP_VENCIDA_ALTA = Decimal("0.40")
CXP_CONCENTRACION_MEDIA = Decimal("0.50")
LIQUIDEZ_MINIMA = Decimal("1.0")
ENDEUDAMIENTO_MAXIMO = Decimal("0.70")
TOP_TERCEROS = 5
MESES_PROMEDIO = 3
#: Egresos de un mes por encima de este múltiplo de la mediana anual se anotan.
FACTOR_ATIPICO = Decimal("2.5")

SerieClases = list[dict[ClaseCuenta, Decimal]]
LectorSerie = Callable[[int, int], SerieClases]
Filas = tuple[dict[str, str | None], ...]
LectorSaldos = Callable[[date], Filas]
LectorIndicadores = Callable[[int], tuple[Decimal | None, Decimal | None] | None]


@dataclass(frozen=True, slots=True)
class _Resultado:
    ingresos: Decimal = CERO
    costos: Decimal = CERO
    gastos: Decimal = CERO

    @property
    def utilidad(self) -> Decimal:
        return self.ingresos - self.costos - self.gastos

    @property
    def margen(self) -> Decimal | None:
        return _dividir(self.utilidad, self.ingresos)

    @property
    def vacio(self) -> bool:
        return self.ingresos == 0 and self.costos == 0 and self.gastos == 0

    def __add__(self, otro: _Resultado) -> _Resultado:
        return _Resultado(
            self.ingresos + otro.ingresos, self.costos + otro.costos, self.gastos + otro.gastos
        )


def _dividir(numerador: Decimal, denominador: Decimal) -> Decimal | None:
    if denominador == 0:
        return None
    return numerador / denominador


def _variacion(actual: Decimal, anterior: Decimal) -> Decimal | None:
    """Variación relativa con el denominador en valor absoluto: una utilidad que
    pasa de −10 a +5 debe leerse como mejora (+150 %), no como caída."""
    if anterior == 0:
        return None
    return (actual - anterior) / abs(anterior)


def _pct(valor: Decimal | None) -> Decimal | None:
    return redondear_porcentaje(valor) if valor is not None else None


def _dinero(valor: Decimal) -> Decimal:
    return redondear_no_nulo(valor, 2)


def _resultado_de(saldos: dict[ClaseCuenta, Decimal]) -> _Resultado:
    return _Resultado(
        ingresos=saldos.get(ClaseCuenta.INGRESO, CERO),
        costos=saldos.get(ClaseCuenta.COSTO_VENTA, CERO)
        + saldos.get(ClaseCuenta.COSTO_PRODUCCION, CERO),
        gastos=saldos.get(ClaseCuenta.GASTO, CERO),
    )


def _periodo(anio: int, mes: int) -> str:
    return f"{anio}{mes:02d}"


def _periodo_anterior(anio: int, mes: int) -> tuple[int, int]:
    return (anio - 1, 12) if mes == 1 else (anio, mes - 1)


def _a_decimal(crudo: str | None) -> Decimal:
    if crudo is None or not crudo.strip():
        return CERO
    try:
        return Decimal(crudo.strip().replace(",", "."))
    except InvalidOperation:
        return CERO


def _columna(fila: dict[str, str | None], *candidatas: str) -> str | None:
    for nombre in candidatas:
        if nombre in fila and fila[nombre] not in (None, ""):
            return fila[nombre]
    return None


@dataclass(slots=True)
class _Compania:
    cia: int
    nombre: str
    #: Un `_Resultado` por mes de `anio`, posición 0 = enero.
    meses: list[_Resultado] = field(default_factory=list)
    #: Diciembre del año anterior, solo cuando el período es enero.
    diciembre_anterior: _Resultado | None = None
    error: str | None = None

    def mes(self, indice: int) -> _Resultado:
        if indice < 0:
            return self.diciembre_anterior or _Resultado()
        return self.meses[indice] if indice < len(self.meses) else _Resultado()


class InteligenciaFinancieraService:
    def __init__(
        self,
        sesion: Session | None = None,
        *,
        hoy: date | None = None,
        lector_serie: LectorSerie | None = None,
        lector_cxc: LectorSaldos | None = None,
        lector_cxp: LectorSaldos | None = None,
        lector_indicadores: LectorIndicadores | None = None,
        companias: dict[int, str] | None = None,
    ) -> None:
        self._sesion = sesion
        self._hoy = hoy or date.today()
        self._lector_serie = lector_serie or _serie_en_vivo
        self._lector_cxc = lector_cxc or _cxc_en_vivo
        self._lector_cxp = lector_cxp or _cxp_en_vivo
        self._lector_indicadores = lector_indicadores or self._indicadores_locales
        self._companias = companias or COMPANIAS

    # ── Entrada ───────────────────────────────────────────────────────────────

    def generar(self, periodo: str) -> RespuestaInteligenciaFinanciera:
        anio, mes = int(periodo[:4]), int(periodo[4:6])
        mes_en_curso = (anio, mes) == (self._hoy.year, self._hoy.month)
        ultimo_dia = date(anio, mes, calendar.monthrange(anio, mes)[1])
        fecha_corte = self._hoy if mes_en_curso else min(ultimo_dia, self._hoy)
        notas: list[str] = []
        if mes_en_curso:
            notas.append(
                f"{_nombre_mes(mes)} está en curso: sus cifras llegan hasta el "
                f"{fecha_corte.day} y se comparan con meses completos."
            )

        companias = self._leer_companias(anio, mes, notas)
        self._anotar_meses_atipicos(companias, mes, mes_en_curso, notas)
        indice = mes - 1
        grupo_mes = sum((c.mes(indice) for c in companias), _Resultado())
        grupo_anterior = sum((c.mes(indice - 1) for c in companias), _Resultado())
        serie_grupo = [sum((c.mes(i) for c in companias), _Resultado()) for i in range(12)]

        resultado_grupo = self._grupo(
            anio, mes, mes_en_curso, grupo_mes, grupo_anterior, serie_grupo
        )
        salidas_companias = self._companias_salida(anio, mes, mes_en_curso, companias, grupo_mes)
        proyeccion = self._proyeccion(anio, mes, mes_en_curso, serie_grupo)
        salud = self._salud(anio, mes, fecha_corte, notas)
        alertas = self._alertas(resultado_grupo, salidas_companias, salud, mes_en_curso)
        diagnostico = self._diagnostico(resultado_grupo, salidas_companias, alertas, mes_en_curso)
        decisiones = self._decisiones(alertas, salidas_companias, periodo)

        return RespuestaInteligenciaFinanciera(
            periodo=periodo,
            fecha_corte=fecha_corte,
            mes_en_curso=mes_en_curso,
            diagnostico=diagnostico,
            grupo=resultado_grupo,
            companias=salidas_companias,
            proyeccion=proyeccion,
            salud=salud,
            alertas=alertas,
            decisiones=decisiones,
            notas=notas,
        )

    # ── Lectura ───────────────────────────────────────────────────────────────

    def _leer_companias(self, anio: int, mes: int, notas: list[str]) -> list[_Compania]:
        """Lee las compañías **en paralelo**: cada una es una descarga distinta
        de SIESA (la de Carnes, ~226.000 filas), y en serie la primera carga del
        año pasaba de los cuatro minutos en el servidor. La caché de la fuente
        se bloquea por `(cia, año)`, así que los hilos no se pisan."""

        def leer(cia: int, nombre: str) -> _Compania:
            compania = _Compania(cia=cia, nombre=nombre)
            try:
                compania.meses = [_resultado_de(s) for s in self._lector_serie(cia, anio)]
                if mes == 1:
                    anterior = self._lector_serie(cia, anio - 1)
                    compania.diciembre_anterior = (
                        _resultado_de(anterior[11]) if len(anterior) == 12 else None
                    )
            except Exception as exc:
                logger.warning("ig_financiera_cia_fallida", cia=cia, error=str(exc))
                compania.error = f"No se pudo leer el estado de resultados en vivo: {exc}"
            return compania

        with ThreadPoolExecutor(max_workers=max(1, len(self._companias))) as hilos:
            companias = list(hilos.map(lambda par: leer(*par), self._companias.items()))
        for compania in companias:
            if compania.error:
                notas.append(
                    f"{compania.nombre} (cía {compania.cia}) no respondió; no suma en el grupo."
                )
        return companias

    @staticmethod
    def _anotar_meses_atipicos(
        companias: list[_Compania], mes: int, mes_en_curso: bool, notas: list[str]
    ) -> None:
        """Avisa de los meses cuyos egresos (costos + gastos) se salen del patrón.

        El libro mayor trae meses con asientos de cierre o reclasificaciones que
        multiplican los egresos de una compañía; no se corrigen (son lo que dice
        la contabilidad), pero el lector debe saber que el acumulado y la
        proyección los incluyen. Se compara contra la mediana de los meses con
        movimiento de esa misma compañía.
        """
        ultimo = mes - 1 if mes_en_curso else mes
        for c in companias:
            if c.error:
                continue
            egresos = [(i, c.mes(i).costos + c.mes(i).gastos) for i in range(ultimo)]
            con_movimiento = sorted(e for _, e in egresos if e > 0)
            if len(con_movimiento) < 3:
                continue
            mediana = con_movimiento[len(con_movimiento) // 2]
            atipicos = [
                _nombre_mes(i + 1)
                for i, e in egresos
                if e > mediana * FACTOR_ATIPICO or (e <= 0 and c.mes(i).ingresos > 0)
            ]
            if atipicos:
                notas.append(
                    f"{c.nombre}: {', '.join(atipicos)} con egresos fuera del patrón del año "
                    f"(cierres o reclasificaciones contables); el acumulado y la proyección "
                    f"los incluyen tal como están en SIESA."
                )

    def _indicadores_locales(self, periodo: int) -> tuple[Decimal | None, Decimal | None] | None:
        if self._sesion is None:
            return None
        from app.application.services.financiero_reportes_service import (
            FiltrosFinanciero,
            FinancieroReportesService,
        )

        indicadores = FinancieroReportesService(self._sesion).indicadores(
            FiltrosFinanciero(periodo=periodo)
        )
        if indicadores.liquidez_corriente is None and indicadores.endeudamiento is None:
            return None
        return indicadores.liquidez_corriente, indicadores.endeudamiento

    def _ultimo_periodo_local(self, periodo: int) -> int | None:
        """El último período del libro mayor local igual o anterior al pedido:
        `cargar_libro_mayor` suele ir uno o dos meses atrás del cierre."""
        if self._sesion is None:
            return None
        from sqlalchemy import func, select

        from app.infrastructure.models.financiero import MovimientoContable

        return self._sesion.scalar(
            select(func.max(MovimientoContable.periodo)).where(
                MovimientoContable.periodo <= periodo
            )
        )

    # ── Bloques ───────────────────────────────────────────────────────────────

    @staticmethod
    def _punto(periodo: str, r: _Resultado, parcial: bool) -> PuntoResultadoMensual:
        return PuntoResultadoMensual(
            periodo=periodo,
            ingresos=_dinero(r.ingresos),
            costos=_dinero(r.costos),
            gastos=_dinero(r.gastos),
            utilidad=_dinero(r.utilidad),
            margen_neto=_pct(r.margen),
            parcial=parcial,
        )

    @staticmethod
    def _comparacion(
        actual: _Resultado, base: _Resultado, periodo: str | None
    ) -> ComparacionResultado | None:
        if base.vacio:
            return None
        margen_actual, margen_base = actual.margen, base.margen
        return ComparacionResultado(
            periodo=periodo,
            ingresos=_dinero(base.ingresos),
            utilidad=_dinero(base.utilidad),
            margen_neto=_pct(margen_base),
            variacion_ingresos=_pct(_variacion(actual.ingresos, base.ingresos)),
            variacion_gastos=_pct(_variacion(actual.gastos, base.gastos)),
            variacion_utilidad=_pct(_variacion(actual.utilidad, base.utilidad)),
            variacion_margen_puntos=(
                _pct(margen_actual - margen_base)
                if margen_actual is not None and margen_base is not None
                else None
            ),
        )

    def _serie(
        self, anio: int, mes: int, mes_en_curso: bool, meses: list[_Resultado]
    ) -> list[PuntoResultadoMensual]:
        return [
            self._punto(_periodo(anio, i + 1), meses[i], mes_en_curso and i == mes - 1)
            for i in range(mes)
        ]

    def _promedio_tres_meses(self, mes: int, serie: list[_Resultado]) -> _Resultado | None:
        previos = [serie[i] for i in range(max(0, mes - 1 - MESES_PROMEDIO), mes - 1)]
        previos = [r for r in previos if not r.vacio]
        if not previos:
            return None
        n = Decimal(len(previos))
        total = sum(previos, _Resultado())
        return _Resultado(total.ingresos / n, total.costos / n, total.gastos / n)

    def _grupo(
        self,
        anio: int,
        mes: int,
        mes_en_curso: bool,
        actual: _Resultado,
        anterior: _Resultado,
        serie: list[_Resultado],
    ) -> ResultadoGrupo:
        a_anio, a_mes = _periodo_anterior(anio, mes)
        promedio = self._promedio_tres_meses(mes, serie)
        return ResultadoGrupo(
            ingresos=_dinero(actual.ingresos),
            costos=_dinero(actual.costos),
            gastos=_dinero(actual.gastos),
            utilidad=_dinero(actual.utilidad),
            margen_neto=_pct(actual.margen),
            mes_anterior=self._comparacion(actual, anterior, _periodo(a_anio, a_mes)),
            promedio_tres_meses=(
                self._comparacion(actual, promedio, None) if promedio is not None else None
            ),
            serie=self._serie(anio, mes, mes_en_curso, serie),
        )

    def _companias_salida(
        self,
        anio: int,
        mes: int,
        mes_en_curso: bool,
        companias: list[_Compania],
        grupo: _Resultado,
    ) -> list[ResultadoCompania]:
        a_anio, a_mes = _periodo_anterior(anio, mes)
        salidas: list[ResultadoCompania] = []
        for c in companias:
            actual = c.mes(mes - 1)
            anterior = c.mes(mes - 2)
            comparacion = self._comparacion(actual, anterior, _periodo(a_anio, a_mes))
            gastos_desbordados = bool(
                comparacion
                and comparacion.variacion_gastos is not None
                and comparacion.variacion_ingresos is not None
                and comparacion.variacion_gastos > 0
                and comparacion.variacion_gastos - comparacion.variacion_ingresos
                > EXCESO_GASTOS_PUNTOS
            )
            salidas.append(
                ResultadoCompania(
                    cia=c.cia,
                    nombre=c.nombre,
                    semaforo=_semaforo(actual, comparacion, c.error),
                    ingresos=_dinero(actual.ingresos),
                    costos=_dinero(actual.costos),
                    gastos=_dinero(actual.gastos),
                    utilidad=_dinero(actual.utilidad),
                    margen_neto=_pct(actual.margen),
                    participacion_ingresos=_pct(_dividir(actual.ingresos, grupo.ingresos)),
                    participacion_utilidad=(
                        _pct(_dividir(actual.utilidad, grupo.utilidad))
                        if grupo.utilidad > 0
                        else None
                    ),
                    mes_anterior=comparacion,
                    gastos_desbordados=gastos_desbordados,
                    serie=self._serie(anio, mes, mes_en_curso, [c.mes(i) for i in range(12)]),
                    error=c.error,
                )
            )
        # Las que fallaron al final; el resto de mayor a menor utilidad.
        salidas.sort(key=lambda s: (s.error is not None, -Decimal(s.utilidad)))
        return salidas

    def _proyeccion(
        self, anio: int, mes: int, mes_en_curso: bool, serie: list[_Resultado]
    ) -> ProyeccionAnual:
        meses_reales = mes - 1 if mes_en_curso else mes
        reales = serie[:meses_reales]
        acumulado = sum(reales, _Resultado())
        base = [r for r in reales[-MESES_PROMEDIO:] if not r.vacio]
        promedio: _Resultado | None = None
        if base:
            n = Decimal(len(base))
            total = sum(base, _Resultado())
            promedio = _Resultado(total.ingresos / n, total.costos / n, total.gastos / n)
        puntos: list[PuntoProyeccionAnual] = []
        cierre = acumulado
        for i in range(12):
            periodo = _periodo(anio, i + 1)
            if i < meses_reales:
                puntos.append(
                    PuntoProyeccionAnual(
                        periodo=periodo,
                        ingresos=_dinero(serie[i].ingresos),
                        utilidad=_dinero(serie[i].utilidad),
                    )
                )
            elif promedio is not None:
                cierre = cierre + promedio
                puntos.append(
                    PuntoProyeccionAnual(
                        periodo=periodo,
                        ingresos_estimado=_dinero(promedio.ingresos),
                        utilidad_estimado=_dinero(promedio.utilidad),
                    )
                )
            else:
                puntos.append(PuntoProyeccionAnual(periodo=periodo))
        metodo = (
            f"Meses reales hasta {_nombre_mes(meses_reales)} más los restantes al promedio de "
            f"los {len(base)} últimos meses completos."
            if promedio is not None
            else "Sin meses completos con movimiento: no hay base para estimar el cierre."
        )
        if mes_en_curso:
            metodo += f" {_nombre_mes(mes)} cuenta como estimado porque está en curso."
        return ProyeccionAnual(
            anio=anio,
            meses_reales=meses_reales,
            acumulado_ingresos=_dinero(acumulado.ingresos),
            acumulado_utilidad=_dinero(acumulado.utilidad),
            promedio_mensual_ingresos=_dinero(promedio.ingresos) if promedio else None,
            promedio_mensual_utilidad=_dinero(promedio.utilidad) if promedio else None,
            cierre_ingresos=_dinero(cierre.ingresos) if promedio else None,
            cierre_utilidad=_dinero(cierre.utilidad) if promedio else None,
            margen_cierre=_pct(cierre.margen) if promedio else None,
            metodo=metodo,
            meses=puntos,
        )

    def _salud(self, anio: int, mes: int, fecha_corte: date, notas: list[str]) -> SaludFinanciera:
        salud = SaludFinanciera()
        try:
            pedido = int(_periodo(anio, mes))
            # El libro mayor local suele ir uno o dos meses atrás del cierre: se
            # usa el último período cargado que no sea posterior al pedido.
            ultimo = self._ultimo_periodo_local(pedido)
            periodo_local = ultimo if ultimo is not None else pedido
            indicadores = self._lector_indicadores(periodo_local)
            if indicadores is not None:
                salud.periodo_indicadores = str(periodo_local)
                liquidez, endeudamiento = indicadores
                salud.liquidez_corriente = redondear_no_nulo(liquidez, 2) if liquidez else None
                salud.endeudamiento = _pct(endeudamiento)
                if (liquidez is not None and liquidez < 0) or (
                    endeudamiento is not None and endeudamiento < 0
                ):
                    notas.append(
                        f"Liquidez o endeudamiento del libro mayor local ({periodo_local}) con "
                        "signo negativo: la clasificación corriente/no corriente está pendiente "
                        "de validar con contabilidad; se publican sin generar alertas."
                    )
        except Exception as exc:
            logger.warning("ig_financiera_indicadores_fallidos", error=str(exc))
            notas.append(
                "Liquidez y endeudamiento no disponibles: el libro mayor local no respondió."
            )

        try:
            salud.cartera = _cartera(self._lector_cxc(fecha_corte), fecha_corte)
        except Exception as exc:
            logger.warning("ig_financiera_cxc_fallida", error=str(exc))
            salud.cartera_error = f"SIESA no entregó la cartera: {exc}"
        try:
            salud.cuentas_por_pagar = _cuentas_por_pagar(self._lector_cxp(fecha_corte), fecha_corte)
        except Exception as exc:
            logger.warning("ig_financiera_cxp_fallida", error=str(exc))
            salud.cuentas_por_pagar_error = f"SIESA no entregó las cuentas por pagar: {exc}"
        return salud

    # ── Lectura gerencial ─────────────────────────────────────────────────────

    def _alertas(
        self,
        grupo: ResultadoGrupo,
        companias: list[ResultadoCompania],
        salud: SaludFinanciera,
        mes_en_curso: bool,
    ) -> list[AlertaFinanciera]:
        alertas: list[AlertaFinanciera] = []
        for c in companias:
            if c.error:
                alertas.append(
                    AlertaFinanciera(
                        tipo="fuente",
                        severidad=Severidad.BAJA,
                        clave=str(c.cia),
                        nombre=c.nombre,
                        titulo="Sin datos",
                        detalle=c.error,
                    )
                )
                continue
            utilidad = Decimal(c.utilidad)
            if Decimal(c.ingresos) == 0 and utilidad == 0:
                continue
            if utilidad < 0:
                alertas.append(
                    AlertaFinanciera(
                        tipo="utilidad_negativa",
                        severidad=Severidad.ALTA,
                        clave=str(c.cia),
                        nombre=c.nombre,
                        titulo="Pérdida en el mes",
                        detalle=(
                            f"Utilidad neta de {_pesos(utilidad)} con ingresos de "
                            f"{_pesos(Decimal(c.ingresos))}"
                            + (" (mes en curso)." if mes_en_curso else ".")
                        ),
                        impacto=abs(utilidad),
                    )
                )
            if c.gastos_desbordados and c.mes_anterior:
                alertas.append(
                    AlertaFinanciera(
                        tipo="gastos_desbordados",
                        severidad=Severidad.MEDIA,
                        clave=str(c.cia),
                        nombre=c.nombre,
                        titulo="Gastos crecen más que ingresos",
                        detalle=(
                            f"Gastos {_signo(c.mes_anterior.variacion_gastos)} frente a ingresos "
                            f"{_signo(c.mes_anterior.variacion_ingresos)} respecto al mes anterior."
                        ),
                        impacto=Decimal(c.gastos),
                    )
                )
            if (
                utilidad >= 0
                and c.mes_anterior
                and c.mes_anterior.variacion_utilidad is not None
                and c.mes_anterior.variacion_utilidad <= CAIDA_UTILIDAD
                and not mes_en_curso
            ):
                alertas.append(
                    AlertaFinanciera(
                        tipo="caida_utilidad",
                        severidad=Severidad.MEDIA,
                        clave=str(c.cia),
                        nombre=c.nombre,
                        titulo="Utilidad cae frente al mes anterior",
                        detalle=(
                            f"Utilidad {_signo(c.mes_anterior.variacion_utilidad)}: de "
                            f"{_pesos(Decimal(c.mes_anterior.utilidad))} a {_pesos(utilidad)}."
                        ),
                        impacto=Decimal(c.mes_anterior.utilidad) - utilidad,
                    )
                )

        cartera = salud.cartera
        if cartera is not None and cartera.porcentaje_vencido is not None:
            pct = Decimal(cartera.porcentaje_vencido)
            vencido = Decimal(cartera.vencido)
            total_cartera = Decimal(cartera.total)
            mas_90 = Decimal(cartera.vencido_mas_90 or 0)
            if pct >= CARTERA_VENCIDA_MEDIA:
                alertas.append(
                    AlertaFinanciera(
                        tipo="cartera_vencida",
                        severidad=Severidad.ALTA
                        if pct >= CARTERA_VENCIDA_ALTA
                        else Severidad.MEDIA,
                        clave="cartera",
                        nombre="Cartera de clientes",
                        titulo="Cartera vencida alta",
                        detalle=(
                            f"{_porcentaje(pct)} de la cartera está vencida: {_pesos(vencido)} "
                            f"de {_pesos(total_cartera)} al {cartera.fecha_corte.isoformat()}."
                        ),
                        impacto=vencido,
                    )
                )
            if (
                cartera.porcentaje_mas_90 is not None
                and Decimal(cartera.porcentaje_mas_90) >= CARTERA_MAS_90_ALTA
            ):
                pct_90 = _porcentaje(Decimal(cartera.porcentaje_mas_90))
                alertas.append(
                    AlertaFinanciera(
                        tipo="cartera_mas_90",
                        severidad=Severidad.ALTA,
                        clave="cartera_90",
                        nombre="Cartera de clientes",
                        titulo="Cartera con más de 90 días",
                        detalle=(
                            f"{pct_90} de la cartera lleva más de 90 días vencida "
                            f"({_pesos(mas_90)}); riesgo de deterioro."
                        ),
                        impacto=mas_90,
                    )
                )
        cxp = salud.cuentas_por_pagar
        if cxp is not None:
            if (
                cxp.porcentaje_vencido is not None
                and Decimal(cxp.porcentaje_vencido) >= CXP_VENCIDA_ALTA
            ):
                pct_cxp = _porcentaje(Decimal(cxp.porcentaje_vencido))
                alertas.append(
                    AlertaFinanciera(
                        tipo="cxp_vencida",
                        severidad=Severidad.MEDIA,
                        clave="cxp",
                        nombre="Proveedores",
                        titulo="Cuentas por pagar vencidas",
                        detalle=(
                            f"{pct_cxp} del saldo con proveedores está vencido "
                            f"({_pesos(Decimal(cxp.vencido))} de {_pesos(Decimal(cxp.total))})."
                        ),
                        impacto=Decimal(cxp.vencido),
                    )
                )
            if (
                cxp.concentracion_top5 is not None
                and Decimal(cxp.concentracion_top5) >= CXP_CONCENTRACION_MEDIA
            ):
                alertas.append(
                    AlertaFinanciera(
                        tipo="cxp_concentrada",
                        severidad=Severidad.BAJA,
                        clave="cxp_top5",
                        nombre="Proveedores",
                        titulo="Deuda concentrada en pocos proveedores",
                        detalle=(
                            f"Los {TOP_TERCEROS} mayores saldos son el "
                            f"{_porcentaje(Decimal(cxp.concentracion_top5))} de las cuentas "
                            "por pagar."
                        ),
                    )
                )
        # Un cociente negativo no es un indicador: es una clasificación de
        # cuentas pendiente de validar. Se publica, pero no alerta.
        if (
            salud.liquidez_corriente is not None
            and CERO < Decimal(salud.liquidez_corriente) < LIQUIDEZ_MINIMA
        ):
            alertas.append(
                AlertaFinanciera(
                    tipo="liquidez",
                    severidad=Severidad.ALTA,
                    clave="liquidez",
                    nombre="Grupo Santacruz",
                    titulo="Liquidez corriente por debajo de 1",
                    detalle=(
                        f"Activo corriente / pasivo corriente = {salud.liquidez_corriente} "
                        f"(libro mayor {salud.periodo_indicadores})."
                    ),
                )
            )
        if salud.endeudamiento is not None and Decimal(salud.endeudamiento) > ENDEUDAMIENTO_MAXIMO:
            alertas.append(
                AlertaFinanciera(
                    tipo="endeudamiento",
                    severidad=Severidad.MEDIA,
                    clave="endeudamiento",
                    nombre="Grupo Santacruz",
                    titulo="Endeudamiento alto",
                    detalle=(
                        f"Pasivo / activo = {_porcentaje(Decimal(salud.endeudamiento))} "
                        f"(libro mayor {salud.periodo_indicadores})."
                    ),
                )
            )
        orden = {Severidad.ALTA: 0, Severidad.MEDIA: 1, Severidad.BAJA: 2}
        alertas.sort(key=lambda a: (orden[a.severidad], -(a.impacto or CERO)))
        return alertas

    def _diagnostico(
        self,
        grupo: ResultadoGrupo,
        companias: list[ResultadoCompania],
        alertas: list[AlertaFinanciera],
        mes_en_curso: bool,
    ) -> DiagnosticoFinanciero:
        con_datos = [c for c in companias if c.error is None and Decimal(c.ingresos) != 0]
        if not con_datos:
            return DiagnosticoFinanciero(
                estado=EstadoGeneral.SIN_DATOS,
                titular="Ninguna compañía tiene movimientos en este período.",
                motivos=[
                    "Revise que el período exista en SIESA y que la API de consulta responda."
                ],
            )
        utilidad = Decimal(grupo.utilidad)
        motivos: list[str] = []
        rojas = [c for c in con_datos if c.semaforo == "ROJO"]
        amarillas = [c for c in con_datos if c.semaforo == "AMARILLO"]
        altas = [
            a for a in alertas if a.severidad == Severidad.ALTA and a.tipo != "utilidad_negativa"
        ]

        margen = f"{_porcentaje(Decimal(grupo.margen_neto))}" if grupo.margen_neto else "sin margen"
        if utilidad < 0:
            estado = EstadoGeneral.CRITICO
            motivos.append(
                f"El grupo pierde {_pesos(abs(utilidad))} en el mes ({margen} de margen neto)."
            )
        elif rojas or altas:
            estado = EstadoGeneral.ATENCION
            motivos.append(f"El grupo gana {_pesos(utilidad)} ({margen} de margen neto).")
        else:
            estado = EstadoGeneral.BIEN
            motivos.append(f"El grupo gana {_pesos(utilidad)} con {margen} de margen neto.")
        if rojas:
            motivos.append("Con pérdida: " + ", ".join(c.nombre for c in rojas) + ".")
        if amarillas:
            motivos.append("En amarillo: " + ", ".join(c.nombre for c in amarillas) + ".")
        if grupo.mes_anterior and grupo.mes_anterior.variacion_utilidad is not None:
            motivos.append(
                _describir_utilidad(utilidad, Decimal(grupo.mes_anterior.utilidad))
                + (" (mes en curso, cifra parcial)." if mes_en_curso else ".")
            )
        for alerta in altas[:2]:
            motivos.append(alerta.detalle)
        titulares = {
            EstadoGeneral.CRITICO: "El grupo cierra el mes en pérdida.",
            EstadoGeneral.ATENCION: (
                "El grupo gana, pero hay compañías o saldos que exigen atención."
            ),
            EstadoGeneral.BIEN: "Todas las compañías ganan y la cartera está bajo control.",
        }
        return DiagnosticoFinanciero(estado=estado, titular=titulares[estado], motivos=motivos)

    def _decisiones(
        self, alertas: list[AlertaFinanciera], companias: list[ResultadoCompania], periodo: str
    ) -> list[DecisionFinanciera]:
        decisiones: list[DecisionFinanciera] = []
        vistos: set[str] = set()
        for a in alertas:
            if a.tipo in ("utilidad_negativa", "caida_utilidad", "gastos_desbordados"):
                if f"cia-{a.clave}" in vistos:
                    continue
                vistos.add(f"cia-{a.clave}")
                decisiones.append(
                    DecisionFinanciera(
                        prioridad=a.severidad,
                        titulo=f"Revisar gastos y costos de {a.nombre}",
                        detalle=a.detalle
                        + " Abra el detalle de cuentas de la compañía para ver qué subgrupos "
                        "crecieron.",
                        ambito="companias",
                        ruta=f"/resumen-financiero?periodo={periodo}&empresa={a.clave}",
                    )
                )
            elif a.tipo in ("cartera_vencida", "cartera_mas_90") and "cartera" not in vistos:
                vistos.add("cartera")
                decisiones.append(
                    DecisionFinanciera(
                        prioridad=a.severidad,
                        titulo="Gestionar el cobro de la cartera vencida",
                        detalle=a.detalle
                        + " Empiece por los clientes con mayor saldo vencido del bloque de "
                        "cartera.",
                        ambito="cartera",
                        ruta="/cxc-clientes",
                    )
                )
            elif a.tipo in ("cxp_vencida", "cxp_concentrada") and "cxp" not in vistos:
                vistos.add("cxp")
                decisiones.append(
                    DecisionFinanciera(
                        prioridad=a.severidad,
                        titulo="Programar los pagos a proveedores",
                        detalle=a.detalle
                        + " Priorice los proveedores con saldo vencido para proteger el "
                        "abastecimiento.",
                        ambito="proveedores",
                        ruta="/cxp-proveedores",
                    )
                )
            elif a.tipo in ("liquidez", "endeudamiento") and a.tipo not in vistos:
                vistos.add(a.tipo)
                decisiones.append(
                    DecisionFinanciera(
                        prioridad=a.severidad,
                        titulo="Revisar la estructura del balance"
                        if a.tipo == "endeudamiento"
                        else "Asegurar la liquidez de corto plazo",
                        detalle=a.detalle,
                        ambito="balance",
                        ruta=f"/resumen-financiero?periodo={periodo}",
                    )
                )
        if not decisiones:
            mejor = next((c for c in companias if c.error is None), None)
            decisiones.append(
                DecisionFinanciera(
                    prioridad=Severidad.BAJA,
                    titulo="Mantener el rumbo",
                    detalle=(
                        "Ninguna señal exige intervención. "
                        + (f"{mejor.nombre} es la que más utilidad aporta; " if mejor else "")
                        + "revise la proyección de cierre para fijar metas del próximo año."
                    ),
                    ambito="resultados",
                    ruta=f"/resumen-financiero?periodo={periodo}",
                )
            )
        return decisiones


# ── Cartera y proveedores ─────────────────────────────────────────────────────


def _cartera(filas: Filas, fecha_corte: date) -> SaludCartera:
    total = corriente = vencido = mas_90 = CERO
    por_tercero: dict[str, TerceroSaldo] = {}
    for fila in filas:
        t = _a_decimal(_columna(fila, "total_cop", "total"))
        v = _a_decimal(_columna(fila, "total_vencido_cop", "total_vencido"))
        total += t
        corriente += _a_decimal(_columna(fila, "total_corriente_cop", "total_corriente"))
        vencido += v
        mas_90 += _a_decimal(_columna(fila, "vencido_mas_90", "vencido_90_mas"))
        nit = _columna(fila, "cliente_nit", "nit")
        nombre = (
            _columna(fila, "razon_social", "razon_social_sucursal", "cliente")
            or nit
            or "Sin nombre"
        )
        clave = f"{_columna(fila, 'compania', 'cia')}|{nit or nombre}"
        previo = por_tercero.get(clave)
        por_tercero[clave] = TerceroSaldo(
            nombre=nombre,
            nit=nit,
            compania=_columna(fila, "compania", "cia"),
            total=_dinero((Decimal(previo.total) if previo else CERO) + t),
            vencido=_dinero((Decimal(previo.vencido) if previo else CERO) + v),
        )
    # SIESA entrega los saldos de cartera con signo contable; se publican en magnitud.
    top = sorted(por_tercero.values(), key=lambda s: -abs(Decimal(s.vencido)))[:TOP_TERCEROS]
    return SaludCartera(
        fecha_corte=fecha_corte,
        total=_dinero(abs(total)),
        corriente=_dinero(abs(corriente)),
        vencido=_dinero(abs(vencido)),
        vencido_mas_90=_dinero(abs(mas_90)),
        porcentaje_vencido=_pct(_dividir(abs(vencido), abs(total))),
        porcentaje_mas_90=_pct(_dividir(abs(mas_90), abs(total))),
        terceros=len(por_tercero),
        top_vencidos=[
            TerceroSaldo(
                nombre=s.nombre,
                nit=s.nit,
                compania=s.compania,
                total=_dinero(abs(Decimal(s.total))),
                vencido=_dinero(abs(Decimal(s.vencido))),
            )
            for s in top
            if Decimal(s.vencido) != 0
        ],
    )


def _cuentas_por_pagar(filas: Filas, fecha_corte: date) -> SaludCuentasPorPagar:
    total = vencido = CERO
    por_tercero: dict[str, TerceroSaldo] = {}
    for fila in filas:
        clase = (_columna(fila, "clase_tercero") or "").strip().lower()
        if clase and clase != "proveedor":
            continue
        t = _a_decimal(_columna(fila, "total_cop", "total"))
        v = _a_decimal(_columna(fila, "total_vencido_cop", "total_vencido"))
        total += t
        vencido += v
        nit = _columna(fila, "nit", "proveedor_nit")
        nombre = (
            _columna(fila, "razon_social", "razon_social_sucursal", "proveedor")
            or nit
            or "Sin nombre"
        )
        clave = f"{_columna(fila, 'compania', 'cia')}|{nit or nombre}"
        previo = por_tercero.get(clave)
        por_tercero[clave] = TerceroSaldo(
            nombre=nombre,
            nit=nit,
            compania=_columna(fila, "compania", "cia"),
            total=_dinero((Decimal(previo.total) if previo else CERO) + t),
            vencido=_dinero((Decimal(previo.vencido) if previo else CERO) + v),
        )
    top = sorted(por_tercero.values(), key=lambda s: -abs(Decimal(s.total)))[:TOP_TERCEROS]
    suma_top = sum((abs(Decimal(s.total)) for s in top), CERO)
    return SaludCuentasPorPagar(
        fecha_corte=fecha_corte,
        total=_dinero(abs(total)),
        vencido=_dinero(abs(vencido)),
        porcentaje_vencido=_pct(_dividir(abs(vencido), abs(total))),
        proveedores=len(por_tercero),
        concentracion_top5=_pct(_dividir(suma_top, abs(total))),
        top_saldos=[
            TerceroSaldo(
                nombre=s.nombre,
                nit=s.nit,
                compania=s.compania,
                total=_dinero(abs(Decimal(s.total))),
                vencido=_dinero(abs(Decimal(s.vencido))),
            )
            for s in top
        ],
    )


# ── Utilidades ────────────────────────────────────────────────────────────────


def _semaforo(
    actual: _Resultado, comparacion: ComparacionResultado | None, error: str | None
) -> str:
    if error or actual.vacio:
        return "SIN_DATOS"
    if actual.utilidad < 0:
        return "ROJO"
    margen = actual.margen
    if margen is not None and margen < MARGEN_MINIMO:
        return "AMARILLO"
    if (
        comparacion
        and comparacion.variacion_utilidad is not None
        and comparacion.variacion_utilidad <= CAIDA_UTILIDAD
    ):
        return "AMARILLO"
    return "VERDE"


MESES = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)


def _nombre_mes(mes: int) -> str:
    return MESES[mes - 1].capitalize() if 1 <= mes <= 12 else "—"


def _pesos(valor: Decimal) -> str:
    entero = int(valor.quantize(Decimal(1)))
    texto = f"{abs(entero):,}".replace(",", ".")
    return f"{'-' if entero < 0 else ''}$ {texto}"


def _porcentaje(fraccion: Decimal) -> str:
    return f"{(fraccion * 100).quantize(Decimal('0.1'))} %".replace(".", ",")


def _signo(fraccion: Decimal | None) -> str:
    if fraccion is None:
        return "sin comparación"
    texto = _porcentaje(fraccion)
    return f"+{texto}" if fraccion > 0 else texto


def _describir_utilidad(actual: Decimal, anterior: Decimal) -> str:
    """Lee el cambio de utilidad con el signo en mente: «la pérdida se reduce»
    en vez de un «+40 %» que nadie entiende cuando los dos meses dieron pérdida."""
    variacion = _variacion(actual, anterior)
    if variacion is None:
        return "Sin mes anterior con movimiento para comparar la utilidad"
    cambio = _porcentaje(abs(variacion))
    if anterior < 0 and actual < 0:
        verbo = "se reduce" if actual > anterior else "aumenta"
        return f"La pérdida {verbo} {cambio} frente al mes anterior"
    if anterior < 0 <= actual:
        return f"Pasa de pérdida ({_pesos(anterior)}) a utilidad frente al mes anterior"
    if anterior >= 0 > actual:
        return f"Pasa de utilidad ({_pesos(anterior)}) a pérdida frente al mes anterior"
    verbo = "crece" if actual >= anterior else "cae"
    return f"La utilidad {verbo} {cambio} frente al mes anterior"


# ── Fuentes en vivo (por defecto) ─────────────────────────────────────────────


def _serie_en_vivo(cia: int, anio: int) -> SerieClases:
    from app.infrastructure.fuentes.financiero_siesa import saldos_por_clase_anual_en_vivo

    return saldos_por_clase_anual_en_vivo(cia, anio)


def _cxc_en_vivo(fecha_corte: date) -> Filas:
    from app.infrastructure.fuentes.cxc_clientes_siesa import FuenteCxcClientesSiesa

    fuente = FuenteCxcClientesSiesa()
    try:
        return fuente.leer(fecha_corte=fecha_corte).filas
    finally:
        fuente.cerrar()


def _cxp_en_vivo(fecha_corte: date) -> Filas:
    from app.infrastructure.fuentes.cxp_proveedores_siesa import FuenteCxpProveedoresSiesa

    fuente = FuenteCxpProveedoresSiesa()
    try:
        return fuente.leer(fecha_corte=fecha_corte).filas
    finally:
        fuente.cerrar()
