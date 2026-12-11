"""El motor de la inteligencia gerencial, común a Agropecuaria y Carnes.

Recibe entradas **neutras** —el consolidado del corte, la venta por día, las
filas con meta de cada eje, los productos con su costo, las compras de cada
cliente, los ítems a vigilar por frecuencia— y produce la respuesta entera:
diagnóstico, incumplimientos, alertas, pronóstico, rentabilidad y decisiones.
Qué consultas producen esas entradas es asunto de cada unidad
(`inteligencia_gerencial_service` para Agro, `inteligencia_gerencial_carnes_service`
para Carnes); las reglas viven aquí **una sola vez**.

Las reglas son deliberadamente simples. Un gerente tiene que poder rehacer la
cuenta en una servilleta; un modelo que acierta más pero que nadie puede
discutir se convierte en una alarma que la gente aprende a ignorar.
"""

from __future__ import annotations

from calendar import monthrange
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise
from statistics import median
from typing import Protocol

from app.domain.enums import Semaforo
from app.domain.indicadores import (
    dividir,
    margen_porcentaje,
    margen_valor,
    redondear,
    redondear_no_nulo,
    redondear_porcentaje,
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
    IndicadoresGerencial,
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
#: perfil por día de la semana, frecuencia de los ítems y ritmo de compra de
#: los clientes. Tres es el mínimo que amortigua un mes raro y el máximo que
#: todavía describe el negocio de hoy.
MESES_BASE = 3
#: Meses de historia que se leen de una vez: doce para la tendencia más los
#: tres anteriores que necesita la variación interanual del pronóstico.
MESES_HISTORIA = 15
#: Meses que se pronostican después del mes en curso.
MESES_PRONOSTICO = 3

#: Un producto cuya venta por kilo deja menos de este margen sobre el costo de
#: referencia está «al costo»: cualquier merma lo vuelve pérdida.
UMBRAL_CERCA_COSTO = Decimal("0.05")
#: Fracción de la venta total por debajo de la cual un producto, cliente o
#: ítem no entra en rankings ni alertas: evita que un ítem de $20 000 con
#: margen −80 % encabece la lista de problemas.
FRACCION_VENTA_MINIMA = Decimal("0.001")
#: Un ítem cuya frecuencia a la fecha está por debajo de este porcentaje de la
#: habitual se señala.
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


# ── Entradas ──────────────────────────────────────────────────────────────────


class TotalesDia(Protocol):
    """Lo que el motor necesita de la venta de un día. Lo cumplen los
    `TotalesAgro` de agro y los `Totales` de carnes tal cual."""

    @property
    def valor(self) -> Decimal: ...
    @property
    def kilos(self) -> Decimal: ...
    @property
    def costo(self) -> Decimal: ...
    @property
    def costo_completo(self) -> bool: ...


@dataclass(frozen=True, slots=True)
class ProductoGerencial:
    """Un producto del corte con su precio y su costo de referencia por kilo.

    `costo_referencia_kilo` es el costo contra el que se juzga el precio: el
    último costo de ingreso del kardex en Agropecuaria, el costo promedio de
    facturación por kilo en Carnes. `None` si no hay referencia.

    `unidad` es `kg` salvo en los ítems vendidos por unidad (Agropecuaria),
    donde precio y costo de referencia van **por unidad** y `cantidad` son las
    unidades vendidas; `kilos` es cero en ese caso.
    """

    clave: str
    nombre: str
    venta: Decimal
    kilos: Decimal
    venta_por_kilo: Decimal | None
    costo: Decimal | None
    margen_valor: Decimal | None
    margen_porcentaje: Decimal | None
    costo_referencia_kilo: Decimal | None = None
    fecha_costo: date | None = None
    unidad: str = "kg"
    cantidad: Decimal = CERO

    @property
    def medida(self) -> Decimal:
        """Lo vendido en la unidad del producto: kilos, o unidades."""
        return self.cantidad if self.unidad != "kg" else self.kilos


@dataclass(frozen=True, slots=True)
class Movimiento:
    """Una compra (de un cliente) o una venta (de un ítem) en un día."""

    fecha: date
    valor: Decimal


@dataclass(frozen=True, slots=True)
class SerieMiembro:
    """Los movimientos de un cliente o de un ítem, con su nombre."""

    clave: str
    nombre: str
    movimientos: list[Movimiento]


@dataclass(frozen=True, slots=True)
class EjeGerencial:
    """Las filas con meta de un eje (centro, especie, punto de venta…).

    `filas` trae **todas** las filas con presupuesto, verdes incluidas; el
    motor se queda con amarillas y rojas. `con_presupuesto` dice si el eje
    tiene alguna meta cargada: sin ella no es que cumpla, es que no hay vara.
    """

    codigo: str
    filas: list[FilaIncumplimiento]
    con_presupuesto: bool


@dataclass(frozen=True, slots=True)
class RutasGerencial:
    """A qué pantalla manda cada decisión. Ya con la cadena de consulta."""

    cumplimiento: str
    costos: str
    clientes: str
    frecuencia: str


@dataclass(frozen=True, slots=True)
class EtiquetasGerencial:
    """Palabras que cambian entre unidades dentro de los textos del motor."""

    #: «Servicio» en agro, «Producto» en carnes: el sujeto de la alerta de
    #: frecuencia.
    item_frecuencia: str
    #: Cómo se llama el costo de referencia en la alerta de precio.
    costo_referencia: str


@dataclass(slots=True)
class EntradasGerencial:
    unidad: str
    periodo: str
    corte: date
    indicadores: IndicadoresGerencial
    #: Venta por día desde `MESES_HISTORIA` meses atrás hasta el corte.
    historia: Mapping[date, TotalesDia]
    ejes: list[EjeGerencial]
    productos: list[ProductoGerencial]
    clientes: list[SerieMiembro]
    #: Ítems a vigilar por frecuencia, con sus ventas por día en base y mes.
    items_frecuencia: list[SerieMiembro]
    #: `(eje, filas)` a rankear por margen.
    rentabilidad: list[tuple[str, list[FilaRentabilidad]]]
    presupuestos_mensuales: Mapping[str, Decimal]
    rutas: RutasGerencial
    etiquetas: EtiquetasGerencial
    filtros: dict[str, str | None] = field(default_factory=dict)
    #: Venta del **mes completo** del mismo mes del año anterior cuando no hay
    #: detalle diario de ese mes (la «Venta del año anterior» cargada a mano
    #: en Carnes). Es la misma cifra que el tablero usa para «Crecimiento»;
    #: solo se usa si la historia diaria no cubre ese mes.
    venta_mes_anio_anterior: Decimal | None = None


# ── Utilidades ────────────────────────────────────────────────────────────────


def _d(valor: str | Decimal | None) -> Decimal | None:
    if valor is None:
        return None
    return valor if isinstance(valor, Decimal) else Decimal(valor)


def _d0(valor: str | Decimal | None) -> Decimal:
    return _d(valor) or CERO


def primer_dia(anio: int, mes: int) -> date:
    return date(anio, mes, 1)


def ultimo_dia(anio: int, mes: int) -> date:
    return date(anio, mes, monthrange(anio, mes)[1])


def mes_relativo(anio: int, mes: int, desplazamiento: int) -> tuple[int, int]:
    indice = anio * 12 + (mes - 1) + desplazamiento
    return indice // 12, indice % 12 + 1


def codigo_mes(anio: int, mes: int) -> str:
    return f"{anio:04d}-{mes:02d}"


def rango_base(anio: int, mes: int) -> tuple[date, date]:
    """Primer y último día de los `MESES_BASE` meses anteriores al mes dado."""
    a0, m0 = mes_relativo(anio, mes, -MESES_BASE)
    return primer_dia(a0, m0), ultimo_dia(*mes_relativo(anio, mes, -1))


def inicio_historia(anio: int, mes: int) -> date:
    return primer_dia(*mes_relativo(anio, mes, -MESES_HISTORIA))


def _pesos(valor: Decimal | None) -> str:
    if valor is None:
        return "—"
    return f"${valor:,.0f}".replace(",", ".")


def _pct(valor: Decimal | None) -> str:
    if valor is None:
        return "—"
    return f"{valor * 100:.1f} %".replace(".", ",")


@dataclass
class _Suma:
    valor: Decimal = CERO
    kilos: Decimal = CERO
    costo: Decimal = CERO
    costo_completo: bool = True

    def sumar(self, otro: TotalesDia) -> None:
        self.valor += otro.valor
        self.kilos += otro.kilos
        self.costo += otro.costo
        self.costo_completo = self.costo_completo and otro.costo_completo


def _en_rango(historia: Mapping[date, TotalesDia], desde: date, hasta: date) -> _Suma:
    suma = _Suma()
    for fecha, totales in historia.items():
        if desde <= fecha <= hasta:
            suma.sumar(totales)
    return suma


def _hay_datos(historia: Mapping[date, TotalesDia], desde: date, hasta: date) -> bool:
    return any(desde <= fecha <= hasta for fecha in historia)


def _valor_dia(historia: Mapping[date, TotalesDia], dia: date) -> Decimal:
    totales = historia.get(dia)
    return totales.valor if totales is not None else CERO


# ── Motor ─────────────────────────────────────────────────────────────────────


def armar_inteligencia(entradas: EntradasGerencial) -> RespuestaInteligenciaGerencial:
    anio, mes = (int(parte) for parte in entradas.periodo.split("-"))
    corte = entradas.corte
    venta_total = _d0(entradas.indicadores.venta)
    venta_minima = venta_total * FRACCION_VENTA_MINIMA

    diagnostico = _diagnostico(
        entradas.indicadores,
        entradas.historia,
        anio,
        mes,
        corte,
        venta_mes_anio_anterior=entradas.venta_mes_anio_anterior,
    )
    incumplimientos = _incumplimientos(entradas.ejes)
    pronostico = _pronostico(
        entradas.indicadores, entradas.historia, entradas.presupuestos_mensuales, anio, mes, corte
    )
    alertas = _alertas(entradas, anio, mes, corte, venta_minima)
    rentabilidad = [_ranking(eje, filas, venta_minima) for eje, filas in entradas.rentabilidad]
    decisiones = _decisiones(
        entradas.indicadores, incumplimientos, alertas, entradas.rutas, entradas.etiquetas
    )
    return RespuestaInteligenciaGerencial(
        unidad=entradas.unidad,
        periodo=entradas.periodo,
        fecha_corte=corte,
        diagnostico=diagnostico,
        incumplimientos=incumplimientos,
        alertas=alertas,
        rentabilidad=rentabilidad,
        pronostico=pronostico,
        decisiones=decisiones,
        filtros=entradas.filtros,
    )


# ── 1 y 2. Diagnóstico ────────────────────────────────────────────────────────


def _diagnostico(
    consolidado: IndicadoresGerencial,
    historia: Mapping[date, TotalesDia],
    anio: int,
    mes: int,
    corte: date,
    *,
    venta_mes_anio_anterior: Decimal | None = None,
) -> DiagnosticoGerencial:
    venta = _d0(consolidado.venta)
    kilos = _d0(consolidado.kilos)
    margen_pct = _d(consolidado.margen_porcentaje)

    mes_anterior = _comparacion(
        historia, *mes_relativo(anio, mes, -1), corte.day, venta, kilos, margen_pct
    )
    anio_anterior = _comparacion(historia, anio - 1, mes, corte.day, venta, kilos, margen_pct)
    if anio_anterior is None and venta_mes_anio_anterior is not None:
        anio_anterior = _comparacion_mes_completo(
            anio - 1, mes, venta_mes_anio_anterior, _d(consolidado.proyeccion)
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
            motivos.append(f"Cumplimiento {_pct(cumplimiento)} frente a un ideal de {_pct(ideal)}.")
        else:
            motivos.append("Sin presupuesto capturado: no hay vara de cumplimiento.")
        if proyectado is not None and proyectado < UNO and estado is EstadoGeneral.BIEN:
            estado = EstadoGeneral.ATENCION
            motivos.append(f"Al ritmo actual el mes cerraría al {_pct(proyectado)} de la meta.")
        if margen_pct is None:
            motivos.append("Utilidad bruta no calculable: hay líneas sin costo en el corte.")
        elif margen_pct < CERO:
            estado = EstadoGeneral.CRITICO
            motivos.append(
                f"Utilidad bruta negativa: {_pct(margen_pct)}. Se está perdiendo dinero."
            )
        else:
            motivos.append(f"Utilidad bruta {_pct(margen_pct)} sobre la venta sin impuesto.")
        for etiqueta, comparacion in (
            ("mes anterior", mes_anterior),
            ("mismo mes del año anterior", anio_anterior),
        ):
            if comparacion is None:
                continue
            if comparacion.variacion_venta is not None:
                variacion = _d0(comparacion.variacion_venta)
                signo = "+" if variacion >= CERO else ""
                if comparacion.base == "mes_completo":
                    motivos.append(
                        f"Cierre proyectado {signo}{_pct(variacion)} frente al {etiqueta} "
                        "completo (venta histórica cargada a mano)."
                    )
                else:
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

    return DiagnosticoGerencial(
        estado=estado,
        titular=_titular(estado, consolidado, margen_pct),
        motivos=motivos,
        indicadores=consolidado,
        mes_anterior=mes_anterior,
        anio_anterior=anio_anterior,
    )


def _titular(
    estado: EstadoGeneral, consolidado: IndicadoresGerencial, margen_pct: Decimal | None
) -> str:
    if estado is EstadoGeneral.SIN_DATOS:
        return "Sin venta cargada en este corte."
    partes = [f"Venta {_pesos(_d(consolidado.venta))}"]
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
    historia: Mapping[date, TotalesDia],
    anio: int,
    mes: int,
    dia_corte: int,
    venta_actual: Decimal,
    kilos_actual: Decimal,
    margen_actual: Decimal | None,
) -> ComparacionPeriodo | None:
    desde = primer_dia(anio, mes)
    hasta = date(anio, mes, min(dia_corte, monthrange(anio, mes)[1]))
    if not _hay_datos(historia, desde, ultimo_dia(anio, mes)):
        return None
    totales = _en_rango(historia, desde, hasta)
    m_valor = margen_valor(totales.valor, totales.costo, costo_completo=totales.costo_completo)
    m_pct = margen_porcentaje(totales.valor, totales.costo, costo_completo=totales.costo_completo)
    puntos = margen_actual - m_pct if margen_actual is not None and m_pct is not None else None
    return ComparacionPeriodo(
        periodo=codigo_mes(anio, mes),
        desde=desde,
        hasta=hasta,
        venta=redondear_no_nulo(totales.valor, 2),
        kilos=redondear_no_nulo(totales.kilos, 3),
        margen_valor=redondear(m_valor, 2),
        margen_porcentaje=redondear_porcentaje(m_pct),
        variacion_venta=redondear_porcentaje(dividir(venta_actual - totales.valor, totales.valor)),
        variacion_kilos=redondear_porcentaje(dividir(kilos_actual - totales.kilos, totales.kilos)),
        variacion_margen_puntos=redondear_porcentaje(puntos),
    )


def _comparacion_mes_completo(
    anio: int, mes: int, venta_mes: Decimal, proyeccion_actual: Decimal | None
) -> ComparacionPeriodo | None:
    """El mismo mes del año anterior cuando solo se conoce su total mensual.

    Sin detalle diario no hay «mismo día» que comparar, así que la variación
    enfrenta el **cierre proyectado** del mes actual contra el mes completo
    anterior: es la misma lectura que el «Crecimiento» del tablero, y se marca
    con `base = mes_completo` para que la pantalla lo diga.
    """
    if venta_mes <= CERO:
        return None
    return ComparacionPeriodo(
        periodo=codigo_mes(anio, mes),
        desde=primer_dia(anio, mes),
        hasta=ultimo_dia(anio, mes),
        venta=redondear_no_nulo(venta_mes, 2),
        kilos=CERO,
        variacion_venta=(
            redondear_porcentaje(dividir(proyeccion_actual - venta_mes, venta_mes))
            if proyeccion_actual is not None
            else None
        ),
        base="mes_completo",
    )


# ── 3. Incumplimientos ────────────────────────────────────────────────────────


def fila_incumplimiento(
    eje: str,
    clave: str,
    nombre: str,
    *,
    venta: Decimal,
    presupuesto: Decimal,
    cumplimiento: Decimal | None,
    ideal: Decimal | None,
    brecha: Decimal | None,
    proyeccion: Decimal | None,
    cumplimiento_proyectado: Decimal | None,
    venta_diaria_requerida: Decimal | None,
    semaforo: Semaforo,
) -> FilaIncumplimiento:
    """Construye la fila con el faltante: `presupuesto × ideal − venta`, nunca negativo."""
    esperado = presupuesto * ideal if ideal is not None else presupuesto
    return FilaIncumplimiento(
        eje=eje,
        clave=clave,
        nombre=nombre,
        venta=redondear_no_nulo(venta, 2),
        presupuesto=redondear_no_nulo(presupuesto, 2),
        cumplimiento=redondear_porcentaje(cumplimiento) or CERO,
        ideal=redondear_porcentaje(ideal),
        brecha=redondear_porcentaje(brecha),
        faltante_a_la_fecha=redondear_no_nulo(max(esperado - venta, CERO), 2),
        proyeccion=redondear(proyeccion, 2),
        cumplimiento_proyectado=redondear_porcentaje(cumplimiento_proyectado),
        venta_diaria_requerida=redondear(venta_diaria_requerida, 2),
        semaforo=semaforo,
    )


def _incumplimientos(ejes: list[EjeGerencial]) -> IncumplimientosGerencial:
    filas = [
        fila
        for eje in ejes
        if eje.con_presupuesto
        for fila in eje.filas
        if fila.semaforo in (Semaforo.ROJO, Semaforo.AMARILLO)
    ]
    filas.sort(key=lambda f: (-_d0(f.faltante_a_la_fecha), f.nombre))
    return IncumplimientosGerencial(
        ejes=[eje.codigo for eje in ejes],
        ejes_sin_presupuesto=[eje.codigo for eje in ejes if not eje.con_presupuesto],
        filas=filas,
        total_rojos=sum(1 for f in filas if f.semaforo is Semaforo.ROJO),
        total_amarillos=sum(1 for f in filas if f.semaforo is Semaforo.AMARILLO),
    )


# ── 4. Alertas ────────────────────────────────────────────────────────────────


def _alertas(
    entradas: EntradasGerencial, anio: int, mes: int, corte: date, venta_minima: Decimal
) -> AlertasGerencial:
    desde_base, hasta_base = rango_base(anio, mes)
    precio_costo = _alertas_precio_costo(
        entradas.productos, venta_minima, entradas.etiquetas.costo_referencia
    )
    margen_negativo = _alertas_margen_negativo(entradas.productos, venta_minima)
    clientes = _alertas_clientes(entradas.clientes, corte, venta_minima)
    frecuencia = _alertas_frecuencia(
        entradas.items_frecuencia,
        entradas.historia,
        desde_base,
        hasta_base,
        primer_dia(anio, mes),
        corte,
        entradas.etiquetas.item_frecuencia,
    )
    return AlertasGerencial(
        precio_costo=precio_costo[:TOPE_LISTA],
        margen_negativo=margen_negativo[:TOPE_LISTA],
        clientes_en_riesgo=clientes[:TOPE_LISTA],
        baja_frecuencia=frecuencia[:TOPE_LISTA],
        totales={
            "precio_costo": len(precio_costo),
            "margen_negativo": len(margen_negativo),
            "clientes_en_riesgo": len(clientes),
            "baja_frecuencia": len(frecuencia),
        },
        base={
            "periodo_base": (
                f"{codigo_mes(*mes_relativo(anio, mes, -MESES_BASE))} a "
                f"{codigo_mes(*mes_relativo(anio, mes, -1))}"
            ),
            "venta_minima": str(redondear_no_nulo(venta_minima, 2)),
            "umbral_cerca_costo": str(UMBRAL_CERCA_COSTO),
            "umbral_frecuencia": str(UMBRAL_FRECUENCIA),
            "factor_riesgo_cliente": str(FACTOR_RIESGO),
            "costo_referencia": entradas.etiquetas.costo_referencia,
        },
    )


def _alertas_precio_costo(
    productos: Iterable[ProductoGerencial], venta_minima: Decimal, costo_referencia: str
) -> list[AlertaGerencial]:
    alertas: list[AlertaGerencial] = []
    for fila in productos:
        precio, costo = fila.venta_por_kilo, fila.costo_referencia_kilo
        if precio is None or costo is None or costo <= CERO or fila.venta < venta_minima:
            continue
        margen_sobre_costo = (precio - costo) / costo
        um = fila.unidad
        if precio < costo:
            tipo, severidad = TipoAlertaGerencial.PRECIO_BAJO_COSTO, Severidad.ALTA
            titulo = f"Se vende por debajo del {costo_referencia}"
            detalle = (
                f"Precio {_pesos(precio)}/{um} frente a un {costo_referencia} de "
                f"{_pesos(costo)}/{um} ({_pct(margen_sobre_costo)})."
            )
        elif margen_sobre_costo < UMBRAL_CERCA_COSTO:
            tipo, severidad = TipoAlertaGerencial.PRECIO_CERCA_COSTO, Severidad.MEDIA
            titulo = "Precio al costo"
            detalle = (
                f"Precio {_pesos(precio)}/{um} deja solo {_pct(margen_sobre_costo)} sobre el "
                f"{costo_referencia} de {_pesos(costo)}/{um}."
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
                impacto=redondear_no_nulo((costo - precio) * fila.medida, 2),
                fecha=fila.fecha_costo,
                unidad=um,
            )
        )
    alertas.sort(key=lambda a: (a.severidad is not Severidad.ALTA, -_d0(a.impacto)))
    return alertas


