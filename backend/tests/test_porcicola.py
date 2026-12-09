"""Agroporcícola: cliente Agriness, carga a `porcicola_raw`, mart y API."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.services.porcicola_ingesta_service import (
    PorcicolaIngestaService,
    ventanas_mensuales,
)
from app.application.services.porcicola_mart_service import PorcicolaMartService
from app.infrastructure.fuentes.agriness import (
    ENDPOINTS,
    ClienteAgriness,
    ConfiguracionAgriness,
    ErrorApiAgriness,
    clave_natural,
)
from app.infrastructure.models.porcicola import PorcicolaCorridaEtl, PorcicolaMeta, PorcicolaRaw

UCC = "d3c23bc9-425e-45ea-a533-cfd7bf215c44"
MAGUA = "6517ed85-eeff-4bee-821c-2e99008f0f09"
GLORIA = "119baba0-cefb-4409-b640-f348687baab7"


# ── Cliente HTTP simulado ────────────────────────────────────────────────────


def _config() -> ConfiguracionAgriness:
    return ConfiguracionAgriness(
        am_url="https://am.test",
        gateway_url="https://gw.test",
        consumer_key=SecretStr("ck"),
        consumer_secret=SecretStr("cs"),
        wso2_user="santacruz",
        wso2_password=SecretStr("w"),
        api_key=SecretStr("apikey-xyz"),
        s4_user="sistemas@test",
        s4_password=SecretStr("p"),
        page_size=2,
        max_retries=3,
    )


def _cliente(manejador: Any) -> tuple[ClienteAgriness, list[httpx.Request]]:
    llamadas: list[httpx.Request] = []

    def responder(request: httpx.Request) -> httpx.Response:
        llamadas.append(request)
        if request.url.host == "am.test" and request.url.path == "/oauth2/token":
            return httpx.Response(
                200, json={"access_token": "WSO2TOKEN", "expires_in": 3600, "refresh_token": "r"}
            )
        if request.url.path.endswith("/api/v1/login"):
            return httpx.Response(200, json={"access_token": "S4TOKEN", "expires_in": 518400})
        return manejador(request)  # type: ignore[no-any-return]

    http = httpx.Client(transport=httpx.MockTransport(responder))
    return ClienteAgriness(_config(), http=http), llamadas


def test_cabeceras_por_producto_y_paginacion() -> None:
    paginas = {
        0: {"count": 3, "data": [{"event_uuid": "a"}, {"event_uuid": "b"}]},
        2: {"count": 3, "data": [{"event_uuid": "c"}]},
    }

    def manejador(request: httpx.Request) -> httpx.Response:
        cuerpo = json.loads(request.content)
        return httpx.Response(200, json=paginas[cuerpo["offset"]])

    cliente, llamadas = _cliente(manejador)
    filas = list(
        cliente.eventos(ENDPOINTS["s1_farrowing"], [UCC], date(2026, 1, 1), date(2026, 1, 31))
    )
    assert [f["event_uuid"] for f in filas] == ["a", "b", "c"]
    datos = [r for r in llamadas if r.url.path.startswith("/sitio1-swine-default/v1")]
    assert len(datos) == 2
    # Sitio 1 va con OAuth2 y el token S4 en HTTP-AUTHORIZATION, sin Bearer.
    assert datos[0].headers["Authorization"] == "Bearer WSO2TOKEN"
    assert datos[0].headers["HTTP-AUTHORIZATION"] == "S4TOKEN"
    assert "apikey" not in datos[0].headers
    cuerpo = json.loads(datos[0].content)
    assert cuerpo["farms"] == [UCC]
    assert cuerpo["start_end_date_behavior"] == "event_date"
    assert cuerpo["limit"] == 2


def test_lotes_usan_api_key_y_kpis_se_aplanan() -> None:
    def manejador(request: httpx.Request) -> httpx.Response:
        if "animal-group/input" in request.url.path:
            return httpx.Response(200, json={"data": [{"event_uuid": "x"}]})
        if request.url.path.endswith("/finishing/kpis"):
            return httpx.Response(
                200,
                json={
                    "count": 1,
                    "data": [
                        {"key": "2026-03", "kpis": {"DAILY_WEIGHT_GAIN_STAGE": 0.8, "X": None}}
                    ],
                },
            )
        raise AssertionError(request.url.path)

    cliente, llamadas = _cliente(manejador)
    list(cliente.eventos(ENDPOINTS["lote_input"], [MAGUA], date(2026, 1, 1), date(2026, 1, 31)))
    entrada = next(r for r in llamadas if "animal-group/input" in r.url.path)
    assert entrada.headers["apikey"] == "apikey-xyz"
    assert "Authorization" not in entrada.headers
    kpis = list(cliente.kpis(ENDPOINTS["kpi_s3"], [GLORIA], date(2026, 1, 1), date(2026, 3, 31)))
    assert kpis == [
        {
            "key": "2026-03",
            "farm_uuid": GLORIA,
            "farm_id": GLORIA,
            "period": "2026-03",
            "kpi": "DAILY_WEIGHT_GAIN_STAGE",
            "value": 0.8,
        },
        {
            "key": "2026-03",
            "farm_uuid": GLORIA,
            "farm_id": GLORIA,
            "period": "2026-03",
            "kpi": "X",
            "value": None,
        },
    ]


def test_reintenta_503_renueva_en_401_y_traduce_validacion(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.infrastructure.fuentes.agriness.cliente.time.sleep", lambda _s: None)
    intentos = {"n": 0}

    def manejador(request: httpx.Request) -> httpx.Response:
        intentos["n"] += 1
        if intentos["n"] == 1:
            return httpx.Response(401)
        if intentos["n"] == 2:
            return httpx.Response(503, headers={"Retry-After": "0"})
        if intentos["n"] == 3:
            return httpx.Response(200, json={"data": [{"event_uuid": "ok"}]})
        return httpx.Response(200, json={"message": {"farms": ["required"]}})

    cliente, llamadas = _cliente(manejador)
    filas = list(cliente.eventos(ENDPOINTS["s1_mating"], [UCC], date(2026, 1, 1), date(2026, 1, 2)))
    assert [f["event_uuid"] for f in filas] == ["ok"]
    # Tras el 401 se volvieron a pedir los dos tokens.
    assert sum(1 for r in llamadas if r.url.path == "/oauth2/token") == 2
    with pytest.raises(ErrorApiAgriness) as exc:
        list(cliente.eventos(ENDPOINTS["s1_mating"], [UCC], date(2026, 1, 1), date(2026, 1, 2)))
    assert exc.value.status == 422


def test_clave_natural_usa_fallback_y_hash() -> None:
    ep = ENDPOINTS["s1_farrowing"]
    assert clave_natural(ep, {"event_uuid": "e1"}) == "e1"
    assert (
        clave_natural(ep, {"animal_uuid": "a", "cycle": 3, "initial_event_date": "2026-02-01"})
        == "a|3|2026-02-01"
    )
    assert clave_natural(ep, {"otra": 1}).startswith("sha1:")


def test_ventanas_mensuales_cubren_el_rango_sin_solapar() -> None:
    ventanas = list(ventanas_mensuales(date(2026, 1, 15), date(2026, 3, 10)))
    assert ventanas == [
        (date(2026, 1, 15), date(2026, 1, 31)),
        (date(2026, 2, 1), date(2026, 2, 28)),
        (date(2026, 3, 1), date(2026, 3, 10)),
    ]


# ── Ingesta ──────────────────────────────────────────────────────────────────


class _ClienteFalso:
    """Devuelve filas fijas por endpoint; `fallar` hace explotar uno."""

    def __init__(self, filas: dict[str, list[dict[str, Any]]], fallar: str | None = None) -> None:
        self.filas = filas
        self.fallar = fallar
        self.c = _config()

    def uuids_granjas(self) -> list[str]:
        return [UCC]

    def eventos(
        self,
        ep: Any,
        granjas: list[str],
        desde: date,
        hasta: date,
        comportamiento: str = "event_date",
    ) -> Iterator[dict[str, Any]]:
        if ep.name == self.fallar:
            raise ErrorApiAgriness(500, "x", "boom")
        yield from self.filas.get(ep.name, [])

    def foto(self, ep: Any, granjas: list[str], referencia: date) -> Iterator[dict[str, Any]]:
        yield from self.filas.get(ep.name, [])

    def kpis(
        self, ep: Any, granjas: list[str], desde: date, hasta: date
    ) -> Iterator[dict[str, Any]]:
        yield from self.filas.get(ep.name, [])

    def cerrar(self) -> None:
        pass


def test_ingesta_hace_upsert_por_clave_y_anota_errores(sesion: Session) -> None:
    filas = {
        "s1_farrowing": [
            {
                "event_uuid": "p1",
                "farm_uuid": UCC,
                "initial_event_date": "2026-02-03",
                "liveborn": 12,
            },
            {
                "event_uuid": "p1",
                "farm_uuid": UCC,
                "initial_event_date": "2026-02-03",
                "liveborn": 13,
            },
        ],
    }
    servicio = PorcicolaIngestaService(sesion, cliente=_ClienteFalso(filas, fallar="s1_mating"))  # type: ignore[arg-type]

    resultado = servicio.inicial([UCC], date(2026, 2, 1), date(2026, 2, 28))

    assert resultado.filas["s1_farrowing"] == 1
    assert resultado.filas["s1_mating"] == -1
    assert resultado.fallidos == ["s1_mating"]
    guardado = sesion.execute(select(PorcicolaRaw)).scalars().all()
    assert len(guardado) == 1
    assert guardado[0].payload["liveborn"] == 13
    assert guardado[0].event_date == "2026-02-03"
    corridas = {c.endpoint: c for c in sesion.execute(select(PorcicolaCorridaEtl)).scalars()}
    assert corridas["s1_farrowing"].ok is True and corridas["s1_farrowing"].rows == 1
    assert corridas["s1_mating"].ok is False and "boom" in (corridas["s1_mating"].error or "")

    # Una segunda carga con la misma clave actualiza, no duplica; y marca borrados.
    filas["s1_farrowing"] = [
        {
            "event_uuid": "p1",
            "farm_uuid": UCC,
            "initial_event_date": "2026-02-03",
            "liveborn": 14,
            "is_deleted": True,
        }
    ]
    servicio.incremental([UCC], hasta=date(2026, 3, 1), endpoints=[ENDPOINTS["s1_farrowing"]])
    guardado = sesion.execute(select(PorcicolaRaw)).scalars().all()
    assert len(guardado) == 1
    assert guardado[0].is_deleted is True


# ── Mart ─────────────────────────────────────────────────────────────────────


def _raw(sesion: Session, endpoint: str, filas: list[dict[str, Any]]) -> None:
    ep = ENDPOINTS[endpoint]
    for f in filas:
        sesion.add(
            PorcicolaRaw(
                endpoint=endpoint,
                natural_key=clave_natural(ep, f),
                farm_uuid=f.get("farm_uuid"),
                event_date=str(f.get(ep.date_field) or f.get("event_date") or "")[:10] or None,
                is_deleted=bool(f.get("is_deleted", False)),
                payload=f,
            )
        )


def _metas(sesion: Session) -> None:
    for clave, meta, tol, mayor in (
        ("nacidos_vivos", 12, 1, True),
        ("tasa_paricion", 85, 5, True),
        ("finishing_gdp", 800, 50, True),
        ("finishing_ca", 2.7, 0.2, False),
        ("finishing_mort", 3, 2, False),
    ):
        sesion.add(
            PorcicolaMeta(
                clave=clave,
                meta=Decimal(str(meta)),
                tolerancia=Decimal(str(tol)),
                mayor_es_mejor=mayor,
            )
        )


def test_mart_calcula_cria_y_lotes_desde_el_crudo(sesion: Session) -> None:
    _metas(sesion)
    ev = {"farm_uuid": UCC, "group_name": "G1", "created": "2026-02-04"}
    _raw(
        sesion,
        "s1_mating",
        [
            {
                **ev,
                "event_uuid": "m1",
                "animal_uuid": "A",
                "cycle": 2,
                "mating_event_date_1": "2025-10-15",
                "event_date": "2025-10-15",
                "weaning_mating_interval": 5,
            },
            {
                **ev,
                "event_uuid": "m2",
                "animal_uuid": "B",
                "cycle": 1,
                "mating_event_date_1": "2025-10-16",
                "event_date": "2025-10-16",
            },
        ],
    )
    _raw(
        sesion,
        "s1_farrowing",
        [
            {
                **ev,
                "event_uuid": "p1",
                "animal_uuid": "A",
                "cycle": 2,
                "initial_event_date": "2026-02-03",
                "liveborn": 12,
                "farrowing_stillborn": 1,
                "farrowing_mummified": 1,
                "piglets_average_weight": 1.4,
            },
            {
                **ev,
                "event_uuid": "p2",
                "animal_uuid": "B",
                "cycle": 1,
                "initial_event_date": "2026-02-05",
                "liveborn": 10,
                "farrowing_stillborn": 0,
                "farrowing_mummified": 0,
                "piglets_average_weight": 1.2,
            },
            # Borrado lógico: no debe contar.
            {
                **ev,
                "event_uuid": "p3",
                "animal_uuid": "C",
                "cycle": 1,
                "initial_event_date": "2026-02-06",
                "liveborn": 99,
                "is_deleted": True,
            },
        ],
    )
    _raw(
        sesion,
        "s1_weaning",
        [
            {
                **ev,
                "event_uuid": "w1",
                "animal_uuid": "A",
                "cycle": 2,
                "event_date": "2026-02-24",
                "quantity": 11,
                "weaning_type": "Total",
                "is_nurse_sow": False,
                "piglets_average_weight": 6.0,
                "piglet_age": 21,
            },
        ],
    )
    _raw(
        sesion,
        "s1_piglet_death",
        [
            {
                **ev,
                "event_uuid": "d1",
                "animal_uuid": "B",
                "cycle": 1,
                "event_date": "2026-02-10",
                "quantity": 2,
                "cause": "Aplastamiento",
            },
        ],
    )
    _raw(
        sesion,
        "s1_repro_loss",
        [
            {
                **ev,
                "event_uuid": "l1",
                "animal_uuid": "D",
                "cycle": 1,
                "event_date": "2026-02-12",
                "reproductive_loss_type": "return_to_estrus",
                "gestation_days": 21,
            },
        ],
    )
    _raw(
        sesion,
        "kpi_s1",
        [
            {
                "farm_uuid": UCC,
                "farm_id": UCC,
                "period": "2026-02",
                "kpi": "ACTIVE_SOWS_INVENTORY",
                "value": 600,
            },
            {
                "farm_uuid": UCC,
                "farm_id": UCC,
                "period": "2026-02",
                "kpi": "FARROWING_RATE",
                "value": 80,
            },
        ],
    )
    lote = {
        "farm_uuid": GLORIA,
        "animal_group_uuid": "L1",
        "animal_group_name": "0426",
        "stage": "finishing",
        "created": "2026-04-05",
    }
    _raw(
        sesion,
        "lote_input",
        [
            {
                **lote,
                "event_uuid": "i1",
                "event_type": "purchase",
                "event_date": "2026-04-01",
                "quantity": 100,
                "total_weight": 2500.0,
                "average_weight": 25.0,
                "average_birthdate": "2026-01-20",
                "facility_name": "GALPON 1",
            },
        ],
    )
    _raw(
        sesion,
        "lote_output",
        [
            {
                **lote,
                "event_uuid": "o1",
                "event_type": "sale",
                "event_date": "2026-06-30",
                "quantity": 95,
                "total_weight": 9500.0,
                "average_weight": 100.0,
                "average_birthdate": "2026-01-20",
            },
        ],
    )
    _raw(
        sesion,
        "lote_death",
        [
            {
                **lote,
                "event_uuid": "x1",
                "event_date": "2026-05-10",
                "quantity": 5,
                "cause_name": "Neumonía",
            },
        ],
    )
    _raw(
        sesion,
        "lote_consumo",
        [
            {
                "farm_uuid": GLORIA,
                "animal_group_uuid": "L1",
                "supply_name": "Alimento ceba",
                "stage_name": "finishing",
                "quantity": 17500.0,
                "event_date": "2026-05-01",
                "event_uuid": "c1",
            },
            {
                "farm_uuid": GLORIA,
                "animal_group_uuid": "L1",
                "supply_name": "Vacuna circovirus",
                "stage_name": "finishing",
                "quantity": 100.0,
                "event_date": "2026-05-01",
                "event_uuid": "c2",
            },
        ],
    )
    sesion.flush()

    datos = PorcicolaMartService(sesion, hoy=date(2026, 7, 15)).construir()

    feb = datos["cria"]["mensual"]["2026-02"]
    assert feb["partos"] == 2
    assert feb["nacidos_vivos"] == 11.0
    assert feb["nacidos_totales"] == 12.0  # (12+1+1 + 10) / 2
    assert feb["pct_nacidos_muertos"] == pytest.approx(4.17, abs=0.01)
    assert feb["destetados_hembra"] == 11.0
    assert feb["pct_mort_predestete"] == pytest.approx(9.09, abs=0.01)
    assert feb["madres"] == 600 and feb["tasa_paricion"] == 80
    assert feb["dias_gestacion"] == pytest.approx(111.5, abs=0.1)  # A: 111 días; B: 112
    assert datos["cria"]["dnp_causa"]["2026-02"]["Repetición de celo"] == 21
    assert datos["cria"]["pareto_muerte_lechones"] == {"Aplastamiento": 2}
    assert [b["banda"] for b in datos["cria"]["bandas"]] == ["G1"]

    lote_g = datos["lotes"]["ceba"]["gloria"]
    ficha = lote_g["lotes"][0]
    assert ficha["estado"] == "Cerrado" and ficha["evaluable"] is True
    assert ficha["peso_entrada"] == 25.0 and ficha["peso_salida"] == 100.0
    assert ficha["dias"] == 90 and ficha["gdp"] == pytest.approx(833, abs=1)
    assert ficha["alimento_kg"] == 17500  # la vacuna no es alimento
    assert ficha["ca"] == pytest.approx(2.5, abs=0.01)  # 17500 / (9500 - 2500)
    assert ficha["pct_mortalidad"] == 5.0
    assert lote_g["anual"]["lotes_cerrados"] == 1 and lote_g["anual"]["gdp"] == ficha["gdp"]
    assert datos["lotes"]["ceba"]["total"]["anual"]["ventas_planta"] == 95
    assert any("Vendidos a planta" in e[1] for e in datos["flujo"])
    # Mortalidad 5 % > meta 3 con tolerancia 2 → alerta amarilla.
    alerta = next(
        a
        for a in datos["alertas"]
        if "Ceba La Gloria" in a["titulo"] and "Mortalidad" in a["titulo"]
    )
    assert alerta["nivel"] == "warn"
    assert datos["metas"]["finishing_ca"] == {"meta": 2.7, "tol": 0.2, "mayor": 0}
    assert datos["datos_hasta"] == "2026-02"
    json.dumps(datos)  # serializable: sin NaN ni tipos de numpy


# ── API ──────────────────────────────────────────────────────────────────────


def test_api_tablero_sin_datos_y_metas_editables(
    cliente_http: TestClient, admin: dict[str, str], sesion: Session
) -> None:
    sin_datos = cliente_http.get("/api/v1/porcicola/tablero", headers=admin)
    assert sin_datos.status_code == 200
    assert sin_datos.json()["disponible"] is False

    sesion.add(
        PorcicolaMeta(clave="dha", meta=Decimal("24"), tolerancia=Decimal("2"), mayor_es_mejor=True)
    )
    sesion.commit()
    cambio = cliente_http.put(
        "/api/v1/porcicola/metas/dha",
        json={"meta": "26", "tolerancia": "1.5", "mayor_es_mejor": True},
        headers=admin,
    )
    assert cambio.status_code == 200, cambio.text
    assert Decimal(cambio.json()["meta"]) == Decimal("26")
    assert cambio.json()["actualizado_por"] == "admin"
    inexistente = cliente_http.put(
        "/api/v1/porcicola/metas/no_existe",
        json={"meta": "1", "tolerancia": "1", "mayor_es_mejor": True},
        headers=admin,
    )
    assert inexistente.status_code == 404

    reconstruido = cliente_http.post("/api/v1/porcicola/tablero/reconstruir", headers=admin)
    assert reconstruido.status_code == 200, reconstruido.text
    assert reconstruido.json()["payload"]["metas"]["dha"]["meta"] == 26.0
    estado = cliente_http.get("/api/v1/porcicola/ingesta", headers=admin)
    assert estado.status_code == 200
    assert estado.json()["en_curso"] is False
    assert estado.json()["agriness_configurado"] is False
    lanzar = cliente_http.post("/api/v1/porcicola/ingesta", json={"modo": "diaria"}, headers=admin)
    assert lanzar.status_code == 422  # sin credenciales no se lanza nada
