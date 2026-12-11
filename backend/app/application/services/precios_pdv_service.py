"""Lista de precios por punto de venta: lo que SIESA entrega, recortado al alcance.

El servicio no inventa agregados: devuelve las listas (columnas) visibles y
los ítems con su precio en cada una, y la pantalla busca, filtra y compara en
el cliente. Lo único que decide aquí es **qué columnas ve quien consulta**: un
JEFE_PDV solo las de sus puntos, y `punto_venta` estrecha a los pedidos. Un
ítem sin precio en ninguna columna visible no se envía: para ese usuario no
existe en la lista.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from decimal import Decimal

from pydantic import BaseModel

from app.infrastructure.fuentes.precios_pdv import LISTAS_PRECIOS, ItemPrecios


class ListaPrecios(BaseModel):
    columna: str
    etiqueta: str
    codigo_co: str | None
    punto_venta: str | None


class ItemListaPrecios(BaseModel):
    #: Compañías de SIESA que traen el ítem; cada una aporta sus propias listas.
    companias: list[int]
    referencia: str
    descripcion: str
    unidad: str
    categoria: str
    precio_base: Decimal | None
    #: Columna → precio; solo las listas con precio para este ítem.
    precios: dict[str, Decimal]


class RespuestaPreciosPdv(BaseModel):
    listas: list[ListaPrecios]
    categorias: list[str]
    items: list[ItemListaPrecios]
    total_items_fuente: int


def _etiqueta(columna: str) -> tuple[str | None, str]:
    if columna in LISTAS_PRECIOS:
        return LISTAS_PRECIOS[columna]
    return None, columna.replace("_", " ").title()


def _fusionar(items: Sequence[ItemPrecios]) -> list[ItemPrecios]:
    """Una fila por referencia.

    SIESA repite el ítem en cada compañía (4, 6 y 7) y cada compañía trae
    precio solo en sus propias listas, así que las filas se complementan sin
    pisarse. La descripción y la categoría se toman de la primera compañía que
    las trae no vacías, en orden de compañía.
    """
    por_referencia: dict[str, list[ItemPrecios]] = {}
    for item in items:
        por_referencia.setdefault(item.referencia, []).append(item)
    salida: list[ItemPrecios] = []
    for referencia, grupo in por_referencia.items():
        grupo.sort(key=lambda i: i.compania)
        precios: dict[str, Decimal] = {}
        for item in grupo:
            for columna, precio in item.precios.items():
                precios.setdefault(columna, precio)
        salida.append(
            ItemPrecios(
                compania=grupo[0].compania,
                referencia=referencia,
                descripcion=next((i.descripcion for i in grupo if i.descripcion), referencia),
                unidad=next((i.unidad for i in grupo if i.unidad), ""),
                categoria=next((i.categoria for i in grupo if i.categoria), ""),
                precio_base=next((i.precio_base for i in grupo if i.precio_base is not None), None),
                precios=precios,
                companias=tuple(sorted({i.compania for i in grupo})),
            )
        )
    return salida


def armar_respuesta(
    items: Sequence[ItemPrecios],
    columnas: Iterable[str],
    nombres_pdv: dict[str, str],
    *,
    alcance: set[str] | None,
    puntos_pedidos: Sequence[str] | None,
) -> RespuestaPreciosPdv:
    """`alcance` son los C.O. que puede ver el usuario (`None` = todos)."""
    listas: list[ListaPrecios] = []
    for columna in columnas:
        codigo, etiqueta = _etiqueta(columna)
        if alcance is not None and (codigo is None or codigo not in alcance):
            continue
        if puntos_pedidos and (codigo is None or codigo not in puntos_pedidos):
            continue
        listas.append(
            ListaPrecios(
                columna=columna,
                etiqueta=etiqueta,
                codigo_co=codigo,
                punto_venta=nombres_pdv.get(codigo) if codigo else None,
            )
        )
    visibles = {lista.columna for lista in listas}
    salida: list[ItemListaPrecios] = []
    categorias: set[str] = set()
    for item in _fusionar(items):
        precios = {c: p for c, p in item.precios.items() if c in visibles}
        if not precios:
            continue
        categorias.add(item.categoria)
        salida.append(
            ItemListaPrecios(
                companias=list(item.companias or (item.compania,)),
                referencia=item.referencia,
                descripcion=item.descripcion,
                unidad=item.unidad,
                categoria=item.categoria,
                precio_base=item.precio_base,
                precios=precios,
            )
        )
    salida.sort(key=lambda i: (i.categoria or "~", i.descripcion, i.referencia))
    return RespuestaPreciosPdv(
        listas=listas,
        categorias=sorted(c for c in categorias if c),
        items=salida,
        total_items_fuente=len(items),
    )
