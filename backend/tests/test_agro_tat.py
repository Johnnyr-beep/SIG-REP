from datetime import date, time
from decimal import Decimal

import httpx
import pytest
from pydantic import SecretStr

from app.application.services.agro_tat_service import AgroTatService
from app.application.services.periodos import obtener_o_crear_periodo
from app.infrastructure.fuentes.agro_tat import (
    COLUMNAS_TAT,
    ConfiguracionTat,
    ErrorFuenteTat,
    FuenteVentasTat,
    LineaTat,
    limpiar_cache_tat,
)
from app.infrastructure.models.agro_dimensiones import AgroDimension
from app.infrastructure.models.agro_tat import AgroTatCorrida, AgroTatVenta
from app.infrastructure.models.agro_venta import AgroVentaLinea
from app.infrastructure.models.agro_vocabulario import TipoDimension


@pytest.fixture(autouse=True)
def _sin_cache_tat():
    limpiar_cache_tat()
    yield
    limpiar_cache_tat()


def test_fuente_tat_envia_contrato_real_y_parsea_csv() -> None:
    llamadas: list[httpx.Request] = []
    csv_real = "\ufeff" + ",".join(COLUMNAS_TAT) + "\n"
    csv_real += "2026-09-01,F-10,Minorista,C-7,Cliente 7,S-1,Sucursal Norte,Calle 1,4,1250.50\n"

    def responder(request: httpx.Request) -> httpx.Response:
        llamadas.append(request)
        return httpx.Response(200, text=csv_real)

    cliente = httpx.Client(transport=httpx.MockTransport(responder), base_url="https://test.local")
    fuente = FuenteVentasTat(
        ConfiguracionTat("https://test.local", SecretStr("1-secreto")), cliente=cliente
    )

    filas = list(fuente.obtener_ventas(date(2026, 9, 1), date(2026, 9, 1)))

    assert len(filas) == 1
    assert filas[0].codigo_sucursal == "S-1"
    assert filas[0].cantidad_inv == Decimal("4")
    assert filas[0].valor_subtotal == Decimal("1250.50")
    assert llamadas[0].url.path == "/ventas/facturas-agropecuaria-tat"
    assert llamadas[0].url.params["fecha_inicio"] == "2026-09-01"
    assert llamadas[0].url.params["fecha_fin"] == "2026-09-01"
    assert llamadas[0].url.params["cia"] == "3"
    assert llamadas[0].url.params["limit"] == "5000"
    assert llamadas[0].url.params["format"] == "csv"
    assert llamadas[0].headers["Authorization"] == "secreto"


def test_fuente_tat_parsea_hora_en_columna_opcional() -> None:
    llamadas: list[httpx.Request] = []
    encabezado = (*COLUMNAS_TAT, "hora_documento")
    fila = "2026-09-01,F-10,Minorista,C-7,Cliente 7,S-1,Sucursal Norte,Calle 1,4,1250.50,08:14:35"

    def responder(request: httpx.Request) -> httpx.Response:
        llamadas.append(request)
        return httpx.Response(200, text=f"{','.join(encabezado)}\n{fila}\n")

    cliente = httpx.Client(transport=httpx.MockTransport(responder), base_url="https://test.local")
    fuente = FuenteVentasTat(
        ConfiguracionTat("https://test.local", SecretStr("secreto")), cliente=cliente
    )

    filas = list(fuente.obtener_ventas(date(2026, 9, 1), date(2026, 9, 1)))

    assert filas[0].hora_documento.isoformat() == "08:14:35"


