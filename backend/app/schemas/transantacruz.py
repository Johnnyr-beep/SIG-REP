"""Esquemas de la unidad Transantacruz — el contrato de `/api/v1/transantacruz`.

Mismas convenciones que el resto de SIGREP (`app/schemas/common.py`): los
importes viajan como `string`, los porcentajes como fracción decimal y lo
indefinido como `null`, nunca como `0`.

El módulo reproduce el informe de facturación que el negocio llevaba en Excel
(meta anual, mensual vs meta, Pareto de clientes, placas, escenarios de cierre
y hallazgos de control). Cada respuesta corresponde a una hoja de aquel libro,
y los nombres de los campos siguen los rótulos que allí se usaban para que
quien lo conocía reconozca cada cifra.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.common import DecimalStr, EsquemaBase

# ── Parámetros del año ────────────────────────────────────────────────────────


class ParametrosAnioSalida(EsquemaBase):
    anio: int
    meta_anual: DecimalStr | None
    descuento_conservador: DecimalStr
    nota: str | None = None
    actualizado_en: datetime | None = None
    #: `False` cuando nadie ha fijado la meta: los indicadores de cumplimiento
    #: viajan en `null` y la pantalla lo dice.
    definido: bool


class ParametrosAnioEntrada(BaseModel):
    meta_anual: Decimal = Field(gt=0)
    descuento_conservador: Decimal = Field(default=Decimal("0.10"), ge=0, lt=1)
    nota: str | None = Field(default=None, max_length=300)


# ── Dashboard ─────────────────────────────────────────────────────────────────


class ResumenMetaSalida(EsquemaBase):
    """Bloque «Cumplimiento de la meta» del informe."""

    anio: int
    fecha_corte: date | None
    dias_transcurridos: int
    dias_del_anio: int
    meta_anual: DecimalStr | None
    meta_mensual: DecimalStr | None
    facturacion_bruta: DecimalStr
    reversiones: DecimalStr
    facturacion_neta: DecimalStr
    cumplimiento_anual: DecimalStr | None
    pendiente_por_facturar: DecimalStr | None
    meta_proporcional: DecimalStr | None
    brecha_vs_proporcional: DecimalStr | None
    indice_avance: DecimalStr | None
    facturas: int
    remesas: int
    ticket_promedio: DecimalStr | None


class EstadisticaMensualSalida(EsquemaBase):
    """Bloque «Tendencia, volatilidad y concentración»."""

    meses_cerrados: int
    promedio_mensual: DecimalStr | None
    desviacion_estandar: DecimalStr | None
    coeficiente_variacion: DecimalStr | None
    pendiente_tendencia: DecimalStr | None
    r2_tendencia: DecimalStr | None
    participacion_cliente_principal: DecimalStr | None
    participacion_tres_principales: DecimalStr | None
    hhi: DecimalStr | None
    participacion_sin_placa: DecimalStr | None
    participacion_administrativo: DecimalStr | None


class MesSalida(EsquemaBase):
    """Una fila de la hoja «Mensual»."""

    mes: int
    etiqueta: str
    #: `True` para el mes del corte, que todavía no está completo.
    parcial: bool
    facturacion_neta: DecimalStr
    facturacion_bruta: DecimalStr
    reversiones: DecimalStr
    meta_mensual: DecimalStr | None
    cumplimiento: DecimalStr | None
    variacion_vs_anterior: DecimalStr | None
    acumulado: DecimalStr
    meta_acumulada: DecimalStr | None
    cumplimiento_acumulado: DecimalStr | None
    tendencia_lineal: DecimalStr | None
    facturas: int
    remesas: int
    dias_con_facturacion: int
    ticket_promedio: DecimalStr | None


class EscenarioSalida(EsquemaBase):
    clave: str
    nombre: str
    supuesto: str
    real: DecimalStr
    proyeccion_mensual: DecimalStr | None
    meses_proyectados: int
    cierre_proyectado: DecimalStr | None
    cumplimiento: DecimalStr | None
    brecha: DecimalStr | None


class ProyeccionSalida(EsquemaBase):
    meses_reales: int
    meses_por_proyectar: int
    promedio_requerido: DecimalStr | None
    escenarios: list[EscenarioSalida]


class RespuestaDashboardTsc(EsquemaBase):
    parametros: ParametrosAnioSalida
    resumen: ResumenMetaSalida
    estadistica: EstadisticaMensualSalida
    meses: list[MesSalida]
    proyeccion: ProyeccionSalida
    ultima_carga: datetime | None


# ── Clientes ──────────────────────────────────────────────────────────────────


class ClienteSalida(EsquemaBase):
    nit: str
    nombre: str
    facturacion_neta: DecimalStr
    facturacion_bruta: DecimalStr
    participacion: DecimalStr | None
    participacion_acumulada: DecimalStr | None
    facturas: int
    remesas: int
    #: Facturación neta por mes (1..12) del año consultado.
    por_mes: list[DecimalStr]


class RespuestaClientesTsc(EsquemaBase):
    anio: int
    total_neto: DecimalStr
    hhi: DecimalStr | None
    #: Total neto por mes (1..12), para calcular participaciones mensuales.
    total_por_mes: list[DecimalStr]
    clientes: list[ClienteSalida]


# ── Vehículos ─────────────────────────────────────────────────────────────────


class VehiculoSalida(EsquemaBase):
    id: int
    placa: str
    descripcion: str | None
    activo: bool


class VehiculoEntrada(BaseModel):
    placa: str = Field(min_length=3, max_length=40)
    descripcion: str | None = Field(default=None, max_length=120)
    activo: bool = True


class FacturacionVehiculoSalida(EsquemaBase):
    vehiculo_id: int | None
    placa: str
    remesas: int
    facturacion_neta: DecimalStr
    participacion: DecimalStr | None
    promedio_por_remesa: DecimalStr | None


class RespuestaVehiculosTsc(EsquemaBase):
    anio: int
    total_neto: DecimalStr
    remesas_sin_placa: int
    neto_sin_placa: DecimalStr
    filas: list[FacturacionVehiculoSalida]


class AsignacionRemesaEntrada(BaseModel):
    remesas: list[str] = Field(min_length=1, max_length=5000)
    #: `null` quita la asignación.
    vehiculo_id: int | None


class RemesaSinPlacaSalida(EsquemaBase):
    remesa: str
    fecha: date
    factura: str
    cliente: str
    neto: DecimalStr


class ResultadoImportacionPlacasSalida(EsquemaBase):
    vehiculos_creados: int
    remesas_asignadas: int
    remesas_sin_vehiculo: int
    filas_leidas: int


# ── Control ───────────────────────────────────────────────────────────────────


class HallazgoSalida(EsquemaBase):
    clave: str
    titulo: str
    #: `info`, `aviso` o `critico`.
    severidad: str
    cantidad: int
    detalle: str
    accion: str
    ejemplos: list[str]


class RespuestaControlTsc(EsquemaBase):
    anio: int
    hallazgos: list[HallazgoSalida]


# ── Facturas ──────────────────────────────────────────────────────────────────


class FacturaSalida(EsquemaBase):
    factura: str
    fecha: date
    cliente: str
    nit: str
    remesas: int
    credito: DecimalStr
    debito: DecimalStr
    neto: DecimalStr
    revertida: bool


class RemesaSalida(EsquemaBase):
    remesa: str
    fecha: date
    placa: str | None
    es_reversion: bool
    debito: DecimalStr
    credito: DecimalStr
    neto: DecimalStr


class RespuestaFacturasTsc(EsquemaBase):
    total: int
    total_neto: DecimalStr
    filas: list[FacturaSalida]


class RespuestaRemesasFacturaTsc(EsquemaBase):
    factura: str
    filas: list[RemesaSalida]


# ── Ingesta ───────────────────────────────────────────────────────────────────


class CorridaTscSalida(EsquemaBase):
    id: int
    cuando: datetime
    quien: str | None
    archivo: str | None
    desde: date | None
    hasta: date | None
    estado: str
    filas_leidas: int
    aceptadas: int
    rechazadas: int
    facturas: int
    duracion_ms: int | None
    mensaje: str | None


class RechazoTscSalida(EsquemaBase):
    fila: int | None
    campo: str | None
    valor: str | None
    motivo: str
