from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import Field

from app.schemas.common import DecimalStr, EsquemaBase

EstadoLinea = Literal["en_meta", "en_riesgo", "atrasado", "sin_presupuesto"]
ClaveLinea = Literal[
    "gerencia_comercial",
    "oficina",
    "distribucion",
    "servicios",
    "gran_total",
    "negocios_especiales",
    "total_planta",
    "monteria",
    "gran_total_compania",
]


class LineaNegocioSalida(EsquemaBase):
    clave: ClaveLinea
    nombre: str
    #: Qué venta entra en la línea, en palabras del negocio.
    descripcion: str
    #: `True` en las filas que suman otras (Distribución, Gran total…).
    es_total: bool = False
    presupuesto: DecimalStr
    venta: DecimalStr
    #: `venta / presupuesto`; `None` sin presupuesto.
    cumplimiento: DecimalStr | None = None
    #: `venta / dias_trabajados × dias_habiles` del centro de la línea; en las
    #: filas de total es la suma de las proyecciones de sus componentes.
    proyeccion: DecimalStr | None = None
    #: `proyeccion / presupuesto`.
    proyeccion_porcentaje: DecimalStr | None = None
    estado: EstadoLinea = "sin_presupuesto"
    #: Ruta de la pantalla de detalle que abre esta línea, si la hay.
    enlace: str | None = None


class CumplimientoLineasSalida(EsquemaBase):
    periodo: str
    fecha_corte: date
    #: Calendario de Planta, que es el de todas las líneas salvo Montería.
    dias_habiles: DecimalStr | None = None
    dias_trabajados: DecimalStr | None = None
    #: `dias_trabajados / dias_habiles`: la marca del ideal en las barras.
    ideal: DecimalStr | None = None
    dias_habiles_monteria: DecimalStr | None = None
    dias_trabajados_monteria: DecimalStr | None = None
    lineas: list[LineaNegocioSalida] = Field(default_factory=list)
    #: Venta del corte que no cae en ninguna línea (tipo de ítem sin
    #: clasificar en Planta). Se publica para que el gran total se pueda
    #: conciliar con la venta acumulada del tablero.
    venta_sin_clasificar: DecimalStr
    umbral_meta: DecimalStr
    umbral_riesgo: DecimalStr
