"""La inteligencia gerencial: reglas explícitas sobre datos pequeños y conocidos.

Cada prueba siembra lo justo para disparar **una** regla y comprueba que la
respuesta la publica con la cifra que la dispara. No se prueba «que salga
algo»: se prueba que el producto vendido bajo costo es ese, que el cliente en
riesgo es ese y que el cierre estimado sale de la cuenta que dice el método.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.application.services.agro_calendario_service import AgroCalendarioService
from app.application.services.agro_presupuesto_service import AgroPresupuestoService
from app.application.services.agro_reportes_service import FiltrosAgro
from app.application.services.inteligencia_gerencial_service import (
    InteligenciaGerencialService,
)
from app.application.services.periodos import obtener_o_crear_periodo
from app.domain.enums import Medida
from app.infrastructure.models.agro_costos import AgroUltimoCostoEntrada
from app.infrastructure.models.agro_dimensiones import AgroDimension
from app.infrastructure.models.agro_venta import AgroVentaLinea
from app.infrastructure.models.agro_vocabulario import DimensionPresupuesto, TipoDimension
from app.schemas.inteligencia_gerencial import EstadoGeneral, TipoAlertaGerencial
from tests.conftest import PERIODO

ANIO, MES = (int(parte) for parte in PERIODO.split("-"))
CORTE = date(ANIO, MES, 15)
PLANTA = "301"


class Semilla:
    """Catálogo mínimo y una fábrica de líneas de venta."""

    def __init__(self, sesion: Session) -> None:
        self.sesion = sesion
        self.miembros: dict[tuple[TipoDimension, str], AgroDimension] = {}
        self.centro = self.miembro(TipoDimension.CENTRO_OPERACION, PLANTA, "PLANTA")
        # Como en producción: la clave es el `TipoItem_Id` de SIESA, no el nombre.
        self.bienes = self.miembro(TipoDimension.TIPO_ITEM, "0001", "BIENES")
        self.servicios = self.miembro(TipoDimension.TIPO_ITEM, "0002", "SERVICIOS")
        for tipo in (
            TipoDimension.ESPECIE,
            TipoDimension.TIPO_COMERCIAL,
            TipoDimension.GRUPO,
            TipoDimension.VENDEDOR,
        ):
            self.miembro(tipo, "SIN_DATO", "SIN DATO")

    def miembro(self, tipo: TipoDimension, clave: str, nombre: str) -> AgroDimension:
        llave = (tipo, clave)
        if llave not in self.miembros:
            fila = AgroDimension(tipo=tipo.value, clave=clave, nombre=nombre)
            self.sesion.add(fila)
            self.sesion.flush()
            self.miembros[llave] = fila
        return self.miembros[llave]

    def venta(
        self,
        fecha: date,
        *,
        item: str,
        valor: str,
        kilos: str = "10",
        costo: str | None = "0",
        cliente: str = "C1",
        servicio: bool = False,
    ) -> None:
        periodo = obtener_o_crear_periodo(self.sesion, f"{fecha.year:04d}-{fecha.month:02d}")
        self.sesion.add(
            AgroVentaLinea(
                periodo_id=periodo.id,
                fecha=fecha,
                centro_id=self.centro.id,
                tipo_item_id=(self.servicios if servicio else self.bienes).id,
                especie_id=self.miembros[(TipoDimension.ESPECIE, "SIN_DATO")].id,
                tipo_comercial_id=self.miembros[(TipoDimension.TIPO_COMERCIAL, "SIN_DATO")].id,
                grupo_id=self.miembros[(TipoDimension.GRUPO, "SIN_DATO")].id,
                vendedor_id=self.miembros[(TipoDimension.VENDEDOR, "SIN_DATO")].id,
                cliente_id=self.miembro(TipoDimension.CLIENTE, cliente, f"CLIENTE {cliente}").id,
                item_id=self.miembro(TipoDimension.ITEM, item, f"ITEM {item}").id,
                valor_bruto=Decimal(valor),
                descuentos=Decimal("0"),
                valor_subtotal=Decimal(valor),
                total_neto=Decimal(valor),
                total_costo=Decimal(costo) if costo is not None else None,
                kilos_total=Decimal(kilos),
                cantidad_inv=Decimal(kilos),
                lineas_facturadas=1,
                es_impuesto=False,
            )
        )


def _filtros(**extra: object) -> FiltrosAgro:
    return FiltrosAgro(periodo=PERIODO, hasta=CORTE, medida=Medida.VALOR, **extra)  # type: ignore[arg-type]


def _mes(desplazamiento: int) -> tuple[int, int]:
    indice = ANIO * 12 + (MES - 1) + desplazamiento
    return indice // 12, indice % 12 + 1


@pytest.fixture
def semilla(sesion: Session) -> Semilla:
    obtener_o_crear_periodo(sesion, PERIODO)
    return Semilla(sesion)


def test_sin_venta_el_estado_es_sin_datos_y_no_rompe(semilla: Semilla) -> None:
    respuesta = InteligenciaGerencialService(semilla.sesion).analizar(_filtros())

    assert respuesta.diagnostico.estado is EstadoGeneral.SIN_DATOS
    assert respuesta.incumplimientos.filas == []
    assert respuesta.alertas.totales == {
        "precio_costo": 0,
        "margen_negativo": 0,
        "clientes_en_riesgo": 0,
        "baja_frecuencia": 0,
    }
    assert len(respuesta.pronostico.mensual.meses) == 12 + 3
    assert respuesta.decisiones[0].titulo == "Sin acciones urgentes"


def test_precio_bajo_el_ultimo_costo_y_margen_negativo_se_senalan(semilla: Semilla) -> None:
    # LOMO: 10 kg a $5.000/kg con último costo $6.000/kg → bajo costo, impacto $10.000.
    semilla.venta(CORTE, item="LOMO", valor="50000", kilos="10", costo="40000")
    # CANAL: margen de facturación negativo (costo 120 % de la venta).
    semilla.venta(CORTE, item="CANAL", valor="100000", kilos="20", costo="120000")
    # BUENO: lleva la venta para que la venta mínima no excluya a los otros.
    semilla.venta(CORTE, item="BUENO", valor="800000", kilos="100", costo="500000")
    semilla.sesion.flush()
    semilla.sesion.add(
        AgroUltimoCostoEntrada(
            item_id=semilla.miembros[(TipoDimension.ITEM, "LOMO")].id,
            centro_id=semilla.centro.id,
            fecha=CORTE - timedelta(days=3),
            bodega="30103",
            tipo_docto="EIN",
            nro_docto=1,
            cantidad=Decimal("100"),
            costo_total=Decimal("600000"),
            costo_unitario=Decimal("6000"),
        )
    )
    semilla.sesion.flush()

    respuesta = InteligenciaGerencialService(semilla.sesion).analizar(_filtros())

    bajo_costo = respuesta.alertas.precio_costo
    assert [a.clave for a in bajo_costo] == ["LOMO"]
    assert bajo_costo[0].tipo is TipoAlertaGerencial.PRECIO_BAJO_COSTO
    assert bajo_costo[0].valor == Decimal("5000.00")
    assert bajo_costo[0].referencia == Decimal("6000.00")
    assert bajo_costo[0].impacto == Decimal("10000.00")

    negativos = respuesta.alertas.margen_negativo
    assert [a.clave for a in negativos] == ["CANAL"]
    assert negativos[0].impacto == Decimal("20000.00")
    assert respuesta.diagnostico.estado is not EstadoGeneral.SIN_DATOS

    ambitos = {d.ambito for d in respuesta.decisiones}
    assert {"precios", "rentabilidad"} <= ambitos
    peores = next(r for r in respuesta.rentabilidad if r.eje == "producto").peores
    assert peores[0].clave == "CANAL"


def test_cliente_que_supera_el_doble_de_su_intervalo_entra_en_riesgo(semilla: Semilla) -> None:
    a1, m1 = _mes(-1)
    a2, m2 = _mes(-2)
    # SEMANAL compraba cada 7 días y lleva 20 sin comprar: en riesgo.
    ultima = CORTE - timedelta(days=20)
    for k in range(6):
        semilla.venta(ultima - timedelta(days=7 * k), item="X", valor="100000", cliente="SEMANAL")
    # MENSUAL compra una vez al mes y lleva 20 días: dentro de lo normal.
    for a, m in ((a2, m2), (a1, m1)):
        semilla.venta(date(a, m, 10), item="X", valor="100000", cliente="MENSUAL")
    semilla.venta(CORTE - timedelta(days=20), item="X", valor="100000", cliente="MENSUAL")
    semilla.venta(CORTE, item="X", valor="100000", cliente="ACTIVO")
    semilla.sesion.flush()

    respuesta = InteligenciaGerencialService(semilla.sesion).analizar(_filtros())

    riesgo = respuesta.alertas.clientes_en_riesgo
    assert [a.clave for a in riesgo] == ["SEMANAL"]
    assert riesgo[0].valor == Decimal("20")
    assert riesgo[0].referencia == Decimal("7")
    assert riesgo[0].fecha == ultima


def test_servicio_que_deja_de_facturarse_sale_con_su_frecuencia_habitual(
    semilla: Semilla,
) -> None:
    # Tres meses de base con venta de bienes todos los días laborables y el
    # servicio FLETE facturado la mitad de esos días; este mes, ninguno.
    a0, m0 = _mes(-3)
    dia = date(a0, m0, 1)
    fin_base = date(ANIO, MES, 1) - timedelta(days=1)
    contador = 0
    while dia <= fin_base:
        if dia.weekday() < 6:
            semilla.venta(dia, item="RES", valor="100000")
            if contador % 2 == 0:
                semilla.venta(dia, item="FLETE", valor="10000", servicio=True)
            contador += 1
        dia += timedelta(days=1)
    dia = date(ANIO, MES, 1)
    while dia <= CORTE:
        if dia.weekday() < 6:
            semilla.venta(dia, item="RES", valor="100000")
        dia += timedelta(days=1)
    semilla.sesion.flush()

    respuesta = InteligenciaGerencialService(semilla.sesion).analizar(_filtros())

    servicios = respuesta.alertas.baja_frecuencia
    assert [a.clave for a in servicios] == ["FLETE"]
    assert servicios[0].valor == Decimal("0")
    assert servicios[0].severidad.value == "alta"
    # La frecuencia habitual es la fracción de los días de venta de la base en
    # que se facturó FLETE; lo esperado a la fecha es esa fracción por los días
    # de venta que lleva el mes.
    dias_base = 0
    dia = date(a0, m0, 1)
    while dia <= fin_base:
        dias_base += dia.weekday() < 6
        dia += timedelta(days=1)
    dias_flete = (dias_base + 1) // 2
    dias_mes = sum(1 for d in range(1, CORTE.day + 1) if date(ANIO, MES, d).weekday() < 6)
    esperados = Decimal(dias_flete) / Decimal(dias_base) * Decimal(dias_mes)
    assert servicios[0].referencia == esperados.quantize(Decimal("0.1"))
    assert any(d.ambito == "frecuencia" for d in respuesta.decisiones)


def test_el_pronostico_diario_usa_el_perfil_semanal_corregido_por_el_nivel(
    semilla: Semilla,
) -> None:
    # Base: tres meses en que cada día de la semana vende lo mismo ($100.000),
    # salvo el domingo, que no vende. Este mes vende el doble cada día.
    a0, m0 = _mes(-3)
    dia = date(a0, m0, 1)
    fin_base = date(ANIO, MES, 1) - timedelta(days=1)
    while dia <= fin_base:
        if dia.weekday() < 6:
            semilla.venta(dia, item="RES", valor="100000")
        dia += timedelta(days=1)
    dia = date(ANIO, MES, 1)
    while dia <= CORTE:
        if dia.weekday() < 6:
            semilla.venta(dia, item="RES", valor="200000")
        dia += timedelta(days=1)
    semilla.sesion.flush()

    respuesta = InteligenciaGerencialService(semilla.sesion).analizar(_filtros())
    diario = respuesta.pronostico.diario

    assert diario.base == [f"{a:04d}-{m:02d}" for a, m in (_mes(-3), _mes(-2), _mes(-1))]
    # El nivel de este mes es el doble del perfil, pero el factor se acota a 1,5.
    assert diario.factor_nivel == Decimal("1.5000")
    restantes = [p for p in diario.dias if p.fecha > CORTE]
    assert all(p.real is None for p in restantes)
    laborables = [p for p in restantes if p.fecha.weekday() < 6]
    domingos = [p for p in restantes if p.fecha.weekday() == 6]
    assert all(p.estimado == Decimal("150000.00") for p in laborables)
    assert all(p.estimado == Decimal("0.00") for p in domingos)
    esperado = diario.venta_a_la_fecha + Decimal("150000") * len(laborables)
    assert diario.cierre_estimado == esperado
    assert diario.dias[-1].acumulado == diario.cierre_estimado

    mensual = respuesta.pronostico.mensual
    actual = next(p for p in mensual.meses if p.periodo == PERIODO)
    assert actual.estimado == diario.cierre_estimado
    futuros = [p for p in mensual.meses if p.periodo > PERIODO]
    assert len(futuros) == 3
    # Sin año anterior cargado, los meses futuros van por promedio móvil.
    assert all(p.metodo is not None and p.metodo.startswith("promedio") for p in futuros)
    assert futuros[0].estimado == mensual.promedio_tres_meses


def test_un_centro_en_rojo_aparece_en_incumplimientos_con_su_faltante(semilla: Semilla) -> None:
    semilla.venta(CORTE, item="RES", valor="100000")
    AgroPresupuestoService(semilla.sesion).guardar(
        codigo_periodo=PERIODO,
        dimension=DimensionPresupuesto.CENTRO_OPERACION,
        clave=PLANTA,
        monto=Decimal("10000000"),
        kilos=Decimal("1000"),
        motivo="Meta de la prueba",
    )
    # Sin calendario no hay ideal ni semáforo: 24 hábiles, 12 trabajados al corte.
    AgroCalendarioService(semilla.sesion).actualizar(
        PLANTA, PERIODO, Decimal("24"), Decimal("12"), hasta=CORTE
    )
    semilla.sesion.flush()

    respuesta = InteligenciaGerencialService(semilla.sesion).analizar(_filtros())

    assert respuesta.diagnostico.estado is EstadoGeneral.CRITICO
    filas = respuesta.incumplimientos.filas
    assert [(f.eje, f.clave) for f in filas] == [("centro_operacion", PLANTA)]
    assert filas[0].semaforo.value == "ROJO"
    # Esperado a la fecha: 10 M × 12/24 = 5 M; vendió 100 000.
    assert filas[0].faltante_a_la_fecha == Decimal("4900000.00")
    assert "especie" in respuesta.incumplimientos.ejes_sin_presupuesto
    assert respuesta.decisiones[0].ambito == "cumplimiento"
    assert respuesta.pronostico.diario.presupuesto == Decimal("10000000.00")
    assert respuesta.pronostico.diario.dias[-1].meta_acumulada == Decimal("10000000.00")
