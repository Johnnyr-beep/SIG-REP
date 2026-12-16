from datetime import date
from decimal import Decimal

import httpx
import pytest
from pydantic import SecretStr

from app.application.services.agro_monteria_service import AgroMonteriaService
from app.application.services.periodos import obtener_o_crear_periodo
from app.infrastructure.fuentes.agro_monteria import (
    ConfiguracionMonteria,
    ErrorFuenteMonteria,
    FuenteVentasMonteria,
    LineaMonteria,
    limpiar_cache_monteria,
)
from app.infrastructure.models.agro_dimensiones import AgroDimension
from app.infrastructure.models.agro_monteria import AgroMonteriaCorrida, AgroMonteriaVenta
from app.infrastructure.models.agro_venta import AgroVentaLinea
from app.infrastructure.models.agro_vocabulario import TipoDimension
from app.infrastructure.models.usuario import UsuarioPermiso

#: Encabezados tal como los entrega SIESA: capitalizados y con BOM.
ENCABEZADO_SIESA = (
    "\ufeffFecha,Nro_documento,Nit_cliente,Cliente,Referencia,Descripcion_item,"
    "Cantidad,Peso_kilo,Valor_neto,Tipo_documento"
)


@pytest.fixture(autouse=True)
def _sin_cache_monteria():
    limpiar_cache_monteria()
    yield
    limpiar_cache_monteria()


def _fuente(csv_texto: str, llamadas: list[httpx.Request] | None = None) -> FuenteVentasMonteria:
    def responder(request: httpx.Request) -> httpx.Response:
        if llamadas is not None:
            llamadas.append(request)
        return httpx.Response(200, text=csv_texto)

    cliente = httpx.Client(transport=httpx.MockTransport(responder), base_url="https://test.local")
    return FuenteVentasMonteria(
        ConfiguracionMonteria("https://test.local", SecretStr("1-secreto")), cliente=cliente
    )


def test_fuente_monteria_envia_contrato_real_y_se_queda_con_el_centro_302() -> None:
    llamadas: list[httpx.Request] = []
    csv_real = "\n".join(
        [
            ENCABEZADO_SIESA,
            "2026-12-09 00:00:00,301-1FE-74746,5459440,TORO TORO FRANGEL,2003      ,"
            "CANAL DE CERDO,71.8000,71.800000,753900.0000,FACTURA",
            "2026-12-09 00:00:00,302-1FE-13631,1102853299,CONTRERAS NAVARRO NADIN,2003      ,"
            "CANAL DE CERDO,75.0000,75.000000,705000.0000,FACTURA",
            "2026-12-09 00:00:00,301-TRB-12,,TRASLADO,1331,LOMO FINO,2,2,0,TRASLADO",
            "",
        ]
    )
    fuente = _fuente(csv_real, llamadas)

    filas = fuente.obtener_ventas(date(2026, 12, 9), date(2026, 12, 10))

    assert [fila.nro_documento for fila in filas] == ["302-1FE-13631"]
    fila = filas[0]
    assert fila.fecha_documento == date(2026, 12, 9)
    assert fila.co_id == "302"
    assert fila.referencia == "2003"
    assert fila.item == "2003 - CANAL DE CERDO"
    assert fila.nit_cliente == "1102853299"
    assert fila.cantidad == Decimal("75.0000")
    assert fila.peso_kilo == Decimal("75.000000")
    assert fila.valor_neto == Decimal("705000.0000")
    assert llamadas[0].url.path == "/ventas/facturas-items-cia3"
    assert llamadas[0].url.params["fecha_inicio"] == "2026-12-09"
    assert llamadas[0].url.params["fecha_fin"] == "2026-12-10"
    assert llamadas[0].url.params["format"] == "csv"
    assert llamadas[0].headers["Authorization"] == "secreto"


def test_fuente_monteria_cachea_por_rango() -> None:
    llamadas: list[httpx.Request] = []
    fila = "2026-12-09,302-1FE-1,1,Cliente,2003,CANAL DE CERDO,1,1,100,FACTURA"
    fuente = _fuente(f"{ENCABEZADO_SIESA}\n{fila}\n", llamadas)

    primera = fuente.obtener_ventas(date(2026, 12, 1), date(2026, 12, 9))
    repetida = fuente.obtener_ventas(date(2026, 12, 1), date(2026, 12, 9))
    otro_rango = fuente.obtener_ventas(date(2026, 12, 1), date(2026, 12, 10))

    assert repetida is primera
    assert len(otro_rango) == 1
    assert len(llamadas) == 2