def _alertas_margen_negativo(
    productos: Iterable[ProductoGerencial], venta_minima: Decimal
) -> list[AlertaGerencial]:
    alertas: list[AlertaGerencial] = []
    for fila in productos:
        margen = fila.margen_valor
        if margen is None or margen >= CERO or fila.venta < venta_minima:
            continue
        alertas.append(
            AlertaGerencial(
                tipo=TipoAlertaGerencial.MARGEN_NEGATIVO,
                severidad=Severidad.ALTA,
                clave=fila.clave,
                nombre=fila.nombre,
                titulo="Utilidad bruta negativa en el corte",
                detalle=(
                    f"Vendió {_pesos(fila.venta)} con costo de facturación "
                    f"{_pesos(fila.costo)}: pierde {_pesos(-margen)} "
                    f"({_pct(fila.margen_porcentaje)})."
                ),
                valor=redondear_no_nulo(fila.venta, 2),
                referencia=redondear(fila.costo, 2),
                variacion=redondear_porcentaje(fila.margen_porcentaje),
                impacto=redondear_no_nulo(-margen, 2),
            )
        )
    alertas.sort(key=lambda a: -_d0(a.impacto))
    return alertas


def _alertas_clientes(
    clientes: Iterable[SerieMiembro], corte: date, venta_minima: Decimal
) -> list[AlertaGerencial]:
    """Clientes que llevan más del doble de su intervalo habitual sin comprar.

    El intervalo habitual es la mediana de los días entre compras del cliente
    en la ventana leída. Un cliente semanal que lleva dieciséis días sin pedido
    está en riesgo; uno que compra cada mes y lleva dieciséis, no. Por eso no
    sirve «no compró este mes»: el día 2 de cada mes casi nadie ha comprado.
    """
    alertas: list[AlertaGerencial] = []
    for cliente in clientes:
        dias = sorted({m.fecha for m in cliente.movimientos if m.valor > CERO})
        venta = sum((m.valor for m in cliente.movimientos), CERO)
        if len(dias) < COMPRAS_MINIMAS or venta < venta_minima:
            continue
        habitual = Decimal(str(median((b - a).days for a, b in pairwise(dias))))
        sin_comprar = (corte - dias[-1]).days
        limite = max(habitual * FACTOR_RIESGO, Decimal(DIAS_RIESGO_MINIMO))
        if sin_comprar <= limite:
            continue
        compra_media = venta / len(dias)
        alertas.append(
            AlertaGerencial(
                tipo=TipoAlertaGerencial.CLIENTE_EN_RIESGO,
                severidad=Severidad.ALTA if sin_comprar > limite * 2 else Severidad.MEDIA,
                clave=cliente.clave,
                nombre=cliente.nombre,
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


def _alertas_frecuencia(
    items: Iterable[SerieMiembro],
    historia: Mapping[date, TotalesDia],
    desde_base: date,
    hasta_base: date,
    desde_mes: date,
    corte: date,
    sujeto: str,
) -> list[AlertaGerencial]:
    """Ítems que se están vendiendo menos días de los habituales.

    La frecuencia de un ítem es la fracción de los días de venta de la
    compañía en que ese ítem se facturó. Comparar fracciones y no días
    absolutos hace que un mes al día 10 se compare con justicia contra el
    trimestre: lo esperado a la fecha es la frecuencia habitual por los días de
    venta que lleva el mes.
    """
    dias_base = sum(
        1 for f, t in historia.items() if desde_base <= f <= hasta_base and t.valor > CERO
    )
    dias_mes = sum(1 for f, t in historia.items() if desde_mes <= f <= corte and t.valor > CERO)
    if dias_base == 0 or dias_mes == 0:
        return []

    alertas: list[AlertaGerencial] = []
    for item in items:
        en_base = {m.fecha for m in item.movimientos if desde_base <= m.fecha <= hasta_base}
        en_mes = {m.fecha for m in item.movimientos if desde_mes <= m.fecha <= corte}
        if len(en_base) < COMPRAS_MINIMAS:
            continue
        ultima = max((m.fecha for m in item.movimientos), default=None)
        if ultima is None:
            continue
        frecuencia_normal = Decimal(len(en_base)) / Decimal(dias_base)
        esperados = frecuencia_normal * Decimal(dias_mes)
        actuales = Decimal(len(en_mes))
        razon = dividir(actuales, esperados)
        if esperados < UNO or razon is None or razon >= UMBRAL_FRECUENCIA:
            continue
        venta_base = sum(
            (m.valor for m in item.movimientos if desde_base <= m.fecha <= hasta_base), CERO
        )
        venta_media_dia = venta_base / Decimal(len(en_base))
        alertas.append(
            AlertaGerencial(
                tipo=TipoAlertaGerencial.BAJA_FRECUENCIA,
                severidad=Severidad.ALTA if actuales == CERO else Severidad.MEDIA,
                clave=item.clave,
                nombre=item.nombre,
                titulo=f"{sujeto} con menos frecuencia de la habitual",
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


# ── Rentabilidad ──────────────────────────────────────────────────────────────


def _ranking(eje: str, filas: list[FilaRentabilidad], venta_minima: Decimal) -> RankingRentabilidad:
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


# ── 6. Pronóstico ─────────────────────────────────────────────────────────────


def _pronostico(
    consolidado: IndicadoresGerencial,
    historia: Mapping[date, TotalesDia],
    presupuestos: Mapping[str, Decimal],
    anio: int,
    mes: int,
    corte: date,
) -> PronosticoGerencial:
    diario = _pronostico_diario(consolidado, historia, anio, mes, corte)
    mensual = _pronostico_mensual(historia, presupuestos, anio, mes, corte, diario)
    return PronosticoGerencial(diario=diario, mensual=mensual)


def _perfil_semanal(
    historia: Mapping[date, TotalesDia], anio: int, mes: int
) -> tuple[dict[int, Decimal], list[str]]:
    """Venta media por día de la semana en los `MESES_BASE` meses anteriores.

    Cuenta **todos** los días del calendario, también los que no vendieron: un
    domingo sin venta es información sobre los domingos, no un hueco.
    """
    suma: defaultdict[int, Decimal] = defaultdict(Decimal)
    cuenta: defaultdict[int, int] = defaultdict(int)
    base: list[str] = []
    for k in range(MESES_BASE, 0, -1):
        a, m = mes_relativo(anio, mes, -k)
        desde, hasta = primer_dia(a, m), ultimo_dia(a, m)
        if not _hay_datos(historia, desde, hasta):
            continue
        base.append(codigo_mes(a, m))
        dia = desde
        while dia <= hasta:
            cuenta[dia.weekday()] += 1
            suma[dia.weekday()] += _valor_dia(historia, dia)
            dia += timedelta(days=1)
    return {w: suma[w] / Decimal(cuenta[w]) for w in cuenta if cuenta[w] > 0}, base


def _pronostico_diario(
    consolidado: IndicadoresGerencial,
    historia: Mapping[date, TotalesDia],
    anio: int,
    mes: int,
    corte: date,
) -> PronosticoDiario:
    perfil, base = _perfil_semanal(historia, anio, mes)
    ultimo = ultimo_dia(anio, mes)
    presupuesto = _d(consolidado.presupuesto)
    dias_del_mes = Decimal(ultimo.day)

    venta_a_la_fecha = CERO
    esperado_a_la_fecha = CERO
    dia = primer_dia(anio, mes)
    while dia <= corte:
        venta_a_la_fecha += _valor_dia(historia, dia)
        esperado_a_la_fecha += perfil.get(dia.weekday(), CERO)
        dia += timedelta(days=1)

    factor: Decimal | None = None
    if perfil and esperado_a_la_fecha > CERO and corte.day >= DIAS_MINIMOS_NIVEL:
        factor = min(
            max(venta_a_la_fecha / esperado_a_la_fecha, FACTOR_NIVEL_MINIMO), FACTOR_NIVEL_MAXIMO
        )
    elif perfil:
        factor = UNO

    cierre_lineal = _d(consolidado.proyeccion)
    puntos: list[PuntoPronosticoDiario] = []
    acumulado = CERO
    dia = primer_dia(anio, mes)
    while dia <= ultimo:
        real: Decimal | None = None
        estimado: Decimal | None = None
        if dia <= corte:
            real = _valor_dia(historia, dia)
            acumulado += real
        elif factor is not None:
            estimado = perfil.get(dia.weekday(), CERO) * factor
            acumulado += estimado
        elif cierre_lineal is not None:
            # Sin historia: reparte la proyección lineal del resumen entre los
            # días que faltan, para que la curva llegue a alguna parte.
            restantes = Decimal(ultimo.day - corte.day)
            estimado = max(cierre_lineal - venta_a_la_fecha, CERO) / restantes
            acumulado += estimado
        meta = presupuesto * Decimal(dia.day) / dias_del_mes if presupuesto is not None else None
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
        cierre_estimado=redondear_no_nulo(acumulado, 2),
        cierre_lineal=redondear(cierre_lineal, 2),
        presupuesto=redondear(presupuesto, 2),
        cumplimiento_estimado=redondear_porcentaje(dividir(acumulado, presupuesto)),
        venta_diaria_requerida=consolidado.venta_diaria_requerida,
        factor_nivel=redondear(factor, 4),
        base=base,
        metodo=metodo,
    )


def _pronostico_mensual(
    historia: Mapping[date, TotalesDia],
    presupuestos: Mapping[str, Decimal],
    anio: int,
    mes: int,
    corte: date,
    diario: PronosticoDiario,
) -> PronosticoMensual:
    def real_de(a: int, m: int) -> Decimal | None:
        desde, hasta = primer_dia(a, m), ultimo_dia(a, m)
        if not _hay_datos(historia, desde, hasta):
            return None
        return _en_rango(historia, desde, min(hasta, corte)).valor

    ultimos = [mes_relativo(anio, mes, -k) for k in range(1, MESES_BASE + 1)]
    actuales = [real_de(a, m) for a, m in ultimos]
    pasados = [real_de(a - 1, m) for a, m in ultimos]
    variacion: Decimal | None = None
    if all(v is not None for v in actuales) and all(v is not None and v > CERO for v in pasados):
        variacion = sum((v or CERO for v in actuales), CERO) / sum(
            (v or CERO for v in pasados), CERO
        )
    con_dato = [v for v in actuales if v is not None]
    promedio = sum(con_dato, CERO) / Decimal(len(con_dato)) if con_dato else None

    meses: list[PuntoPronosticoMensual] = []
    for k in range(-11, MESES_PRONOSTICO + 1):
        a, m = mes_relativo(anio, mes, k)
        codigo = codigo_mes(a, m)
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


# ── 5. Decisiones ─────────────────────────────────────────────────────────────


def _decisiones(
    consolidado: IndicadoresGerencial,
    incumplimientos: IncumplimientosGerencial,
    alertas: AlertasGerencial,
    rutas: RutasGerencial,
    etiquetas: EtiquetasGerencial,
) -> list[DecisionGerencial]:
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
                ruta=rutas.cumplimiento,
            )
        )
    rojos = [f for f in incumplimientos.filas if f.semaforo is Semaforo.ROJO][:3]
    if rojos:
        lista = "; ".join(
            f"{f.nombre} ({_pct(_d(f.cumplimiento))}, faltan {_pesos(_d(f.faltante_a_la_fecha))})"
            for f in rojos
        )
        decisiones.append(
            DecisionGerencial(
                prioridad=Severidad.ALTA,
                ambito="cumplimiento",
                titulo=f"Intervenir {incumplimientos.total_rojos} área(s) en rojo",
                detalle=f"Las de mayor faltante a la fecha: {lista}.",
                ruta=rutas.cumplimiento,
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
                titulo=(f"Revisar el precio de {len(bajo_costo)} producto(s) vendidos bajo costo"),
                detalle=(
                    f"Pérdida estimada frente al {etiquetas.costo_referencia}: "
                    f"{_pesos(impacto)} en el corte. Empezar por {bajo_costo[0].nombre}."
                ),
                ruta=rutas.costos,
            )
        )
    elif alertas.precio_costo:
        decisiones.append(
            DecisionGerencial(
                prioridad=Severidad.MEDIA,
                ambito="precios",
                titulo=f"Revisar {alertas.totales['precio_costo']} producto(s) vendidos al costo",
                detalle=(
                    f"Dejan menos del {_pct(UMBRAL_CERCA_COSTO)} sobre el "
                    f"{etiquetas.costo_referencia}. Empezar por {alertas.precio_costo[0].nombre}."
                ),
                ruta=rutas.costos,
            )
        )
    if alertas.margen_negativo:
        impacto = sum((_d0(a.impacto) for a in alertas.margen_negativo), CERO)
        decisiones.append(
            DecisionGerencial(
                prioridad=Severidad.ALTA,
                ambito="rentabilidad",
                titulo=(
                    f"Corregir {alertas.totales['margen_negativo']} producto(s) con margen negativo"
                ),
                detalle=f"Pierden {_pesos(impacto)} en el corte según el costo de facturación.",
                ruta=rutas.costos,
            )
        )
    if alertas.clientes_en_riesgo:
        impacto = sum((_d0(a.impacto) for a in alertas.clientes_en_riesgo), CERO)
        decisiones.append(
            DecisionGerencial(
                prioridad=Severidad.MEDIA,
                ambito="clientes",
                titulo=(f"Contactar {alertas.totales['clientes_en_riesgo']} cliente(s) en riesgo"),
                detalle=(
                    f"Llevan más del doble de su intervalo habitual sin comprar; su compra "
                    f"media suma {_pesos(impacto)} por pedido."
                ),
                ruta=rutas.clientes,
            )
        )
    if alertas.baja_frecuencia:
        sujeto = etiquetas.item_frecuencia.lower()
        decisiones.append(
            DecisionGerencial(
                prioridad=Severidad.MEDIA,
                ambito="frecuencia",
                titulo=(
                    f"Verificar {alertas.totales['baja_frecuencia']} {sujeto}(s) "
                    "con menos frecuencia"
                ),
                detalle=(
                    "Se facturan menos días de lo habitual: confirmar si cayó la demanda o si "
                    "falta facturación. Empezar por "
                    f"{alertas.baja_frecuencia[0].nombre}."
                ),
                ruta=rutas.frecuencia,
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
