from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.application.services.agro_obsequios_service import AgroObsequiosService
from app.core.deps import (
    PERMISO_AGRO_CONSULTAR_OBSEQUIOS,
    SesionDep,
    exigir_permiso_consulta_agro,
)
from app.infrastructure.models.usuario import Usuario
from app.schemas.agro_obsequios import ResumenObsequios

router = APIRouter(prefix="/agro/obsequios", tags=["Obsequios Agropecuaria"])

PATRON_PERIODO = r"^\d{4}-\d{2}$"


@router.get("", response_model=ResumenObsequios, summary="Obsequios a clientes, a costo")
def resumen(
    _: Annotated[Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_OBSEQUIOS))],
    sesion: SesionDep,
    periodo_inicio: str = Query(pattern=PATRON_PERIODO, description="Primer mes `AAAA-MM`"),
    periodo_fin: str = Query(pattern=PATRON_PERIODO, description="Último mes `AAAA-MM`"),
    centro: str | None = Query(default=None, min_length=1, max_length=20),
) -> ResumenObsequios:
    """Lo entregado sin cobrar entre dos meses, agregado para la gerencia.

    Consulta SIESA en vivo (`/ventas/obsequios`, cía 3) y compara el costo de
    lo obsequiado con la venta facturada del mismo rango y centro.
    """
    return AgroObsequiosService(sesion).resumen(periodo_inicio, periodo_fin, centro)
