from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import BigInteger, Date, ForeignKey, Index, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class AgroMonteriaCorrida(Base):
    __tablename__ = "agro_monteria_corridas"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    desde: Mapped[date] = mapped_column(Date, nullable=False)
    hasta: Mapped[date] = mapped_column(Date, nullable=False)
    filas_leidas: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    filas_insertadas: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class AgroMonteriaVenta(Base):
    """Respaldo local de las líneas de factura de Montería (centro 302).

    Es la copia que responde cuando SIESA no contesta; la pantalla lee en vivo.
    """

    __tablename__ = "agro_monteria_ventas"
    __table_args__ = (
        Index("ix_agro_monteria_fecha", "fecha_documento"),
        Index("ix_agro_monteria_documento", "nro_documento"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    corrida_id: Mapped[int] = mapped_column(ForeignKey("agro_monteria_corridas.id"), nullable=False)
    fecha_documento: Mapped[date] = mapped_column(Date, nullable=False)
    nro_documento: Mapped[str] = mapped_column(String(80), nullable=False)
    nit_cliente: Mapped[str | None] = mapped_column(String(80))
    cliente: Mapped[str | None] = mapped_column(String(240))
    referencia: Mapped[str | None] = mapped_column(String(80))
    descripcion_item: Mapped[str | None] = mapped_column(String(240))
    cantidad: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    peso_kilo: Mapped[Decimal | None] = mapped_column(Numeric(18, 3))
    valor_neto: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    tipo_documento: Mapped[str | None] = mapped_column(String(40))
