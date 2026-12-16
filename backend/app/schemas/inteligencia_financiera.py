"""Contrato de la Inteligencia gerencial financiera — instancia Grupo Santacruz.

Misma lectura en cuatro preguntas que la IG comercial (`inteligencia_gerencial.py`),
pero sobre el libro mayor: estado de resultados en vivo de cada compañía,
proyección de cierre del año, salud financiera (liquidez, endeudamiento,
cartera y cuentas por pagar) y las decisiones que se deducen. No hay
presupuesto financiero cargado, así que aquí no existe «cumplimiento»: la
referencia es el propio pasado (mes anterior y promedio de los tres últimos).

Todo importe viaja como texto decimal (`DecimalStr`) y todo porcentaje como
fracción (`0.1234` = 12,34 %), igual que el resto de la API.
"""

from __future__ import annotations

from datetime import date

from pydantic import Field

from app.schemas.common import DecimalStr, EsquemaBase
from app.schemas.inteligencia_gerencial import EstadoGeneral, Severidad

Semaforo = str  # "VERDE" | "AMARILLO" | "ROJO" | "SIN_DATOS"


class PuntoResultadoMensual(EsquemaBase):
    periodo: str = Field(description="AAAAMM")
    ingresos: DecimalStr
    costos: DecimalStr
    gastos: DecimalStr
    utilidad: DecimalStr
    margen_neto: DecimalStr | None = None
    #: `True` para el mes en curso: su cifra es parcial al corte.
    parcial: bool = False


class ComparacionResultado(EsquemaBase):
    """Contra qué se compara el mes y cuánto cambió."""

    periodo: str | None = Field(default=None, description="Mes anterior; nulo si es un promedio")
    ingresos: DecimalStr
    utilidad: DecimalStr
    margen_neto: DecimalStr | None = None
    variacion_ingresos: DecimalStr | None = None
    variacion_gastos: DecimalStr | None = None
    variacion_utilidad: DecimalStr | None = None
    #: Diferencia de margen neto en puntos (fracción): 0.02 = +2 puntos.
    variacion_margen_puntos: DecimalStr | None = None


class ResultadoGrupo(EsquemaBase):
    """La suma de las compañías en vivo del mes."""

    ingresos: DecimalStr
    costos: DecimalStr
    gastos: DecimalStr
    utilidad: DecimalStr
    margen_neto: DecimalStr | None = None
    mes_anterior: ComparacionResultado | None = None
    promedio_tres_meses: ComparacionResultado | None = None
    serie: list[PuntoResultadoMensual]


class ResultadoCompania(EsquemaBase):
    cia: int
    nombre: str
    semaforo: Semaforo
    ingresos: DecimalStr
    costos: DecimalStr
    gastos: DecimalStr
    utilidad: DecimalStr
    margen_neto: DecimalStr | None = None
    participacion_ingresos: DecimalStr | None = None
    participacion_utilidad: DecimalStr | None = None
    mes_anterior: ComparacionResultado | None = None
    #: Gastos creciendo más que los ingresos frente al mes anterior.
    gastos_desbordados: bool = False
    serie: list[PuntoResultadoMensual]
    #: Motivo por el que no se pudo leer la compañía; con él, las cifras van en cero.
    error: str | None = None


class PuntoProyeccionAnual(EsquemaBase):
    periodo: str
    ingresos: DecimalStr | None = Field(default=None, description="Real; nulo si estimado")
    utilidad: DecimalStr | None = None
    ingresos_estimado: DecimalStr | None = None
    utilidad_estimado: DecimalStr | None = None


class ProyeccionAnual(EsquemaBase):
    anio: int
    meses_reales: int
    acumulado_ingresos: DecimalStr
    acumulado_utilidad: DecimalStr
    promedio_mensual_ingresos: DecimalStr | None = None
    promedio_mensual_utilidad: DecimalStr | None = None
    cierre_ingresos: DecimalStr | None = None
    cierre_utilidad: DecimalStr | None = None
    margen_cierre: DecimalStr | None = None
    metodo: str
    meses: list[PuntoProyeccionAnual]


class TerceroSaldo(EsquemaBase):
    nombre: str
    nit: str | None = None
    compania: str | None = None
    total: DecimalStr
    vencido: DecimalStr


class SaludCartera(EsquemaBase):
    fecha_corte: date
    total: DecimalStr
    corriente: DecimalStr
    vencido: DecimalStr
    vencido_mas_90: DecimalStr | None = None
    porcentaje_vencido: DecimalStr | None = None
    porcentaje_mas_90: DecimalStr | None = None
    terceros: int
    #: Los que más deben vencido, de mayor a menor.
    top_vencidos: list[TerceroSaldo]


class SaludCuentasPorPagar(EsquemaBase):
    fecha_corte: date
    total: DecimalStr
    vencido: DecimalStr
    porcentaje_vencido: DecimalStr | None = None
    proveedores: int
    #: Participación de los cinco mayores saldos sobre el total.
    concentracion_top5: DecimalStr | None = None
    top_saldos: list[TerceroSaldo]


class SaludFinanciera(EsquemaBase):
    #: Del libro mayor local (`cargar_libro_mayor`), último período disponible.
    liquidez_corriente: DecimalStr | None = None
    endeudamiento: DecimalStr | None = None
    periodo_indicadores: str | None = None
    cartera: SaludCartera | None = None
    cartera_error: str | None = None
    cuentas_por_pagar: SaludCuentasPorPagar | None = None
    cuentas_por_pagar_error: str | None = None


class AlertaFinanciera(EsquemaBase):
    tipo: str = Field(
        description="utilidad_negativa | gastos_desbordados | caida_utilidad | cartera_vencida | "
        "cartera_mas_90 | cxp_vencida | cxp_concentrada | liquidez | endeudamiento | fuente"
    )
    severidad: Severidad
    clave: str
    nombre: str
    titulo: str
    detalle: str
    impacto: DecimalStr | None = None


class DecisionFinanciera(EsquemaBase):
    prioridad: Severidad
    titulo: str
    detalle: str
    ambito: str = Field(description="resultados | companias | cartera | proveedores | balance")
    ruta: str | None = None


class DiagnosticoFinanciero(EsquemaBase):
    estado: EstadoGeneral
    titular: str
    motivos: list[str]


class RespuestaInteligenciaFinanciera(EsquemaBase):
    periodo: str
    fecha_corte: date
    mes_en_curso: bool
    diagnostico: DiagnosticoFinanciero
    grupo: ResultadoGrupo
    companias: list[ResultadoCompania]
    proyeccion: ProyeccionAnual
    salud: SaludFinanciera
    alertas: list[AlertaFinanciera]
    decisiones: list[DecisionFinanciera]
    #: Avisos sobre las fuentes (compañías que fallaron, corte parcial…).
    notas: list[str] = Field(default_factory=list)
