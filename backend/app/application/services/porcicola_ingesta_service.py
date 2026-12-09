"""ETL de Agroporcícola: Agriness → `porcicola_raw`, con bitácora por endpoint.

Cuatro modos, portados del conector original:

- **inicial**: por fecha de evento (`event_date`), en ventanas mensuales, para
  cargar un histórico. No borra nada: hace *upsert* por clave natural.
- **incremental**: por `last_modified` desde la última corrida exitosa del
  endpoint menos un solape de seguridad (3 días). Es lo que trae los eventos
  creados, corregidos o eliminados (`is_deleted`) sin releer el año.
- **foto**: `animal-list` a una fecha de referencia (ayer), una fila por animal.
- **kpi**: los indicadores precalculados de Agriness del mes en curso y los dos
  anteriores (los meses cerrados cambian cuando se digitan eventos tardíos).

`diaria()` encadena incremental + foto + KPIs y es lo que corre el programador
a las 06:00. Un endpoint que falla queda anotado en la bitácora y **no detiene**
a los demás: un 500 en consumos no debe dejar sin partos al tablero.
"""

from __future__ import annotations

from calendar import monthrange
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import obtener_settings
from app.core.logging import obtener_logger
from app.infrastructure.fuentes.agriness import (
    KPIS,
    SNAPSHOTS,
    TRANSACCIONALES,
    ClienteAgriness,
    ConfiguracionAgriness,
    Endpoint,
    clave_natural,
)
from app.infrastructure.models.mixins import ahora_utc
from app.infrastructure.models.porcicola import PorcicolaCorridaEtl, PorcicolaRaw

logger = obtener_logger(__name__)

LOTE_UPSERT = 500


def ventanas_mensuales(desde: date, hasta: date) -> Iterator[tuple[date, date]]:
    """Divide `[desde, hasta]` en meses para no pedir rangos enormes a la API."""
    actual = desde
    while actual <= hasta:
        ultimo = date(actual.year, actual.month, monthrange(actual.year, actual.month)[1])
        yield actual, min(ultimo, hasta)
        actual = ultimo + timedelta(days=1)


@dataclass
class ResultadoEtl:
    """Filas por endpoint (-1 = falló) y la lista de los que fallaron."""

    filas: dict[str, int] = field(default_factory=dict)
    fallidos: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(v for v in self.filas.values() if v > 0)


