"""Ingesta de la facturación de Transantacruz desde la exportación de Avansat.

Invariantes, en el mismo espíritu que las cargas de carnes y agropecuaria:

1. **Idempotencia por factura.** Avansat entrega el acumulado del año en cada
   exportación. Se borran las líneas de las facturas que trae el archivo y se
   insertan las nuevas, en una sola transacción; las facturas que el archivo no
   trae se quedan como estaban. Así una exportación parcial no vacía la
   historia, y una completa la deja idéntica al origen.
2. **Nada se descarta en silencio.** Las filas que el lector no pudo
   interpretar quedan en `tsc_rechazos_ingesta` con fila, campo y motivo.
3. **Las reversiones se guardan, no se restan a mano.** Entran como línea de
   la misma factura con el importe en débito y `es_reversion = True`; el neto
   por factura sale solo de sumar.
4. **La placa sobrevive a la recarga.** No está en la línea: está en
   `tsc_remesas_vehiculo`, que esta corrida no toca.
"""

from __future__ import annotations

from datetime import date
from time import perf_counter
from typing import Any

from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session

from app.application.services.bitacora_ingesta import BitacoraIngesta
from app.core.errors import ErrorNoEncontrado, ErrorValidacion
from app.core.logging import obtener_logger
from app.domain.enums import EstadoCorrida
from app.infrastructure.fuentes.avansat import LecturaAvansat, leer_avansat
from app.infrastructure.models.transantacruz import (
    PLACA_ADMINISTRATIVA,
    TscCliente,
    TscCorridaIngesta,
    TscFacturaLinea,
    TscRechazoIngesta,
    TscRemesaVehiculo,
    TscVehiculo,
)
from app.infrastructure.models.usuario import Usuario
from app.schemas.transantacruz import (
    CorridaTscSalida,
    RechazoTscSalida,
    ResultadoImportacionPlacasSalida,
)

logger = obtener_logger(__name__)

TAMANO_LOTE = 2000


def normalizar_placa(cruda: object) -> str:
    """`uqf 103` → `UQF103`. El rubro administrativo se conserva tal cual."""
    texto = " ".join(str(cruda or "").split())
    if not texto:
        return ""
    if texto.lower().startswith("administrativo"):
        return PLACA_ADMINISTRATIVA
    return texto.replace(" ", "").replace("-", "").upper()