def test_fuente_tat_extrae_hora_embebida_en_fecha_documento() -> None:
    encabezado = ",".join(COLUMNAS_TAT)
    fila = "2026-09-01T16:42:05,F-10,Minorista,C-7,Cliente 7,S-1,Sucursal Norte,Calle 1,4,1250.50"
    cliente = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, text=f"{encabezado}\n{fila}\n")
        ),
        base_url="https://test.local",
    )
    fuente = FuenteVentasTat(
        ConfiguracionTat("https://test.local", SecretStr("secreto")), cliente=cliente
    )

    filas = list(fuente.obtener_ventas(date(2026, 9, 1), date(2026, 9, 1)))

    assert filas[0].fecha_documento == date(2026, 9, 1)
    assert filas[0].hora_documento.isoformat() == "16:42:05"


def test_fuente_tat_csv_completo_se_descarga_en_una_solicitud() -> None:
    llamadas: list[httpx.Request] = []
    encabezado = ",".join(COLUMNAS_TAT)
    fila = "2026-09-01,F-10,Minorista,C-7,Cliente 7,S-1,Sucursal Norte,Calle 1,4,1250.50"
    csv_completo = "\n".join([encabezado, *([fila] * 5001)]) + "\n"

    def responder(request: httpx.Request) -> httpx.Response:
        llamadas.append(request)
        return httpx.Response(200, text=csv_completo)

    cliente = httpx.Client(transport=httpx.MockTransport(responder), base_url="https://test.local")
    fuente = FuenteVentasTat(
        ConfiguracionTat("https://test.local", SecretStr("secreto")), cliente=cliente
    )

    filas = list(fuente.obtener_ventas(date(2026, 9, 1), date(2026, 9, 1)))

    assert len(filas) == 5001
    assert len(llamadas) == 1
    assert llamadas[0].url.params["format"] == "csv"


def test_fuente_tat_pide_el_rango_completo_en_una_solicitud_y_lo_cachea() -> None:
    llamadas: list[httpx.Request] = []
    encabezado = ",".join(COLUMNAS_TAT)

    def responder(request: httpx.Request) -> httpx.Response:
        llamadas.append(request)
        filas = [
            f"2026-09-0{dia},F-1{dia},1331 - LOMO FINO,C-7,Cliente 7,S-1,Sucursal,Calle 1,4,1250.50"
            for dia in (1, 2, 3)
        ]
        return httpx.Response(200, text="\n".join([encabezado, *filas]) + "\n")

    cliente = httpx.Client(transport=httpx.MockTransport(responder), base_url="https://test.local")
    fuente = FuenteVentasTat(
        ConfiguracionTat("https://test.local", SecretStr("secreto")), cliente=cliente
    )

    filas = fuente.obtener_ventas(date(2026, 9, 1), date(2026, 9, 3))
    repetidas = fuente.obtener_ventas(date(2026, 9, 1), date(2026, 9, 3))
    otro_rango = fuente.obtener_ventas(date(2026, 9, 1), date(2026, 9, 2))

    assert len(filas) == 3
    assert repetidas is filas
    assert len(otro_rango) == 3
    assert [
        (llamada.url.params["fecha_inicio"], llamada.url.params["fecha_fin"])
        for llamada in llamadas
    ] == [("2026-09-01", "2026-09-03"), ("2026-09-01", "2026-09-02")]