def test_fuente_monteria_rechaza_csv_sin_columnas_requeridas() -> None:
    fuente = _fuente("Fecha,Nro_documento,Cliente\n2026-12-09,302-1FE-1,X\n")

    with pytest.raises(ErrorFuenteMonteria, match="nit_cliente"):
        fuente.obtener_ventas(date(2026, 12, 9), date(2026, 12, 9))


def _dimension(sesion, tipo: TipoDimension, clave: str) -> AgroDimension:
    miembro = AgroDimension(tipo=tipo.value, clave=clave, nombre=clave)
    sesion.add(miembro)
    sesion.flush()
    return miembro


def _linea(
    documento: str,
    referencia: str | None,
    descripcion: str,
    cliente: str,
    cantidad: str,
    valor: str,
    nit: str = "900123",
    dia: date = date(2026, 9, 1),
) -> LineaMonteria:
    return LineaMonteria(
        fecha_documento=dia,
        nro_documento=documento,
        nit_cliente=nit,
        cliente=cliente,
        referencia=referencia,
        descripcion_item=descripcion,
        cantidad=Decimal(cantidad),
        peso_kilo=Decimal(cantidad),
        valor_neto=Decimal(valor),
        tipo_documento="FACTURA",
    )


class _FuentePrueba:
    def __init__(self, filas: list[LineaMonteria]) -> None:
        self.filas = filas

    def obtener_ventas(self, inicio: date, fin: date) -> list[LineaMonteria]:
        return self.filas

    def cerrar(self) -> None:
        pass


def test_listar_monteria_valora_al_costo_del_centro_302_y_filtra(
    cliente_http, admin, sesion, monkeypatch
) -> None:
    dia = date(2026, 9, 1)
    periodo = obtener_o_crear_periodo(sesion, "2026-09")
    dimensiones = {
        tipo: _dimension(sesion, tipo, tipo.value.upper())
        for tipo in TipoDimension
        if tipo not in {TipoDimension.CENTRO_OPERACION, TipoDimension.ITEM}
    }
    planta = _dimension(sesion, TipoDimension.CENTRO_OPERACION, "301")
    monteria = _dimension(sesion, TipoDimension.CENTRO_OPERACION, "302")
    lomo = _dimension(sesion, TipoDimension.ITEM, "1331")
    canal = _dimension(sesion, TipoDimension.ITEM, "2003")

    def venta(centro: AgroDimension, item: AgroDimension, cantidad: str, costo: str | None):
        sesion.add(
            AgroVentaLinea(
                periodo_id=periodo.id,
                fecha=dia,
                centro_id=centro.id,
                tipo_item_id=dimensiones[TipoDimension.TIPO_ITEM].id,
                especie_id=dimensiones[TipoDimension.ESPECIE].id,
                tipo_comercial_id=dimensiones[TipoDimension.TIPO_COMERCIAL].id,
                grupo_id=dimensiones[TipoDimension.GRUPO].id,
                vendedor_id=dimensiones[TipoDimension.VENDEDOR].id,
                cliente_id=dimensiones[TipoDimension.CLIENTE].id,
                item_id=item.id,
                valor_bruto=Decimal("1000"),
                descuentos=Decimal("0"),
                valor_subtotal=Decimal("1000"),
                total_neto=Decimal("1000"),
                total_costo=Decimal(costo) if costo is not None else None,
                utilidad_bruta=None,
                kilos_total=Decimal(cantidad),
                cantidad_inv=Decimal(cantidad),
                lineas_facturadas=1,
            )
        )

    # Planta vendió lomo a 400/kg; Montería a 500/kg. La canal no tiene costo.
    venta(planta, lomo, "10", "4000")
    venta(monteria, lomo, "5", "2500")
    venta(monteria, canal, "20", None)
    sesion.flush()

    filas_fuente = [
        _linea("302-1FE-1", "1331", "LOMO FINO", "Almacenes Éxito", "2", "1200"),
        _linea("302-1FE-2", "2003", "CANAL DE CERDO", "Cotiche SAS", "10", "5000", nit="800555"),
        _linea("302-1FE-3", None, "SERVICIO", "Cotiche SAS", "1", "300", nit="800555"),
    ]
    monkeypatch.setattr(
        "app.application.services.agro_monteria_service.FuenteVentasMonteria",
        lambda: _FuentePrueba(filas_fuente),
    )
    parametros = {"fecha_inicio": "2026-09-01", "fecha_fin": "2026-09-01"}

    respuesta = cliente_http.get("/api/v1/agro/monteria", params=parametros, headers=admin)
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    por_documento = {fila["nro_documento"]: fila for fila in cuerpo["filas"]}

    # El costo es el de Montería (500/kg), no el de Planta ni el promedio.
    assert por_documento["302-1FE-1"]["co_id"] == "302"
    assert por_documento["302-1FE-1"]["item"] == "1331 - LOMO FINO"
    assert por_documento["302-1FE-1"]["costo_unitario"] == "500.00"
    assert por_documento["302-1FE-1"]["costo_total"] == "1000.00"
    assert por_documento["302-1FE-1"]["precio_unitario"] == "600.00"
    assert por_documento["302-1FE-1"]["margen"] == "200.00"
    assert por_documento["302-1FE-1"]["margen_porcentaje"] == "0.1667"
    # SIESA no entregó costo para la canal: nada se inventa.
    assert por_documento["302-1FE-2"]["costo_total"] is None
    assert por_documento["302-1FE-2"]["precio_unitario"] == "500.00"
    # Sin referencia no hay con qué cruzar.
    assert por_documento["302-1FE-3"]["costo_unitario"] is None

    assert cuerpo["lineas"] == 3
    assert cuerpo["lineas_con_costo"] == 1
    assert cuerpo["total_cantidad"] == "13.000"
    assert cuerpo["total_kilos"] == "13.000"
    assert cuerpo["total_subtotal"] == "6500.00"
    assert cuerpo["total_neto"] == "6500.00"
    assert cuerpo["total_impuesto"] == "0.00"
    assert cuerpo["total_costo"] == "1000.00"
    assert cuerpo["total_margen"] == "200.00"
    assert cuerpo["items"] == ["1331 - LOMO FINO", "2003 - CANAL DE CERDO", "SERVICIO"]
    assert cuerpo["clientes"] == ["Almacenes Éxito", "Cotiche SAS"]

    por_item = cliente_http.get(
        "/api/v1/agro/monteria", params={**parametros, "item": "lomo fíno"}, headers=admin
    )
    assert [fila["nro_documento"] for fila in por_item.json()["filas"]] == ["302-1FE-1"]
    # Las listas son del rango completo, no del filtro.
    assert len(por_item.json()["items"]) == 3

    por_codigo = cliente_http.get(
        "/api/v1/agro/monteria", params={**parametros, "item": "2003"}, headers=admin
    )
    assert [fila["nro_documento"] for fila in por_codigo.json()["filas"]] == ["302-1FE-2"]

    por_nit = cliente_http.get(
        "/api/v1/agro/monteria", params={**parametros, "cliente": "800555"}, headers=admin
    )
    assert len(por_nit.json()["filas"]) == 2
    assert por_nit.json()["total_costo"] is None

    paginado = cliente_http.get(
        "/api/v1/agro/monteria", params={**parametros, "limit": 1, "offset": 1}, headers=admin
    )
    assert [fila["nro_documento"] for fila in paginado.json()["filas"]] == ["302-1FE-2"]
    assert paginado.json()["total_subtotal"] == "6500.00"


