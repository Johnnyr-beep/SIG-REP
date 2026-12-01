"""Inteligencia gerencial de Agropecuaria: seis preguntas, una respuesta.

No calcula ninguna venta por su cuenta. Compone los reportes que ya existen
—resumen por eje, costos y margen— y una sola consulta histórica por día
(`AgroReportesService.agregar_rango`), que pasa por el mismo `WHERE` que todo
lo demás: sin impuesto y con los filtros de pantalla. Lo que añade es la
**lectura**: reglas explícitas, escritas aquí y publicadas en la respuesta,
que convierten esos números en estado, incumplimientos, alertas, pronóstico y
decisiones.

Las reglas son deliberadamente simples. Un gerente tiene que poder rehacer la
cuenta en una servilleta; un modelo que acierta más pero que nadie puede
discutir se convierte en una alarma que la gente aprende a ignorar.
"""

from __future__ import annotations

from calendar import monthrange
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.services.agro_reportes_service import (
    AgroReportesService,
    FiltrosAgro,
    TotalesAgro,
)
from app.application.services.periodos import parsear_periodo
from app.domain.enums import Medida, Semaforo
from app.domain.indicadores import (
    dividir,
    margen_porcentaje,
    margen_valor,
    redondear,
    redondear_no_nulo,
    redondear_porcentaje,
)
from app.infrastructure.models.agro_dimensiones import AgroDimension
from app.infrastructure.models.agro_venta import AgroVentaLinea
from app.infrastructure.models.agro_vocabulario import EjeResumen, TipoDimension
from app.schemas.agro import (
    FilaCostoAgro,
    FilaResumenAgro,
    IndicadoresAgro,
    RespuestaCostosAgro,
    RespuestaResumenAgro,
)
from app.schemas.inteligencia_gerencial import (
    AlertaGerencial,
    AlertasGerencial,
    ComparacionPeriodo,
    DecisionGerencial,
    DiagnosticoGerencial,
    EstadoGeneral,
    FilaIncumplimiento,
    FilaRentabilidad,
    IncumplimientosGerencial,
    PronosticoDiario,
    PronosticoGerencial,
    PronosticoMensual,
    PuntoPronosticoDiario,
    PuntoPronosticoMensual,
    RankingRentabilidad,
    RespuestaInteligenciaGerencial,
    Severidad,
    TipoAlertaGerencial,
)

CERO = Decimal("0")
UNO = Decimal("1")

#: Meses completos anteriores al mes en curso de los que sale «lo normal»:
#: perfil por día de la semana, frecuencia de los servicios y ritmo de compra
#: de los clientes. Tres es el mínimo que amortigua un mes raro y el máximo
#: que todavía describe el negocio de hoy.
MESES_BASE = 3
#: Meses de historia que se leen de una vez: doce para la tendencia más los
#: tres anteriores que necesita la variación interanual del pronóstico.
MESES_HISTORIA = 15
#: Meses que se pronostican después del mes en curso.
MESES_PRONOSTICO = 3

#: Un producto cuya venta por kilo deja menos de este margen sobre el último
#: costo de ingreso está «al costo»: cualquier merma lo vuelve pérdida.
UMBRAL_CERCA_COSTO = Decimal("0.05")
#: Fracción de la venta total por debajo de la cual un producto, cliente o
#: servicio no entra en rankings ni alertas: evita que un ítem de $20 000 con
#: margen −80 % encabece la lista de problemas.
FRACCION_VENTA_MINIMA = Decimal("0.001")
#: Un servicio cuya frecuencia a la fecha está por debajo de este porcentaje de
#: la habitual se señala.
UMBRAL_FRECUENCIA = Decimal("0.6")
#: Un cliente está en riesgo cuando lleva más de este múltiplo de su intervalo
#: habitual de compra sin comprar (y al menos `DIAS_RIESGO_MINIMO`).
FACTOR_RIESGO = 2
DIAS_RIESGO_MINIMO = 7
#: Compras mínimas en la base para que el intervalo habitual signifique algo.
COMPRAS_MINIMAS = 3
#: Límites de la corrección de nivel del pronóstico diario: fuera de ellos lo
#: que hay no es un mes mejor o peor, es un cambio de negocio o de datos.
FACTOR_NIVEL_MINIMO = Decimal("0.5")
FACTOR_NIVEL_MAXIMO = Decimal("1.5")
#: Días transcurridos mínimos para corregir el nivel con la venta del mes.
DIAS_MINIMOS_NIVEL = 3

TOPE_LISTA = 15
TOPE_RANKING = 10

#: Ejes que se revisan buscando incumplimientos, en este orden.
EJES_INCUMPLIMIENTO: tuple[EjeResumen, ...] = (
    EjeResumen.CENTRO_OPERACION,
    EjeResumen.ESPECIE,
    EjeResumen.TIPO_COMERCIAL,
    EjeResumen.VENDEDOR,
)

NOMBRE_EJE = {
    EjeResumen.CENTRO_OPERACION: "Centro de operación",
    EjeResumen.ESPECIE: "Especie",
    EjeResumen.TIPO_COMERCIAL: "Tipo comercial",
    EjeResumen.VENDEDOR: "Vendedor",
    EjeResumen.CLIENTE: "Cliente",
}

ETIQUETA_SERVICIOS = "SERVICIOS"


def _d(valor: str | Decimal | None) -> Decimal | None:
    """Un `DecimalStr` del contrato de vuelta a `Decimal`."""
    if valor is None:
        return None
    return valor if isinstance(valor, Decimal) else Decimal(valor)


def _d0(valor: str | Decimal | None) -> Decimal:
    return _d(valor) or CERO


def _primer_dia(anio: int, mes: int) -> date:
    return date(anio, mes, 1)


def _ultimo_dia(anio: int, mes: int) -> date:
    return date(anio, mes, monthrange(anio, mes)[1])