def test_listar_tat_lee_fuente_directa_y_filtra_tipo_comercial(
    cliente_http, admin, monkeypatch
) -> None:
    desde = date(2026, 9, 1)
    filas_fuente = [
        LineaTat(
            fecha_documento=desde,
            nro_documento=f"F-{indice:03}",
            tipo_comercial="TAT",
            hora_documento=time(8, 14),
            cliente_factura=None,
            razon_social_cliente="Cliente TAT",
            codigo_sucursal=None,
            descripcion_sucursal="Sucursal",
            direccion_sucursal=None,
            cantidad_inv=Decimal("1"),
            valor_subtotal=Decimal("10.00"),
        )
        for indice in range(101)
    ] + [
        LineaTat(
            fecha_documento=desde,
            nro_documento="F-MINORISTA",
            tipo_comercial="Minorista",
            cliente_factura=None,
            razon_social_cliente="Cliente minorista",
            codigo_sucursal=None,
            descripcion_sucursal="Sucursal",
            direccion_sucursal=None,
            cantidad_inv=Decimal("2"),
            valor_subtotal=Decimal("25.00"),
        )
    ]

    class FuentePrueba:
        def obtener_ventas(self, inicio: date, fin: date) -> list[LineaTat]:
            assert (inicio, fin) == (desde, date(2026, 9, 30))
            return filas_fuente

        def cerrar(self) -> None:
            pass

    monkeypatch.setattr("app.application.services.agro_tat_service.FuenteVentasTat", FuentePrueba)

    parametros = {"fecha_inicio": "2026-09-01", "fecha_fin": "2026-09-30"}
    todas = cliente_http.get("/api/v1/agro/tat", params=parametros, headers=admin)
    assert todas.status_code == 200, todas.text
    assert len(todas.json()["filas"]) == 102
    assert todas.json()["filas"][0]["hora_documento"] == "08:14:00"
    assert todas.json()["tipos_comerciales"] == ["Minorista", "TAT"]

    filtradas = cliente_http.get(
        "/api/v1/agro/tat",
        params={**parametros, "tipo_comercial": "TAT"},
        headers=admin,
    )
    assert filtradas.status_code == 200, filtradas.text
    assert len(filtradas.json()["filas"]) == 101
    assert {fila["tipo_comercial"] for fila in filtradas.json()["filas"]} == {"TAT"}
    assert filtradas.json()["total_cantidad"] == "101.000"
    assert filtradas.json()["total_subtotal"] == "1010.00"


def test_listar_tat_filtra_por_item_sin_mayusculas_ni_tildes(
    cliente_http, admin, monkeypatch
) -> None:
    desde = date(2026, 9, 1)

    def linea(documento: str, item: str, cantidad: str) -> LineaTat:
        return LineaTat(
            fecha_documento=desde,
            nro_documento=documento,
            tipo_comercial=item,
            cliente_factura=None,
            razon_social_cliente="Cliente",
            codigo_sucursal=None,
            descripcion_sucursal="Sucursal",
            direccion_sucursal=None,
            cantidad_inv=Decimal(cantidad),
            valor_subtotal=Decimal("10.00"),
        )

    filas_fuente = [
        linea("F-1", "1331 - LOMO FINO* SI - 71391", "2"),
        linea("F-2", "1609 - MOLIDA ESPECIAL AL VACIO 1Kls", "3"),
        linea("F-3", "2003 - CANAL DE CERDO", "5"),
    ]

    class FuentePrueba:
        def obtener_ventas(self, inicio: date, fin: date) -> list[LineaTat]:
            return filas_fuente

        def cerrar(self) -> None:
            pass

    monkeypatch.setattr("app.application.services.agro_tat_service.FuenteVentasTat", FuentePrueba)
    parametros = {"fecha_inicio": "2026-09-01", "fecha_fin": "2026-09-30"}

    por_descripcion = cliente_http.get(
        "/api/v1/agro/tat", params={**parametros, "item": "lomo fíno"}, headers=admin
    )
    assert por_descripcion.status_code == 200, por_descripcion.text
    assert [fila["nro_documento"] for fila in por_descripcion.json()["filas"]] == ["F-1"]
    assert por_descripcion.json()["total_cantidad"] == "2.000"
    # La lista de ítems es la del rango completo, no la del filtro aplicado.
    assert len(por_descripcion.json()["items"]) == 3

    por_codigo = cliente_http.get(
        "/api/v1/agro/tat", params={**parametros, "item": "2003"}, headers=admin
    )
    assert [fila["nro_documento"] for fila in por_codigo.json()["filas"]] == ["F-3"]

    sin_coincidencia = cliente_http.get(
        "/api/v1/agro/tat", params={**parametros, "item": "pollo"}, headers=admin
    )
    assert sin_coincidencia.json()["filas"] == []
    assert sin_coincidencia.json()["total_subtotal"] == "0.00"