class PorcicolaIngestaService:
    def __init__(
        self,
        sesion: Session,
        cliente: ClienteAgriness | None = None,
        usuario: str | None = None,
    ) -> None:
        self._sesion = sesion
        self._cliente = cliente
        self._propio = cliente is None
        self._usuario = usuario

    # ── Cliente ──────────────────────────────────────────────────────────────

    @property
    def cliente(self) -> ClienteAgriness:
        if self._cliente is None:
            self._cliente = ClienteAgriness(
                ConfiguracionAgriness.desde_settings(obtener_settings())
            )
        return self._cliente

    def cerrar(self) -> None:
        if self._propio and self._cliente is not None:
            self._cliente.cerrar()

    def granjas(self) -> list[str]:
        return self.cliente.uuids_granjas()

    # ── Bitácora y upsert ────────────────────────────────────────────────────

    def _correr(
        self,
        ep: Endpoint,
        modo: str,
        desde: date | None,
        hasta: date | None,
        filas: Iterable[dict[str, object]],
    ) -> int:
        corrida = PorcicolaCorridaEtl(
            endpoint=ep.name,
            mode=modo,
            start_date=desde.isoformat() if desde else None,
            end_date=hasta.isoformat() if hasta else None,
            started_at=ahora_utc(),
            usuario=self._usuario,
        )
        self._sesion.add(corrida)
        self._sesion.flush()
        total = 0
        try:
            lote: list[dict[str, object]] = []
            for fila in filas:
                lote.append(fila)
                if len(lote) >= LOTE_UPSERT:
                    total += self._upsert(ep, lote)
                    lote.clear()
            total += self._upsert(ep, lote)
            corrida.rows = total
            corrida.ok = True
            corrida.finished_at = ahora_utc()
            self._sesion.commit()
            logger.info("porcicola_etl_endpoint", endpoint=ep.name, modo=modo, filas=total)
        except Exception as exc:
            self._sesion.rollback()
            corrida = self._sesion.get(PorcicolaCorridaEtl, corrida.id) or corrida
            corrida.rows = total
            corrida.ok = False
            corrida.error = f"{type(exc).__name__}: {exc}"[:2000]
            corrida.finished_at = ahora_utc()
            self._sesion.add(corrida)
            self._sesion.commit()
            logger.exception("porcicola_etl_endpoint_fallo", endpoint=ep.name, modo=modo)
            raise
        return total

    def _upsert(self, ep: Endpoint, filas: list[dict[str, object]]) -> int:
        if not filas:
            return 0
        ahora = ahora_utc()
        # Dentro del lote la última ocurrencia gana.
        unicos: dict[str, dict[str, object]] = {clave_natural(ep, f): f for f in filas}
        existentes = {
            r.natural_key: r
            for r in self._sesion.execute(
                select(PorcicolaRaw).where(
                    PorcicolaRaw.endpoint == ep.name,
                    PorcicolaRaw.natural_key.in_(list(unicos)),
                )
            ).scalars()
        }
        for clave, fila in unicos.items():
            fecha = str(fila.get(ep.date_field) or fila.get("event_date") or "")[:10] or None
            valores = {
                "farm_uuid": fila.get("farm_uuid") or fila.get("farm_id"),
                "event_date": fecha,
                "last_modified": fila.get("last_modified"),
                "is_deleted": bool(fila.get("is_deleted", False)),
                "payload": fila,
                "loaded_at": ahora,
            }
            registro = existentes.get(clave)
            if registro is None:
                self._sesion.add(PorcicolaRaw(endpoint=ep.name, natural_key=clave, **valores))
            else:
                for k, v in valores.items():
                    setattr(registro, k, v)
        self._sesion.flush()
        return len(unicos)

    def _ultimo_exito(self, endpoint: str) -> date | None:
        fin = self._sesion.execute(
            select(PorcicolaCorridaEtl.finished_at)
            .where(PorcicolaCorridaEtl.endpoint == endpoint, PorcicolaCorridaEtl.ok.is_(True))
            .order_by(PorcicolaCorridaEtl.finished_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        return fin.date() if fin else None

    def _seguro(self, salida: ResultadoEtl, ep: Endpoint, fn: Callable[[], int]) -> None:
        try:
            salida.filas[ep.name] = fn()
        except Exception as exc:
            logger.error("porcicola_etl_omitido", endpoint=ep.name, error=str(exc)[:300])
            salida.filas[ep.name] = -1
            salida.fallidos.append(ep.name)

    # ── Modos ────────────────────────────────────────────────────────────────

    def inicial(
        self,
        granjas: list[str],
        desde: date,
        hasta: date,
        endpoints: list[Endpoint] | None = None,
    ) -> ResultadoEtl:
        salida = ResultadoEtl()
        for ep in endpoints or TRANSACCIONALES:

            def cargar(ep: Endpoint = ep) -> int:
                return sum(
                    self._correr(
                        ep,
                        "initial",
                        vi,
                        vf,
                        self.cliente.eventos(ep, granjas, vi, vf, "event_date"),
                    )
                    for vi, vf in ventanas_mensuales(desde, hasta)
                )

            self._seguro(salida, ep, cargar)
        return salida

    def incremental(
        self,
        granjas: list[str],
        hasta: date | None = None,
        endpoints: list[Endpoint] | None = None,
    ) -> ResultadoEtl:
        hasta = hasta or date.today()
        solape = timedelta(days=self.cliente.c.overlap_days)
        salida = ResultadoEtl()
        for ep in endpoints or TRANSACCIONALES:
            ultimo = self._ultimo_exito(ep.name)
            desde = (ultimo or (hasta - timedelta(days=30))) - solape

            def cargar(ep: Endpoint = ep, desde: date = desde) -> int:
                return self._correr(
                    ep,
                    "incremental",
                    desde,
                    hasta,
                    self.cliente.eventos(ep, granjas, desde, hasta, "last_modified"),
                )

            self._seguro(salida, ep, cargar)
        return salida

    def fotos(self, granjas: list[str], referencia: date | None = None) -> ResultadoEtl:
        referencia = referencia or (date.today() - timedelta(days=1))
        salida = ResultadoEtl()
        for ep in SNAPSHOTS:

            def cargar(ep: Endpoint = ep) -> int:
                return self._correr(
                    ep,
                    "snapshot",
                    referencia,
                    referencia,
                    self.cliente.foto(ep, granjas, referencia),
                )

            self._seguro(salida, ep, cargar)
        return salida

    def kpis(self, granjas: list[str], desde: date, hasta: date) -> ResultadoEtl:
        salida = ResultadoEtl()
        for ep in KPIS:

            def cargar(ep: Endpoint = ep) -> int:
                return self._correr(
                    ep, "kpi", desde, hasta, self.cliente.kpis(ep, granjas, desde, hasta)
                )

            self._seguro(salida, ep, cargar)
        return salida

    def diaria(self, granjas: list[str] | None = None) -> ResultadoEtl:
        """Incremental + foto de ayer + KPIs de los últimos tres meses."""
        granjas = granjas or self.granjas()
        hoy = date.today()
        salida = self.incremental(granjas, hasta=hoy)
        fotos = self.fotos(granjas, hoy - timedelta(days=1))
        primero = (hoy.replace(day=1) - timedelta(days=62)).replace(day=1)
        kpis = self.kpis(granjas, primero, hoy)
        for parte in (fotos, kpis):
            salida.filas.update(parte.filas)
            salida.fallidos.extend(parte.fallidos)
        return salida

    def historico(self, desde: date, hasta: date | None = None) -> ResultadoEtl:
        """Carga inicial completa: eventos por fecha, foto de ayer y KPIs del rango."""
        hasta = hasta or date.today()
        granjas = self.granjas()
        salida = self.inicial(granjas, desde, hasta)
        fotos = self.fotos(granjas, hasta - timedelta(days=1))
        kpis = self.kpis(granjas, desde.replace(day=1), hasta)
        for parte in (fotos, kpis):
            salida.filas.update(parte.filas)
            salida.fallidos.extend(parte.fallidos)
        return salida

    # ── Consultas para la pantalla ───────────────────────────────────────────

    def corridas(self, limite: int = 200) -> list[PorcicolaCorridaEtl]:
        return list(
            self._sesion.execute(
                select(PorcicolaCorridaEtl).order_by(PorcicolaCorridaEtl.id.desc()).limit(limite)
            ).scalars()
        )
