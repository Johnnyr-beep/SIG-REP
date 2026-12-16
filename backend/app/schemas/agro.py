"""Esquemas de la unidad Agropecuaria — el contrato de `/api/v1/agro`.

Las convenciones son las mismas que las del resto de SIGREP y no se repiten
aquí: los importes y las cantidades viajan como `string`, los porcentajes como
fracción decimal (`"0.2885"` = 28.85 %) y todo indicador indefinido viaja como
`null` para pintarse «—», nunca como `0`. Ver `app/schemas/common.py`.

Lo que sí es propio de este módulo, y es lo que hay que entender antes de
tocarlo, son dos formas deliberadas:

**1. El presupuesto se publica agrupado por dimensión, nunca en una lista
plana.** `RespuestaPresupuestoAgro` es una lista de `PresupuestoDimensionSalida`,
cada una con **su** total, y no existe ningún campo con «el total del
presupuesto». No es un olvido: las cuatro dimensiones —vendedor, centro de
operación, especie y tipo comercial— son cuatro repartos del mismo dinero, y un
total global solo podría salir de sumarlos, que da el doble de la meta real. Una
pantalla que necesite el presupuesto de la compañía elige una dimensión; las
cuatro dan la misma cifra cuando la captura está bien, y cuando no, eso es
justamente lo que publica `CuadrePresupuestoSalida`.

**2. `IndicadoresAgro` es un solo bloque, reutilizado en todos los ejes.** Igual
que `FilaIndicadores` en carnes: un esquema, un tipo en el frontend y un
componente de fila. Los campos que dependen del presupuesto viajan vacíos en los
ejes que no lo tienen —cliente, grupo y tipo de ítem no se presupuestan— y eso
es información, no un hueco: dicen que ahí no hay meta contra la que medir.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.domain.enums import Medida, Semaforo
from app.infrastructure.models.agro_vocabulario import (
    DimensionPresupuesto,
    EjeCruce,
    EjeResumen,
)
from app.schemas.common import DecimalStr, EsquemaBase

# ── Catálogo de dimensiones ───────────────────────────────────────────────────


class MiembroDimensionSalida(EsquemaBase):
    """Un miembro del catálogo: `clave` para cruzar, `nombre` para pintar."""

    tipo: str
    clave: str
    nombre: str
    activo: bool = True


class FilaVentaComercialAgro(EsquemaBase):
    """Venta por tipo comercial y especie, sin sumar dimensiones distintas."""

    tipo_comercial: str
    especie: str
    venta_valor: DecimalStr
    kilos: DecimalStr


class RespuestaVentasComercialesAgro(EsquemaBase):
    periodo: str
    fecha_corte: date
    filas: list[FilaVentaComercialAgro]


class CategoriaVentaComercialAgro(StrEnum):
    CORTES = "cortes"
    CANALES = "canales"
    SACRIFICIO = "sacrificio"
    SUBPRODUCTOS = "subproductos"
    DESPOSTE = "desposte"


class FilaDetalleVentaComercialAgro(EsquemaBase):
    producto: str
    especie: str
    venta_valor: DecimalStr
    kilos: DecimalStr


class RespuestaDetalleVentaComercialAgro(EsquemaBase):
    periodo: str
    fecha_corte: date
    categoria: CategoriaVentaComercialAgro
    filas: list[FilaDetalleVentaComercialAgro]


# ── Presupuesto ───────────────────────────────────────────────────────────────


class PresupuestoAgroSalida(EsquemaBase):
    """La meta de un miembro dentro de una dimensión."""

    dimension: str
    clave: str
    nombre: str
    monto: DecimalStr
    kilos: DecimalStr


class PresupuestoDimensionSalida(EsquemaBase):
    """El presupuesto del período **visto por una dimensión**, con su total.

    `total_monto` es el presupuesto **de la compañía** repartido por esta
    dimensión, no el de un trozo. Por eso no hay ningún total por encima de
    este: sumar los de dos dimensiones contaría el mismo dinero dos veces.
    """

    dimension: str
    etiqueta: str
    #: `False` cuando nadie ha capturado nada en esta dimensión. No es lo mismo
    #: que un presupuesto de cero: aquel es una afirmación del negocio y este es
    #: la ausencia de la parametrización.
    definido: bool
    total_monto: DecimalStr
    total_kilos: DecimalStr
    filas: list[PresupuestoAgroSalida] = Field(default_factory=list)


class PresupuestoAgroEntrada(BaseModel):
    """Alta o modificación de una meta.

    `dimension` es obligatoria y tipada: sin ella no se sabe en cuál de los
    cuatro repartos va la cifra, y ponerla en el que no es descuadra los dos.

    `motivo` es obligatorio y no admite una palabra suelta: todo cambio de
    presupuesto queda con autor, fecha y motivo (§7), y «ajuste» no sirve para
    evaluar a nadie seis meses después.
    """

    periodo: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", examples=["2026-08"])
    dimension: DimensionPresupuesto
    clave: str = Field(min_length=1, max_length=60, examples=["301", "V-07"])
    etiqueta: str | None = Field(default=None, max_length=200)
    monto: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    kilos: Decimal = Field(ge=0, max_digits=18, decimal_places=3)
    motivo: str = Field(min_length=5, max_length=400)


class CuadreDimension(EsquemaBase):
    """El total de una dimensión, para contrastarlo con las demás."""

    dimension: str
    etiqueta: str
    total_monto: DecimalStr
    total_kilos: DecimalStr


class CuadrePresupuestoSalida(EsquemaBase):
    """¿Las cuatro descomposiciones dan el mismo total?

    Es la comprobación que hace visible un error de captura que de otro modo no
    se vería: si el presupuesto por vendedor suma distinto que el presupuesto
    por especie, uno de los dos repartos está mal, porque los dos describen el
    mismo dinero.

    **El sistema no lo corrige.** Repartir la diferencia sería inventarse la
    meta de alguien. La publica —aquí y dentro de `parametros_calculo` de cada
    reporte— y quien la capturó la arregla.
    """

    periodo: str
    cuadra: bool
    #: Diferencia entre el total más alto y el más bajo de las dimensiones
    #: capturadas. Cero cuando cuadra.
    diferencia_monto: DecimalStr
    diferencia_kilos: DecimalStr
    mensaje: str
    dimensiones: list[CuadreDimension] = Field(default_factory=list)


class HistorialAgroSalida(EsquemaBase):
    cuando: datetime
    quien: str | None = None
    dimension: str
    clave: str
    campo: str
    valor_anterior: DecimalStr | None = None
    valor_nuevo: DecimalStr | None = None
    motivo: str


class ErrorFilaAgro(BaseModel):
    fila: int
    motivo: str


class ResultadoCargaAgro(BaseModel):
    """Resultado de la carga masiva, con el cuadre recién calculado.

    El cuadre viaja aquí a propósito: el momento de ver que las cuatro
    descomposiciones no dan lo mismo es justo después de subirlas, cuando quien
    lo hizo todavía tiene el archivo abierto.
    """

    aceptadas: int
    rechazadas: int
    errores: list[ErrorFilaAgro] = Field(default_factory=list)
    cuadre: CuadrePresupuestoSalida


# ── Calendario ────────────────────────────────────────────────────────────────


class CalendarioAgroSalida(EsquemaBase):
    """Días hábiles y trabajados de un centro de operación en un período.

    La unidad de calendario de agropecuaria es el **centro de operación** —301
    Planta y 302 Montería—, no una zona: son dos y pueden abrir días distintos.
    Los días admiten media jornada, así que son decimales (`"27.5"`).
    """

    centro: str = Field(description="Código de centro de operación (`CO_Id`)")
    nombre: str
    dias_habiles: DecimalStr
    dias_trabajados: DecimalStr | None = None
    ideal: DecimalStr | None = None
    fecha_corte: date | None = None
    #: `True` si los días trabajados los derivó el sistema de la fecha de corte;
    #: `False` si los escribió el usuario, cuya afirmación manda.
    derivado: bool = True
    #: Lo que el sistema propone para el mes: días del patrón del centro (Planta
    #: lunes a domingo, Montería lunes a sábado) menos festivos de Colombia. Es
    #: lo que se usa cuando nadie ha capturado nada; si hay captura, se muestra
    #: al lado para que una diferencia se vea.
    dias_habiles_sugeridos: DecimalStr | None = None


class CalendarioAgroEntrada(BaseModel):
    """`dias_trabajados` nulo significa **derivado** de la fecha de corte."""

    dias_habiles: Decimal = Field(gt=0, le=31, max_digits=5, decimal_places=2)
    dias_trabajados: Decimal | None = Field(default=None, ge=0, le=31, max_digits=5)


# ── Indicadores y reportes ────────────────────────────────────────────────────


class IndicadoresAgro(EsquemaBase):
    """El bloque de indicadores de una fila, sea cual sea el eje.

    Un solo esquema reutilizado en los siete ejes de resumen, en los dos cruces
    y en el consolidado, por la misma razón que `FilaIndicadores` en carnes: un
    tipo en el frontend y un componente de fila. Si un eje necesita un campo
    propio, se añade aquí como opcional; duplicar el esquema es cómo se empieza
    a divergir.

    **Las filas de `TipoItem = IMPUESTO` no están en ninguno de estos números.**
    El impuesto se ingiere y se guarda marcado —para poder conciliar con el
    origen— y se excluye de todo total, de todo porcentaje y de toda comparación
    contra presupuesto: no es venta, es recaudo a nombre de terceros. Lo que sí
    se publica, aparte, es cuánto se excluyó: ver `ConciliacionAgro`.

    Los campos que dependen del presupuesto viajan **vacíos** en los ejes que no
    se presupuestan —cliente, grupo y tipo de ítem—. No es un hueco por cargar:
    es que ahí no hay meta contra la que medir.
    """

    #: La venta en la medida del reporte (pesos o kilos). Es `TotalNeto` cuando
    #: la medida es `valor`; ver el supuesto marcado en `agro_venta.py`.
    venta: DecimalStr
    #: La venta **siempre en pesos**, aunque el reporte se esté mirando en
    #: kilos: el margen y la participación son conceptos monetarios.
    venta_valor: DecimalStr
    kilos: DecimalStr
    cantidad: DecimalStr
    #: `LineasFacturadas`. **Líneas, no documentos ni tickets.** Una venta de
    #: ocho productos son ocho líneas y **un** documento, y la fuente no entrega
    #: el documento. No se aproxima y no se renombra.
    lineas_facturadas: int
    #: Fracción de la venta total del corte que representa esta fila.
    participacion: DecimalStr | None = None

    margen_valor: DecimalStr | None = None
    margen_porcentaje: DecimalStr | None = None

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


class FilaResumenAgro(IndicadoresAgro):
    """Una fila del reporte de resumen: el miembro y sus indicadores."""

    clave: str
    nombre: str
    #: El último día **dentro del corte** en que este miembro tuvo venta.
    #:
    #: Se llama `ultima_venta` y no `ultima_compra` aunque en el eje de cliente
    #: la pantalla lo rotule así: el sistema mide ventas, y el mismo campo en el
    #: eje de vendedor o de centro no describe la compra de nadie.
    #:
    #: **Está acotado al corte, no es la última venta histórica.** Filtrar por
    #: julio y leer «12 de julio» significa que ese fue su último día *en julio*;
    #: puede haber comprado en agosto. Un campo que a veces mirara fuera del
    #: rango y a veces no sería imposible de interpretar.
    ultima_venta: date | None = None


class FilaCostoAgro(EsquemaBase):
    clave: str
    nombre: str
    venta: DecimalStr
    #: Kilos que cuentan: cero en los ítems vendidos por unidad.
    kilos: DecimalStr
    #: `KG` o `UND`. En `UND` el ítem está marcado como vendido por unidad en
    #: Parametrización: `cantidad` son sus unidades y **todas** las columnas
    #: «por kilo» de esta fila (`venta_por_kilo`, `costo_por_kilo`,
    #: `costo_inventario_kilo`, `precio_lista_kilo`, `ultimo_costo_kilo`) están
    #: expresadas por unidad. Los agregados (centro, categoría, consolidado)
    #: siempre van en `KG`.
    unidad_medida: Literal["KG", "UND"] = "KG"
    cantidad: DecimalStr = Decimal("0")
    venta_por_kilo: DecimalStr | None
    costo: DecimalStr | None
    #: `costo ÷ kilos`; `null` sin costo completo o sin kilos.
    costo_por_kilo: DecimalStr | None = None
    costo_porcentaje: DecimalStr | None
    impuesto: DecimalStr
    margen_valor: DecimalStr | None
    margen_porcentaje: DecimalStr | None
    cobertura_costo: DecimalStr | None
    #: Costo promedio de inventario según SIESA (`detalle-item`), por kilo y
    #: total (`× kilos vendidos`). Solo en el eje de producto; `null` cuando no
    #: hay foto o ninguna bodega del centro registra costo para el producto.
    costo_inventario_kilo: DecimalStr | None = None
    costo_inventario: DecimalStr | None = None
    #: Precio de la lista configurada, por kilo, sin impuestos.
    precio_lista_kilo: DecimalStr | None = None
    #: `(costo inventario − costo facturación) / costo facturación`.
    diferencia_costo: DecimalStr | None = None
    #: La diferencia supera `SIGREP_AGRO_COSTOS_UMBRAL_ALERTA`: revisar en SIESA.
    alerta_costo: bool = False
    #: Último costo de ingreso real del producto (kardex, sin traslados), por
    #: kilo, ponderado por los kilos vendidos en cada centro; y la fecha de ese
    #: ingreso (la más reciente entre los centros). Solo en filas de producto.
    ultimo_costo_kilo: DecimalStr | None = None
    ultimo_costo_fecha: date | None = None
    productos: list[FilaCostoAgro] = Field(default_factory=list)


class FotoCostosAgro(EsquemaBase):
    """De dónde salen las columnas de costo de inventario de la respuesta."""

    #: Fecha de la foto usada: la última igual o anterior al corte, o la primera
    #: posterior si el corte es anterior a toda foto.
    fecha: date
    capturado_en: datetime | None
    bodegas: dict[str, str]
    lista: str
    productos_con_costo: int
    productos_sin_costo: int
    umbral_alerta: DecimalStr


class RespuestaCostosAgro(EsquemaBase):
    fecha_corte: date
    consolidado: FilaCostoAgro
    centros: list[FilaCostoAgro]
    categorias: list[FilaCostoAgro]
    productos: list[FilaCostoAgro]
    #: `null` mientras no se haya capturado ninguna foto de costos.
    costo_inventario: FotoCostosAgro | None = None


class ResultadoCapturaCostosSalida(EsquemaBase):
    """Lo que dejó una captura de costos de inventario."""

    fecha: date
    desde: date
    hasta: date
    productos: int
    con_costo: int
    sin_costo: int
    sin_codigo: int
    #: Productos que quedaron con último costo de ingreso tras leer el kardex.
    ultimo_costo: int = 0
    errores: int
    duracion_ms: int
    bodegas: dict[str, str]
    lista: str
    #: Hasta diez motivos de error, para no adivinar qué pasó.
    detalle_errores: list[str] = Field(default_factory=list)


class EstadoCostosAgroSalida(EsquemaBase):
    """Última foto de costos disponible, para la pantalla de ingesta."""

    fecha: date | None
    capturado_en: datetime | None
    productos: int
    con_costo: int
    bodegas: dict[str, str]
    lista: str


class ItemUnidadSalida(EsquemaBase):
    """Un ítem del catálogo y cómo lo mide SIESA, para decidir si va por unidad.

    `unidad_siesa` es la UM del maestro de ítems (`agro_items_siesa`); `U`/`UN`
    es la pista de que el ítem se mueve por unidad. `kilos_por_unidad` es lo que
    SIESA asumió por unidad en el rango consultado (`KilosTotal ÷ CantidadInv`):
    23 kg por víscera de res es un peso nominal, 0,8 kg por butifarra es el peso
    del paquete. El negocio decide; `vendido_por_unidad` es la decisión.
    """

    clave: str
    nombre: str
    unidad_siesa: str | None = None
    vendido_por_unidad: bool
    unidades_vendidas: DecimalStr | None = None
    kilos_siesa: DecimalStr | None = None
    kilos_por_unidad: DecimalStr | None = None


class ItemUnidadEntrada(BaseModel):
    vendido_por_unidad: bool


class ConciliacionAgro(EsquemaBase):
    """Lo que se dejó fuera de los totales, y por qué.

    Existe para que la cifra del reporte se pueda conciliar con el origen sin
    tener que adivinar la diferencia. `impuesto_*` es la venta que trae la
    fuente con `TipoItem = IMPUESTO` y que **no** suma en ningún indicador: no
    es venta, es recaudo a nombre de terceros. Está guardada y marcada, no
    descartada, para que nadie crea que se perdieron filas.
    """

    impuesto_valor: DecimalStr
    impuesto_kilos: DecimalStr
    #: Suma de `LineasFacturadas` de las filas de impuesto: **líneas, no filas**.
    #: No tiene por qué coincidir con el campo `impuesto` de la corrida, que
    #: cuenta filas del origen —una fila puede traer varias líneas facturadas—.
    #: En una carga real de siete días fueron 170 filas y 180 líneas. Se dice
    #: aquí porque quien concilie contra el ERP va a ver los dos números juntos
    #: y, sin esta nota, va a leer la diferencia como diez filas perdidas.
    impuesto_lineas: int
    nota: str = Field(
        default=(
            "TipoItem = IMPUESTO se ingiere y se guarda marcado, y se excluye de todo total, "
            "porcentaje y comparación contra presupuesto: no es venta, es recaudo a nombre "
            "de terceros. Sumado a la venta publicada da el total bruto del origen."
        )
    )


class ParametrosCalculoAgro(EsquemaBase):
    """De dónde sale cada número (§4.2), y qué se dejó fuera.

    Va en toda respuesta de reporte para que la pantalla pueda mostrar la
    fórmula y sus parámetros al lado del resultado. Un número sin origen es
    exactamente el problema que SIGREP viene a resolver.

    `cuadre` viaja aquí **en todos los reportes**, y no solo en la pantalla de
    presupuesto, porque un descuadre entre descomposiciones invalida la lectura
    de cualquiera de ellas y quien mire un cumplimiento tiene derecho a saberlo
    sin ir a buscarlo a otra pantalla.
    """

    fecha_corte: date
    dias_habiles: DecimalStr | None = None
    dias_trabajados: DecimalStr | None = None
    umbrales: dict[str, str]
    dimension_presupuesto: str | None = None
    cuadre: CuadrePresupuestoSalida | None = None
    conciliacion: ConciliacionAgro
    formulas: dict[str, str] = Field(
        default_factory=lambda: dict(_FORMULAS),
        description="Las fórmulas tal como están escritas en la especificación",
    )


_FORMULAS: dict[str, str] = {
    "venta": "suma(TotalNeto) de las lineas con TipoItem distinto de IMPUESTO",
    "cumplimiento": "V / P, **dentro de una sola dimension de presupuesto**",
    "ideal": "centro de operacion: T / H · resto: suma(P_i x ideal_i) / suma(P_i) por centro",
    "brecha": "cumplimiento - ideal",
    "venta_diaria_promedio": "V / T",
    "proyeccion": "venta_diaria_promedio * H",
    "cumplimiento_proyectado": "proyeccion / P",
    "venta_diaria_requerida": "(P - V) / (H - T); 0 si V >= P; indefinido si H = T",
    "margen_valor": (
        "suma(TotalNeto) - suma(TotalCosto); indefinido si alguna linea no tiene costo"
    ),
    "margen_porcentaje": (
        "margen_valor / suma(TotalNeto); indefinido si alguna linea no tiene costo"
    ),
    "participacion": "venta de la fila / venta total del corte, recalculada sobre totales",
    "presupuesto": (
        "cuatro descomposiciones del MISMO total (vendedor, centro de operacion, especie, "
        "tipo comercial). NO se suman entre si: sumarlas daria el doble de la meta"
    ),
}


class RespuestaResumenAgro(EsquemaBase):
    """`GET /agro/reportes/resumen` — la venta por cualquiera de los siete ejes."""

    periodo: str
    fecha_corte: date
    medida: Medida
    por: EjeResumen
    consolidado: IndicadoresAgro
    filas: list[FilaResumenAgro]
    parametros_calculo: ParametrosCalculoAgro


# ── Serie mensual del año ─────────────────────────────────────────────────────


class MesSerieAgro(EsquemaBase):
    """Un mes de un miembro: la venta en las **dos** medidas y su meta.

    Publica pesos y kilos a la vez en lugar de depender del conmutador
    `medida`. No es un capricho de forma: el tablero anual enseña las dos
    columnas juntas —«Ventas $» al lado de «Ventas Kg»— y con una sola medida
    por respuesta la pantalla tendría que pedir el año dos veces y casar dos
    listas de doce meses por índice. Cuando eso se desalinea nadie lo nota.

    `presupuesto` viaja vacío —nunca en cero— cuando ese miembro no está
    presupuestado en el mes, o cuando el eje no es una de las cuatro
    dimensiones de presupuesto. Vacío dice «no hay vara»; un cero afirmaría
    que la meta era ninguna.
    """

    #: `2026-08`. Va aunque el mes no exista en `periodos`: la columna se pinta
    #: igual y lo que falta es la venta, no el mes. En el total del año lleva
    #: solo el año (`2026`), porque ahí no hay un mes al que referirse.
    periodo: str
    #: 1–12, y **0 en el total del año**. El cero no es un mes: es la etiqueta
    #: de «esto es el año entero», y tenerla explícita evita que la pantalla
    #: tenga que reconocer el total por su posición en la lista.
    mes: int = Field(ge=0, le=12)
    #: `False` si el mes no tiene fila en `periodos`. La columna sale vacía y la
    #: pantalla puede decir por qué en lugar de enseñar doce ceros.
    abierto: bool = False

    venta_valor: DecimalStr
    kilos: DecimalStr

    presupuesto: DecimalStr | None = None
    presupuesto_kilos: DecimalStr | None = None
    cumplimiento: DecimalStr | None = None
    cumplimiento_kilos: DecimalStr | None = None
    #: `V - P` en pesos. Negativo cuando falta para la meta, que es el signo con
    #: el que el negocio lee la diferencia contra presupuesto.
    diferencia: DecimalStr | None = None
    proyeccion: DecimalStr | None = None
    cumplimiento_proyectado: DecimalStr | None = None
    semaforo: Semaforo = Semaforo.SIN_PRESUPUESTO


class FilaSerieAgro(EsquemaBase):
    """Un miembro del eje con sus doce meses y el total del año.

    `total` **no es la suma de los porcentajes de los meses**: es un mes más
    calculado sobre las sumas del año, con lo que el cumplimiento anual sale de
    `Σ ventas / Σ metas` y no de promediar doce cumplimientos (§7). Promediarlos
    daría el mismo peso a un enero de mil millones que a un diciembre de cien.
    """

    clave: str
    nombre: str
    #: Doce entradas, de enero a diciembre, siempre en orden y siempre las doce.
    meses: list[MesSerieAgro]
    total: MesSerieAgro


class RespuestaSerieMensualAgro(EsquemaBase):
    """`GET /agro/serie-mensual` — el año mes a mes por un eje.

    Es el único reporte agropecuario que cruza de período. Los demás miden
    **dentro** de un mes; este pone los doce en columnas para que la gerencia
    lea la tendencia y el cumplimiento acumulado del año sin abrir doce
    pantallas.

    El corte se aplica una sola vez, al año entero: los meses ya cerrados salen
    completos y el mes en curso sale hasta la fecha de corte. Un mes futuro sale
    en cero y con `abierto` en `false`.
    """

    anio: int
    eje: EjeResumen
    #: La dimensión de presupuesto contra la que se midió, o `null` si el eje no
    #: tiene meta —cliente, grupo y tipo de ítem—.
    dimension_presupuesto: str | None = None
    fecha_corte: date
    #: `["2026-01", …, "2026-12"]`, para alinear las columnas de la pantalla.
    periodos: list[str]
    filas: list[FilaSerieAgro]
    #: El año entero, con los mismos doce meses agregados sobre todas las filas.
    totales: FilaSerieAgro


class FilaCruceAgro(IndicadoresAgro):
    """Una fila de un cruce: las claves de sus dos o tres ejes.

    `claves` y `nombres` viajan como listas alineadas con `ejes` en lugar de
    como campos con nombre fijo, y es deliberado: los dos cruces tienen distinto
    número de ejes y con campos fijos el de dos tendría uno vacío. La pantalla
    recorre `ejes` y pinta una columna por cada uno.
    """

    claves: list[str]
    nombres: list[str]


class RespuestaCruceAgro(EsquemaBase):
    """`GET /agro/reportes/cruce` — vendedor × cliente y vendedor × cliente × producto.

    **Los cruces cuadran con el total.** La suma de sus filas es exactamente la
    venta del corte, porque las tres dimensiones son obligatorias en la línea:
    lo que llega sin vendedor, sin cliente o sin producto entra con su miembro
    visible (`SIN VENDEDOR`, `SIN CLIENTE`, `SIN PRODUCTO`) y sigue sumando.
    Un cruce que descartara los nulos publicaría menos venta que el resumen y
    nadie sabría por qué.

    `truncado` avisa de que la respuesta trae solo las primeras `limite` filas
    por venta. El **consolidado no se trunca**: es el total del corte entero, no
    el de las filas publicadas, para que la participación siga siendo cierta.
    """

    periodo: str
    fecha_corte: date
    medida: Medida
    por: EjeCruce
    ejes: list[str]
    consolidado: IndicadoresAgro
    filas: list[FilaCruceAgro]
    truncado: bool = False
    limite: int
    parametros_calculo: ParametrosCalculoAgro


class NodoJerarquiaAgro(EsquemaBase):
    """Un vendedor, un cliente o un producto en el árbol del cruce.

    Las cuatro cifras que pidió gerencia y nada más: venta en la medida del
    reporte, kilos, porcentaje de utilidad y participación sobre el corte
    completo. `hijos` son los clientes del vendedor o los productos del
    cliente; en el producto va vacío.
    """

    clave: str
    nombre: str
    venta: DecimalStr
    kilos: DecimalStr
    margen_porcentaje: DecimalStr | None
    participacion: DecimalStr | None
    hijos: list[NodoJerarquiaAgro] = Field(default_factory=list)


class RespuestaJerarquiaCruceAgro(EsquemaBase):
    """`GET /agro/cruce/jerarquia` — vendedor → cliente → producto, sin recorte.

    Cada nivel suma exactamente sus hijos y el total es el del corte entero:
    el árbol se construye de la agregación completa, no de un top-N, así que
    los subtotales por vendedor y por cliente son los verdaderos.
    """

    periodo: str
    fecha_corte: date
    medida: Medida
    total: NodoJerarquiaAgro
    vendedores: list[NodoJerarquiaAgro]
    parametros_calculo: ParametrosCalculoAgro


class PuntoComparativoDiarioCruce(EsquemaBase):
    fecha: date
    venta_actual: DecimalStr | None
    fecha_anterior: date | None
    venta_anterior: DecimalStr | None


class RespuestaComparativoDiarioCruce(EsquemaBase):
    periodo: str
    medida: Medida
    desde: date
    hasta: date
    dias: list[PuntoComparativoDiarioCruce]


class FilaVentaDiariaAgro(EsquemaBase):
    """Una fila del reporte de venta diaria: un centro de operación."""

    centro: str
    nombre: str
    #: Un valor por fecha, en el mismo orden que `fechas`. `null` en los días
    #: sin venta registrada, que no es lo mismo que un día con venta cero.
    valores: list[DecimalStr | None]
    total: DecimalStr


class TotalesVentaDiariaAgro(EsquemaBase):
    """La fila de totales, en un campo propio y no como una fila más.

    Mezclada entre las filas, la pantalla tendría que reconocerla por su nombre,
    y esa clase de convención se rompe el día que alguien bautice así un centro.
    Cuadra con la suma de `filas` por construcción: se acumula sobre los mismos
    valores que se publican.
    """

    valores: list[DecimalStr | None]
    total: DecimalStr
    #: `Σ (P_i / H_i)` sobre los centros: la suma de las líneas de referencia de
    #: las filas, no el presupuesto agregado partido por unos días ponderados.
    #: `null` si ningún centro tiene presupuesto, y también si alguno lo tiene y
    #: no tiene días hábiles: ahí el término es incalculable y sumar solo el
    #: resto publicaría una referencia más baja que la real con pinta de
    #: completa (§7).
    presupuesto_diario: DecimalStr | None = None


class RespuestaVentaDiariaAgro(EsquemaBase):
    """`GET /agro/reportes/venta-diaria` — la serie por día, por centro."""

    periodo: str
    fecha_corte: date
    desde: date
    hasta: date
    medida: Medida
    fechas: list[date]
    #: Presupuesto diario derivado por centro: `presupuesto_mensual / H`. Sale
    #: de la dimensión `centro_operacion`, que es la única que reparte la meta
    #: por la unidad que tiene calendario.
    presupuesto_diario_por_centro: dict[str, DecimalStr | None] = Field(default_factory=dict)
    filas: list[FilaVentaDiariaAgro]
    totales: TotalesVentaDiariaAgro
    parametros_calculo: ParametrosCalculoAgro


class DesgloseDiaAgro(EsquemaBase):
    """Lo facturado un día, repartido como lo sigue gerencia.

    `canales` es el tipo comercial CANAL, `cortes` es CORTE, `servicios` es
    todo lo que SIESA clasifica como tipo de ítem SERVICIOS (sacrificio,
    desposte, logística…) y `otros` el resto (subproductos, embutidos,
    víveres). Suman `total`. `documentos` son facturas distintas emitidas ese
    día; `null` cuando la fuente de facturas no respondió.
    """

    fecha: date
    total: DecimalStr
    canales: DecimalStr
    cortes: DecimalStr
    servicios: DecimalStr
    otros: DecimalStr
    documentos: int | None


class CentroSeguimientoAgro(EsquemaBase):
    centro: str
    nombre: str
    dias: list[DesgloseDiaAgro]
    #: El rango entero, en los mismos campos.
    acumulado: DesgloseDiaAgro


class RespuestaSeguimientoDiarioAgro(EsquemaBase):
    """`GET /agro/venta-diaria/seguimiento` — canales, cortes, servicios y documentos por día."""

    periodo: str
    desde: date
    hasta: date
    medida: Medida
    fechas: list[date]
    centros: list[CentroSeguimientoAgro]
    #: Todos los centros visibles sumados, día a día y en el rango.
    total: CentroSeguimientoAgro
    #: `None` si las facturas se contaron bien; si no, por qué no hay documentos.
    documentos_error: str | None = None
    parametros_calculo: ParametrosCalculoAgro


# ── Ingesta ───────────────────────────────────────────────────────────────────


class SolicitudIngestaAgro(BaseModel):
    """Rango a cargar. **Los dos extremos se incluyen.**"""

    desde: date
    hasta: date

    @model_validator(mode="after")
    def _rango_coherente(self) -> SolicitudIngestaAgro:
        if self.hasta < self.desde:
            raise ValueError("La fecha final no puede ser anterior a la inicial.")
        return self


class CorridaAgroSalida(EsquemaBase):
    id: int
    cuando: datetime
    quien: str | None = None
    fuente: str
    desde: date | None = None
    hasta: date | None = None
    estado: str
    filas_leidas: int
    aceptadas: int
    rechazadas: int
    #: Filas de impuesto cargadas. Van **dentro** de `aceptadas` —se guardan— y
    #: se cuentan aparte porque son las que no van a aparecer en ningún total.
    #: Sin este número, conciliar la corrida contra el origen daría una
    #: diferencia sin explicación.
    impuesto: int = 0
    duracion_ms: int | None = None


class RechazoAgroSalida(EsquemaBase):
    fila: int | None = None
    campo: str | None = None
    valor: str | None = None
    motivo: str = Field(description="Por qué no se pudo aceptar la fila")


# ── Presupuesto mensual configurable ──────────────────────────────────────────
#
# Este es un módulo **distinto** de `PresupuestoDimensionSalida`. Aquí hay cuatro
# bloques independientes —commercial, agro_distribucion, servicio, nacional— y
# el total mensual **es la suma de los cuatro**. En el presupuesto por
# dimensiones, las cuatro descomposiciones describen el mismo dinero y no se
# suman; aquí cada bloque es una meta distinta y se suman. Por eso las rutas
# viven bajo `/agro/presupuesto-mensual` y no se mezclan con las de
# `/agro/presupuesto`.


class MapeoMensualSalida(EsquemaBase):
    """Una asignación configurable: bloque → vendedor / cliente / categoría."""

    id: int
    bloque: str
    vendedor_clave: str | None = None
    cliente_clave: str | None = None
    categoria: str | None = None
    activo: bool = True


class MapeoMensualEntrada(BaseModel):
    """Alta o modificación de una asignación de bloque.

    `vendedor_clave`, `cliente_clave` y `categoria` son opcionales porque no
    todos los bloques los usan: el bloque de servicio no tiene vendedor ni
    cliente, y la categoría A–F solo aplica al bloque comercial.
    """

    bloque: str = Field(
        pattern=r"^(commercial|agro_distribucion|servicio|nacional)$",
        examples=["commercial"],
    )
    vendedor_clave: str | None = Field(default=None, max_length=60)
    cliente_clave: str | None = Field(default=None, max_length=60)
    categoria: str | None = Field(default=None, pattern=r"^[A-FZ]$")
    activo: bool = True


class DetalleMensualSalida(EsquemaBase):
    """Una fila de presupuesto mensual de un bloque."""

    id: int | None = None
    bloque: str
    cliente_clave: str | None = None
    vendedor_clave: str | None = None
    categoria: str | None = None
    cliente_etiqueta: str | None = None
    vendedor_etiqueta: str | None = None
    monto: DecimalStr
    kilos: DecimalStr


class DetalleMensualEntrada(BaseModel):
    """Alta o modificación de una fila de presupuesto mensual de detalle.

    El bloque de servicio no usa esta ruta: tiene su propio endpoint porque es
    un solo valor mensual sin descomposición.
    """

    bloque: str = Field(
        pattern=r"^(commercial|agro_distribucion|nacional)$",
        examples=["commercial"],
        description="Bloque del presupuesto. Servicio se captura aparte.",
    )
    cliente_clave: str | None = Field(default=None, max_length=60)
    vendedor_clave: str | None = Field(default=None, max_length=60)
    categoria: str | None = Field(default=None, pattern=r"^[A-FZ]$")
    cliente_etiqueta: str | None = Field(default=None, max_length=200)
    vendedor_etiqueta: str | None = Field(default=None, max_length=200)
    monto: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    kilos: Decimal = Field(ge=0, max_digits=18, decimal_places=3)


class ServicioMensualSalida(EsquemaBase):
    """El bloque de servicio: un solo valor mensual."""

    monto: DecimalStr
    kilos: DecimalStr


class ServicioMensualEntrada(BaseModel):
    """Alta o modificación del presupuesto mensual de servicio."""

    monto: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    kilos: Decimal = Field(ge=0, max_digits=18, decimal_places=3)


class PresupuestoEjecutivoMensualEntrada(BaseModel):
    """Importes que se capturan directamente en la tabla ejecutiva."""

    gerencia_comercial: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    oficina: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    servicios: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    negocios_especiales: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    #: Centro 302, aparte de Planta. Opcional para no romper capturas previas.
    monteria: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=2)


class BloqueMensualSalida(EsquemaBase):
    """El total de un bloque en el período, con sus filas de detalle."""

    bloque: str
    total_monto: DecimalStr
    total_kilos: DecimalStr
    filas: list[DetalleMensualSalida] = Field(default_factory=list)


class ResumenEjecutivoPresupuestoSalida(EsquemaBase):
    """Resumen ejecutivo mensual y total anual directos o heredados."""

    gerencia_comercial: DecimalStr
    oficina: DecimalStr
    distribucion: DecimalStr
    servicios: DecimalStr
    gran_total: DecimalStr
    negocios_especiales: DecimalStr
    #: `gran_total + negocios_especiales`: el total de Planta.
    total_planta: DecimalStr = Field(default=Decimal("0"))
    monteria: DecimalStr = Field(default=Decimal("0"))
    #: `total_planta + monteria`.
    gran_total_compania: DecimalStr = Field(default=Decimal("0"))
    anio: int
    total_ppto_anual: DecimalStr
    meses_con_presupuesto: int


class ResumenPresupuestoMensualSalida(EsquemaBase):
    """El presupuesto mensual completo: los cuatro bloques y el total.

    A diferencia del presupuesto por dimensiones, aquí el `total_monto` **es la
    suma de los cuatro bloques**, porque cada bloque es una meta independiente.
    """

    periodo: str
    bloques: list[BloqueMensualSalida]
    total_monto: DecimalStr
    total_kilos: DecimalStr
    resumen_ejecutivo: ResumenEjecutivoPresupuestoSalida


# ── Importación configurable del Excel comercial ──────────────────────────────
#
# El libro anual de agropecuaria trae una hoja `RESUMEN (MES)` con los canales
# como filas (`SUPER MAYORISTA`, `MAYORISTA`, `TAT`, `Call Center`…) y los meses
# `ENE..DIC` como columnas. La importación lee el valor del mes elegido **tal
# cual está almacenado** (sin escalar por 1 000) y lo vuelca en el bloque
# **commercial** del presupuesto mensual, mapeando cada canal a vendedor, cliente
# y categoría A–F mediante la configuración de `agro_ppto_mensual_canal_mapeo`.
# Los canales sin mapeo se rechazan con su motivo, no se adivinan.


class CanalMapeoMensualSalida(EsquemaBase):
    """Un mapeo de canal del Excel → vendedor / cliente / categoría A–F."""

    id: int
    canal: str
    vendedor_clave: str | None = None
    cliente_clave: str | None = None
    categoria: str | None = None
    activo: bool = True


class CanalMapeoMensualEntrada(BaseModel):
    """Alta o modificación de un mapeo de canal.

    `canal` se normaliza en el backend (mayúsculas, sin tildes, espacios
    colapsados) y es único: un canal se mapea a una sola combinación de
    vendedor / cliente / categoría. Los tres son obligatorios para el bloque
    comercial, porque la importación escribe filas de detalle de ese bloque.
    """

    canal: str = Field(min_length=1, max_length=120, examples=["SUPER MAYORISTA"])
    vendedor_clave: str = Field(min_length=1, max_length=60)
    cliente_clave: str = Field(min_length=1, max_length=60)
    categoria: str = Field(pattern=r"^[A-FZ]$")
    activo: bool = True


class FilaImportacionComercial(EsquemaBase):
    """Una fila del resultado de la importación: un canal del Excel.

    `aceptada` distingue los canales que se volcaron al bloque comercial de los
    que se rechazaron; `motivo` explica por qué en los rechazados y queda
    `None` en los aceptados.
    """

    canal: str
    vendedor_clave: str | None = None
    cliente_clave: str | None = None
    categoria: str | None = None
    monto: DecimalStr
    kilos: DecimalStr
    aceptada: bool
    motivo: str | None = None


class ResultadoImportacionComercial(EsquemaBase):
    """Resultado de la importación del Excel comercial: aceptados y rechazados.

    El total es la suma de las filas aceptadas, no la del libro: lo que se
    rechazó no entra al presupuesto y publicarlo como parte del total sería
    engañoso. Cada canal del Excel aparece aquí una sola vez, con su veredicto.
    """

    periodo: str
    aceptadas: int
    rechazadas: int
    total_monto: DecimalStr
    total_kilos: DecimalStr
    filas: list[FilaImportacionComercial] = Field(default_factory=list)


# ── Cubo de ventas (cubo dinámico) ────────────────────────────────────────────


class FilaCuboAgro(EsquemaBase):
    """Una fila del cubo de ventas: valores de las dimensiones + todas las medidas.

    Replica el «Filtro Cubo» del ERP SIESA: el negocio elige qué dimensiones
    poner en las filas (tipo comercial, grupo, tipo de ítem, etc.) y el cubo
    agrega la venta por esa combinación, con todas las medidas que trae la
    fuente: cantidad, kilos, valor bruto, valor subtotal, valor neto, costo y
    utilidad.

    `claves` y `nombres` son listas alineadas con `dimensiones` de la respuesta,
    igual que en el cruce: cada elemento corresponde a una de las dimensiones
    pedidas, en el mismo orden.
    """

    claves: list[str] = Field(default_factory=list)
    nombres: list[str] = Field(default_factory=list)
    cantidad_inv: DecimalStr
    kilos_total: DecimalStr
    valor_bruto: DecimalStr
    valor_subtotal: DecimalStr
    total_neto: DecimalStr
    total_costo: DecimalStr | None = None
    utilidad_bruta: DecimalStr | None = None
    lineas_facturadas: int = 0


class RespuestaCuboAgro(EsquemaBase):
    """`GET /agro/cubo` — venta agregada por N dimensiones, con todas las medidas.

    A diferencia del resumen (una dimensión) y el cruce (dos o tres fijas), el
    cubo admite cualquier combinación de dimensiones en las filas. Es la vista
    dinámica que el negocio usa en SIESA y la que se quiso traer a SIGREP.

    El `total` es la suma de todas las filas, sin truncar: aunque `filas` se
    limite, el total refleja el corte entero.
    """

    periodo: str
    fecha_corte: date
    dimensiones: list[str] = Field(default_factory=list)
    filas: list[FilaCuboAgro] = Field(default_factory=list)
    total: FilaCuboAgro
    truncado: bool = False
    limite: int = 0
