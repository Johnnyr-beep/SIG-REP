"""Catálogo de endpoints de Agriness contratados por Santacruz.

Cada entrada dice cómo armar la ruta, con qué cuerpo se consulta y cuál es la
clave natural con la que se hace el *upsert* en `porcicola_raw`.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Literal

Tipo = Literal["s1_event", "s1_snapshot", "lote_event", "consumo", "kpi"]


@dataclass(frozen=True, slots=True)
class Endpoint:
    #: Nombre con el que se guarda en `porcicola_raw.endpoint`.
    name: str
    kind: Tipo
    #: Ruta relativa al contexto del producto (`ConfiguracionAgriness.ctx_*`).
    path: str
    descripcion: str
    key_fields: tuple[str, ...] = ("event_uuid",)
    fallback_key: tuple[str, ...] = ()
    date_field: str = "event_date"


_S1: Tipo = "s1_event"
_L: Tipo = "lote_event"

ENDPOINTS: dict[str, Endpoint] = {
    e.name: e
    for e in [
        # ── Sitio 1 ───────────────────────────────────────────────────────────
        Endpoint(
            "s1_animal_female",
            "s1_snapshot",
            "/animal-list/female",
            "Plantel hembras (foto)",
            key_fields=("animal_uuid", "reference_date"),
            date_field="reference_date",
        ),
        Endpoint(
            "s1_animal_male",
            "s1_snapshot",
            "/animal-list/male",
            "Plantel machos (foto)",
            key_fields=("animal_uuid", "reference_date"),
            date_field="reference_date",
        ),
        Endpoint(
            "s1_mating",
            _S1,
            "/mating-list/female",
            "Servicios",
            fallback_key=("animal_uuid", "cycle", "mating_event_date_1"),
            date_field="mating_event_date_1",
        ),
        Endpoint(
            "s1_skip_heat",
            _S1,
            "/skip-heat-list/female",
            "Salta celo",
            fallback_key=("animal_uuid", "cycle", "event_date"),
        ),
        Endpoint(
            "s1_repro_loss",
            _S1,
            "/reproductive-loss-list/female",
            "Pérdidas reproductivas",
            fallback_key=("animal_uuid", "cycle", "event_date", "reproductive_loss_type"),
        ),
        Endpoint("s1_purchase_female", _S1, "/purchase-list/female", "Compra de hembras"),
        Endpoint("s1_purchase_male", _S1, "/purchase-list/male", "Compra de machos y semen"),
        Endpoint(
            "s1_internal_repl_female",
            _S1,
            "/internal-replacement-list/female",
            "Reposición interna hembras",
        ),
        Endpoint(
            "s1_internal_repl_male",
            _S1,
            "/internal-replacement-list/male",
            "Reposición interna machos",
        ),
        Endpoint(
            "s1_gilt_estrus",
            _S1,
            "/gilt-estrus-list/female",
            "Celos de reemplazo",
            fallback_key=("animal_uuid", "event_date"),
        ),
        Endpoint("s1_death_female", _S1, "/death-list/female", "Muerte de hembras"),
        Endpoint("s1_death_male", _S1, "/death-list/male", "Muerte de machos"),
        Endpoint("s1_culling_female", _S1, "/culling-list/female", "Descarte de hembras"),
        Endpoint("s1_culling_male", _S1, "/culling-list/male", "Descarte de machos"),
        Endpoint("s1_sale_female", _S1, "/sale-list/female", "Venta de hembras"),
        Endpoint("s1_sale_male", _S1, "/sale-list/male", "Venta de machos"),
        Endpoint(
            "s1_farrowing",
            _S1,
            "/farrowing-list/female",
            "Partos",
            fallback_key=("animal_uuid", "cycle", "initial_event_date"),
            date_field="initial_event_date",
        ),
        Endpoint(
            "s1_piglet_death",
            _S1,
            "/piglet-death-list/female",
            "Muerte de lechones en maternidad",
        ),
        Endpoint(
            "s1_fostering",
            _S1,
            "/fostering-piglet-list/female",
            "Movimientos de lechones / nodrizas",
            fallback_key=("animal_uuid", "cycle", "event_date"),
        ),
        Endpoint(
            "s1_weaning",
            _S1,
            "/weaning-list/female",
            "Destetes",
            fallback_key=("animal_uuid", "cycle", "event_date", "weaning_type"),
        ),
        # ── Sitio 2 / 3 ───────────────────────────────────────────────────────
        Endpoint("lote_input", _L, "/v1/swine/farm/animal-group/input", "Entradas a lotes"),
        Endpoint("lote_output", _L, "/v1/swine/farm/animal-group/output", "Salidas de lotes"),
        Endpoint("lote_death", _L, "/v1/swine/farm/animal-group/death", "Muertes en lotes"),
        Endpoint(
            "lote_transfer",
            _L,
            "/v1/swine/farm/animal-group/transfers",
            "Transferencias entre lotes/fases",
            fallback_key=("event_uuid", "operation_type"),
        ),
        Endpoint(
            "lote_events",
            _L,
            "/v1/swine/animal-group-events",
            "Todos los movimientos de lotes",
            fallback_key=("event_uuid", "operation_type"),
        ),
        Endpoint(
            "lote_consumo",
            "consumo",
            "/v1/swine/animal-group-consumptions",
            "Consumo de insumos (por holding)",
        ),
        # ── KPIs ──────────────────────────────────────────────────────────────
        Endpoint(
            "kpi_s1",
            "kpi",
            "",
            "KPIs Sitio 1",
            key_fields=("farm_id", "period", "kpi"),
            date_field="period",
        ),
        Endpoint(
            "kpi_s2",
            "kpi",
            "",
            "KPIs Sitio 2 (nursery)",
            key_fields=("farm_id", "period", "kpi"),
            date_field="period",
        ),
        Endpoint(
            "kpi_s3",
            "kpi",
            "",
            "KPIs Sitio 3 (finishing)",
            key_fields=("farm_id", "period", "kpi"),
            date_field="period",
        ),
    ]
}

TRANSACCIONALES = [e for e in ENDPOINTS.values() if e.kind in ("s1_event", "lote_event", "consumo")]
SNAPSHOTS = [e for e in ENDPOINTS.values() if e.kind == "s1_snapshot"]
KPIS = [e for e in ENDPOINTS.values() if e.kind == "kpi"]

#: KPIs que pide el tablero (documento de diseño, Anexo A). Los `*_ANIMAL_GROUP`
#: figuran en la documentación pero el endpoint los rechaza («Invalid KPIs»):
#: los indicadores por lote se calculan desde los transaccionales.
KPI_CODES: dict[str, list[str]] = {
    "kpi_s1": [
        "ACTIVE_SOWS_INVENTORY",
        "AVERAGE_ACTIVE_SOWS_INVENTORY",
        "ACTIVE_GILTS_INVENTORY",
        "ACTIVE_OPEN_SOWS_INVENTORY",
        "ACTIVE_PREGNANT_SOWS_INVENTORY",
        "ACTIVE_LACTATING_SOWS_INVENTORY",
        "PIGLET_INVENTORY",
        "PIGS_WEANED_MATED_FEMALE_YEAR",
        "LITTERS_FEMALE_YEAR",
        "TOTAL_FARROWINGS",
        "TOTAL_BORN",
        "AVERAGE_BORN",
        "TOTAL_BORN_ALIVE",
        "AVERAGE_BORN_ALIVE",
        "TOTAL_BORN_STILLBORN",
        "TOTAL_BORN_MUMMIFIED",
        "PIGLET_WEIGHT_BORN",
        "RATE_WEANING_PIG_DEATHS",
        "TOTAL_WEANED_PIGS_RELATED",
        "AVERAGE_WEANED_PIGS",
        "TOTAL_WEANING",
        "WAVERAGE_WEANED_PIGS_AGE",
        "PIGLET_WEIGHT_WEAN",
        "WAVERAGE_WEANED_PIGS_DAILY_WEIGHT_GAIN",
        "WEIGHT_WEANED_MATED_FEMALE_YEAR",
        "FARROWING_RATE",
        "TOTAL_PERFORMED_FARROWING",
        "TOTAL_EXPECTED_FARROWING",
        "AVERAGE_NON_PRODUCTIVE_DAYS",
        "AVERAGE_WMI_DAYS",
        "RATE_SERVICES_7DAYS",
        "TOTAL_SERVICES",
        "TOTAL_PRIMIPAROUS_SERVICES",
        "RATE_HEAT_REPETITION",
        "TOTAL_HEAT_REPETITION",
        "RATE_ABORTION",
        "TOTAL_ABORTION",
        "RATE_FAKE_PREGNANCY",
        "TOTAL_FAKE_PREGNANCY",
        "AVERAGE_GESTATION_DAYS",
        "AVERAGE_LACTATING_DAYS",
        "RATE_REPLACEMENT_SOWS",
        "RATE_MORTALITY_FEMALES",
        "TOTAL_DEATHS_ACTIVE_SOW",
        "TOTAL_FEED_CONSUMPTION_BREEDING",
        "TOTAL_FEED_CONSUMPTION_FARROWING",
    ],
    "kpi_s2": [
        "ANIMAL_INVENTORY",
        "TOTAL_ANIMAL_INPUT_STAGE",
        "TOTAL_ANIMAL_INPUT_PURCHASE",
        "TOTAL_WEIGHT_INPUT_STAGE",
        "WAVERAGE_WEIGHT_INPUT_STAGE",
        "WAVERAGE_AGE_INPUT_STAGE",
        "TOTAL_DEATHS_INPLACE",
        "RATE_MORTALITY_INPLACE_STAGE",
        "TOTAL_ANIMAL_OUTPUT_STAGE",
        "TOTAL_ANIMAL_OUTPUT_SALES",
        "TOTAL_ANIMAL_OUTPUT_DONATED",
        "WAVERAGE_AGE_OUTPUT_STAGE",
        "WAVERAGE_WEIGHT_OUTPUT_STAGE",
        "WAVERAGE_DAYS_IN_STAGE_STAGE",
        "DAILY_WEIGHT_GAIN_STAGE",
        "FEED_CONVERSION_RATIO_STAGE",
        "FEED_CONVERSION_RATIO_ADJUSTED_STAGE",
        "TOTAL_FEED_CONSUMPTION_STAGE",
        "TOTAL_FEED_PER_ANIMAL_STAGE",
    ],
}
KPI_CODES["kpi_s3"] = KPI_CODES["kpi_s2"]


def clave_natural(ep: Endpoint, fila: dict[str, Any]) -> str:
    """Clave estable para el *upsert*: `key_fields`, si no `fallback_key`, si no hash."""
    for campos in (ep.key_fields, ep.fallback_key):
        if campos and all(fila.get(c) not in (None, "") for c in campos):
            return "|".join(str(fila[c]) for c in campos)
    cuerpo = json.dumps(fila, sort_keys=True, ensure_ascii=False, default=str)
    return "sha1:" + hashlib.sha1(cuerpo.encode()).hexdigest()  # noqa: S324 - no es criptográfico
