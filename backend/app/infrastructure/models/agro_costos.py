"""Costo promedio de inventario y precio de lista por producto, foto diaria.

Complemento al costo que trae cada línea de venta (`TotalCosto` de la t470):
ese costo es el que SIESA asignó **al facturar**, y en algunas líneas sale de
una bodega sin costo registrado —LOMO FINO a $737/kg en una factura y a
$45 000/kg en la siguiente—. La API de consulta expone, por producto, bodega y
fecha, el costo promedio del inventario y el precio de la lista; aquí se guarda
una **foto por día** para poder ponerla al lado del costo de facturación y
señalar dónde difieren.

Dos tablas:

- `agro_items_siesa`: la traducción `Item_Ref` → código interno de SIESA. La
  venta identifica el producto por referencia (`1001`) y `detalle-item` exige el
  código (`1`); la búsqueda cuesta una llamada por producto y no cambia, así
  que se resuelve una vez y se recuerda.
- `agro_costos_inventario`: una fila por `(fecha, item, centro)` con la bodega
  de la que salió el costo. Se escribe en la ingesta y por acción manual; no se
  reescribe la historia: la foto de un día es la que se tomó ese día.

La regla de bodega vive en `SIGREP_AGRO_COSTOS_BODEGAS`; la fila guarda la que
realmente se usó para que la cifra sea auditable aunque la regla cambie.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.infrastructure.models.mixins import Dinero, Kilos, UtcDateTime, ahora_utc


class AgroItemSiesa(Base):
    """Código interno de SIESA de un producto del catálogo agropecuario."""

    __tablename__ = "agro_items_siesa"

    item_id: Mapped[int] = mapped_column(ForeignKey("agro_dimensiones.id"), primary_key=True)
    #: `codigo` de `/productos`, el que exige `detalle-item`.
    codigo: Mapped[str] = mapped_column(String(30), nullable=False)
    descripcion: Mapped[str | None] = mapped_column(String(200))
    unidad: Mapped[str | None] = mapped_column(String(10))
    actualizado_en: Mapped[datetime] = mapped_column(UtcDateTime, default=ahora_utc, nullable=False)


class AgroCostoInventario(Base):
    """Costo promedio y precio de lista de un producto en un centro, a una fecha."""

    __tablename__ = "agro_costos_inventario"
    __table_args__ = (
        UniqueConstraint(
            "fecha", "item_id", "centro_id", name="uq_agro_costo_inv_fecha_item_centro"
        ),
        # Costo vigente a una fecha: `WHERE item = ? AND centro = ? AND fecha <= ?`.
        Index("ix_agro_costo_inv_item_centro_fecha", "item_id", "centro_id", "fecha"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fecha: Mapped[date] = mapped_column(Date, nullable=False)
    item_id: Mapped[int] = mapped_column(ForeignKey("agro_dimensiones.id"), nullable=False)
    centro_id: Mapped[int] = mapped_column(ForeignKey("agro_dimensiones.id"), nullable=False)
    #: Bodega de la que salió el costo, o la preferida si ninguna lo tenía.
    bodega: Mapped[str] = mapped_column(String(20), nullable=False)
    #: `False` = ninguna bodega del centro registra costo para el producto;
    #: `costo_promedio` queda en cero y la pantalla pinta «—», no «0».
    tiene_costo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    costo_promedio: Mapped[Decimal] = mapped_column(Dinero, nullable=False, default=0)
    precio_lista: Mapped[Decimal | None] = mapped_column(Dinero)
    existencia: Mapped[Decimal | None] = mapped_column(Kilos)
    lista: Mapped[str] = mapped_column(String(10), nullable=False)
    capturado_en: Mapped[datetime] = mapped_column(UtcDateTime, default=ahora_utc, nullable=False)


class AgroUltimoCostoEntrada(Base):
    """El último ingreso real de un producto en un centro, según el kardex.

    Una fila por `(item, centro)` que se **sobrescribe** cuando aparece un
    ingreso más reciente: no es histórico, es «el último costo al que entró».
    Ingreso real = entrada de inventario que no es traslado entre bodegas
    (`TIPOS_TRASLADO`); mover LOMO FINO de proceso a planta no es comprarlo.
    """

    __tablename__ = "agro_ultimo_costo_entrada"
    __table_args__ = (
        UniqueConstraint("item_id", "centro_id", name="uq_agro_ultimo_costo_item_centro"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("agro_dimensiones.id"), nullable=False)
    centro_id: Mapped[int] = mapped_column(ForeignKey("agro_dimensiones.id"), nullable=False)
    fecha: Mapped[date] = mapped_column(Date, nullable=False)
    bodega: Mapped[str] = mapped_column(String(20), nullable=False)
    tipo_docto: Mapped[str] = mapped_column(String(10), nullable=False)
    nro_docto: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cantidad: Mapped[Decimal] = mapped_column(Kilos, nullable=False)
    costo_total: Mapped[Decimal] = mapped_column(Dinero, nullable=False)
    #: `costo_total ÷ cantidad`, redondeado a dos decimales.
    costo_unitario: Mapped[Decimal] = mapped_column(Dinero, nullable=False)
    actualizado_en: Mapped[datetime] = mapped_column(UtcDateTime, default=ahora_utc, nullable=False)
