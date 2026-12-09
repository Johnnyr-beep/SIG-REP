"""Cliente HTTP de alto nivel para las APIs de Agriness (paginación, reintentos)."""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import date
from typing import Any

import httpx

from app.core.logging import obtener_logger
from app.infrastructure.fuentes.agriness.auth import AutenticadorAgriness
from app.infrastructure.fuentes.agriness.config import ConfiguracionAgriness
from app.infrastructure.fuentes.agriness.endpoints import ENDPOINTS, KPI_CODES, Endpoint

logger = obtener_logger(__name__)

_REINTENTAR = {408, 425, 429, 500, 502, 503, 504}
_CLAVES_LISTA = ("results", "data", "items", "content", "records", "list")


class ErrorApiAgriness(RuntimeError):
    def __init__(self, status: int, url: str, cuerpo: str) -> None:
        super().__init__(f"{status} {url}: {cuerpo[:300]}")
        self.status = status


def extraer_items(cuerpo: Any) -> list[dict[str, Any]]:
    """Lista directa, o diccionario con la lista bajo una clave conocida."""
    if cuerpo is None:
        return []
    if isinstance(cuerpo, list):
        return [c for c in cuerpo if isinstance(c, dict)]
    if isinstance(cuerpo, dict):
        for k in _CLAVES_LISTA:
            v = cuerpo.get(k)
            if isinstance(v, list):
                return [c for c in v if isinstance(c, dict)]
        if any(k in cuerpo for k in ("farm_uuid", "farm_id", "animal_uuid")):
            return [cuerpo]
    return []