def _mes_relativo(anio: int, mes: int, desplazamiento: int) -> tuple[int, int]:
    indice = anio * 12 + (mes - 1) + desplazamiento
    return indice // 12, indice % 12 + 1


def _codigo(anio: int, mes: int) -> str:
    return f"{anio:04d}-{mes:02d}"


def _sumar(totales: Iterable[TotalesAgro]) -> TotalesAgro:
    suma = TotalesAgro()
    for t in totales:
        suma.sumar(t)
    return suma


def _pesos(valor: Decimal | None) -> str:
    if valor is None:
        return "—"
    return f"${valor:,.0f}".replace(",", ".")


def _pct(valor: Decimal | None) -> str:
    if valor is None:
        return "—"
    return f"{valor * 100:.1f} %".replace(".", ",")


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
        consolidado = principal.consolidado
        corte = principal.fecha_corte
        anio, mes = parsear_periodo(principal.periodo)
        costos = self._reportes.costos_margen(filtros)

        historia = self._historia_diaria(filtros, anio, mes, corte)
        venta_total = _d0(consolidado.venta_valor)
        venta_minima = venta_total * FRACCION_VENTA_MINIMA

        diagnostico = self._diagnostico(consolidado, historia, anio, mes, corte)
        incumplimientos = self._incumplimientos(resumenes)
        pronostico = self._pronostico(filtros, consolidado, historia, anio, mes, corte)
        alertas = self._alertas(filtros, costos, historia, anio, mes, corte, venta_minima)
        rentabilidad = self._rentabilidad(costos, resumenes, venta_minima)
        decisiones = self._decisiones(
            consolidado, incumplimientos, alertas, pronostico, filtros, principal.periodo
        )

        return RespuestaInteligenciaGerencial(
            periodo=principal.periodo,
            fecha_corte=corte,
            diagnostico=diagnostico,
            incumplimientos=incumplimientos,
            alertas=alertas,
            rentabilidad=rentabilidad,
            pronostico=pronostico,
            decisiones=decisiones,
            filtros={
                "centro": ",".join(filtros.centros) if filtros.centros else None,
                "tipo_item": ",".join(filtros.tipos_item) if filtros.tipos_item else None,
                "especie": ",".join(filtros.especies) if filtros.especies else None,
                "tipo_comercial": (
                    ",".join(filtros.tipos_comerciales) if filtros.tipos_comerciales else None
                ),
            },
        )

    # ── Historia diaria ───────────────────────────────────────────────────────

    def _historia_diaria(
        self, filtros: FiltrosAgro, anio: int, mes: int, corte: date
    ) -> dict[date, TotalesAgro]:
        """La venta por día desde `MESES_HISTORIA` meses atrás hasta el corte.

        Una sola consulta de la que salen todas las comparaciones: el mismo
        corte del mes pasado y del año pasado, el perfil semanal, los doce
        meses de tendencia y la base del pronóstico.
        """
        a0, m0 = _mes_relativo(anio, mes, -MESES_HISTORIA)
        agregados = self._reportes.agregar_rango(
            filtros, _primer_dia(a0, m0), corte, [AgroVentaLinea.fecha]
        )
        historia: dict[date, TotalesAgro] = {}
        for (fecha,), totales in agregados.items():
            if isinstance(fecha, str):
                fecha = date.fromisoformat(fecha)
            assert isinstance(fecha, date)
            historia[fecha] = totales
        return historia

    @staticmethod
    def _en_rango(historia: dict[date, TotalesAgro], desde: date, hasta: date) -> TotalesAgro:
        return _sumar(t for f, t in historia.items() if desde <= f <= hasta)

    @staticmethod
    def _hay_datos(historia: dict[date, TotalesAgro], desde: date, hasta: date) -> bool:
        return any(desde <= f <= hasta for f in historia)

    # ── 1 y 2. Diagnóstico ────────────────────────────────────────────────────

    def _diagnostico(
        self,
        consolidado: IndicadoresAgro,
        historia: dict[date, TotalesAgro],
        anio: int,
        mes: int,
        corte: date,
    ) -> DiagnosticoGerencial:
        venta = _d0(consolidado.venta_valor)
        kilos = _d0(consolidado.kilos)
        margen_pct = _d(consolidado.margen_porcentaje)

        mes_anterior = self._comparacion(
            historia, *_mes_relativo(anio, mes, -1), corte.day, venta, kilos, margen_pct
        )
        anio_anterior = self._comparacion(
            historia, anio - 1, mes, corte.day, venta, kilos, margen_pct
        )

        motivos: list[str] = []
        estado = EstadoGeneral.BIEN
        if venta == CERO:
            estado = EstadoGeneral.SIN_DATOS
            motivos.append("No hay venta cargada en el corte.")
        else:
            semaforo = consolidado.semaforo
            cumplimiento = _d(consolidado.cumplimiento)
            ideal = _d(consolidado.ideal)
            proyectado = _d(consolidado.cumplimiento_proyectado)
            if semaforo is Semaforo.ROJO:
                estado = EstadoGeneral.CRITICO
                motivos.append(
                    f"Cumplimiento {_pct(cumplimiento)} frente a un ideal de {_pct(ideal)}: "
                    "semáforo rojo."
                )
            elif semaforo is Semaforo.AMARILLO:
                estado = EstadoGeneral.ATENCION
                motivos.append(
                    f"Cumplimiento {_pct(cumplimiento)} frente a un ideal de {_pct(ideal)}: "
                    "semáforo amarillo."
                )
            elif semaforo is Semaforo.VERDE:
                motivos.append(
                    f"Cumplimiento {_pct(cumplimiento)} frente a un ideal de {_pct(ideal)}."
                )
            else:
                motivos.append("Sin presupuesto capturado: no hay vara de cumplimiento.")
            if proyectado is not None and proyectado < UNO and estado is EstadoGeneral.BIEN:
                estado = EstadoGeneral.ATENCION
                motivos.append(f"Al ritmo actual el mes cerraría al {_pct(proyectado)} de la meta.")
            if margen_pct is None:
                motivos.append("Margen no calculable: hay líneas sin costo en el corte.")
            elif margen_pct < CERO:
                estado = EstadoGeneral.CRITICO
                motivos.append(f"Margen negativo: {_pct(margen_pct)}. Se está perdiendo dinero.")
            else:
                motivos.append(f"Margen bruto {_pct(margen_pct)} sobre la venta sin impuesto.")
            for etiqueta, comparacion in (
                ("mes anterior", mes_anterior),
                ("mismo mes del año anterior", anio_anterior),
            ):
                if comparacion is None:
                    continue
                if comparacion.variacion_venta is not None:
                    variacion = _d0(comparacion.variacion_venta)
                    signo = "+" if variacion >= CERO else ""
                    motivos.append(
                        f"Venta {signo}{_pct(variacion)} frente al {etiqueta} al mismo día."
                    )
                    if variacion <= Decimal("-0.10") and estado is EstadoGeneral.BIEN:
                        estado = EstadoGeneral.ATENCION
                puntos = _d(comparacion.variacion_margen_puntos)
                if puntos is not None and puntos <= Decimal("-0.05"):
                    motivos.append(f"El margen cayó {_pct(-puntos)} puntos frente al {etiqueta}.")
                    if estado is EstadoGeneral.BIEN:
                        estado = EstadoGeneral.ATENCION

        titular = self._titular(estado, consolidado, margen_pct)
        return DiagnosticoGerencial(
            estado=estado,
            titular=titular,
            motivos=motivos,
            indicadores=consolidado,
            mes_anterior=mes_anterior,
            anio_anterior=anio_anterior,
        )

    @staticmethod
    def _titular(
        estado: EstadoGeneral, consolidado: IndicadoresAgro, margen_pct: Decimal | None
    ) -> str:
        if estado is EstadoGeneral.SIN_DATOS:
            return "Sin venta cargada en este corte."
        partes = [f"Venta {_pesos(_d(consolidado.venta_valor))}"]
        cumplimiento = _d(consolidado.cumplimiento)
        if cumplimiento is not None:
            partes.append(f"cumplimiento {_pct(cumplimiento)}")
        proyectado = _d(consolidado.cumplimiento_proyectado)
        if proyectado is not None:
            partes.append(f"cierre proyectado {_pct(proyectado)}")
        if margen_pct is not None:
            partes.append(f"margen {_pct(margen_pct)}")
        return ", ".join(partes) + "."

    def _comparacion(
        self,
        historia: dict[date, TotalesAgro],
        anio: int,
        mes: int,
        dia_corte: int,
        venta_actual: Decimal,
        kilos_actual: Decimal,
        margen_actual: Decimal | None,
    ) -> ComparacionPeriodo | None:
        desde = _primer_dia(anio, mes)
        hasta = date(anio, mes, min(dia_corte, monthrange(anio, mes)[1]))
        if not self._hay_datos(historia, desde, _ultimo_dia(anio, mes)):
            return None
        totales = self._en_rango(historia, desde, hasta)
        m_valor = margen_valor(totales.valor, totales.costo, costo_completo=totales.costo_completo)
        m_pct = margen_porcentaje(
            totales.valor, totales.costo, costo_completo=totales.costo_completo
        )
        variacion = dividir(venta_actual - totales.valor, totales.valor)
        variacion_kilos = dividir(kilos_actual - totales.kilos, totales.kilos)
        puntos = margen_actual - m_pct if margen_actual is not None and m_pct is not None else None
        return ComparacionPeriodo(
            periodo=_codigo(anio, mes),
            desde=desde,
            hasta=hasta,
            venta=redondear_no_nulo(totales.valor, 2),
            kilos=redondear_no_nulo(totales.kilos, 3),
            margen_valor=redondear(m_valor, 2),
            margen_porcentaje=redondear_porcentaje(m_pct),
            variacion_venta=redondear_porcentaje(variacion),
            variacion_kilos=redondear_porcentaje(variacion_kilos),
            variacion_margen_puntos=redondear_porcentaje(puntos),
        )

    # ── 3. Incumplimientos ────────────────────────────────────────────────────

    def _incumplimientos(
        self, resumenes: dict[EjeResumen, RespuestaResumenAgro]
    ) -> IncumplimientosGerencial:
        filas: list[FilaIncumplimiento] = []
        sin_presupuesto: list[str] = []
        for eje in EJES_INCUMPLIMIENTO:
            respuesta = resumenes[eje]
            con_meta = [f for f in respuesta.filas if f.presupuesto is not None]
            if not con_meta:
                sin_presupuesto.append(eje.value)
                continue
            for fila in con_meta:
                if fila.semaforo not in (Semaforo.ROJO, Semaforo.AMARILLO):
                    continue
                filas.append(self._fila_incumplimiento(eje, fila))
        filas.sort(key=lambda f: (-_d0(f.faltante_a_la_fecha), f.nombre))
        return IncumplimientosGerencial(
            ejes=[eje.value for eje in EJES_INCUMPLIMIENTO],
            ejes_sin_presupuesto=sin_presupuesto,
            filas=filas,
            total_rojos=sum(1 for f in filas if f.semaforo is Semaforo.ROJO),
            total_amarillos=sum(1 for f in filas if f.semaforo is Semaforo.AMARILLO),
        )

    @staticmethod
    def _fila_incumplimiento(eje: EjeResumen, fila: FilaResumenAgro) -> FilaIncumplimiento:
        presupuesto = _d0(fila.presupuesto)
        ideal = _d(fila.ideal)
        esperado = presupuesto * ideal if ideal is not None else presupuesto
        faltante = max(esperado - _d0(fila.venta_valor), CERO)
        return FilaIncumplimiento(
            eje=eje.value,
            clave=fila.clave,
            nombre=fila.nombre,
            venta=fila.venta_valor,
            presupuesto=fila.presupuesto or CERO,
            cumplimiento=fila.cumplimiento or CERO,
            ideal=fila.ideal,
            brecha=fila.brecha,
            faltante_a_la_fecha=redondear_no_nulo(faltante, 2),
            proyeccion=fila.proyeccion,
            cumplimiento_proyectado=fila.cumplimiento_proyectado,
            venta_diaria_requerida=fila.venta_diaria_requerida,
            semaforo=fila.semaforo,
        )

    # ── 4. Alertas ────────────────────────────────────────────────────────────

    def _alertas(
        self,
        filtros: FiltrosAgro,
        costos: RespuestaCostosAgro,
        historia: dict[date, TotalesAgro],
        anio: int,
        mes: int,
        corte: date,
        venta_minima: Decimal,
    ) -> AlertasGerencial:
        precio_costo = self._alertas_precio_costo(costos.productos, venta_minima)
        margen_negativo = self._alertas_margen_negativo(costos.productos, venta_minima)
        a_base, m_base = _mes_relativo(anio, mes, -MESES_BASE)
        desde_base = _primer_dia(a_base, m_base)
        hasta_base = _ultimo_dia(*_mes_relativo(anio, mes, -1))
        clientes = self._alertas_clientes(filtros, desde_base, corte, venta_minima)
        servicios = self._alertas_servicios(
            filtros, historia, desde_base, hasta_base, _primer_dia(anio, mes), corte
        )
        return AlertasGerencial(
            precio_costo=precio_costo[:TOPE_LISTA],
            margen_negativo=margen_negativo[:TOPE_LISTA],
            clientes_en_riesgo=clientes[:TOPE_LISTA],
            servicios_baja_frecuencia=servicios[:TOPE_LISTA],
            totales={
                "precio_costo": len(precio_costo),
                "margen_negativo": len(margen_negativo),
                "clientes_en_riesgo": len(clientes),
                "servicios_baja_frecuencia": len(servicios),
            },
            base={
                "periodo_base": (
                    f"{_codigo(a_base, m_base)} a {_codigo(*_mes_relativo(anio, mes, -1))}"
                ),
                "venta_minima": str(redondear_no_nulo(venta_minima, 2)),
                "umbral_cerca_costo": str(UMBRAL_CERCA_COSTO),
                "umbral_frecuencia": str(UMBRAL_FRECUENCIA),
                "factor_riesgo_cliente": str(FACTOR_RIESGO),
            },
        )

    @staticmethod
    def _alertas_precio_costo(
        productos: list[FilaCostoAgro], venta_minima: Decimal
    ) -> list[AlertaGerencial]:
        alertas: list[AlertaGerencial] = []
        for fila in productos:
            precio = _d(fila.venta_por_kilo)
            costo = _d(fila.ultimo_costo_kilo)
            if precio is None or costo is None or costo <= CERO:
                continue
            if _d0(fila.venta) < venta_minima:
                continue
            margen_sobre_costo = (precio - costo) / costo
            kilos = _d0(fila.kilos)
            if precio < costo:
                tipo, severidad = TipoAlertaGerencial.PRECIO_BAJO_COSTO, Severidad.ALTA
                titulo = "Se vende por debajo del último costo"
                detalle = (
                    f"Precio {_pesos(precio)}/kg frente a un último costo de ingreso de "
                    f"{_pesos(costo)}/kg ({_pct(margen_sobre_costo)})."
                )
            elif margen_sobre_costo < UMBRAL_CERCA_COSTO:
                tipo, severidad = TipoAlertaGerencial.PRECIO_CERCA_COSTO, Severidad.MEDIA
                titulo = "Precio al costo"
                detalle = (
                    f"Precio {_pesos(precio)}/kg deja solo {_pct(margen_sobre_costo)} sobre el "
                    f"último costo de {_pesos(costo)}/kg."
                )
            else:
                continue
            alertas.append(
                AlertaGerencial(
                    tipo=tipo,
                    severidad=severidad,
                    clave=fila.clave,
                    nombre=fila.nombre,
                    titulo=titulo,
                    detalle=detalle,
                    valor=redondear_no_nulo(precio, 2),
                    referencia=redondear_no_nulo(costo, 2),
                    variacion=redondear_porcentaje(margen_sobre_costo),
                    impacto=redondear_no_nulo((costo - precio) * kilos, 2),
                    fecha=fila.ultimo_costo_fecha,
                )
            )
        alertas.sort(key=lambda a: (a.severidad is not Severidad.ALTA, -_d0(a.impacto)))
        return alertas

    @staticmethod
    def _alertas_margen_negativo(
        productos: list[FilaCostoAgro], venta_minima: Decimal
    ) -> list[AlertaGerencial]:
        alertas: list[AlertaGerencial] = []
        for fila in productos:
            margen = _d(fila.margen_valor)
            if margen is None or margen >= CERO or _d0(fila.venta) < venta_minima:
                continue
            alertas.append(
                AlertaGerencial(
                    tipo=TipoAlertaGerencial.MARGEN_NEGATIVO,
                    severidad=Severidad.ALTA,
                    clave=fila.clave,
                    nombre=fila.nombre,
                    titulo="Margen negativo en el corte",
                    detalle=(
                        f"Vendió {_pesos(_d(fila.venta))} con costo de facturación "
                        f"{_pesos(_d(fila.costo))}: pierde {_pesos(-margen)} "
                        f"({_pct(_d(fila.margen_porcentaje))})."
                    ),
                    valor=fila.venta,
                    referencia=fila.costo,
                    variacion=fila.margen_porcentaje,
                    impacto=redondear_no_nulo(-margen, 2),
                )
            )
        alertas.sort(key=lambda a: -_d0(a.impacto))
        return alertas

    def _alertas_clientes(
        self, filtros: FiltrosAgro, desde: date, corte: date, venta_minima: Decimal
    ) -> list[AlertaGerencial]:
        """Clientes que llevan más del doble de su intervalo habitual sin comprar.

        El intervalo habitual es la mediana de los días entre compras del
        cliente desde `desde`. Un cliente semanal que lleva dieciséis días sin
        pedido está en riesgo; uno que compra cada mes y lleva dieciséis, no.
        Por eso no sirve «no compró este mes»: el día 2 de cada mes casi nadie
        ha comprado.
        """
        agregados = self._reportes.agregar_rango(
            filtros, desde, corte, [AgroVentaLinea.cliente_id, AgroVentaLinea.fecha]
        )
        fechas: defaultdict[int, list[date]] = defaultdict(list)
        venta: defaultdict[int, Decimal] = defaultdict(Decimal)
        for (cliente_id, fecha), totales in agregados.items():
            if isinstance(fecha, str):
                fecha = date.fromisoformat(fecha)
            assert isinstance(fecha, date) and isinstance(cliente_id, int)
            if totales.valor <= CERO:
                continue
            fechas[cliente_id].append(fecha)
            venta[cliente_id] += totales.valor

        catalogo = self._catalogo(TipoDimension.CLIENTE)
        alertas: list[AlertaGerencial] = []
        for cliente_id, dias in fechas.items():
            if len(dias) < COMPRAS_MINIMAS or venta[cliente_id] < venta_minima:
                continue
            dias.sort()
            intervalos = [(b - a).days for a, b in pairwise(dias)]
            habitual = Decimal(str(median(intervalos)))
            sin_comprar = (corte - dias[-1]).days
            limite = max(habitual * FACTOR_RIESGO, Decimal(DIAS_RIESGO_MINIMO))
            if sin_comprar <= limite:
                continue
            miembro = catalogo.get(cliente_id)
            compra_media = venta[cliente_id] / len(dias)
            alertas.append(
                AlertaGerencial(
                    tipo=TipoAlertaGerencial.CLIENTE_EN_RIESGO,
                    severidad=(Severidad.ALTA if sin_comprar > limite * 2 else Severidad.MEDIA),
                    clave=miembro.clave if miembro else str(cliente_id),
                    nombre=miembro.nombre if miembro else str(cliente_id),
                    titulo="Cliente sin comprar más de lo habitual",
                    detalle=(
                        f"Lleva {sin_comprar} días sin comprar; compraba cada "
                        f"{habitual:.0f} días. Compra media {_pesos(compra_media)}."
                    ),
                    valor=Decimal(sin_comprar),
                    referencia=habitual,
                    variacion=redondear_porcentaje(dividir(Decimal(sin_comprar), habitual)),
                    impacto=redondear_no_nulo(compra_media, 2),
                    fecha=dias[-1],
                )
            )
        alertas.sort(key=lambda a: -_d0(a.impacto))
        return alertas

    def _alertas_servicios(
        self,
        filtros: FiltrosAgro,
        historia: dict[date, TotalesAgro],
        desde_base: date,
        hasta_base: date,
        desde_mes: date,
        corte: date,
    ) -> list[AlertaGerencial]:
        """Servicios que se están vendiendo menos días de los habituales.

        La frecuencia de un servicio es la fracción de los días de venta de la
        compañía en que ese servicio se facturó. Comparar fracciones y no días
        absolutos hace que un mes al día 10 se compare con justicia contra el
        trimestre: lo esperado a la fecha es la frecuencia habitual por los
        días de venta que lleva el mes.
        """
        servicios = replace(filtros, tipos_item=(ETIQUETA_SERVICIOS,))
        agregados = self._reportes.agregar_rango(
            servicios, desde_base, corte, [AgroVentaLinea.item_id, AgroVentaLinea.fecha]
        )
        dias_base = sum(
            1 for f, t in historia.items() if desde_base <= f <= hasta_base and t.valor > CERO
        )
        dias_mes = sum(1 for f, t in historia.items() if desde_mes <= f <= corte and t.valor > CERO)
        if dias_base == 0 or dias_mes == 0:
            return []

        por_item: defaultdict[int, _Servicio] = defaultdict(_Servicio)
        for (item_id, fecha), totales in agregados.items():
            if isinstance(fecha, str):
                fecha = date.fromisoformat(fecha)
            assert isinstance(fecha, date) and isinstance(item_id, int)
            datos = por_item[item_id]
            if fecha <= hasta_base:
                datos.dias_base.add(fecha)
                datos.venta_base += totales.valor
            elif fecha >= desde_mes:
                datos.dias_mes.add(fecha)
            if datos.ultima is None or fecha > datos.ultima:
                datos.ultima = fecha

        catalogo = self._catalogo(TipoDimension.ITEM)
        alertas: list[AlertaGerencial] = []
        for item_id, datos in por_item.items():
            dias_con_venta_base = len(datos.dias_base)
            if dias_con_venta_base < COMPRAS_MINIMAS or datos.ultima is None:
                continue
            frecuencia_normal = Decimal(dias_con_venta_base) / Decimal(dias_base)
            esperados = frecuencia_normal * Decimal(dias_mes)
            actuales = Decimal(len(datos.dias_mes))
            razon = dividir(actuales, esperados)
            if esperados < UNO or razon is None or razon >= UMBRAL_FRECUENCIA:
                continue
            miembro = catalogo.get(item_id)
            ultima = datos.ultima
            venta_media_dia = datos.venta_base / Decimal(dias_con_venta_base)
            alertas.append(
                AlertaGerencial(
                    tipo=TipoAlertaGerencial.SERVICIO_BAJA_FRECUENCIA,
                    severidad=Severidad.ALTA if actuales == CERO else Severidad.MEDIA,
                    clave=miembro.clave if miembro else str(item_id),
                    nombre=miembro.nombre if miembro else str(item_id),
                    titulo="Servicio con menos frecuencia de la habitual",
                    detalle=(
                        f"Se facturó {actuales:.0f} de los {dias_mes} días de venta del mes; "
                        f"lo habitual eran {esperados:.1f} "
                        f"({_pct(frecuencia_normal)} de los días). "
                        f"Última venta: {ultima.isoformat()}."
                    ),
                    valor=actuales,
                    referencia=redondear_no_nulo(esperados, 1),
                    variacion=redondear_porcentaje(razon - UNO),
                    impacto=redondear_no_nulo((esperados - actuales) * venta_media_dia, 2),
                    fecha=ultima,
                )
            )
        alertas.sort(key=lambda a: -_d0(a.impacto))
        return alertas

    def _catalogo(self, tipo: TipoDimension) -> dict[int, _Miembro]:
        filas = self._sesion.execute(
            select(AgroDimension.id, AgroDimension.clave, AgroDimension.nombre).where(
                AgroDimension.tipo == tipo.value
            )
        )
        return {int(i): _Miembro(clave, nombre) for i, clave, nombre in filas}

    # ── Rentabilidad ──────────────────────────────────────────────────────────

    def _rentabilidad(
        self,
        costos: RespuestaCostosAgro,
        resumenes: dict[EjeResumen, RespuestaResumenAgro],
        venta_minima: Decimal,
    ) -> list[RankingRentabilidad]:
        productos = [
            FilaRentabilidad(
                clave=f.clave,
                nombre=f.nombre,
                venta=f.venta,
                kilos=f.kilos,
                margen_valor=f.margen_valor,
                margen_porcentaje=f.margen_porcentaje,
            )
            for f in costos.productos
        ]
        rankings = [self._ranking("producto", productos, venta_minima)]
        for eje in (EjeResumen.CLIENTE, EjeResumen.VENDEDOR):
            filas = [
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
            ]
            rankings.append(self._ranking(eje.value, filas, venta_minima))
        return rankings

    @staticmethod
    def _ranking(
        eje: str, filas: list[FilaRentabilidad], venta_minima: Decimal
    ) -> RankingRentabilidad:
        con_margen = [f for f in filas if f.margen_valor is not None]
        mejores = sorted(con_margen, key=lambda f: -_d0(f.margen_valor))[:TOPE_RANKING]
        relevantes = [f for f in con_margen if _d0(f.venta) >= venta_minima]
        peores = sorted(relevantes, key=lambda f: _d0(f.margen_porcentaje))[:TOPE_RANKING]
        return RankingRentabilidad(
            eje=eje,
            mejores=mejores,
            peores=peores,
            venta_minima=redondear_no_nulo(venta_minima, 2),
            sin_margen=len(filas) - len(con_margen),
        )

    # ── 6. Pronóstico ─────────────────────────────────────────────────────────

    def _pronostico(
        self,
        filtros: FiltrosAgro,
        consolidado: IndicadoresAgro,
        historia: dict[date, TotalesAgro],
        anio: int,
        mes: int,
        corte: date,
    ) -> PronosticoGerencial:
        diario = self._pronostico_diario(consolidado, historia, anio, mes, corte)
        mensual = self._pronostico_mensual(filtros, historia, anio, mes, corte, diario)
        return PronosticoGerencial(diario=diario, mensual=mensual)

    def _perfil_semanal(
        self, historia: dict[date, TotalesAgro], anio: int, mes: int
    ) -> tuple[dict[int, Decimal], list[str]]:
        """Venta media por día de la semana en los `MESES_BASE` meses anteriores.

        Cuenta **todos** los días del calendario, también los que no vendieron:
        un domingo sin venta es información sobre los domingos, no un hueco.
        """
        suma: defaultdict[int, Decimal] = defaultdict(Decimal)
        cuenta: defaultdict[int, int] = defaultdict(int)
        base: list[str] = []
        for k in range(MESES_BASE, 0, -1):
            a, m = _mes_relativo(anio, mes, -k)
            desde, hasta = _primer_dia(a, m), _ultimo_dia(a, m)
            if not self._hay_datos(historia, desde, hasta):
                continue
            base.append(_codigo(a, m))
            dia = desde
            while dia <= hasta:
                cuenta[dia.weekday()] += 1
                totales = historia.get(dia)
                if totales is not None:
                    suma[dia.weekday()] += totales.valor
                dia += timedelta(days=1)
        perfil = {w: suma[w] / Decimal(cuenta[w]) for w in cuenta if cuenta[w] > 0}
        return perfil, base

    def _pronostico_diario(
        self,
        consolidado: IndicadoresAgro,
        historia: dict[date, TotalesAgro],
        anio: int,
        mes: int,
        corte: date,
    ) -> PronosticoDiario:
        perfil, base = self._perfil_semanal(historia, anio, mes)
        ultimo = _ultimo_dia(anio, mes)
        presupuesto = _d(consolidado.presupuesto)
        dias_del_mes = Decimal(ultimo.day)

        venta_a_la_fecha = CERO
        esperado_a_la_fecha = CERO
        dia = _primer_dia(anio, mes)
        while dia <= corte:
            venta_a_la_fecha += historia.get(dia, TotalesAgro()).valor
            esperado_a_la_fecha += perfil.get(dia.weekday(), CERO)
            dia += timedelta(days=1)

        factor: Decimal | None = None
        if perfil and esperado_a_la_fecha > CERO and corte.day >= DIAS_MINIMOS_NIVEL:
            factor = min(
                max(venta_a_la_fecha / esperado_a_la_fecha, FACTOR_NIVEL_MINIMO),
                FACTOR_NIVEL_MAXIMO,
            )
        elif perfil:
            factor = UNO

        cierre_lineal = _d(consolidado.proyeccion)
        puntos: list[PuntoPronosticoDiario] = []
        acumulado = CERO
        dia = _primer_dia(anio, mes)
        while dia <= ultimo:
            real: Decimal | None = None
            estimado: Decimal | None = None
            if dia <= corte:
                real = historia.get(dia, TotalesAgro()).valor
                acumulado += real
            elif factor is not None:
                estimado = perfil.get(dia.weekday(), CERO) * factor
                acumulado += estimado
            elif cierre_lineal is not None:
                # Sin historia: reparte la proyección lineal del resumen entre
                # los días que faltan, para que la curva llegue a alguna parte.
                restantes = Decimal(ultimo.day - corte.day)
                estimado = max(cierre_lineal - venta_a_la_fecha, CERO) / restantes
                acumulado += estimado
            meta = (
                presupuesto * Decimal(dia.day) / dias_del_mes if presupuesto is not None else None
            )
            puntos.append(
                PuntoPronosticoDiario(
                    fecha=dia,
                    real=redondear(real, 2),
                    estimado=redondear(estimado, 2),
                    acumulado=redondear_no_nulo(acumulado, 2),
                    meta_acumulada=redondear(meta, 2),
                )
            )
            dia += timedelta(days=1)

        cierre = acumulado
        if factor is not None:
            metodo = (
                f"Perfil por día de la semana de {', '.join(base)}, corregido por el nivel "
                f"de este mes (factor {factor:.2f})."
            )
        elif cierre_lineal is not None:
            metodo = "Sin meses anteriores: proyección lineal por días hábiles del resumen."
        else:
            metodo = "Sin historia ni calendario: no se puede estimar el cierre."
        return PronosticoDiario(
            dias=puntos,
            venta_a_la_fecha=redondear_no_nulo(venta_a_la_fecha, 2),
            cierre_estimado=redondear_no_nulo(cierre, 2),
            cierre_lineal=redondear(cierre_lineal, 2),
            presupuesto=redondear(presupuesto, 2),
            cumplimiento_estimado=redondear_porcentaje(dividir(cierre, presupuesto)),
            venta_diaria_requerida=consolidado.venta_diaria_requerida,
            factor_nivel=redondear(factor, 4),
            base=base,
            metodo=metodo,
        )

    def _pronostico_mensual(
        self,
        filtros: FiltrosAgro,
        historia: dict[date, TotalesAgro],
        anio: int,
        mes: int,
        corte: date,
        diario: PronosticoDiario,
    ) -> PronosticoMensual:
        def real_de(a: int, m: int) -> Decimal | None:
            desde, hasta = _primer_dia(a, m), _ultimo_dia(a, m)
            if not self._hay_datos(historia, desde, hasta):
                return None
            return self._en_rango(historia, desde, min(hasta, corte)).valor

        presupuestos = self._presupuestos_mensuales(filtros, anio, mes, corte)

        # Variación interanual de los tres últimos meses completos.
        ultimos = [_mes_relativo(anio, mes, -k) for k in range(1, MESES_BASE + 1)]
        actuales = [real_de(a, m) for a, m in ultimos]
        pasados = [real_de(a - 1, m) for a, m in ultimos]
        variacion: Decimal | None = None
        if all(v is not None for v in actuales) and all(
            v is not None and v > CERO for v in pasados
        ):
            variacion = sum((v or CERO for v in actuales), CERO) / sum(
                (v or CERO for v in pasados), CERO
            )
        con_dato = [v for v in actuales if v is not None]
        promedio = sum(con_dato, CERO) / Decimal(len(con_dato)) if con_dato else None

        meses: list[PuntoPronosticoMensual] = []
        for k in range(-11, MESES_PRONOSTICO + 1):
            a, m = _mes_relativo(anio, mes, k)
            codigo = _codigo(a, m)
            anterior = real_de(a - 1, m)
            if k < 0:
                meses.append(
                    PuntoPronosticoMensual(
                        periodo=codigo,
                        real=redondear(real_de(a, m), 2),
                        presupuesto=presupuestos.get(codigo),
                        anio_anterior=redondear(anterior, 2),
                    )
                )
            elif k == 0:
                meses.append(
                    PuntoPronosticoMensual(
                        periodo=codigo,
                        real=diario.venta_a_la_fecha,
                        estimado=diario.cierre_estimado,
                        presupuesto=presupuestos.get(codigo),
                        anio_anterior=redondear(anterior, 2),
                        metodo="cierre estimado del pronóstico diario",
                    )
                )
            else:
                estimado: Decimal | None
                metodo: str | None
                if anterior is not None and anterior > CERO and variacion is not None:
                    estimado = anterior * variacion
                    metodo = "estacional: mismo mes del año anterior × variación interanual"
                elif promedio is not None:
                    estimado = promedio
                    metodo = f"promedio móvil de los últimos {MESES_BASE} meses completos"
                else:
                    estimado, metodo = None, None
                meses.append(
                    PuntoPronosticoMensual(
                        periodo=codigo,
                        estimado=redondear(estimado, 2),
                        presupuesto=presupuestos.get(codigo),
                        anio_anterior=redondear(anterior, 2),
                        metodo=metodo,
                    )
                )
        return PronosticoMensual(
            meses=meses,
            variacion_interanual=redondear_porcentaje(variacion - UNO if variacion else None),
            promedio_tres_meses=redondear(promedio, 2),
        )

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
            _mes_relativo(anio, mes, -11)[0],
            _mes_relativo(anio, mes, MESES_PRONOSTICO)[0],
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

    # ── 5. Decisiones ─────────────────────────────────────────────────────────

    def _decisiones(
        self,
        consolidado: IndicadoresAgro,
        incumplimientos: IncumplimientosGerencial,
        alertas: AlertasGerencial,
        pronostico: PronosticoGerencial,
        filtros: FiltrosAgro,
        periodo: str,
    ) -> list[DecisionGerencial]:
        consulta = f"?periodo={periodo}"
        if filtros.centros:
            consulta += "&centro=" + ",".join(filtros.centros)
        decisiones: list[DecisionGerencial] = []

        proyectado = _d(consolidado.cumplimiento_proyectado)
        requerida = _d(consolidado.venta_diaria_requerida)
        promedio = _d(consolidado.venta_diaria_promedio)
        if proyectado is not None and proyectado < UNO and requerida is not None:
            decisiones.append(
                DecisionGerencial(
                    prioridad=Severidad.ALTA if proyectado < Decimal("0.9") else Severidad.MEDIA,
                    ambito="cumplimiento",
                    titulo="Cerrar la brecha de la meta del mes",
                    detalle=(
                        f"Al ritmo actual el mes cierra al {_pct(proyectado)}. Hace falta vender "
                        f"{_pesos(requerida)} por día hábil restante, frente a un promedio de "
                        f"{_pesos(promedio)}."
                    ),
                    ruta=f"/agro{consulta}",
                )
            )
        rojos = [f for f in incumplimientos.filas if f.semaforo is Semaforo.ROJO][:3]
        if rojos:
            lista = "; ".join(
                f"{f.nombre} ({_pct(_d(f.cumplimiento))}, "
                f"faltan {_pesos(_d(f.faltante_a_la_fecha))})"
                for f in rojos
            )
            decisiones.append(
                DecisionGerencial(
                    prioridad=Severidad.ALTA,
                    ambito="cumplimiento",
                    titulo=f"Intervenir {incumplimientos.total_rojos} área(s) en rojo",
                    detalle=f"Las de mayor faltante a la fecha: {lista}.",
                    ruta=f"/agro{consulta}&por={rojos[0].eje}",
                )
            )
        bajo_costo = [
            a for a in alertas.precio_costo if a.tipo is TipoAlertaGerencial.PRECIO_BAJO_COSTO
        ]
        if bajo_costo:
            impacto = sum((_d0(a.impacto) for a in bajo_costo), CERO)
            decisiones.append(
                DecisionGerencial(
                    prioridad=Severidad.ALTA,
                    ambito="precios",
                    titulo=(
                        f"Revisar el precio de {len(bajo_costo)} producto(s) vendidos bajo costo"
                    ),
                    detalle=(
                        f"Pérdida estimada frente al último costo de ingreso: {_pesos(impacto)} "
                        f"en el corte. Empezar por {bajo_costo[0].nombre}."
                    ),
                    ruta=f"/agro/costos-margen{consulta}",
                )
            )
        if alertas.margen_negativo:
            impacto = sum((_d0(a.impacto) for a in alertas.margen_negativo), CERO)
            decisiones.append(
                DecisionGerencial(
                    prioridad=Severidad.ALTA,
                    ambito="rentabilidad",
                    titulo=(
                        f"Corregir {alertas.totales['margen_negativo']} producto(s) "
                        "con margen negativo"
                    ),
                    detalle=f"Pierden {_pesos(impacto)} en el corte según el costo de facturación.",
                    ruta=f"/agro/costos-margen{consulta}",
                )
            )
        if alertas.clientes_en_riesgo:
            impacto = sum((_d0(a.impacto) for a in alertas.clientes_en_riesgo), CERO)
            decisiones.append(
                DecisionGerencial(
                    prioridad=Severidad.MEDIA,
                    ambito="clientes",
                    titulo=(
                        f"Contactar {alertas.totales['clientes_en_riesgo']} cliente(s) en riesgo"
                    ),
                    detalle=(
                        f"Llevan más del doble de su intervalo habitual sin comprar; su compra "
                        f"media suma {_pesos(impacto)} por pedido."
                    ),
                    ruta=f"/agro/inteligencia{consulta}",
                )
            )
        if alertas.servicios_baja_frecuencia:
            decisiones.append(
                DecisionGerencial(
                    prioridad=Severidad.MEDIA,
                    ambito="servicios",
                    titulo=(
                        f"Verificar {alertas.totales['servicios_baja_frecuencia']} servicio(s) "
                        "con menos frecuencia"
                    ),
                    detalle=(
                        "Se facturan menos días de lo habitual: confirmar si cayó la demanda o si "
                        "falta facturación. Empezar por "
                        f"{alertas.servicios_baja_frecuencia[0].nombre}."
                    ),
                    ruta=f"/agro/reportes-ventas{consulta}&tipo_item=SERVICIOS",
                )
            )
        if not decisiones:
            decisiones.append(
                DecisionGerencial(
                    prioridad=Severidad.BAJA,
                    ambito="cumplimiento",
                    titulo="Sin acciones urgentes",
                    detalle=(
                        "Ninguna regla disparó una decisión en este corte. Revisar el pronóstico "
                        "para anticipar el cierre."
                    ),
                )
            )
        orden = {Severidad.ALTA: 0, Severidad.MEDIA: 1, Severidad.BAJA: 2}
        decisiones.sort(key=lambda d: orden[d.prioridad])
        return decisiones


class _Miembro:
    __slots__ = ("clave", "nombre")

    def __init__(self, clave: str, nombre: str) -> None:
        self.clave = clave
        self.nombre = nombre


@dataclass
class _Servicio:
    """Acumulador de un servicio: los días en que se facturó, en la base y en el mes."""

    dias_base: set[date] = field(default_factory=set)
    dias_mes: set[date] = field(default_factory=set)
    venta_base: Decimal = CERO
    ultima: date | None = None