def _dimension(sesion, tipo: TipoDimension, clave: str) -> AgroDimension:
    miembro = AgroDimension(tipo=tipo.value, clave=clave, nombre=clave)
    sesion.add(miembro)
    sesion.flush()
    return miembro


def test_listar_tat_valora_a_costo_siesa_del_dia_centro_e_item_y_filtra_cliente(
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

    # Planta vendió 10 kg de lomo a 400/kg de costo; Montería, 5 kg a 500/kg.
    venta(planta, lomo, "4", "1600")
    venta(planta, lomo, "6", "2400")
    venta(monteria, lomo, "5", "2500")
    venta(planta, canal, "20", None)
    sesion.flush()

    def linea(documento: str, co: str | None, item: str, cliente: str, cantidad: str, sub: str):
        return LineaTat(
            fecha_documento=dia,
            nro_documento=documento,
            tipo_comercial=item,
            cliente_factura="900123",
            razon_social_cliente=cliente,
            codigo_sucursal=None,
            descripcion_sucursal="Sucursal Norte",
            direccion_sucursal=None,
            cantidad_inv=Decimal(cantidad),
            valor_subtotal=Decimal(sub),
            co_id=co,
        )

    filas_fuente = [
        linea("1FE-1", "301", "1331 - LOMO FINO", "Almacenes Éxito", "2", "1200"),
        linea("1FE-2", "302", "1331 - LOMO FINO", "Cotiche SAS", "1", "600"),
        linea("1FE-3", None, "1331 - LOMO FINO", "Cotiche SAS", "3", "1800"),
        linea("1FE-4", "301", "2003 - CANAL DE CERDO", "Cotiche SAS", "10", "5000"),
    ]

    class FuentePrueba:
        def obtener_ventas(self, inicio: date, fin: date) -> list[LineaTat]:
            return filas_fuente

        def cerrar(self) -> None:
            pass

    monkeypatch.setattr("app.application.services.agro_tat_service.FuenteVentasTat", FuentePrueba)
    parametros = {"fecha_inicio": "2026-09-01", "fecha_fin": "2026-09-01"}

    respuesta = cliente_http.get("/api/v1/agro/tat", params=parametros, headers=admin)
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    por_documento = {fila["nro_documento"]: fila for fila in cuerpo["filas"]}

    # Planta: 400/kg × 2 kg; precio 600/kg; margen 400 = 33,33 %.
    assert por_documento["1FE-1"]["costo_unitario"] == "400.00"
    assert por_documento["1FE-1"]["costo_total"] == "800.00"
    assert por_documento["1FE-1"]["precio_unitario"] == "600.00"
    assert por_documento["1FE-1"]["margen"] == "400.00"
    assert por_documento["1FE-1"]["costo_porcentaje"] == "0.6667"
    assert por_documento["1FE-1"]["margen_porcentaje"] == "0.3333"
    # Montería tiene su propio costo.
    assert por_documento["1FE-2"]["costo_unitario"] == "500.00"
    # Sin centro: promedio de los dos centros (6500 / 15).
    assert por_documento["1FE-3"]["costo_unitario"] == "433.33"
    # SIESA no entregó costo para la canal: nada se inventa.
    assert por_documento["1FE-4"]["costo_total"] is None
    assert por_documento["1FE-4"]["margen_porcentaje"] is None
    assert por_documento["1FE-4"]["precio_unitario"] == "500.00"

    assert cuerpo["lineas"] == 4
    assert cuerpo["lineas_con_costo"] == 3
    assert cuerpo["total_subtotal"] == "8600.00"
    # Totales de costo solo sobre las líneas con costo: 800 + 500 + 1300 = 2600 de 3600.
    assert cuerpo["total_costo"] == "2600.00"
    assert cuerpo["total_margen"] == "1000.00"
    assert cuerpo["margen_porcentaje"] == "0.2778"
    assert cuerpo["clientes"] == ["Almacenes Éxito", "Cotiche SAS"]

    por_cliente = cliente_http.get(
        "/api/v1/agro/tat", params={**parametros, "cliente": "exito"}, headers=admin
    )
    assert [fila["nro_documento"] for fila in por_cliente.json()["filas"]] == ["1FE-1"]
    assert por_cliente.json()["clientes"] == ["Almacenes Éxito", "Cotiche SAS"]

    por_nit = cliente_http.get(
        "/api/v1/agro/tat", params={**parametros, "cliente": "900123"}, headers=admin
    )
    assert len(por_nit.json()["filas"]) == 4

    combinado = cliente_http.get(
        "/api/v1/agro/tat",
        params={**parametros, "cliente": "cotiche", "item": "canal"},
        headers=admin,
    )
    assert [fila["nro_documento"] for fila in combinado.json()["filas"]] == ["1FE-4"]
    assert combinado.json()["total_costo"] is None


def test_listar_tat_cae_a_datos_locales_si_siesa_falla(sesion) -> None:
    corrida = AgroTatCorrida(desde=date(2026, 9, 1), hasta=date(2026, 9, 1))
    sesion.add(corrida)
    sesion.flush()
    sesion.add(
        AgroTatVenta(
            corrida_id=corrida.id,
            fecha_documento=date(2026, 9, 1),
            hora_documento=time(8, 30),
            nro_documento="F-LOCAL",
            tipo_comercial="TAT",
            cliente_factura="C-1",
            razon_social_cliente="Cliente local",
            codigo_sucursal="S-1",
            descripcion_sucursal="Sucursal local",
            direccion_sucursal="Calle 1",
            cantidad_inv=Decimal("3"),
            valor_subtotal=Decimal("450.25"),
        )
    )
    sesion.flush()

    class FuenteQueFalla:
        def obtener_ventas(self, desde: date, hasta: date):
            raise ErrorFuenteTat("SIESA TAT respondió HTTP 500.")

        def cerrar(self) -> None:
            pass

    resultado = AgroTatService(sesion).listar(
        date(2026, 9, 1),
        date(2026, 9, 1),
        None,
        100,
        0,
        fuente=FuenteQueFalla(),
    )

    assert len(resultado.filas) == 1
    assert resultado.filas[0].nro_documento == "F-LOCAL"
    assert resultado.total_cantidad == Decimal("3.000")
    assert resultado.total_subtotal == Decimal("450.25")
    assert resultado.respaldo_local is True


def test_listar_tat_propaga_error_si_no_hay_respaldo_local(sesion) -> None:
    class FuenteQueFalla:
        def obtener_ventas(self, desde: date, hasta: date):
            raise ErrorFuenteTat("SIESA TAT respondió HTTP 500.")

        def cerrar(self) -> None:
            pass

    with pytest.raises(ErrorFuenteTat):
        AgroTatService(sesion).listar(
            date(2026, 9, 1),
            date(2026, 9, 1),
            None,
            100,
            0,
            fuente=FuenteQueFalla(),
        )


def test_ingesta_tat_cierra_fuente_si_siesa_falla(sesion, monkeypatch) -> None:
    class FuenteQueFalla:
        cerrada = False

        def obtener_ventas(self, desde: date, hasta: date):
            raise ErrorFuenteTat("SIESA TAT respondió HTTP 500.")

        def cerrar(self) -> None:
            self.cerrada = True

    fuente = FuenteQueFalla()
    monkeypatch.setattr(
        "app.application.services.agro_tat_service.FuenteVentasTat",
        lambda: fuente,
    )

    with pytest.raises(ErrorFuenteTat):
        AgroTatService(sesion).ingerir(date(2026, 9, 1), date(2026, 9, 1))

    assert fuente.cerrada is True
