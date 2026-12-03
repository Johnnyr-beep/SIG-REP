"""Esquemas de `GET /agro/inteligencia-gerencial`.

La pantalla existe para que la gerencia conteste seis preguntas en cinco
minutos, y la respuesta está organizada por esas preguntas y no por tablas de
la base:

1. ¿Cómo está realmente la empresa?           → `diagnostico`
2. ¿Estamos ganando o perdiendo dinero?       → `diagnostico` (margen y su tendencia)
3. ¿Qué áreas incumplen sus objetivos?        → `incumplimientos`
4. ¿Dónde hay problemas que requieren intervención? → `alertas`
5. ¿Qué decisiones debemos tomar hoy?         → `decisiones`
6. ¿Qué puede pasar si seguimos así?          → `pronostico`

Las convenciones son las del resto del contrato: importes como `string`,
porcentajes como fracción decimal y lo indefinido como `null`, nunca `0`. Cada
bloque dice de dónde sale (`metodo`, `base`) porque un número sin origen es
justo lo que SIGREP viene a evitar.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Literal

from pydantic import Field

from app.domain.enums import Semaforo
from app.schemas.common import DecimalStr, EsquemaBase

# ── 1 y 2. Diagnóstico ────────────────────────────────────────────────────────


class EstadoGeneral(StrEnum):
    """La lectura de un vistazo. Sale de reglas explícitas, ver `motivos`."""

    BIEN = "bien"
    ATENCION = "atencion"
    CRITICO = "critico"
    SIN_DATOS = "sin_datos"


class IndicadoresGerencial(EsquemaBase):
    """El consolidado del corte, **siempre en pesos**, común a las dos unidades.

    Es el subconjunto de `IndicadoresAgro` y de `FilaIndicadores` (carnes) que
    la lectura gerencial necesita. Las dos unidades lo llenan desde su propio
    resumen; la pantalla es una sola.
    """

    venta: DecimalStr
    kilos: DecimalStr
    presupuesto: DecimalStr | None = None
    cumplimiento: DecimalStr | None = None
    ideal: DecimalStr | None = None
    brecha: DecimalStr | None = None
    semaforo: Semaforo = Semaforo.SIN_PRESUPUESTO
    proyeccion: DecimalStr | None = None
    cumplimiento_proyectado: DecimalStr | None = None
    venta_diaria_promedio: DecimalStr | None = None
    venta_diaria_requerida: DecimalStr | None = None
    dias_habiles: DecimalStr | None = None
    dias_trabajados: DecimalStr | None = None
    margen_valor: DecimalStr | None = None
    margen_porcentaje: DecimalStr | None = None


class ComparacionPeriodo(EsquemaBase):
    """La venta y el margen de otro corte comparable, y la variación contra él.

    El corte comparable es **el mismo día del mes**: noviembre al 18 se compara
    con octubre al 18 y con noviembre del año pasado al 18. Comparar un mes
    corrido contra uno completo diría que vamos mal todos los días menos el
    último.
    """

    periodo: str
    desde: date
    hasta: date
    venta: DecimalStr
    kilos: DecimalStr
    margen_valor: DecimalStr | None = None
    margen_porcentaje: DecimalStr | None = None
    #: `venta_actual / venta_comparable − 1`. `null` si la comparable es cero.
    variacion_venta: DecimalStr | None = None
    variacion_kilos: DecimalStr | None = None
    #: Diferencia en **puntos** de margen (`margen_actual − margen_comparable`).
    variacion_margen_puntos: DecimalStr | None = None
    #: Cómo se comparó. `mismo_dia`: el corte contra el mismo día del período
    #: comparable, con detalle diario. `mes_completo`: el período comparable no
    #: tiene detalle diario (solo el total del mes cargado en «Venta del año
    #: anterior»), así que `venta` es el mes entero y `variacion_venta` compara
    #: el **cierre proyectado** del mes actual contra él, igual que el
    #: «Crecimiento» del tablero. Sin kilos ni margen en ese caso.
    base: Literal["mismo_dia", "mes_completo"] = "mismo_dia"


class DiagnosticoGerencial(EsquemaBase):
    estado: EstadoGeneral
    #: Una frase: «Vamos al 92 % del ideal con margen del 18 %».
    titular: str
    #: Por qué el estado es el que es, una razón por línea. Son las reglas que
    #: se aplicaron, escritas; la pantalla las enseña y nadie tiene que adivinar.
    motivos: list[str]
    #: El consolidado del corte, en pesos (venta, margen, cumplimiento, ideal,
    #: proyección, venta diaria requerida…).
    indicadores: IndicadoresGerencial
    mes_anterior: ComparacionPeriodo | None = None
    anio_anterior: ComparacionPeriodo | None = None


# ── 3. Incumplimientos ────────────────────────────────────────────────────────


class FilaIncumplimiento(EsquemaBase):
    """Un miembro por debajo de su ideal, con lo que le falta en pesos."""

    eje: str
    clave: str
    nombre: str
    venta: DecimalStr
    presupuesto: DecimalStr
    cumplimiento: DecimalStr
    ideal: DecimalStr | None = None
    brecha: DecimalStr | None = None
    #: `presupuesto × ideal − venta`: los pesos que debería llevar y no lleva.
    faltante_a_la_fecha: DecimalStr
    proyeccion: DecimalStr | None = None
    cumplimiento_proyectado: DecimalStr | None = None
    venta_diaria_requerida: DecimalStr | None = None
    semaforo: Semaforo


class IncumplimientosGerencial(EsquemaBase):
    #: Ejes revisados, en el orden en que se revisaron (centro, especie, tipo
    #: comercial, vendedor). Si un eje no tiene presupuesto cargado, no aparece
    #: en `filas` y sí en `ejes_sin_presupuesto`: no es que cumpla, es que no
    #: hay vara.
    ejes: list[str]
    ejes_sin_presupuesto: list[str]
    #: Solo amarillos y rojos, ordenados por `faltante_a_la_fecha` descendente.
    filas: list[FilaIncumplimiento]
    total_rojos: int
    total_amarillos: int


# ── 4. Alertas ────────────────────────────────────────────────────────────────


class TipoAlertaGerencial(StrEnum):
    PRECIO_BAJO_COSTO = "precio_bajo_costo"
    PRECIO_CERCA_COSTO = "precio_cerca_costo"
    MARGEN_NEGATIVO = "margen_negativo"
    CLIENTE_EN_RIESGO = "cliente_en_riesgo"
    #: Un ítem que se factura menos días de lo habitual: los servicios en
    #: Agropecuaria, cualquier producto en Carnes.
    BAJA_FRECUENCIA = "baja_frecuencia"


class Severidad(StrEnum):
    ALTA = "alta"
    MEDIA = "media"
    BAJA = "baja"


class AlertaGerencial(EsquemaBase):
    """Una señal concreta sobre un miembro, con la cifra que la dispara.

    `valor` y `referencia` son los dos números de la comparación —precio y
    costo, días sin compra y días habituales, frecuencia actual y normal— y
    `impacto` lo que está en juego en pesos cuando se puede estimar.
    """

    tipo: TipoAlertaGerencial
    severidad: Severidad
    clave: str
    nombre: str
    titulo: str
    detalle: str
    valor: DecimalStr | None = None
    referencia: DecimalStr | None = None
    variacion: DecimalStr | None = None
    impacto: DecimalStr | None = None
    fecha: date | None = None
    #: En las alertas de precio: la unidad de `valor` y `referencia` (`kg`, o
    #: `und` en los ítems que Agropecuaria vende por unidad).
    unidad: str | None = None


class AlertasGerencial(EsquemaBase):
    precio_costo: list[AlertaGerencial]
    margen_negativo: list[AlertaGerencial]
    clientes_en_riesgo: list[AlertaGerencial]
    baja_frecuencia: list[AlertaGerencial]
    #: Cuántas se calcularon antes de recortar cada lista a su tope.
    totales: dict[str, int]
    #: Qué se consideró «normal» y desde cuándo, para que la alerta se pueda
    #: discutir con el número en la mano.
    base: dict[str, str]


# ── Rentabilidad ──────────────────────────────────────────────────────────────


class FilaRentabilidad(EsquemaBase):
    clave: str
    nombre: str
    venta: DecimalStr
    kilos: DecimalStr
    #: `KG` salvo en los ítems que Agropecuaria vende por unidad: ahí `kilos`
    #: es cero y `cantidad` son las unidades vendidas.
    unidad_medida: str = "KG"
    cantidad: DecimalStr | None = None
    margen_valor: DecimalStr | None = None
    margen_porcentaje: DecimalStr | None = None
    participacion: DecimalStr | None = None


class RankingRentabilidad(EsquemaBase):
    """Los que más y los que menos margen dejan, en un eje."""

    eje: str
    #: Por `margen_valor` descendente.
    mejores: list[FilaRentabilidad]
    #: Por `margen_porcentaje` ascendente, entre los que superan la venta mínima
    #: (`venta_minima`): un producto de $20 000 con margen −80 % no es el
    #: problema de nadie.
    peores: list[FilaRentabilidad]
    venta_minima: DecimalStr
    #: Miembros sin margen calculable (alguna línea sin costo). Se dicen, no se
    #: esconden: son los que **no se pudieron** rankear.
    sin_margen: int


# ── 6. Pronóstico ─────────────────────────────────────────────────────────────


class PuntoPronosticoDiario(EsquemaBase):
    fecha: date
    #: Venta real del día; `null` desde el día siguiente al corte.
    real: DecimalStr | None = None
    #: Venta estimada; `null` hasta el corte.
    estimado: DecimalStr | None = None
    #: Acumulado real + estimado hasta ese día.
    acumulado: DecimalStr
    #: Meta acumulada lineal (`presupuesto × día / días del mes`), `null` sin meta.
    meta_acumulada: DecimalStr | None = None


class PronosticoDiario(EsquemaBase):
    """El cierre del mes día a día, por perfil de día de la semana.

    El método es deliberadamente simple y explicable: la venta media de cada
    día de la semana en los meses de `base`, reescalada por cómo viene **este**
    mes hasta el corte (`factor_nivel`). Un lunes de este mes se parece más a
    los lunes de los últimos meses que al promedio de todos los días.
    """

    dias: list[PuntoPronosticoDiario]
    venta_a_la_fecha: DecimalStr
    cierre_estimado: DecimalStr
    #: La proyección lineal del resumen (`venta diaria promedio × días hábiles`),
    #: para leer las dos juntas: cuando difieren mucho, el mes no es uniforme.
    cierre_lineal: DecimalStr | None = None
    presupuesto: DecimalStr | None = None
    cumplimiento_estimado: DecimalStr | None = None
    #: `(presupuesto − venta) / días hábiles restantes`, `null` sin meta.
    venta_diaria_requerida: DecimalStr | None = None
    factor_nivel: DecimalStr | None = None
    #: Períodos de los que salió el perfil semanal.
    base: list[str]
    metodo: str


class PuntoPronosticoMensual(EsquemaBase):
    periodo: str
    #: Venta real del mes (completo, o al corte si es el mes en curso).
    real: DecimalStr | None = None
    #: Estimado de cierre (mes en curso) o pronóstico (meses futuros).
    estimado: DecimalStr | None = None
    presupuesto: DecimalStr | None = None
    #: Mismo mes del año anterior, si existe.
    anio_anterior: DecimalStr | None = None
    metodo: str | None = None


class PronosticoMensual(EsquemaBase):
    """Los últimos doce meses reales y los tres siguientes estimados.

    Dos métodos, y cada punto dice cuál usó: **estacional** cuando existe el
    mismo mes del año anterior —ese mes multiplicado por la variación
    interanual de los últimos tres meses completos— y **promedio móvil** de los
    tres últimos meses completos cuando no. Nada de modelos opacos: el gerente
    tiene que poder rehacer la cuenta en una servilleta.
    """

    meses: list[PuntoPronosticoMensual]
    variacion_interanual: DecimalStr | None = None
    promedio_tres_meses: DecimalStr | None = None


class PronosticoGerencial(EsquemaBase):
    diario: PronosticoDiario
    mensual: PronosticoMensual


# ── 5. Decisiones ─────────────────────────────────────────────────────────────


class DecisionGerencial(EsquemaBase):
    """Una acción concreta deducida de los bloques anteriores."""

    prioridad: Severidad
    titulo: str
    detalle: str
    #: A qué pregunta responde: `cumplimiento`, `rentabilidad`, `clientes`,
    #: `servicios`, `precios`.
    ambito: str
    #: Ruta de la pantalla donde se profundiza, con sus filtros.
    ruta: str | None = None


# ── Respuesta ─────────────────────────────────────────────────────────────────


class RespuestaInteligenciaGerencial(EsquemaBase):
    #: `agropecuaria` o `carnes`: la pantalla elige con esto los rótulos de
    #: los ejes y de la alerta de frecuencia.
    unidad: str
    periodo: str
    fecha_corte: date
    diagnostico: DiagnosticoGerencial
    incumplimientos: IncumplimientosGerencial
    alertas: AlertasGerencial
    rentabilidad: list[RankingRentabilidad]
    pronostico: PronosticoGerencial
    decisiones: list[DecisionGerencial]
    #: Qué filtros se aplicaron, tal como los entendió el servidor.
    filtros: dict[str, str | None] = Field(default_factory=dict)
