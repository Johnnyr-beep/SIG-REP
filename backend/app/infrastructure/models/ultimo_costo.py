"""Último costo de ingreso por producto y punto de venta (Carnes Santacruz).

El costo que trae cada línea de venta (`costo_promedio`) es el que SIESA asignó
**al facturar**. El negocio quiere ver al lado el costo al que el producto
**entró** por última vez al punto de venta: la referencia de reposición contra
la que se juzga el precio de hoy. Sale del kardex de SIESA
(`/ventas/movimientos-inventario`, compañías 4, 6 y 7), quedándose con la
entrada más reciente de cada `(punto de venta, referencia)` entre los tipos de
documento que son un ingreso con costo nuevo —entrada de inventario (`EIN`),
entrada por compra (`EXC`) y entrada por ajuste de compra (`EAC`)—; los
traslados entre bodegas mueven el mismo inventario y no cuentan.

Una fila por `(punto de venta, referencia)` que se **sobrescribe** cuando
aparece un ingreso más reciente: no es histórico, es «el último costo al que
entró». El `CO_Docto` del kardex coincide con el `codigo_co` del punto de
venta, y la `Referencia` con `venta_lineas.referencia`; no hace falta catálogo
intermedio.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.infrastructure.models.mixins import Dinero, Kilos, UtcDateTime, ahora_utc


class UltimoCostoEntrada(Base):
    """El último ingreso real de una referencia en un punto de venta, según el kardex."""

    __tablename__ = "ultimo_costo_entrada"
    __table_args__ = (
        UniqueConstraint("punto_venta_id", "referencia", name="uq_ultimo_costo_pdv_referencia"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    punto_venta_id: Mapped[int] = mapped_column(
        ForeignKey("puntos_venta.id"), nullable=False, index=True
    )
    #: La `Referencia` de SIESA, la misma de `venta_lineas.referencia`.
    referencia: Mapped[str] = mapped_column(String(60), nullable=False)
    fecha: Mapped[date] = mapped_column(Date, nullable=False)
    bodega: Mapped[str] = mapped_column(String(20), nullable=False)
    tipo_docto: Mapped[str] = mapped_column(String(10), nullable=False)
    nro_docto: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cantidad: Mapped[Decimal] = mapped_column(Kilos, nullable=False)
    costo_total: Mapped[Decimal] = mapped_column(Dinero, nullable=False)
    #: `costo_total ÷ cantidad`, redondeado a dos decimales.
    costo_unitario: Mapped[Decimal] = mapped_column(Dinero, nullable=False)
    actualizado_en: Mapped[datetime] = mapped_column(UtcDateTime, default=ahora_utc, nullable=False)