class TscIngestaService:
    def __init__(self, sesion: Session) -> None:
        self._sesion = sesion

    # ── Carga ─────────────────────────────────────────────────────────────────

    def ingerir_archivo(
        self, contenido: bytes, nombre: str, usuario: Usuario | None = None
    ) -> CorridaTscSalida:
        inicio = perf_counter()
        corrida = TscCorridaIngesta(
            usuario_id=usuario.id if usuario else None,
            archivo=nombre[:200],
            estado=EstadoCorrida.EN_CURSO.value,
        )
        self._sesion.add(corrida)
        self._sesion.flush()

        bitacora = BitacoraIngesta()
        try:
            lectura = leer_avansat(contenido)
        except ErrorValidacion as exc:
            corrida.estado = EstadoCorrida.FALLIDA.value
            corrida.mensaje = exc.mensaje
            corrida.duracion_ms = int((perf_counter() - inicio) * 1000)
            self._sesion.flush()
            raise

        try:
            with self._sesion.begin_nested():
                self._cargar(lectura, corrida, bitacora)
        except Exception as exc:
            corrida.estado = EstadoCorrida.FALLIDA.value
            corrida.mensaje = f"{type(exc).__name__}: {exc}"[:1000]
            corrida.aceptadas = 0
            logger.exception("tsc_ingesta_fallida", archivo=nombre)
        else:
            corrida.estado = (
                EstadoCorrida.COMPLETADA_CON_RECHAZOS.value
                if bitacora.rechazadas
                else EstadoCorrida.COMPLETADA.value
            )

        corrida.filas_leidas = lectura.leidas
        corrida.rechazadas = bitacora.rechazadas
        corrida.duracion_ms = int((perf_counter() - inicio) * 1000)
        for fila in bitacora.filas():
            self._sesion.add(TscRechazoIngesta(corrida_id=corrida.id, **fila))
        self._sesion.flush()

        logger.info(
            "tsc_ingesta_terminada",
            corrida=corrida.id,
            estado=corrida.estado,
            leidas=corrida.filas_leidas,
            aceptadas=corrida.aceptadas,
            rechazadas=corrida.rechazadas,
            facturas=corrida.facturas,
            duracion_ms=corrida.duracion_ms,
        )
        return self._a_salida(corrida, usuario.usuario if usuario else None)

    def _cargar(
        self, lectura: LecturaAvansat, corrida: TscCorridaIngesta, bitacora: BitacoraIngesta
    ) -> None:
        for rechazo in lectura.rechazos:
            bitacora.rechazar(rechazo.fila, rechazo.campo, rechazo.valor, rechazo.motivo)
        if not lectura.lineas:
            return

        clientes = self._resolver_clientes(lectura)
        facturas = {linea.factura for linea in lectura.lineas}
        self._sesion.execute(
            delete(TscFacturaLinea).where(TscFacturaLinea.factura.in_(sorted(facturas)))
        )

        lote: list[dict[str, object]] = []
        desde: date | None = None
        hasta: date | None = None
        for linea in lectura.lineas:
            desde = linea.fecha if desde is None or linea.fecha < desde else desde
            hasta = linea.fecha if hasta is None or linea.fecha > hasta else hasta
            lote.append(
                {
                    "corrida_id": corrida.id,
                    "fecha": linea.fecha,
                    "cliente_id": clientes[linea.nit],
                    "factura": linea.factura,
                    "consecutivo": linea.consecutivo,
                    "remesa": linea.remesa,
                    "es_reversion": linea.es_reversion,
                    "debito": linea.debito,
                    "credito": linea.credito,
                    "neto": linea.neto,
                }
            )
            if len(lote) >= TAMANO_LOTE:
                self._sesion.execute(insert(TscFacturaLinea), lote)
                lote.clear()
        if lote:
            self._sesion.execute(insert(TscFacturaLinea), lote)

        corrida.aceptadas = len(lectura.lineas)
        corrida.facturas = len(facturas)
        corrida.desde = desde
        corrida.hasta = hasta

    def _resolver_clientes(self, lectura: LecturaAvansat) -> dict[str, int]:
        existentes = {
            nit: (identificador, nombre)
            for identificador, nit, nombre in self._sesion.execute(
                select(TscCliente.id, TscCliente.nit, TscCliente.nombre)
            )
        }
        resultado: dict[str, int] = {}
        for linea in lectura.lineas:
            if linea.nit in resultado:
                continue
            actual = existentes.get(linea.nit)
            if actual is None:
                cliente = TscCliente(nit=linea.nit, nombre=linea.cliente[:200])
                self._sesion.add(cliente)
                self._sesion.flush()
                resultado[linea.nit] = cliente.id
                continue
            identificador, nombre = actual
            if nombre != linea.cliente[:200]:
                registro = self._sesion.get(TscCliente, identificador)
                if registro is not None:
                    registro.nombre = linea.cliente[:200]
            resultado[linea.nit] = identificador
        return resultado

    # ── Placas ────────────────────────────────────────────────────────────────

    def importar_placas(
        self, contenido: bytes, usuario: Usuario | None = None
    ) -> ResultadoImportacionPlacasSalida:
        """Carga asignaciones remesa → placa desde un libro con columnas
        `Remesa` y `Centro de costo` (la hoja `Datos` del informe histórico).

        Crea los vehículos que no existan y reemplaza la asignación de cada
        remesa que venga con placa. Las que vengan vacías o «Sin dato» se
        ignoran: no se borra una asignación por que el archivo no la traiga.
        """
        import io

        from openpyxl import load_workbook

        try:
            libro = load_workbook(io.BytesIO(contenido), data_only=True, read_only=True)
        except Exception as exc:
            raise ErrorValidacion("No se pudo abrir el libro de placas.") from exc

        try:
            hoja, fila_cabecera, columnas = self._cabecera_placas(libro)
            vehiculos = {
                placa: identificador
                for identificador, placa in self._sesion.execute(
                    select(TscVehiculo.id, TscVehiculo.placa)
                )
            }
            asignaciones: dict[str, int] = {}
            creados = 0
            leidas = 0
            sin_vehiculo = 0
            for fila in hoja.iter_rows(min_row=fila_cabecera + 1, values_only=True):
                remesa = str(fila[columnas["remesa"]] or "").replace(" ", "").upper()
                if not remesa:
                    continue
                leidas += 1
                placa = normalizar_placa(fila[columnas["centro de costo"]])
                if not placa or placa.upper().startswith("SINDATO"):
                    sin_vehiculo += 1
                    continue
                identificador = vehiculos.get(placa)
                if identificador is None:
                    vehiculo = TscVehiculo(placa=placa, activo=True)
                    self._sesion.add(vehiculo)
                    self._sesion.flush()
                    vehiculos[placa] = vehiculo.id
                    identificador = vehiculo.id
                    creados += 1
                asignaciones[remesa] = identificador
        finally:
            libro.close()

        self.asignar_remesas(list(asignaciones), None, usuario, por_remesa=asignaciones)
        return ResultadoImportacionPlacasSalida(
            vehiculos_creados=creados,
            remesas_asignadas=len(asignaciones),
            remesas_sin_vehiculo=sin_vehiculo,
            filas_leidas=leidas,
        )

    @staticmethod
    def _cabecera_placas(libro: Any) -> tuple[Any, int, dict[str, int]]:
        from app.infrastructure.fuentes.avansat import _normalizar

        for nombre in libro.sheetnames:
            hoja = libro[nombre]
            for numero, fila in enumerate(
                hoja.iter_rows(min_row=1, max_row=30, values_only=True), 1
            ):
                columnas = {
                    _normalizar(valor): indice
                    for indice, valor in enumerate(fila)
                    if valor is not None
                }
                if "remesa" in columnas and "centro de costo" in columnas:
                    return hoja, numero, columnas
        raise ErrorValidacion(
            "El libro de placas necesita una hoja con las columnas «Remesa» y «Centro de costo»."
        )

    def asignar_remesas(
        self,
        remesas: list[str],
        vehiculo_id: int | None,
        usuario: Usuario | None = None,
        *,
        por_remesa: dict[str, int] | None = None,
    ) -> int:
        """Asigna (o quita, con `vehiculo_id=None`) la placa de un lote de remesas."""
        if vehiculo_id is not None and self._sesion.get(TscVehiculo, vehiculo_id) is None:
            raise ErrorNoEncontrado(f"No existe el vehículo {vehiculo_id}.")
        claves = [r.replace(" ", "").upper() for r in remesas if r and r.strip()]
        if not claves:
            return 0
        existentes = {
            fila.remesa: fila
            for fila in self._sesion.execute(
                select(TscRemesaVehiculo).where(TscRemesaVehiculo.remesa.in_(claves))
            ).scalars()
        }
        tocadas = 0
        for clave in claves:
            destino = por_remesa.get(clave, vehiculo_id) if por_remesa else vehiculo_id
            actual = existentes.get(clave)
            if destino is None:
                if actual is not None:
                    self._sesion.delete(actual)
                    tocadas += 1
                continue
            if actual is None:
                self._sesion.add(
                    TscRemesaVehiculo(
                        remesa=clave,
                        vehiculo_id=destino,
                        usuario_id=usuario.id if usuario else None,
                    )
                )
                tocadas += 1
            elif actual.vehiculo_id != destino:
                actual.vehiculo_id = destino
                actual.usuario_id = usuario.id if usuario else None
                tocadas += 1
        self._sesion.flush()
        return tocadas

    # ── Lectura ───────────────────────────────────────────────────────────────

    def listar_corridas(self, limite: int = 50) -> list[CorridaTscSalida]:
        corridas = self._sesion.execute(
            select(TscCorridaIngesta).order_by(TscCorridaIngesta.cuando.desc()).limit(limite)
        ).scalars()
        autores = {
            fila[0]: fila[1] for fila in self._sesion.execute(select(Usuario.id, Usuario.usuario))
        }
        return [self._a_salida(c, autores.get(c.usuario_id)) for c in corridas]

    def rechazos(self, corrida_id: int) -> list[RechazoTscSalida]:
        if self._sesion.get(TscCorridaIngesta, corrida_id) is None:
            raise ErrorNoEncontrado(f"No existe la corrida {corrida_id}.")
        filas = self._sesion.execute(
            select(TscRechazoIngesta)
            .where(TscRechazoIngesta.corrida_id == corrida_id)
            .order_by(TscRechazoIngesta.fila)
        ).scalars()
        return [
            RechazoTscSalida(fila=r.fila, campo=r.campo, valor=r.valor, motivo=r.motivo)
            for r in filas
        ]

    def ultima_carga(self) -> TscCorridaIngesta | None:
        return self._sesion.execute(
            select(TscCorridaIngesta)
            .where(TscCorridaIngesta.estado != EstadoCorrida.FALLIDA.value)
            .order_by(TscCorridaIngesta.cuando.desc())
            .limit(1)
        ).scalar_one_or_none()

    def total_lineas(self) -> int:
        return int(self._sesion.execute(select(func.count(TscFacturaLinea.id))).scalar_one())

    @staticmethod
    def _a_salida(corrida: TscCorridaIngesta, quien: str | None) -> CorridaTscSalida:
        return CorridaTscSalida(
            id=corrida.id,
            cuando=corrida.cuando,
            quien=quien,
            archivo=corrida.archivo,
            desde=corrida.desde,
            hasta=corrida.hasta,
            estado=corrida.estado,
            filas_leidas=corrida.filas_leidas,
            aceptadas=corrida.aceptadas,
            rechazadas=corrida.rechazadas,
            facturas=corrida.facturas,
            duracion_ms=corrida.duracion_ms,
            mensaje=corrida.mensaje,
        )