class ClienteAgriness:
    def __init__(
        self,
        configuracion: ConfiguracionAgriness,
        http: httpx.Client | None = None,
        auth: AutenticadorAgriness | None = None,
    ) -> None:
        self.c = configuracion
        self.http = http or httpx.Client(
            timeout=httpx.Timeout(configuracion.timeout_s), verify=configuracion.verify_ssl
        )
        self._propio = http is None
        self.auth = auth or AutenticadorAgriness(configuracion, self.http)

    def cerrar(self) -> None:
        if self._propio:
            self.http.close()

    # ── HTTP ─────────────────────────────────────────────────────────────────

    def _peticion(self, metodo: str, path: str, cuerpo: dict[str, Any] | None = None) -> Any:
        url = f"{self.c.gateway_url}{path}"
        espera = 2.0
        for intento in range(1, self.c.max_retries + 1):
            try:
                r = self.http.request(
                    metodo,
                    url,
                    headers=self.auth.cabeceras(path),
                    json=cuerpo,
                    timeout=self.c.timeout_s,
                )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                if intento >= self.c.max_retries:
                    raise ErrorApiAgriness(
                        598, url, f"error de red tras {intento} intentos: {exc!r}"
                    ) from exc
                logger.warning("agriness_red", url=url, intento=intento, espera=espera)
                time.sleep(espera)
                espera = min(espera * 2, 60)
                continue
            if r.status_code == 401 and intento == 1:
                logger.warning("agriness_401_renovando_tokens", url=url)
                self.auth.invalidar()
                continue
            if r.status_code == 403:
                raise ErrorApiAgriness(
                    403,
                    url,
                    "Sin permiso: el usuario S4 no está habilitado para leer datos vía API "
                    "(solicitar liberación a Agriness). " + r.text,
                )
            if r.status_code in _REINTENTAR and intento < self.c.max_retries:
                espera_srv = r.headers.get("Retry-After")
                pausa = float(espera_srv) if espera_srv else espera
                logger.warning("agriness_reintento", url=url, status=r.status_code, espera=pausa)
                time.sleep(pausa)
                espera = min(espera * 2, 60)
                continue
            if r.status_code == 204:
                return None
            if r.status_code >= 400:
                raise ErrorApiAgriness(r.status_code, url, r.text)
            if not r.content:
                return None
            datos = r.json()
            # Agriness devuelve errores de validación con HTTP 200 y {"message": {...}}.
            if (
                isinstance(datos, dict)
                and "message" in datos
                and not any(k in datos for k in _CLAVES_LISTA)
            ):
                raise ErrorApiAgriness(422, url, f"validación: {datos['message']}")
            return datos
        raise ErrorApiAgriness(599, url, "agotados los reintentos")

    def post(self, path: str, cuerpo: dict[str, Any]) -> Any:
        return self._peticion("POST", path, cuerpo)

    def get(self, path: str) -> Any:
        return self._peticion("GET", path)

    # ── Catálogos ────────────────────────────────────────────────────────────

    def granjas(self) -> list[dict[str, Any]]:
        """Respuesta real: `{"count", "data": [{farm_uuid, farm_name, holding_uuid, ?}]}`."""
        return extraer_items(self.get(self.c.farms_path))

    def uuids_granjas(self) -> list[str]:
        if self.c.farms:
            return list(self.c.farms)
        salida: list[str] = []
        for g in self.granjas():
            uid = g.get("farm_uuid") or g.get("uuid") or g.get("id")
            if uid:
                salida.append(str(uid))
        return salida

    def uuids_holdings(self) -> list[str]:
        vistos: list[str] = []
        for g in self.granjas():
            h = g.get("holding_uuid")
            if h and h not in vistos:
                vistos.append(str(h))
        return vistos

    # ── Rutas ────────────────────────────────────────────────────────────────

    def ruta(self, ep: Endpoint) -> str:
        if ep.kind in ("s1_event", "s1_snapshot"):
            return f"{self.c.ctx_sitio1}{ep.path}"
        if ep.kind in ("lote_event", "consumo"):
            return f"{self.c.ctx_lotes}{ep.path}"
        return {
            "kpi_s1": self.c.ctx_kpi_s1,
            "kpi_s2": self.c.ctx_kpi_s2,
            "kpi_s3": self.c.ctx_kpi_s3,
        }[ep.name]

    # ── Paginación ───────────────────────────────────────────────────────────

    def paginar(
        self, path: str, cuerpo: dict[str, Any], tamano: int | None = None
    ) -> Iterator[dict[str, Any]]:
        limite = tamano or self.c.page_size
        offset = 0
        while True:
            pagina = self.post(path, {**cuerpo, "offset": offset, "limit": limite})
            items = extraer_items(pagina)
            yield from items
            if len(items) < limite:
                break
            offset += limite

    # ── Consultas ────────────────────────────────────────────────────────────

    def eventos(
        self,
        ep: Endpoint,
        granjas: list[str],
        desde: date,
        hasta: date,
        comportamiento: str = "event_date",
    ) -> Iterator[dict[str, Any]]:
        """Eventos transaccionales (Sitio 1, lotes y consumos)."""
        comun = {
            "start_date": desde.isoformat(),
            "end_date": hasta.isoformat(),
            "start_end_date_behavior": comportamiento,
        }
        if ep.kind == "consumo":
            holdings = [self.c.holding_uuid] if self.c.holding_uuid else self.uuids_holdings()
            for h in holdings:
                yield from self.paginar(self.ruta(ep), {"holding": h, **comun})
            return
        yield from self.paginar(self.ruta(ep), {"farms": granjas, **comun})

    def foto(self, ep: Endpoint, granjas: list[str], referencia: date) -> Iterator[dict[str, Any]]:
        """Foto del plantel a una fecha (`animal-list`)."""
        cuerpo = {"farms": granjas, "reference_date": referencia.isoformat()}
        for fila in self.paginar(self.ruta(ep), cuerpo):
            fila.setdefault("reference_date", referencia.isoformat())
            yield fila

    def kpis(
        self,
        ep: Endpoint,
        granjas: list[str],
        desde: date,
        hasta: date,
        codigos: list[str] | None = None,
    ) -> Iterator[dict[str, Any]]:
        """KPIs aplanados: una fila por (granja, período, código).

        Formato real: `{"count": n, "data": [{"key": "2026-11", "kpis": {CODIGO: valor}}]}`.
        No existe agrupación por lote ni por grupo de servicio; se consulta
        granja por granja para que `key` sea el período.
        """
        for granja in granjas:
            cuerpo = {
                "farms": [granja],
                "start_date": desde.isoformat(),
                "end_date": hasta.isoformat(),
                "group_by": "reference_date",
                "date_format": "year_month",
                "sort": "asc",
                "kpis": codigos or KPI_CODES[ep.name],
            }
            for fila in self.paginar(self.ruta(ep), cuerpo, tamano=100):
                base = {k: v for k, v in fila.items() if k != "kpis"}
                for codigo, valor in (fila.get("kpis") or {}).items():
                    yield {
                        **base,
                        "farm_uuid": granja,
                        "farm_id": granja,
                        "period": fila.get("key"),
                        "kpi": codigo,
                        "value": valor,
                    }

    def endpoint(self, nombre: str) -> Endpoint:
        return ENDPOINTS[nombre]
