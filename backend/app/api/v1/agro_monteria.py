from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.v1 import AnalistaDep
from app.application.services.agro_monteria_service import AgroMonteriaService
from app.core.deps import (
    PERMISO_AGRO_CONSULTAR_VENTAS_MONTERIA,
    SesionDep,
    exigir_permiso_consulta_agro,
)
from app.infrastructure.models.usuario import Usuario
from app.schemas.agro_monteria import AgroMonteriaIngestaSalida, AgroMonteriaResumen

router = APIRouter(prefix="/agro/monteria", tags=["Ventas Montería Agropecuaria"])


@router.get("", response_model=AgroMonteriaResumen, summary="Ventas Montería por factura")
def listar(
    _: Annotated[
        Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_VENTAS_MONTERIA))
    ],
    sesion: SesionDep,
    fecha_inicio: date,
    fecha_fin: date,
    item: str | None = Query(
        default=None,
        min_length=1,
        max_length=120,
        description="Ítem de factura: código o parte de la descripción, sin distinguir mayúsculas.",
    ),
    cliente: str | None = Query(
        default=None,
        min_length=1,
        max_length=120,
        description="Cliente: parte del nombre o el NIT.",
    ),
    limit: int | None = Query(default=None, ge=1, le=5000),
    offset: int = Query(0, ge=0),
) -> AgroMonteriaResumen:
    return AgroMonteriaService(sesion).listar(
        fecha_inicio, fecha_fin, limit, offset, item=item, cliente=cliente
    )


@router.post(
    "/ingesta", response_model=AgroMonteriaIngestaSalida, summary="Ingerir ventas Montería"
)
def ingesta(
    datos: dict[str, date],
    _: AnalistaDep,
    sesion: SesionDep,
) -> AgroMonteriaIngestaSalida:
    return AgroMonteriaService(sesion).ingerir(datos["fecha_inicio"], datos["fecha_fin"])
