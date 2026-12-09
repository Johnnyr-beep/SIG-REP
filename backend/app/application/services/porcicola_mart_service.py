"""Mart de Agroporcícola: de los JSON crudos de Agriness al JSON del tablero.

Portado de `agriness_client/mart.py` del conector original **sin cambiar las
fórmulas**: cada indicador sigue el documento «Diseño Dashboard Gerencial
Agriness» (§5 y §6) y las cifras ya se validaron contra el dashboard HTML que
la gerencia revisó. Lo que cambia respecto al conector:

- lee `porcicola_raw` (una tabla, columna `endpoint`) en vez de `raw_*`;
- las metas salen de `porcicola_metas` (editables), no de una constante;
- la fecha «de hoy» se inyecta (`hoy`) para que las pruebas sean estables;
- el resultado se guarda en `porcicola_tablero` y la API lo sirve tal cual.

Convenciones heredadas: `None` cuando el indicador no se puede calcular
(nunca `0`), porcentajes en 0–100 (no fracción: así los pinta el tablero) y
promedios ponderados por cantidad de animales.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import obtener_logger
from app.infrastructure.models.mixins import ahora_utc
from app.infrastructure.models.porcicola import (
    PorcicolaCorridaEtl,
    PorcicolaMeta,
    PorcicolaRaw,
    PorcicolaTablero,
)

logger = obtener_logger(__name__)

#: Las tres unidades de Santacruz en Agriness (confirmadas el 01/12/2026).
FARMS: dict[str, dict[str, Any]] = {
    "d3c23bc9-425e-45ea-a533-cfd7bf215c44": {
        "id": "ucc",
        "nombre": "UCC · Granja Sabrosa",
        "corto": "UCC",
        "sitios": [1, 2],
    },
    "6517ed85-eeff-4bee-821c-2e99008f0f09": {
        "id": "magua",
        "nombre": "La Magua",
        "corto": "La Magua",
        "sitios": [2, 3],
    },
    "119baba0-cefb-4409-b640-f348687baab7": {
        "id": "gloria",
        "nombre": "La Gloria",
        "corto": "La Gloria",
        "sitios": [3],
    },
}
UCC = "d3c23bc9-425e-45ea-a533-cfd7bf215c44"
MAGUA = "6517ed85-eeff-4bee-821c-2e99008f0f09"
GLORIA = "119baba0-cefb-4409-b640-f348687baab7"

#: Insumos que NO son alimento (heurística sobre `supply_name`; afinar con Zootecnia).
NO_FEED = (
    "vacun",
    "antib",
    "medic",
    "ivermec",
    "oxitet",
    "amoxi",
    "enro",
    "flor",
    "tilm",
    "tulat",
    "desinf",
    "yodo",
    "cloro",
    "vitam",
    "hierro",
    "suero",
    "jeringa",
    "aguja",
    "cal ",
    "formol",
    "insectic",
    "raticid",
)

#: Cuántos tableros construidos se conservan (historial corto para auditar).
TABLEROS_CONSERVADOS = 10

_EV = (
    "farm_uuid",
    "animal_uuid",
    "cycle",
    "event_date",
    "created",
    "group_name",
    "primary_identification",
)
_LOTE = (
    "farm_uuid",
    "animal_group_uuid",
    "animal_group_name",
    "stage",
    "event_type",
    "event_date",
    "quantity",
    "total_weight",
    "average_weight",
    "average_birthdate",
    "facility_name",
    "supplier_name",
    "cause_name",
    "created",
)


@dataclass(frozen=True)
class Meta:
    meta: float
    tol: float
    mayor: bool


# ── utilidades ───────────────────────────────────────────────────────────────


def _dt(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, errors="coerce")


def _mes(s: pd.Series) -> pd.Series:
    return _dt(s).dt.strftime("%Y-%m")


def _num(s: Any) -> pd.Series:
    return pd.to_numeric(s, errors="coerce")


def _r(v: Any, d: int = 2) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if pd.isna(f) or f in (float("inf"), float("-inf")):
        return None
    return round(f, d)


def _wavg(df: pd.DataFrame, val: str, w: str) -> float | None:
    d = df[[val, w]].dropna()
    total = d[w].sum()
    return float((d[val] * d[w]).sum() / total) if total else None


def _pct(a: Any, b: Any) -> float | None:
    return _r(100.0 * float(a) / float(b), 2) if b else None


def _div(a: Any, b: Any, d: int = 2) -> float | None:
    return _r(float(a) / float(b), d) if b else None


def _col(df: pd.DataFrame, name: str, default: Any = None) -> pd.Series:
    return df[name] if name in df.columns else pd.Series([default] * len(df), index=df.index)


def _frame(registros: Iterable[dict[str, Any]], columnas: tuple[str, ...] = ()) -> pd.DataFrame:
    df = pd.DataFrame(list(registros))
    for c in columnas:
        if c not in df.columns:
            df[c] = pd.Series(dtype=object)
    return df


# ── servicio ─────────────────────────────────────────────────────────────────


class PorcicolaMartService:
    def __init__(self, sesion: Session, hoy: date | None = None) -> None:
        self._sesion = sesion
        self._hoy = hoy or date.today()

    # ── carga ────────────────────────────────────────────────────────────────

    def _cargar(self, endpoint: str, columnas: tuple[str, ...] = ()) -> pd.DataFrame:
        filas = self._sesion.execute(
            select(PorcicolaRaw.payload).where(
                PorcicolaRaw.endpoint == endpoint, PorcicolaRaw.is_deleted.is_(False)
            )
        ).scalars()
        registros: list[dict[str, Any]] = []
        for payload in filas:
            rec = json.loads(payload) if isinstance(payload, str) else dict(payload)
            if rec.get("is_deleted"):
                continue
            registros.append(rec)
        df = _frame(registros, columnas)
        logger.debug("porcicola_mart_carga", endpoint=endpoint, filas=len(df))
        return df

    def metas(self) -> dict[str, Meta]:
        return {
            m.clave: Meta(float(m.meta), float(m.tolerancia), bool(m.mayor_es_mejor))
            for m in self._sesion.execute(select(PorcicolaMeta)).scalars()
        }

    # ── Sitio 1 ──────────────────────────────────────────────────────────────

    def cria(self) -> dict[str, Any]:
        mat = self._cargar(
            "s1_mating", (*_EV, "weaning_mating_interval", "male_primary_identification_1")
        )
        par = self._cargar(
            "s1_farrowing",
            (
                *_EV,
                "initial_event_date",
                "liveborn",
                "piglets_average_weight",
                "piglets_total_weight",
            ),
        )
        des = self._cargar(
            "s1_weaning",
            (
                *_EV,
                "quantity",
                "weaning_type",
                "is_nurse_sow",
                "piglets_average_weight",
                "piglet_age",
                "destination_group",
            ),
        )
        pdth = self._cargar("s1_piglet_death", (*_EV, "quantity", "cause"))
        loss = self._cargar("s1_repro_loss", (*_EV, "reproductive_loss_type", "gestation_days"))
        dth = self._cargar("s1_death_female", (*_EV, "cause"))
        cul = self._cargar("s1_culling_female", (*_EV, "cause"))
        sale = self._cargar("s1_sale_female", _EV)
        snap = self._cargar(
            "s1_animal_female",
            ("animal_situation", "reproductive_status", "cycle", "reference_date"),
        )
        kpi = self._cargar("kpi_s1", ("farm_uuid", "period", "kpi", "value"))

        mat["mes"] = _mes(mat["event_date"])
        mat["fecha"] = _dt(mat["event_date"])
        mat["idc"] = _num(_col(mat, "weaning_mating_interval"))
        par["fecha"] = _dt(par["initial_event_date"])
        par["mes"] = par["fecha"].dt.strftime("%Y-%m")
        for c in (
            "liveborn",
            "farrowing_stillborn",
            "farrowing_mummified",
            "farrowing_low_viability",
            "piglets_total_weight",
            "piglets_average_weight",
        ):
            par[c] = _num(_col(par, c)).fillna(0)
        par["nt"] = par["liveborn"] + par["farrowing_stillborn"] + par["farrowing_mummified"]
        des["fecha"] = _dt(des["event_date"])
        des["mes"] = des["fecha"].dt.strftime("%Y-%m")
        for c in (
            "quantity",
            "weaned",
            "piglets_total_weight",
            "piglets_average_weight",
            "piglet_age",
            "piglet_death_quantity",
        ):
            des[c] = _num(_col(des, c))
        des["es_total"] = (
            _col(des, "weaning_type", "").fillna("").astype(str).str.lower().eq("total")
        )
        des["nodriza"] = _col(des, "is_nurse_sow", False).fillna(False).astype(bool)
        pdth["mes"] = _mes(pdth["event_date"])
        pdth["quantity"] = _num(pdth["quantity"]).fillna(0)
        loss["mes"] = _mes(loss["event_date"])
        loss["gestation_days"] = _num(_col(loss, "gestation_days"))
        for d in (dth, cul, sale):
            d["mes"] = _mes(d["event_date"]) if len(d) else pd.Series(dtype=str)
        kpi["value"] = _num(kpi["value"])
        kpi = kpi[kpi["farm_uuid"] == UCC]
        kpiw = (
            kpi.pivot_table(index="period", columns="kpi", values="value", aggfunc="first")
            if len(kpi)
            else pd.DataFrame()
        )

        meses = sorted(
            set(par["mes"].dropna()) | set(des["mes"].dropna()) | set(mat["mes"].dropna())
        )

        # gestación: servicio → parto por animal+ciclo
        last_mat = (
            mat.sort_values("fecha")
            .groupby(["animal_uuid", "cycle"])
            .agg(f_serv=("fecha", "last"), banda=("group_name", "last"))
            .reset_index()
        )
        par = par.merge(last_mat, on=["animal_uuid", "cycle"], how="left")
        par["dias_gest"] = (par["fecha"] - par["f_serv"]).dt.days
        par.loc[~par["dias_gest"].between(100, 125), "dias_gest"] = pd.NA
        # lactancia: parto → destete
        par_f = (
            par.groupby(["animal_uuid", "cycle"])
            .agg(f_parto=("fecha", "last"), peso_nac=("piglets_average_weight", "last"))
            .reset_index()
        )
        des = des.merge(par_f, on=["animal_uuid", "cycle"], how="left")
        des["dias_lact"] = (des["fecha"] - des["f_parto"]).dt.days
        des.loc[~des["dias_lact"].between(10, 40), "dias_lact"] = pd.NA
        des["gdp"] = (des["piglets_average_weight"] - des["peso_nac"]) / des["piglet_age"] * 1000
        des.loc[~des["gdp"].between(50, 450), "gdp"] = pd.NA

        def bloque(
            p: pd.DataFrame,
            d: pd.DataFrame,
            m: pd.DataFrame,
            pd_: pd.DataFrame,
            lo: pd.DataFrame,
            k: pd.DataFrame | None,
        ) -> dict[str, Any]:
            destetes_tot = d[d["es_total"] & ~d["nodriza"]]
            nv = p["liveborn"].sum()
            nt = p["nt"].sum()
            servicios = len(m)
            out: dict[str, Any] = {
                "partos": len(p),
                "nacidos_vivos_total": int(nv),
                "nacidos_totales_total": int(nt),
                "nacidos_totales": _div(nt, len(p)),
                "nacidos_vivos": _div(nv, len(p)),
                "pct_nacidos_muertos": _pct(p["farrowing_stillborn"].sum(), nt),
                "pct_momias": _pct(p["farrowing_mummified"].sum(), nt),
                "pct_perdidas_nac": _pct(
                    p["farrowing_stillborn"].sum() + p["farrowing_mummified"].sum(), nt
                ),
                "peso_nacimiento": _r(
                    _wavg(p[p["piglets_average_weight"] > 0], "piglets_average_weight", "liveborn"),
                    2,
                ),
                "destetes": len(destetes_tot),
                "destetados": int(d["quantity"].sum()),
                "destetados_hembra": _div(d["quantity"].sum(), len(destetes_tot)),
                "peso_destete": _r(
                    _wavg(d[d["piglets_average_weight"] > 0], "piglets_average_weight", "quantity"),
                    2,
                ),
                "peso_camada_destete": _r(destetes_tot["piglets_total_weight"].mean(), 1),
                "edad_destete": _r(_wavg(d, "piglet_age", "quantity"), 1),
                "gdp_lactancia": _r(_wavg(d.dropna(subset=["gdp"]), "gdp", "quantity"), 0),
                "dias_lactancia": _r(d["dias_lact"].mean(), 1),
                "dias_gestacion": _r(p["dias_gest"].mean(), 1),
                "muertes_lechones": int(pd_["quantity"].sum()),
                "pct_mort_predestete": _pct(pd_["quantity"].sum(), nv),
                "servicios": servicios,
                "ids": _r(m["idc"].mean(), 1),
                "repeticiones": int((lo["reproductive_loss_type"] == "return_to_estrus").sum()),
                "abortos": int((lo["reproductive_loss_type"] == "abortion").sum()),
                "detectadas_vacias": int((lo["reproductive_loss_type"] == "not_in_pig").sum()),
            }
            out["pct_repeticion"] = _pct(out["repeticiones"], servicios)
            out["pct_aborto"] = _pct(out["abortos"], servicios)
            out["pct_detectada_vacia"] = _pct(out["detectadas_vacias"], servicios)
            if k is not None and len(k):

                def g(c: str, how: str = "mean") -> float | None:
                    if c not in k.columns or not k[c].notna().any():
                        return None
                    s_ = k[c].dropna()
                    if how == "last":
                        return _r(s_.iloc[-1], 2)
                    return _r(s_.sum() if how == "sum" else s_.mean(), 2)

                out.update(
                    {
                        "madres": g("ACTIVE_SOWS_INVENTORY", "last"),
                        "madres_prom": g("AVERAGE_ACTIVE_SOWS_INVENTORY"),
                        "primerizas": g("ACTIVE_GILTS_INVENTORY", "last"),
                        "lechones_maternidad": g("PIGLET_INVENTORY", "last"),
                        "madres_vacias": g("ACTIVE_OPEN_SOWS_INVENTORY", "last"),
                        "madres_gestantes": g("ACTIVE_PREGNANT_SOWS_INVENTORY", "last"),
                        "madres_lactantes": g("ACTIVE_LACTATING_SOWS_INVENTORY", "last"),
                        "tasa_paricion": g("FARROWING_RATE"),
                        "dha": g("PIGS_WEANED_MATED_FEMALE_YEAR"),
                        "partos_hembra_anio": g("LITTERS_FEMALE_YEAR"),
                        "dnp": g("AVERAGE_NON_PRODUCTIVE_DAYS"),
                        "ids_agriness": g("AVERAGE_WMI_DAYS"),
                        "pct_servicios_7d": g("RATE_SERVICES_7DAYS"),
                        "pct_reposicion": g("RATE_REPLACEMENT_SOWS"),
                        "pct_mortalidad_hembras": g("RATE_MORTALITY_FEMALES"),
                        "kg_destetado_hembra_anio": g("WEIGHT_WEANED_MATED_FEMALE_YEAR"),
                        "edad_primer_servicio": g("AVERAGE_FIRST_SERVICE_AGE"),
                        "tasa_paricion_c1": g("FARROWING_RATE_CYCLE_1"),
                        "nv_c1": g("AVERAGE_BORN_ALIVE_CYCLE_1"),
                        "alimento_gestacion_kg": g("TOTAL_FEED_CONSUMPTION_BREEDING", "sum"),
                        "alimento_maternidad_kg": g("TOTAL_FEED_CONSUMPTION_FARROWING", "sum"),
                    }
                )
            return out

        mensual: dict[str, dict[str, Any]] = {}
        for mes in meses:
            k = kpiw.loc[[mes]] if len(kpiw) and mes in kpiw.index else None
            mensual[mes] = bloque(
                par[par["mes"] == mes],
                des[des["mes"] == mes],
                mat[mat["mes"] == mes],
                pdth[pdth["mes"] == mes],
                loss[loss["mes"] == mes],
                k,
            )
            mensual[mes].update(
                {
                    "muertes_hembras": int((dth["mes"] == mes).sum()),
                    "descartes_hembras": int((cul["mes"] == mes).sum()),
                    "ventas_hembras": int((sale["mes"] == mes).sum()),
                }
            )
        # El mes en curso trae KPIs parciales (Agriness devuelve 0 en D/H/A, DNP…):
        # no entra al acumulado ni a las tendencias.
        mes_actual = self._hoy.strftime("%Y-%m")
        kpiw_cerr = kpiw[kpiw.index < mes_actual] if len(kpiw) else kpiw
        anual = bloque(par, des, mat, pdth, loss, kpiw_cerr if len(kpiw_cerr) else None)
        anual.update(
            {
                "muertes_hembras": len(dth),
                "descartes_hembras": len(cul),
                "ventas_hembras": len(sale),
            }
        )

        # por banda (grupo de servicio)
        bandas: list[dict[str, Any]] = []
        hoy = pd.Timestamp(self._hoy)
        pdth_b = (
            pdth.groupby("group_name")["quantity"].sum()
            if "group_name" in pdth.columns
            else pd.Series(dtype=float)
        )
        for b, m in mat.groupby("group_name"):
            p = par[par["group_name"] == b]
            d = des[des["group_name"] == b]
            servidas = m["animal_uuid"].nunique()
            nv = p["liveborn"].sum()
            nt = p["nt"].sum()
            dt_ = d[d["es_total"] & ~d["nodriza"]]
            muertes = float(pdth_b.get(b, 0))
            inicio = m["fecha"].min()
            if len(d) and hoy - inicio > timedelta(days=150):
                estado = "Cerrada"
            elif len(d):
                estado = "Destetando"
            elif len(p):
                estado = "Pariendo"
            else:
                estado = "Gestando"
            repes = loss.merge(
                m[["animal_uuid", "cycle"]].drop_duplicates(), on=["animal_uuid", "cycle"]
            )
            bandas.append(
                {
                    "banda": b,
                    "inicio": inicio.strftime("%Y-%m-%d") if pd.notna(inicio) else None,
                    "servidas": int(servidas),
                    "partos": len(p),
                    "tasa_paricion": _pct(len(p), servidas) if estado != "Gestando" else None,
                    "nacidos_totales": _div(nt, len(p)),
                    "nacidos_vivos": _div(nv, len(p)),
                    "pct_nacidos_muertos": _pct(p["farrowing_stillborn"].sum(), nt),
                    "pct_momias": _pct(p["farrowing_mummified"].sum(), nt),
                    "destetes": len(dt_),
                    "destetados": int(d["quantity"].sum()),
                    "destetados_hembra": _div(d["quantity"].sum(), len(dt_)),
                    "peso_destete": _r(
                        _wavg(
                            d[d["piglets_average_weight"] > 0], "piglets_average_weight", "quantity"
                        ),
                        2,
                    ),
                    "edad_destete": _r(_wavg(d, "piglet_age", "quantity"), 1),
                    "muertes_lechones": int(muertes),
                    "pct_mort_predestete": _pct(muertes, nv),
                    "repeticiones": int(
                        (repes["reproductive_loss_type"] == "return_to_estrus").sum()
                    ),
                    "destino": ", ".join(sorted(set(d["destination_group"].dropna().astype(str))))[
                        :60
                    ]
                    if "destination_group" in d
                    else "",
                    "estado": estado,
                }
            )
        bandas.sort(key=lambda x: x["inicio"] or "", reverse=True)

        # DNP por causa (§6.2)
        dnp: dict[str, dict[str, float]] = {}
        for mes in meses:
            lo = loss[loss["mes"] == mes]
            m = mat[mat["mes"] == mes]
            dnp[mes] = {
                "IDS": _r(m["idc"].sum(), 0) or 0,
                "Repetición de celo": _r(
                    lo.loc[
                        lo["reproductive_loss_type"] == "return_to_estrus", "gestation_days"
                    ].sum(),
                    0,
                )
                or 0,
                "Aborto": _r(
                    lo.loc[lo["reproductive_loss_type"] == "abortion", "gestation_days"].sum(), 0
                )
                or 0,
                "Detectada vacía": _r(
                    lo.loc[lo["reproductive_loss_type"] == "not_in_pig", "gestation_days"].sum(), 0
                )
                or 0,
            }
            # Muertes/descartes de gestantes: días desde el último servicio sin
            # parto posterior (§6.3).
            for nombre, d_ in (("Muerte gestante", dth), ("Descarte gestante", cul)):
                dd = d_[d_["mes"] == mes].merge(last_mat, on=["animal_uuid", "cycle"], how="inner")
                dd = dd.merge(par_f, on=["animal_uuid", "cycle"], how="left")
                dd = dd[dd["f_parto"].isna()]
                dias = (_dt(dd["event_date"]) - dd["f_serv"]).dt.days
                dnp[mes][nombre] = _r(dias[dias.between(0, 125)].sum(), 0) or 0
        # paridad
        paridad: list[dict[str, Any]] = []
        if len(par):
            par["ciclo_c"] = _num(par["cycle"]).clip(upper=7)
            des["ciclo_c"] = _num(des["cycle"]).clip(upper=7)
            for c, p in par.groupby("ciclo_c"):
                d = des[des["ciclo_c"] == c]
                paridad.append(
                    {
                        "ciclo": f"C{int(c)}" + ("+" if c == 7 else ""),
                        "partos": len(p),
                        "nacidos_vivos": _div(p["liveborn"].sum(), len(p)),
                        "nacidos_totales": _div(p["nt"].sum(), len(p)),
                        "destetados_hembra": _div(
                            d["quantity"].sum(), len(d[d["es_total"] & ~d["nodriza"]])
                        ),
                        "pct_nacidos_muertos": _pct(p["farrowing_stillborn"].sum(), p["nt"].sum()),
                    }
                )
        # paretos
        pareto_lech = (
            pdth.groupby("cause")["quantity"].sum().sort_values(ascending=False)
            if len(pdth)
            else pd.Series(dtype=float)
        )
        pareto_desc = cul["cause"].value_counts() if len(cul) else pd.Series(dtype=int)
        pareto_mue = dth["cause"].value_counts() if len(dth) else pd.Series(dtype=int)
        # inventario (foto más reciente)
        inv: dict[str, Any] = {}
        if len(snap):
            snap = snap[snap["reference_date"] == snap["reference_date"].max()]
            s = snap[snap["animal_situation"] == "active"]
            inv = {
                "fecha": str(snap["reference_date"].max()),
                "total_activas": len(s),
                "por_estado": {
                    str(k): int(v) for k, v in s["reproductive_status"].value_counts().items()
                },
                "por_tipo": {
                    str(k): int(v) for k, v in _col(s, "animal_type").value_counts().items()
                },
                "por_ciclo": {
                    str(k): int(v) for k, v in s["cycle"].value_counts().sort_index().items()
                },
                "situaciones": {
                    str(k): int(v) for k, v in snap["animal_situation"].value_counts().items()
                },
            }
        kpi_series = (
            {
                str(c): {str(p): _r(v, 3) for p, v in kpiw_cerr[c].dropna().items()}
                for c in kpiw_cerr.columns
            }
            if len(kpiw_cerr)
            else {}
        )
        return {
            "mensual": mensual,
            "anual": anual,
            "bandas": bandas,
            "dnp_causa": dnp,
            "paridad": paridad,
            "pareto_muerte_lechones": {str(k): int(v) for k, v in pareto_lech.head(8).items()},
            "pareto_descartes": {str(k): int(v) for k, v in pareto_desc.head(8).items()},
            "pareto_muertes_hembras": {str(k): int(v) for k, v in pareto_mue.head(8).items()},
            "inventario": inv,
            "kpi_agriness": kpi_series,
            "nodrizas_eventos": len(des[des["nodriza"]]),
            "machos_usados": int(mat["male_primary_identification_1"].nunique()),
        }

    # ── Sitio 2 / 3 ──────────────────────────────────────────────────────────

    def lotes(self) -> dict[str, Any]:
        inp = self._cargar("lote_input", _LOTE)
        out = self._cargar("lote_output", _LOTE)
        dth = self._cargar("lote_death", _LOTE)
        cons = self._cargar(
            "lote_consumo",
            (
                "farm_uuid",
                "animal_group_uuid",
                "supply_name",
                "stage_name",
                "quantity",
                "event_date",
            ),
        )
        kpi2 = self._cargar("kpi_s2", ("farm_uuid", "period", "kpi", "value"))
        kpi3 = self._cargar("kpi_s3", ("farm_uuid", "period", "kpi", "value"))
        for d in (inp, out, dth):
            d["fecha"] = _dt(d["event_date"])
            d["mes"] = d["fecha"].dt.strftime("%Y-%m")
            d["quantity"] = _num(d["quantity"]).fillna(0)
        for d in (inp, out):
            d["total_weight"] = _num(d["total_weight"])
            d["average_weight"] = _num(d["average_weight"])
            d["nac"] = _dt(_col(d, "average_birthdate"))
            d["edad"] = (d["fecha"] - d["nac"]).dt.days
        cons["fecha"] = _dt(cons["event_date"])
        cons["mes"] = cons["fecha"].dt.strftime("%Y-%m")
        cons["quantity"] = _num(cons["quantity"]).fillna(0)
        cons["es_feed"] = ~cons["supply_name"].fillna("").astype(str).str.lower().str.contains(
            "|".join(NO_FEED)
        )
        feed_lote = (
            cons[cons["es_feed"] & cons["animal_group_uuid"].notna()]
            .groupby("animal_group_uuid")["quantity"]
            .sum()
        )
        feed_fase_mes = (
            cons[cons["es_feed"]].groupby(["farm_uuid", "stage_name", "mes"])["quantity"].sum()
        )

        def fecha_media(d: pd.DataFrame) -> pd.Timestamp | None:
            dd = d.dropna(subset=["fecha"])
            if not len(dd) or dd["quantity"].sum() == 0:
                return None
            secs = (dd["fecha"] - pd.Timestamp("1970-01-01")).dt.total_seconds()
            return pd.Timestamp(
                (secs * dd["quantity"]).sum() / dd["quantity"].sum(), unit="s"
            ).normalize()

        def fase_real(stage: str, peso_salida: float | None) -> str:
            """Nursery con salida > 60 kg es wean-to-finish: se analiza como Ceba."""
            if stage == "finishing":
                return "ceba"
            if peso_salida and peso_salida > 60:
                return "ceba"
            return "precebo"

        fichas: list[dict[str, Any]] = []
        grupos = (
            set(inp["animal_group_uuid"].dropna())
            | set(out["animal_group_uuid"].dropna())
            | set(dth["animal_group_uuid"].dropna())
        )
        for g in grupos:
            i = inp[inp["animal_group_uuid"] == g]
            o = out[out["animal_group_uuid"] == g]
            m = dth[dth["animal_group_uuid"] == g]
            ref = i if len(i) else (o if len(o) else m)
            n_in = i["quantity"].sum()
            n_out = o["quantity"].sum()
            n_dead = m["quantity"].sum()
            if n_in == 0:
                continue
            w_in = i["total_weight"].sum()
            w_out = o["total_weight"].sum()
            p_in = w_in / n_in if n_in and w_in else None
            p_out = w_out / n_out if n_out and w_out else None
            f_in = fecha_media(i)
            f_out = fecha_media(o)
            dias = (f_out - f_in).days if (f_in is not None and f_out is not None) else None
            saldo = n_in - n_out - n_dead
            cerrado = bool(n_out > 0 and saldo <= max(2, 0.05 * n_in))
            gan = (p_out - p_in) if (p_in and p_out) else None
            gdp = gan / dias * 1000 if (gan is not None and dias and dias > 0) else None
            feed = float(feed_lote.get(g, 0))
            kg_ganados = (w_out + 0) - w_in if (w_out and w_in) else None
            ca = feed / kg_ganados if (feed and kg_ganados and kg_ganados > 0) else None
            transito = bool(
                n_out > 0 and ((gan is not None and gan < 2) or (dias is not None and dias < 7))
            )
            stage = str(ref["stage"].iloc[0])
            farm = str(ref["farm_uuid"].iloc[0])
            fichas.append(
                {
                    "lote": str(ref["animal_group_name"].iloc[0]),
                    "uuid": g,
                    "farm_uuid": farm,
                    "unidad": FARMS.get(farm, {}).get("id"),
                    "stage": stage,
                    "fase": fase_real(stage, p_out),
                    "transito": transito,
                    "evaluable": bool(cerrado and not transito and gdp is not None),
                    "instalacion": str(_col(i, "facility_name").dropna().iloc[0])
                    if len(i) and _col(i, "facility_name").notna().any()
                    else None,
                    "origen": str(_col(i, "supplier_name").dropna().iloc[0])
                    if len(i) and _col(i, "supplier_name").notna().any()
                    else None,
                    "tipo_entrada": ", ".join(sorted(set(i["event_type"].dropna().astype(str)))),
                    "fecha_entrada": f_in.strftime("%Y-%m-%d") if f_in is not None else None,
                    "fecha_salida": f_out.strftime("%Y-%m-%d") if f_out is not None else None,
                    "mes_cierre": f_out.strftime("%Y-%m")
                    if (cerrado and f_out is not None)
                    else None,
                    "estado": "Cerrado" if cerrado else "Abierto",
                    "entradas": int(n_in),
                    "salidas": int(n_out),
                    "muertes": int(n_dead),
                    "saldo": int(saldo),
                    "edad_entrada": _r(_wavg(i.dropna(subset=["edad"]), "edad", "quantity"), 1),
                    "edad_salida": _r(_wavg(o.dropna(subset=["edad"]), "edad", "quantity"), 1),
                    "peso_entrada": _r(p_in, 2),
                    "peso_salida": _r(p_out, 1),
                    "dias": dias,
                    "ganancia": _r(gan, 1),
                    "gdp": _r(gdp, 0),
                    "alimento_kg": _r(feed, 0),
                    "alimento_animal": _r(feed / n_in, 1) if feed else None,
                    "alimento_dia_animal": _r(feed / n_in / dias, 2) if (feed and dias) else None,
                    "ca": _r(ca, 2),
                    "pct_mortalidad": _pct(n_dead, n_in),
                    "ventas_planta": int(o.loc[o["event_type"] == "sale", "quantity"].sum()),
                    "causas_muerte": {
                        str(k): int(v)
                        for k, v in m.groupby("cause_name")["quantity"]
                        .sum()
                        .sort_values(ascending=False)
                        .head(5)
                        .items()
                    }
                    if len(m)
                    else {},
                }
            )
        # Orden estable: fecha de entrada descendente y, a igual fecha, por nombre
        # y uuid, para que dos construcciones den la misma tabla.
        fichas.sort(key=lambda x: (x["fecha_entrada"] or "", x["lote"], x["uuid"]), reverse=True)
        df = pd.DataFrame(fichas)
        fase_de_lote: dict[str, str] = (
            dict(zip(df["uuid"], df["fase"], strict=False)) if len(df) else {}
        )
        stage_map = {"precebo": "nursery", "ceba": "finishing"}
        for d in (inp, out, dth):
            d["fase"] = (
                d["animal_group_uuid"]
                .map(fase_de_lote)
                .fillna(
                    d["stage"].map(
                        {"nursery": "precebo", "finishing": "ceba", "weantofinish": "ceba"}
                    )
                )
            )
            d["con_historial"] = d["animal_group_uuid"].isin(fase_de_lote)

        def agg_fase(unidad_ids: list[str], fase: str) -> dict[str, Any]:
            res: dict[str, Any] = {"mensual": {}, "anual": {}, "lotes": []}
            sel = df[(df["unidad"].isin(unidad_ids)) & (df["fase"] == fase)] if len(df) else df
            res["lotes"] = sel.to_dict("records") if len(sel) else []
            fu = [k for k, v in FARMS.items() if v["id"] in unidad_ids]
            i = inp[inp["farm_uuid"].isin(fu) & (inp["fase"] == fase)]
            o = out[out["farm_uuid"].isin(fu) & (out["fase"] == fase)]
            m = dth[dth["farm_uuid"].isin(fu) & (dth["fase"] == fase)]
            meses = sorted(set(i["mes"].dropna()) | set(o["mes"].dropna()) | set(m["mes"].dropna()))

            def bloque(
                i_: pd.DataFrame,
                o_: pd.DataFrame,
                m_: pd.DataFrame,
                cerr: pd.DataFrame,
                mensual: bool = False,
            ) -> dict[str, Any]:
                n_in = i_["quantity"].sum()
                n_out = o_["quantity"].sum()
                n_d = m_["quantity"].sum()
                # Mortalidad: anual sobre lotes con historial; mensual sobre lotes
                # cerrados en el mes (muertes del mes / entradas del mes no es una tasa).
                n_in_h = i_.loc[i_["con_historial"], "quantity"].sum()
                n_d_h = m_.loc[m_["con_historial"], "quantity"].sum()
                ventas = o_[o_["event_type"] == "sale"]
                b: dict[str, Any] = {
                    "entradas": int(n_in),
                    "salidas": int(n_out),
                    "muertes": int(n_d),
                    "muertes_sin_historial": int(n_d - n_d_h),
                    "peso_entrada": _r(
                        _wavg(i_.dropna(subset=["average_weight"]), "average_weight", "quantity"), 2
                    ),
                    "peso_salida": _r(
                        _wavg(
                            ventas.dropna(subset=["average_weight"]), "average_weight", "quantity"
                        ),
                        1,
                    ),
                    "edad_entrada": _r(_wavg(i_.dropna(subset=["edad"]), "edad", "quantity"), 1),
                    "edad_salida": _r(_wavg(ventas.dropna(subset=["edad"]), "edad", "quantity"), 1),
                    "ventas_planta": int(ventas["quantity"].sum()),
                    "kg_vendidos": _r(ventas["total_weight"].sum(), 0),
                    "lotes_cerrados": len(cerr),
                    "animales_evaluados": int(cerr["entradas"].sum()) if len(cerr) else 0,
                    "pct_mortalidad": (
                        _pct(cerr["muertes"].sum(), cerr["entradas"].sum()) if len(cerr) else None
                    )
                    if mensual
                    else _pct(n_d_h, n_in_h),
                }
                if len(cerr):
                    b.update(
                        {
                            "dias": _r(_wavg(cerr.dropna(subset=["dias"]), "dias", "entradas"), 1),
                            "gdp": _r(_wavg(cerr.dropna(subset=["gdp"]), "gdp", "entradas"), 0),
                            "ganancia": _r(
                                _wavg(cerr.dropna(subset=["ganancia"]), "ganancia", "entradas"), 1
                            ),
                            "ca": _r(_wavg(cerr.dropna(subset=["ca"]), "ca", "entradas"), 2),
                            "alimento_animal": _r(
                                _wavg(
                                    cerr.dropna(subset=["alimento_animal"]),
                                    "alimento_animal",
                                    "entradas",
                                ),
                                1,
                            ),
                            "alimento_dia_animal": _r(
                                _wavg(
                                    cerr.dropna(subset=["alimento_dia_animal"]),
                                    "alimento_dia_animal",
                                    "entradas",
                                ),
                                2,
                            ),
                            "pct_mortalidad_lotes": _pct(
                                cerr["muertes"].sum(), cerr["entradas"].sum()
                            ),
                            "peso_entrada_lotes": _r(
                                _wavg(
                                    cerr.dropna(subset=["peso_entrada"]), "peso_entrada", "entradas"
                                ),
                                2,
                            ),
                            "peso_salida_lotes": _r(
                                _wavg(
                                    cerr.dropna(subset=["peso_salida"]), "peso_salida", "entradas"
                                ),
                                1,
                            ),
                            "edad_entrada_lotes": _r(
                                _wavg(
                                    cerr.dropna(subset=["edad_entrada"]), "edad_entrada", "entradas"
                                ),
                                1,
                            ),
                            "edad_salida_lotes": _r(
                                _wavg(
                                    cerr.dropna(subset=["edad_salida"]), "edad_salida", "entradas"
                                ),
                                1,
                            ),
                        }
                    )
                return b

            cerrados = sel[sel["evaluable"]] if len(sel) else sel
            st = stage_map[fase]
            for mes in meses:
                cerr_mes = cerrados[cerrados["mes_cierre"] == mes] if len(cerrados) else cerrados
                res["mensual"][mes] = bloque(
                    i[i["mes"] == mes],
                    o[o["mes"] == mes],
                    m[m["mes"] == mes],
                    cerr_mes,
                    mensual=True,
                )
                res["mensual"][mes]["alimento_kg"] = _r(
                    sum(float(feed_fase_mes.get((f, st, mes), 0)) for f in fu), 0
                )
            res["anual"] = bloque(i, o, m, cerrados)
            res["anual"]["alimento_kg"] = _r(
                sum(float(v) for (f, s_, _), v in feed_fase_mes.items() if f in fu and s_ == st), 0
            )
            res["inventario_estimado"] = (
                int(sel.loc[(sel["estado"] == "Abierto") & ~sel["transito"], "saldo"].sum())
                if len(sel)
                else 0
            )
            res["causas_muerte"] = (
                {
                    str(k): int(v)
                    for k, v in m.groupby("cause_name")["quantity"]
                    .sum()
                    .sort_values(ascending=False)
                    .head(8)
                    .items()
                }
                if len(m)
                else {}
            )
            return res

        def kpis(k: pd.DataFrame) -> dict[str, Any]:
            if not len(k) or "value" not in k.columns:
                return {}
            k["value"] = _num(k["value"])
            return {
                FARMS[f]["id"]: {
                    str(p): {
                        str(kk): _r(v, 3)
                        for kk, v in grp.set_index("kpi")["value"].dropna().items()
                    }
                    for p, grp in g.groupby("period")
                }
                for f, g in k.groupby("farm_uuid")
                if f in FARMS
            }

        pares = {(a, b) for (a, b, _) in feed_fase_mes.index} if len(feed_fase_mes) else set()
        return {
            "precebo": {
                "magua": agg_fase(["magua"], "precebo"),
                "ucc": agg_fase(["ucc"], "precebo"),
                "total": agg_fase(["magua", "ucc"], "precebo"),
            },
            "ceba": {
                "gloria": agg_fase(["gloria"], "ceba"),
                "magua": agg_fase(["magua"], "ceba"),
                "total": agg_fase(["gloria", "magua"], "ceba"),
            },
            "kpi_agriness": {"nursery": kpis(kpi2), "finishing": kpis(kpi3)},
            "consumo_por_fase": {
                f"{FARMS.get(f, {}).get('id', f)}|{st}": {
                    str(m): _r(v, 0)
                    for (ff, ss, m), v in feed_fase_mes.items()
                    if ff == f and ss == st
                }
                for f, st in pares
            },
            "insumos_no_alimento": {
                str(k): _r(v, 1)
                for k, v in cons[~cons["es_feed"]]
                .groupby("supply_name")["quantity"]
                .sum()
                .sort_values(ascending=False)
                .head(12)
                .items()
            },
            "_fichas": fichas,
        }

    # ── flujo, calidad y alertas ─────────────────────────────────────────────

    def flujo(self, cria_anual: dict[str, Any]) -> list[list[Any]]:
        inp = self._cargar("lote_input", _LOTE)
        out = self._cargar("lote_output", _LOTE)
        dth = self._cargar("lote_death", _LOTE)
        for d in (inp, out, dth):
            d["quantity"] = _num(d["quantity"]).fillna(0)

        def q(d: pd.DataFrame, farm: str, stage: str, et: str | None = None) -> int:
            sel = d[(d["farm_uuid"] == farm) & (d["stage"] == stage)]
            if et:
                sel = sel[sel["event_type"] == et]
            return int(sel["quantity"].sum())

        nv, mm, dest = (
            cria_anual["nacidos_vivos_total"],
            cria_anual["muertes_lechones"],
            cria_anual["destetados"],
        )
        enlaces: list[list[Any]] = [
            ["Nacidos vivos · UCC", "Muertes maternidad", mm],
            ["Nacidos vivos · UCC", "Destetados · UCC", dest],
            ["Destetados · UCC", "Precebo · UCC", q(inp, UCC, "nursery", "entry_by_weaning")],
            ["Precebo · UCC", "Muertes Precebo", q(dth, UCC, "nursery")],
            ["Precebo · UCC", "Reposición interna", q(out, UCC, "nursery", "internal_replacement")],
            ["Precebo · UCC", "Precebo · La Magua", q(inp, MAGUA, "nursery", "purchase")],
            ["Precebo · La Magua", "Muertes Precebo", q(dth, MAGUA, "nursery")],
            ["Precebo · La Magua", "Ceba · La Magua", q(inp, MAGUA, "finishing", "purchase")],
            ["Precebo · La Magua", "Ceba · La Gloria", q(inp, GLORIA, "finishing", "purchase")],
            ["Ceba · La Magua", "Muertes Ceba", q(dth, MAGUA, "finishing")],
            ["Ceba · La Magua", "Vendidos a planta", q(out, MAGUA, "finishing", "sale")],
            ["Ceba · La Gloria", "Muertes Ceba", q(dth, GLORIA, "finishing")],
            ["Ceba · La Gloria", "Vendidos a planta", q(out, GLORIA, "finishing", "sale")],
        ]
        _ = nv
        return [e for e in enlaces if e[2] > 0]

    def calidad(self, fichas: list[dict[str, Any]]) -> dict[str, Any]:
        lags: list[pd.DataFrame] = []
        for t in (
            "s1_mating",
            "s1_farrowing",
            "s1_weaning",
            "s1_piglet_death",
            "lote_input",
            "lote_output",
            "lote_death",
        ):
            d = self._cargar(t)
            if not len(d):
                continue
            ev = _dt(d["initial_event_date"] if "initial_event_date" in d else d["event_date"])
            cr = _dt(_col(d, "created"))
            lag = (cr - ev).dt.days.dropna()
            lags.append(pd.DataFrame({"tabla": f"raw_{t}", "lag": lag}))
        lag = pd.concat(lags) if lags else pd.DataFrame({"tabla": [], "lag": []})
        bins = [
            (-1e9, 0, "0 d"),
            (0, 1, "1 d"),
            (1, 2, "2 d"),
            (2, 3, "3 d"),
            (3, 7, "4–7 d"),
            (7, 1e9, "> 7 d"),
        ]
        dist = {
            lbl: _pct(((lag["lag"] > lo) & (lag["lag"] <= hi)).sum(), len(lag))
            for lo, hi, lbl in bins
        }
        por_tabla = {str(t): _r(g["lag"].mean(), 1) for t, g in lag.groupby("tabla")}
        des = self._cargar("s1_weaning")
        par = self._cargar("s1_farrowing")
        mat = self._cargar("s1_mating")
        anomalias: list[dict[str, Any]] = []
        tempranos = des[_num(_col(des, "piglet_age")) < 14] if len(des) else des
        if len(tempranos):
            nodrizas = int(_col(tempranos, "is_nurse_sow", False).fillna(False).astype(bool).sum())
            anomalias.append(
                {
                    "nivel": "warn",
                    "titulo": f"{len(tempranos)} destetes con edad < 14 días",
                    "detalle": f"UCC · {nodrizas} marcados como nodriza · hembras: "
                    + ", ".join(_col(tempranos, "primary_identification").astype(str).head(6)),
                }
            )
        if len(par) and len(mat):
            sin_serv = par.merge(
                mat[["animal_uuid", "cycle"]].drop_duplicates(),
                on=["animal_uuid", "cycle"],
                how="left",
                indicator=True,
            )
            sin_serv = sin_serv[sin_serv["_merge"] == "left_only"]
            if len(sin_serv):
                anomalias.append(
                    {
                        "nivel": "warn",
                        "titulo": (
                            f"{len(sin_serv)} partos sin servicio registrado en el mismo ciclo"
                        ),
                        "detalle": "Puede ser servicio del año anterior o falta de digitación · "
                        "hembras: "
                        + ", ".join(_col(sin_serv, "primary_identification").astype(str).head(6)),
                    }
                )
        if len(par):
            vacios = par[_num(_col(par, "liveborn")).fillna(0) == 0]
            if len(vacios):
                anomalias.append(
                    {
                        "nivel": "warn",
                        "titulo": f"{len(vacios)} partos con 0 nacidos vivos",
                        "detalle": "Revisar si son partos reales o registros de aborto tardío",
                    }
                )
            sin_peso = par[_num(_col(par, "piglets_total_weight")).fillna(0) == 0]
            if len(sin_peso):
                anomalias.append(
                    {
                        "nivel": "warn",
                        "titulo": (
                            f"{len(sin_peso)} partos sin peso de camada "
                            f"({_pct(len(sin_peso), len(par))} %)"
                        ),
                        "detalle": "Afecta peso al nacimiento y GDP en lactancia",
                    }
                )
        tarde = int((lag["lag"] > 7).sum())
        pct_tarde = _pct(tarde, len(lag))
        anomalias.append(
            {
                "nivel": "ok" if (pct_tarde or 0) <= 5 else "warn",
                "titulo": f"Eventos registrados con > 7 días de retraso: {pct_tarde} %",
                "detalle": f"{tarde} de {len(lag)} eventos · meta ≤ 5 %",
            }
        )
        cons = self._cargar(
            "lote_consumo", ("animal_group_uuid", "stage_name", "quantity", "farm_uuid")
        )
        if len(cons):
            sin_lote = cons[
                cons["animal_group_uuid"].isna() & cons["stage_name"].isin(["nursery", "finishing"])
            ]
            if len(sin_lote):
                granjas = ", ".join(
                    sorted({str(FARMS.get(f, {}).get("corto", "?")) for f in sin_lote["farm_uuid"]})
                )
                kg = _r(_num(sin_lote["quantity"]).sum(), 0) or 0
                anomalias.append(
                    {
                        "nivel": "warn",
                        "titulo": (
                            f"{len(sin_lote)} registros de consumo en precebo/ceba "
                            "sin lote asociado"
                        ),
                        "detalle": (
                            f"{kg:,.0f} kg que no pueden asignarse a la CA de ningún lote · "
                            f"granjas: {granjas}"
                        ),
                    }
                )
        lotes_ca = [
            f
            for f in fichas
            if f["fase"] == "ceba" and f["evaluable"] and f["ca"] is not None and f["ca"] < 2.2
        ]
        if lotes_ca:
            anomalias.append(
                {
                    "nivel": "bad",
                    "titulo": (
                        f"{len(lotes_ca)} lotes de Ceba con CA < 2,2 (biológicamente improbable)"
                    ),
                    "detalle": "Falta registro de consumo de alimento en Agriness · "
                    + ", ".join(f"{f['lote']} ({f['unidad']}: CA {f['ca']})" for f in lotes_ca[:6]),
                }
            )
        corridas = (
            self._sesion.execute(
                select(PorcicolaCorridaEtl).order_by(PorcicolaCorridaEtl.id.desc()).limit(600)
            )
            .scalars()
            .all()
        )
        ultimo: dict[str, dict[str, Any]] = {}
        total_filas: dict[str, int] = {}
        for r in corridas:
            if r.endpoint not in ultimo and (r.rows or not r.ok):
                ultimo[r.endpoint] = {
                    "endpoint": r.endpoint,
                    "modo": r.mode,
                    "rango": f"{r.start_date} → {r.end_date}",
                    "filas": r.rows,
                    "ok": bool(r.ok),
                    "error": (r.error or "")[:120],
                    "fin": r.finished_at.strftime("%Y-%m-%d %H:%M") if r.finished_at else "",
                }
            if r.ok:
                total_filas[r.endpoint] = total_filas.get(r.endpoint, 0) + (r.rows or 0)
        for k, v in ultimo.items():
            v["filas_2026"] = total_filas.get(k, 0)
        return {
            "retraso_registro": dist,
            "retraso_por_tabla": por_tabla,
            "anomalias": anomalias,
            "etl": list(ultimo.values()),
        }

    def alertas(
        self, c: dict[str, Any], lts: dict[str, Any], metas: dict[str, Meta]
    ) -> list[dict[str, Any]]:
        salida: list[dict[str, Any]] = []
        # Último mes cerrado: el mes en curso está incompleto y distorsiona.
        meses = [m for m in sorted(c["mensual"]) if m < self._hoy.strftime("%Y-%m")]
        ult = meses[-1] if meses else None
        m = c["mensual"].get(ult, {}) if ult else {}

        def chk(valor: Any, clave: str, titulo: str, unidad: str, det: str) -> None:
            if valor is None or clave not in metas:
                return
            mt = metas[clave]
            d = (mt.meta - valor) if mt.mayor else (valor - mt.meta)
            if d > 0:
                salida.append(
                    {
                        "nivel": "bad" if d > mt.tol else "warn",
                        "titulo": (
                            f"{unidad} · {titulo} {valor:g} "
                            f"{'<' if mt.mayor else '>'} meta {mt.meta:g}"
                        ),
                        "detalle": det,
                    }
                )

        if ult:
            chk(
                m.get("tasa_paricion"),
                "tasa_paricion",
                "Tasa de parición",
                "UCC",
                f"{ult} · KPI Agriness FARROWING_RATE",
            )
            chk(
                m.get("nacidos_vivos"),
                "nacidos_vivos",
                "Nacidos vivos",
                "UCC",
                f"{ult} · {m.get('partos')} partos",
            )
            chk(
                m.get("pct_mort_predestete"),
                "pct_mort_predestete",
                "% Mort. pre-destete",
                "UCC",
                f"{ult} · {m.get('muertes_lechones')} muertes / {m.get('nacidos_vivos_total')} NV"
                f" · causa principal: {next(iter(c['pareto_muerte_lechones']), '—')}",
            )
            chk(
                m.get("pct_repeticion"),
                "pct_repeticion",
                "% Repetición de celo",
                "UCC",
                f"{ult} · {m.get('repeticiones')} repeticiones / {m.get('servicios')} servicios",
            )
            chk(m.get("dnp"), "dnp", "DNP", "UCC", f"{ult} · KPI Agriness")
            chk(
                m.get("destetados_hembra"),
                "destetados_hembra",
                "Destetados/hembra",
                "UCC",
                f"{ult} · {m.get('destetados')} destetados en {m.get('destetes')} destetes totales",
            )
        for fase, key, nombres in (
            ("ceba", "finishing", {"gloria": "Ceba La Gloria", "magua": "Ceba La Magua"}),
            ("precebo", "nursery", {"magua": "Precebo La Magua"}),
        ):
            for uid, nombre in nombres.items():
                a = lts[fase][uid]["anual"]
                chk(
                    a.get("gdp"),
                    f"{key}_gdp",
                    "GDP (lotes cerrados)",
                    nombre,
                    f"{a.get('lotes_cerrados')} lotes · {a.get('animales_evaluados')} animales",
                )
                chk(
                    a.get("ca"),
                    f"{key}_ca",
                    "CA (lotes cerrados)",
                    nombre,
                    f"{a.get('alimento_animal')} kg alimento/animal",
                )
                chk(
                    a.get("pct_mortalidad"),
                    f"{key}_mort",
                    "% Mortalidad",
                    nombre,
                    f"{a.get('muertes')} muertes / {a.get('entradas')} entradas",
                )
        salida.sort(key=lambda x: x["nivel"] != "bad")
        return salida

    # ── construcción y persistencia ──────────────────────────────────────────

    def construir(self) -> dict[str, Any]:
        metas = self.metas()
        c = self.cria()
        lts = self.lotes()
        fichas = lts.pop("_fichas")
        datos: dict[str, Any] = {
            "generado": ahora_utc().astimezone().strftime("%Y-%m-%d %H:%M"),
            "datos_hasta": max(c["mensual"]) if c["mensual"] else None,
            "unidades": {v["id"]: {**v, "uuid": k} for k, v in FARMS.items()},
            "metas": {
                k: {"meta": m.meta, "tol": m.tol, "mayor": 1 if m.mayor else 0}
                for k, m in metas.items()
            },
            "cria": c,
            "lotes": lts,
            "flujo": self.flujo(c["anual"]),
        }
        datos["calidad"] = self.calidad(fichas)
        datos["alertas"] = self.alertas(c, lts, metas)
        limpio: dict[str, Any] = _limpiar(datos)
        return limpio

    def guardar(self, datos: dict[str, Any] | None = None) -> PorcicolaTablero:
        datos = datos or self.construir()
        tablero = PorcicolaTablero(
            generado_en=ahora_utc(), datos_hasta=datos.get("datos_hasta"), payload=datos
        )
        self._sesion.add(tablero)
        self._sesion.flush()
        viejos = (
            self._sesion.execute(
                select(PorcicolaTablero.id)
                .order_by(PorcicolaTablero.id.desc())
                .offset(TABLEROS_CONSERVADOS)
            )
            .scalars()
            .all()
        )
        for viejo in viejos:
            obj = self._sesion.get(PorcicolaTablero, viejo)
            if obj is not None:
                self._sesion.delete(obj)
        self._sesion.flush()
        return tablero

    def ultimo(self) -> PorcicolaTablero | None:
        tablero: PorcicolaTablero | None = self._sesion.execute(
            select(PorcicolaTablero).order_by(PorcicolaTablero.id.desc()).limit(1)
        ).scalar_one_or_none()
        return tablero


def _limpiar(valor: Any) -> Any:
    """JSON apto: sin NaN/NaT ni tipos de numpy/pandas/Decimal."""
    if isinstance(valor, dict):
        return {str(k): _limpiar(v) for k, v in valor.items()}
    if isinstance(valor, list | tuple):
        return [_limpiar(v) for v in valor]
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, Decimal):
        return float(valor)
    if isinstance(valor, pd.Timestamp):
        return None if pd.isna(valor) else valor.strftime("%Y-%m-%d")
    if hasattr(valor, "item") and not isinstance(valor, str):
        try:
            valor = valor.item()
        except (ValueError, AttributeError):
            return str(valor)
    if isinstance(valor, float):
        return None if (valor != valor or valor in (float("inf"), float("-inf"))) else valor
    if valor is None or isinstance(valor, int | str):
        return valor
    if valor is pd.NaT or (isinstance(valor, float) and pd.isna(valor)):
        return None
    return str(valor)