def test_listar_monteria_trata_los_items_por_unidad_sin_kilos_nominales(
    cliente_http, admin, sesion, monkeypatch
) -> None:
    butifarra = _dimension(sesion, TipoDimension.ITEM, "6158")
    butifarra.vendido_por_unidad = True
    _dimension(sesion, TipoDimension.ITEM, "2003")
    sesion.flush()

    filas_fuente = [
        # 6 paquetes de 225 g: SIESA pone 1,35 kg nominales que no se pesaron.
        LineaMonteria(
            fecha_documento=date(2026, 12, 1),
            nro_documento="302-1FE-13377",
            nit_cliente="1071351387",
            cliente="ARRIETA VERTEL JOSE LUIS",
            referencia="6158",
            descripcion_item="BUTIFARRA SABANERA SUPER 6 UND X 225 G.",
            cantidad=Decimal("6"),
            peso_kilo=Decimal("1.35"),
            valor_neto=Decimal("25830"),
            tipo_documento="FACTURA",
        ),
        _linea("302-1FE-13631", "2003", "CANAL DE CERDO", "CONTRERAS", "75", "705000"),
    ]
    monkeypatch.setattr(
        "app.application.services.agro_monteria_service.FuenteVentasMonteria",
        lambda: _FuentePrueba(filas_fuente),
    )

    respuesta = cliente_http.get(
        "/api/v1/agro/monteria",
        params={"fecha_inicio": "2026-12-01", "fecha_fin": "2026-12-01"},
        headers=admin,
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    por_documento = {fila["nro_documento"]: fila for fila in cuerpo["filas"]}

    assert por_documento["302-1FE-13377"]["unidad_medida"] == "UND"
    assert por_documento["302-1FE-13377"]["peso_kilo"] is None
    assert por_documento["302-1FE-13377"]["cantidad"] == "6"
    assert por_documento["302-1FE-13631"]["unidad_medida"] == "KG"
    assert por_documento["302-1FE-13631"]["peso_kilo"] == "75"
    assert cuerpo["total_cantidad"] == "81.000"
    assert cuerpo["total_kilos"] == "75.000"
    assert cuerpo["total_unidades"] == "6.000"


def test_listar_monteria_descuenta_el_iva_con_la_relacion_subtotal_neto_de_siesa(
    cliente_http, admin, sesion, monkeypatch
) -> None:
    """La butifarra real: 25 und, subtotal 102 500, neto 107 625 (IVA 5 %), costo 102 500."""
    dia = date(2026, 12, 1)
    periodo = obtener_o_crear_periodo(sesion, "2026-12")
    dimensiones = {
        tipo: _dimension(sesion, tipo, tipo.value.upper())
        for tipo in TipoDimension
        if tipo not in {TipoDimension.CENTRO_OPERACION, TipoDimension.ITEM}
    }
    monteria = _dimension(sesion, TipoDimension.CENTRO_OPERACION, "302")
    butifarra = _dimension(sesion, TipoDimension.ITEM, "6158")
    sesion.add(
        AgroVentaLinea(
            periodo_id=periodo.id,
            fecha=dia,
            centro_id=monteria.id,
            tipo_item_id=dimensiones[TipoDimension.TIPO_ITEM].id,
            especie_id=dimensiones[TipoDimension.ESPECIE].id,
            tipo_comercial_id=dimensiones[TipoDimension.TIPO_COMERCIAL].id,
            grupo_id=dimensiones[TipoDimension.GRUPO].id,
            vendedor_id=dimensiones[TipoDimension.VENDEDOR].id,
            cliente_id=dimensiones[TipoDimension.CLIENTE].id,
            item_id=butifarra.id,
            valor_bruto=Decimal("102500"),
            descuentos=Decimal("0"),
            valor_subtotal=Decimal("102500"),
            total_neto=Decimal("107625"),
            total_costo=Decimal("102500"),
            utilidad_bruta=Decimal("0"),
            kilos_total=Decimal("5.625"),
            cantidad_inv=Decimal("25"),
            lineas_facturadas=5,
        )
    )
    sesion.flush()

    filas_fuente = [
        _linea("302-1FE-13377", "6158", "BUTIFARRA SABANERA", "ARRIETA", "6", "25830", dia=dia),
        # El día 2 no está ingerido: se usa la tarifa del ítem en el rango.
        _linea(
            "302-1FE-13400",
            "6158",
            "BUTIFARRA SABANERA",
            "ARRIETA",
            "4",
            "17220",
            dia=date(2026, 12, 2),
        ),
        # Sin referencia en la venta ingerida: se asume sin IVA.
        _linea("302-1FE-13401", "2003", "CANAL DE CERDO", "CONTRERAS", "10", "94000", dia=dia),
    ]
    monkeypatch.setattr(
        "app.application.services.agro_monteria_service.FuenteVentasMonteria",
        lambda: _FuentePrueba(filas_fuente),
    )

    respuesta = cliente_http.get(
        "/api/v1/agro/monteria",
        params={"fecha_inicio": "2026-12-01", "fecha_fin": "2026-12-02"},
        headers=admin,
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    por_documento = {fila["nro_documento"]: fila for fila in cuerpo["filas"]}

    con_iva = por_documento["302-1FE-13377"]
    assert con_iva["valor_neto"] == "25830"
    assert con_iva["valor_subtotal"] == "24600.00"
    assert con_iva["impuesto"] == "1230.00"
    assert con_iva["precio_unitario"] == "4100.00"
    # Costo SIESA 4 100/und sobre la venta sin IVA: utilidad cero, no 4,8 %.
    assert con_iva["costo_unitario"] == "4100.00"
    assert con_iva["margen"] == "0.00"
    assert con_iva["costo_porcentaje"] == "1.0000"

    sin_dia = por_documento["302-1FE-13400"]
    assert sin_dia["valor_subtotal"] == "16400.00"
    assert sin_dia["costo_unitario"] is None

    sin_referencia = por_documento["302-1FE-13401"]
    assert sin_referencia["valor_subtotal"] == "94000.00"
    assert sin_referencia["impuesto"] == "0.00"

    assert cuerpo["total_neto"] == "137050.00"
    assert cuerpo["total_subtotal"] == "135000.00"
    assert cuerpo["total_impuesto"] == "2050.00"
    assert cuerpo["total_costo"] == "24600.00"
    assert cuerpo["total_margen"] == "0.00"


def test_listar_monteria_cae_a_datos_locales_si_siesa_falla(sesion) -> None:
    corrida = AgroMonteriaCorrida(desde=date(2026, 9, 1), hasta=date(2026, 9, 1))
    sesion.add(corrida)
    sesion.flush()
    sesion.add(
        AgroMonteriaVenta(
            corrida_id=corrida.id,
            fecha_documento=date(2026, 9, 1),
            nro_documento="302-1FE-LOCAL",
            nit_cliente="C-1",
            cliente="Cliente local",
            referencia="2003",
            descripcion_item="CANAL DE CERDO",
            cantidad=Decimal("3"),
            peso_kilo=None,
            valor_neto=Decimal("450.25"),
            tipo_documento="FACTURA",
        )
    )
    sesion.flush()

    class FuenteQueFalla:
        def obtener_ventas(self, desde: date, hasta: date):
            raise ErrorFuenteMonteria("SIESA facturas cia 3 respondió HTTP 500.")

        def cerrar(self) -> None:
            pass

    resultado = AgroMonteriaService(sesion).listar(
        date(2026, 9, 1), date(2026, 9, 1), 100, 0, fuente=FuenteQueFalla()
    )

    assert [fila.nro_documento for fila in resultado.filas] == ["302-1FE-LOCAL"]
    assert resultado.filas[0].item == "2003 - CANAL DE CERDO"
    assert resultado.total_cantidad == Decimal("3.000")
    assert resultado.total_kilos == Decimal("0.000")
    assert resultado.total_subtotal == Decimal("450.25")
    assert resultado.total_neto == Decimal("450.25")
    assert resultado.respaldo_local is True

    with pytest.raises(ErrorFuenteMonteria):
        AgroMonteriaService(sesion).listar(
            date(2026, 10, 1), date(2026, 10, 1), 100, 0, fuente=FuenteQueFalla()
        )


def test_ingesta_monteria_reemplaza_el_rango_y_cierra_la_fuente(sesion, monkeypatch) -> None:
    filas = [
        _linea("302-1FE-1", "2003", "CANAL DE CERDO", "Cliente", "1", "100"),
        _linea("302-1FE-2", "2003", "CANAL DE CERDO", "Cliente", "2", "200"),
    ]

    class FuenteEspiada(_FuentePrueba):
        cerrada = False

        def cerrar(self) -> None:
            self.cerrada = True

    fuente = FuenteEspiada(filas)
    monkeypatch.setattr(
        "app.application.services.agro_monteria_service.FuenteVentasMonteria", lambda: fuente
    )

    primera = AgroMonteriaService(sesion).ingerir(date(2026, 9, 1), date(2026, 9, 1))
    fuente.filas = filas[:1]
    segunda = AgroMonteriaService(sesion).ingerir(date(2026, 9, 1), date(2026, 9, 1))

    assert primera.filas_insertadas == 2
    assert segunda.filas_insertadas == 1
    assert fuente.cerrada is True
    guardadas = sesion.query(AgroMonteriaVenta).all()
    assert [fila.nro_documento for fila in guardadas] == ["302-1FE-1"]
    assert guardadas[0].corrida_id == segunda.corrida_id


def test_ventas_monteria_exige_su_propio_permiso(cliente_http, sesion, monkeypatch) -> None:
    from app.domain.enums import Rol
    from tests.conftest import _crear_usuario, autenticar

    monkeypatch.setattr(
        "app.application.services.agro_monteria_service.FuenteVentasMonteria",
        lambda: _FuentePrueba([]),
    )
    usuario = _crear_usuario(sesion, "consulta_monteria", Rol.CONSULTA)
    sesion.add(UsuarioPermiso(usuario_id=usuario.id, codigo="PERMISO_AGRO_CONSULTAR_TAT"))
    sesion.commit()
    cabeceras = autenticar(cliente_http, "consulta_monteria")
    ruta = "/api/v1/agro/monteria?fecha_inicio=2026-09-01&fecha_fin=2026-09-01"

    assert cliente_http.get(ruta, headers=cabeceras).status_code == 403

    sesion.add(
        UsuarioPermiso(usuario_id=usuario.id, codigo="PERMISO_AGRO_CONSULTAR_VENTAS_MONTERIA")
    )
    sesion.commit()
    respuesta = cliente_http.get(ruta, headers=cabeceras)
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["filas"] == []
