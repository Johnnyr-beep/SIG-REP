"""Facturación de Transantacruz: líneas por remesa, catálogo y bitácora.

La unidad de transporte factura **servicios** y su origen no es SIESA sino
**Avansat**, el sistema de despachos: cada factura `FE###` agrupa varias
remesas `REM###`, y la exportación contable de la cuenta 41450501 trae una
línea por remesa con su crédito (facturación) o su débito (reversión). Esa
línea es el grano de `tsc_facturas_lineas`; todo lo demás —mensual, clientes,
placas, escenarios— se agrega desde ahí en el momento de consultar.

Las tablas llevan prefijo `tsc_` y viven en la base propia de la unidad
(`SIGREP_DB_URL_TRANSANTACRUZ`), como las financieras de Grupo Santacruz:
ninguna otra instancia las ve porque ninguna otra instancia está conectada a
esa base.

Decisiones que conviene conocer antes de tocar el modelo:

1. **La placa no viene en el archivo.** Avansat exporta el movimiento contable
   sin centro de costo, así que la asignación remesa → vehículo se mantiene en
   SIGREP (`tsc_remesas_vehiculo`) y sobrevive a las recargas: la línea no
   guarda la placa, la resuelve por la remesa al consultar.
2. **El neto es crédito menos débito.** Una reversión llega como línea de la
   misma factura con el importe en débito; sumando netos la factura revertida
   vale cero sin borrar nada, que es lo que la contabilidad espera.
3. **La corrida reemplaza por factura.** Avansat entrega el acumulado del año
   en cada exportación; reemplazar las facturas que trae el archivo deja igual
   las que no trae y permite cargar un extracto parcial sin vaciar la historia.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.domain.enums import EstadoCorrida
from app.infrastructure.models.mixins import UtcDateTime, ahora_utc

#: Centro de costo con el que Avansat marca las remesas que no van en un
#: vehículo propio (administración, terceros). Se conserva como vehículo del
#: catálogo para que el reporte lo muestre y pueda medirse su peso.
PLACA_ADMINISTRATIVA = "Administrativo - Pri"


class TscCliente(Base):
    """Cliente facturado, por NIT. El nombre se actualiza si el origen lo cambia."""

    __tablename__ = "tsc_clientes"

    id: Mapped[int] = mapped_column(primary_key=True)
    nit: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    nombre: Mapped[str] = mapped_column(String(200), nullable=False)
    creado_en: Mapped[datetime] = mapped_column(UtcDateTime, default=ahora_utc, nullable=False)


class TscVehiculo(Base):
    """Un centro de costo de facturación: una placa, o el rubro administrativo."""

    __tablename__ = "tsc_vehiculos"

    id: Mapped[int] = mapped_column(primary_key=True)
    #: Placa normalizada: mayúsculas y sin espacios (`UQF 103` → `UQF103`),
    #: salvo `PLACA_ADMINISTRATIVA`, que se guarda tal cual.
    placa: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    descripcion: Mapped[str | None] = mapped_column(String(120))
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(UtcDateTime, default=ahora_utc, nullable=False)


class TscRemesaVehiculo(Base):
    """Qué vehículo hizo cada remesa. Es lo único que el archivo no trae."""

    __tablename__ = "tsc_remesas_vehiculo"

    remesa: Mapped[str] = mapped_column(String(40), primary_key=True)
    vehiculo_id: Mapped[int] = mapped_column(ForeignKey("tsc_vehiculos.id"), nullable=False)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    actualizado_en: Mapped[datetime] = mapped_column(
        UtcDateTime, default=ahora_utc, onupdate=ahora_utc, nullable=False
    )

    vehiculo: Mapped[TscVehiculo] = relationship()


class TscCorridaIngesta(Base):
    """Una carga de la exportación de Avansat, exitosa o no."""

    __tablename__ = "tsc_corridas_ingesta"
    __table_args__ = (Index("ix_tsc_corridas_cuando", "cuando"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    cuando: Mapped[datetime] = mapped_column(UtcDateTime, default=ahora_utc, nullable=False)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    archivo: Mapped[str | None] = mapped_column(String(200))
    desde: Mapped[date | None] = mapped_column(Date)
    hasta: Mapped[date | None] = mapped_column(Date)
    estado: Mapped[str] = mapped_column(
        String(30), nullable=False, default=EstadoCorrida.EN_CURSO.value
    )
    filas_leidas: Mapped[int] = mapped_column(default=0, nullable=False)
    aceptadas: Mapped[int] = mapped_column(default=0, nullable=False)
    rechazadas: Mapped[int] = mapped_column(default=0, nullable=False)
    #: Facturas distintas que trajo el archivo: es lo que se reemplazó.
    facturas: Mapped[int] = mapped_column(default=0, nullable=False)
    duracion_ms: Mapped[int | None] = mapped_column()
    mensaje: Mapped[str | None] = mapped_column(Text)

    rechazos: Mapped[list[TscRechazoIngesta]] = relationship(
        back_populates="corrida", cascade="all, delete-orphan"
    )


class TscRechazoIngesta(Base):
    """Una fila del archivo que no entró, con su motivo."""

    __tablename__ = "tsc_rechazos_ingesta"
    __table_args__ = (Index("ix_tsc_rechazos_corrida", "corrida_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    corrida_id: Mapped[int] = mapped_column(
        ForeignKey("tsc_corridas_ingesta.id", ondelete="CASCADE"), nullable=False
    )
    fila: Mapped[int | None] = mapped_column()
    campo: Mapped[str | None] = mapped_column(String(60))
    valor: Mapped[str | None] = mapped_column(String(300))
    motivo: Mapped[str] = mapped_column(String(300), nullable=False)

    corrida: Mapped[TscCorridaIngesta] = relationship(back_populates="rechazos")


class TscFacturaLinea(Base):
    """Una remesa dentro de una factura, tal como la contabiliza Avansat."""

    __tablename__ = "tsc_facturas_lineas"
    __table_args__ = (
        Index("ix_tsc_lineas_fecha", "fecha"),
        Index("ix_tsc_lineas_factura", "factura"),
        Index("ix_tsc_lineas_cliente_fecha", "cliente_id", "fecha"),
        Index("ix_tsc_lineas_remesa", "remesa"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    corrida_id: Mapped[int] = mapped_column(ForeignKey("tsc_corridas_ingesta.id"), nullable=False)
    fecha: Mapped[date] = mapped_column(Date, nullable=False)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("tsc_clientes.id"), nullable=False)
    #: `FE1105`. Las reversiones repiten el número de la factura que revierten.
    factura: Mapped[str] = mapped_column(String(40), nullable=False)
    #: Número secuencial dentro del consecutivo (`1105`), para buscar huecos.
    consecutivo: Mapped[int | None] = mapped_column()
    remesa: Mapped[str] = mapped_column(String(40), nullable=False)
    #: `True` cuando el comprobante es una reversión: el importe va en débito.
    es_reversion: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    debito: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    credito: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    #: Crédito menos débito. Redundante a propósito: es lo que suman todos los
    #: reportes y no merece recalcularse en cada consulta.
    neto: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    cliente: Mapped[TscCliente] = relationship()


class TscParametrosAnio(Base):
    """Lo que el negocio fija a mano para un año: la meta y el supuesto conservador."""

    __tablename__ = "tsc_parametros_anio"
    __table_args__ = (UniqueConstraint("anio", name="uq_tsc_parametros_anio"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    anio: Mapped[int] = mapped_column(Integer, nullable=False)
    meta_anual: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    #: Fracción que se descuenta al promedio mensual en el escenario
    #: conservador (`0.10` = 10 %).
    descuento_conservador: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), nullable=False, default=Decimal("0.10")
    )
    nota: Mapped[str | None] = mapped_column(String(300))
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    actualizado_en: Mapped[datetime] = mapped_column(
        UtcDateTime, default=ahora_utc, onupdate=ahora_utc, nullable=False
    )
