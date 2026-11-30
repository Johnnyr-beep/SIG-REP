"""Una sola carga agropecuaria a la vez.

Dos corridas simultáneas se pisaban: ambas leían el catálogo antes de que la
otra confirmara, intentaban dar de alta el mismo ítem nuevo y una moría por
llave duplicada; o se bloqueaban borrando los mismos pares `(fecha, centro)` y
PostgreSQL mataba una por interbloqueo. En la bitácora quedaba una COMPLETADA
seguida de una o dos FALLIDAS, y quien cargaba leía «la ingesta no funciona».

La raíz era de interfaz: la corrida se confirmaba junto con la carga, así que
mientras corría no aparecía en la bitácora y el botón volvía a quedar activo
dos segundos después de pulsarlo. Estas pruebas fijan las dos piezas del
arreglo: la corrida se publica `EN_CURSO` antes de leer la fuente, y el
endpoint rechaza con 409 abrir otra mientras haya una abierta.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.services.agro_ingesta_service import AgroIngestaService
from app.core.errors import ErrorConflicto
from app.domain.enums import EstadoCorrida
from app.infrastructure.fuentes.agropecuaria import LineaAgro
from app.infrastructure.models.agro_ingesta import AgroCorridaIngesta
from app.infrastructure.models.mixins import ahora_utc

DIA = date(2026, 11, 3)


def _linea() -> LineaAgro:
    return LineaAgro(
        fecha=DIA,
        co_id="301",
        centro_operacion="PLANTA",
        tipo_item_id="0001",
        tipo_item="BIENES",
        especie_id="1",
        especie="RES",
        tipo_comercial_id="1",
        tipo_comercial="CORTE",
        grupo_id=None,
        grupo=None,
        item_ref="6400",
        item_desc="MORTADELA PARA ASAR",
        cliente="CLIENTE UNO",
        codigo_vendedor="V1",
        nombre_vendedor="VENDEDOR UNO",
        cantidad_inv=Decimal("10"),
        kilos_total=Decimal("10"),
        valor_bruto=Decimal("100"),
        descuentos=Decimal(0),
        valor_subtotal=Decimal("100"),
        total_neto=Decimal("100"),
        total_costo=Decimal("60"),
        utilidad_bruta=None,
        lineas_facturadas=1,
    )


class _FuenteQueSeAcuerda:
    """Recuerda si ya la leyeron, para ordenarlo contra los `commit` de la sesión."""

    nombre = "fuente de prueba"

    def __init__(self) -> None:
        self.leida = False

    def obtener_ventas(self, desde: date, hasta: date) -> Iterator[LineaAgro]:
        self.leida = True
        yield _linea()


def test_la_corrida_se_publica_en_curso_antes_de_leer_la_fuente(
    sesion: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """En SQLite de memoria todas las sesiones comparten una conexión, así que
    la visibilidad desde «otra sesión» no se puede observar; se observa el
    `commit`: el primero tiene que ocurrir con la corrida EN_CURSO y antes de
    que la fuente haya entregado una sola fila."""
    fuente = _FuenteQueSeAcuerda()
    commits: list[tuple[str | None, bool]] = []
    commit_original = sesion.commit

    def commit_espiado() -> None:
        abierta = sesion.execute(
            select(AgroCorridaIngesta.estado).order_by(AgroCorridaIngesta.id.desc()).limit(1)
        ).scalar_one_or_none()
        commits.append((abierta, fuente.leida))
        commit_original()

    monkeypatch.setattr(sesion, "commit", commit_espiado)

    salida = AgroIngestaService(sesion).ejecutar(DIA, DIA, fuente=fuente)
    sesion.commit()

    assert commits[0] == (EstadoCorrida.EN_CURSO.value, False)
    assert salida.estado == EstadoCorrida.COMPLETADA.value
    assert salida.aceptadas == 1
    assert AgroIngestaService(sesion).corrida_en_curso() is None


def test_no_se_abre_otra_carga_mientras_hay_una_en_curso(sesion: Session) -> None:
    sesion.add(AgroCorridaIngesta(desde=DIA, hasta=DIA, estado=EstadoCorrida.EN_CURSO.value))
    sesion.commit()

    with pytest.raises(ErrorConflicto) as excepcion:
        AgroIngestaService(sesion).exigir_sin_corrida_en_curso()
    assert "en curso" in str(excepcion.value)


def test_una_corrida_abandonada_no_bloquea_la_siguiente(sesion: Session) -> None:
    """Un proceso que murió sin cerrar su corrida no puede vetar las cargas para siempre."""
    zombi = AgroCorridaIngesta(desde=DIA, hasta=DIA, estado=EstadoCorrida.EN_CURSO.value)
    zombi.cuando = ahora_utc() - timedelta(hours=3)
    sesion.add(zombi)
    sesion.commit()

    AgroIngestaService(sesion).exigir_sin_corrida_en_curso()

    sesion.refresh(zombi)
    assert zombi.estado == EstadoCorrida.FALLIDA.value
    assert zombi.mensaje is not None and "Interrumpida" in zombi.mensaje


def test_el_endpoint_responde_409_con_una_corrida_en_curso(
    cliente_http: TestClient,
    analista: dict[str, str],
    sesion: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api.v1 import agro as agro_api

    llamadas: list[tuple[object, ...]] = []
    monkeypatch.setattr(agro_api, "_ejecutar_ingesta_agro", lambda *args: llamadas.append(args))
    sesion.add(AgroCorridaIngesta(desde=DIA, hasta=DIA, estado=EstadoCorrida.EN_CURSO.value))
    sesion.commit()

    respuesta = cliente_http.post(
        "/api/v1/agro/ingesta/ejecutar",
        params={"desde": "2026-11-01", "hasta": "2026-11-30"},
        headers=analista,
    )

    assert respuesta.status_code == 409
    assert respuesta.json()["codigo"] == "conflicto"
    assert llamadas == []
