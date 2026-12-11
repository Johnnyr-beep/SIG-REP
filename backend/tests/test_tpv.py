from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.services.tpv_service import RegistroTpv, resumir_tpv
from app.core.deps import PERMISO_CONSULTAR_COSTOS, PERMISO_CONSULTAR_TPV, PERMISO_COSTO_POR_PDV
from app.infrastructure.fuentes.tpv import leer_paginas_tpv
from app.infrastructure.models.usuario import Usuario, UsuarioPermiso


def test_cuenta_acumulados_por_dias_ausentes_del_endpoint_de_no_acumulados() -> None:
    def fila(dia: int, codigo: str, caja: str, estado: str) -> RegistroTpv:
        return RegistroTpv.model_validate(
            {
                "Compania": 4,
                "CO": codigo,
                "Fecha": f"2026-11-{dia:02}T00:00:00",
                "TPV": caja,
                "Estado": estado,
            }
        )

    respuesta = resumir_tpv(
        [
            fila(2, "042", "TPV1", "Cerrado"),
            fila(2, "042", "TPV2", "Abierto"),
            fila(2, "999", "TPV3", "Abierto"),
        ],
        {"042": "PDV visible"},
        date(2026, 11, 1),
        date(2026, 11, 3),
    )

    (punto,) = respuesta.puntos
    assert punto.fecha_acumulada == date(2026, 11, 3)
    assert punto.dias_acumulados == 2
    assert punto.dias_sin_acumulacion == 1
    assert punto.dias_sin_registros == 0
    (abierta,) = respuesta.abiertas
    assert abierta.tpv == "TPV2"
    assert abierta.fecha == date(2026, 11, 2)


def test_lee_todas_las_paginas_por_compania_sin_filtrar_estado() -> None:
    llamadas = []

    def responder(peticion: httpx.Request) -> httpx.Response:
        consulta = peticion.url.params
        compania, offset = int(consulta["cia"]), int(consulta["offset"])
        llamadas.append((compania, offset))
        assert consulta["fecha_inicio"] == "2026-11-01"
        assert consulta["fecha_fin"] == "2026-11-03"
        assert "estado" not in consulta
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "Compania": compania,
                        "CO": "402",
                        "Fecha": "2026-11-01T00:00:00",
                        "TPV": "TPV1",
                        "Estado": "Abierto" if offset else "Cerrado",
                    }
                ],
                "has_more": compania == 4 and offset == 0,
                "next_offset": 1 if offset == 0 else None,
            },
        )

    with httpx.Client(
        base_url="https://siesa.test", transport=httpx.MockTransport(responder)
    ) as cliente:
        registros = leer_paginas_tpv(cliente, (4, 6), date(2026, 11, 1), date(2026, 11, 3))

    assert llamadas == [(4, 0), (4, 1), (6, 0)]
    assert [registro.estado for registro in registros] == ["Cerrado", "Abierto", "Cerrado"]


def test_costos_tpv_respeta_alcance_por_http(
    cliente_http: TestClient, jefe_pdv: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fuente(*_argumentos: object) -> list[RegistroTpv]:
        return [
            RegistroTpv.model_validate(
                {
                    "Compania": 4,
                    "CO": codigo,
                    "Fecha": "2026-08-01T00:00:00",
                    "TPV": "TPV1",
                    "Estado": "Abierto",
                }
            )
            for codigo in ("402", "413")
        ]

    monkeypatch.setattr("app.api.v1.reportes.consultar_registros_tpv", fuente)
    ruta = "/api/v1/reportes/costos/tpv?periodo=2026-08"
    respuesta = cliente_http.get(ruta, headers=jefe_pdv)
    assert respuesta.status_code == 200
    assert [fila["codigo_co"] for fila in respuesta.json()["puntos"]] == ["402"]
    assert [fila["codigo_co"] for fila in respuesta.json()["abiertas"]] == ["402"]

    sin_acceso = cliente_http.get(f"{ruta}&punto_venta=413", headers=jefe_pdv)
    assert sin_acceso.status_code == 200
    assert sin_acceso.json()["puntos"] == sin_acceso.json()["abiertas"] == []


def test_costos_tpv_exige_su_propio_permiso_a_cuentas_de_consulta(
    sesion: Session,
    cliente_http: TestClient,
    consulta: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Costo por punto de venta ya no abre los cierres de TPV: hace falta el permiso propio."""
    monkeypatch.setattr("app.api.v1.reportes.consultar_registros_tpv", lambda *_: [])
    usuario = sesion.scalars(select(Usuario).where(Usuario.usuario == "consulta")).one()
    sesion.add_all(
        UsuarioPermiso(usuario_id=usuario.id, codigo=codigo)
        for codigo in (PERMISO_CONSULTAR_COSTOS, PERMISO_COSTO_POR_PDV)
    )
    sesion.commit()
    ruta = f"/api/v1/reportes/costos/tpv?periodo={date.today():%Y-%m}"

    assert cliente_http.get(ruta, headers=consulta).status_code == 403

    sesion.add(UsuarioPermiso(usuario_id=usuario.id, codigo=PERMISO_CONSULTAR_TPV))
    sesion.commit()
    assert cliente_http.get(ruta, headers=consulta).status_code == 200
