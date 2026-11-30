"""Reportes de facturación de Transantacruz.

Reproduce, sobre `tsc_facturas_lineas`, los cálculos del informe de Excel que
llevaba el negocio. Las fórmulas se copian con nombre y apellido para que quien
conocía el libro encuentre cada cifra:

- **Meta proporcional al corte** = meta anual × días transcurridos ÷ días del
  año; **brecha** = neto − proporcional; **índice de avance** = neto ÷
  proporcional (1,00 = en meta).
- **Estadística mensual** sobre los meses *cerrados* (todos menos el del
  corte): promedio, desviación estándar muestral, coeficiente de variación,
  pendiente y R² de la recta de mínimos cuadrados contra el número de mes.
- **Pareto y HHI** sobre la facturación neta por cliente; HHI = Σ (participación
  × 100)², en la escala 0–10 000 donde > 2 500 es concentración alta.
- **Escenarios de cierre**: real de los meses cerrados + proyección de los que
  faltan al promedio (base), al promedio menos el descuento (conservador) o al
  promedio de los últimos siete meses cerrados (optimista).

Lo que no hay es relleno: donde el Excel dividía por cero y mostraba 0 %, aquí
viaja `null`.
"""

from __future__ import annotations

import calendar
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from statistics import mean, pstdev, stdev

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ErrorConflicto, ErrorNoEncontrado
from app.infrastructure.models.transantacruz import (
    PLACA_ADMINISTRATIVA,
    TscCliente,
    TscCorridaIngesta,
    TscFacturaLinea,
    TscParametrosAnio,
    TscRemesaVehiculo,
    TscVehiculo,
)
from app.infrastructure.models.usuario import Usuario
from app.schemas.transantacruz import (
    ClienteSalida,
    EscenarioSalida,
    EstadisticaMensualSalida,
    FacturacionVehiculoSalida,
    FacturaSalida,
    HallazgoSalida,
    MesSalida,
    ParametrosAnioEntrada,
    ParametrosAnioSalida,
    ProyeccionSalida,
    RemesaSalida,
    RemesaSinPlacaSalida,
    RespuestaClientesTsc,
    RespuestaControlTsc,
    RespuestaDashboardTsc,
    RespuestaFacturasTsc,
    RespuestaRemesasFacturaTsc,
    RespuestaVehiculosTsc,
    ResumenMetaSalida,
    VehiculoEntrada,
    VehiculoSalida,
)

CERO = Decimal(0)
MESES = (
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
)
#: Meses cerrados que toma el escenario optimista: en el libro, abril–octubre
#: sobre un año con diez meses cerrados.
MESES_OPTIMISTA = 7
#: Umbral de la regla «valores atípicos»: media + 3 desviaciones.
DESVIACIONES_ATIPICO = 3
#: Facturas netas por debajo de este importe se consideran «valores bajos».
UMBRAL_VALOR_BAJO = Decimal("100000")


def _dividir(numerador: Decimal | None, denominador: Decimal | None) -> Decimal | None:
    if numerador is None or denominador is None or denominador == 0:
        return None
    return (numerador / denominador).quantize(Decimal("0.000001"))


def _redondear(valor: Decimal | float | None, decimales: int = 2) -> Decimal | None:
    if valor is None:
        return None
    return Decimal(str(valor)).quantize(Decimal(1).scaleb(-decimales), rounding=ROUND_HALF_UP)


@dataclass(slots=True)
class _Linea:
    fecha: date
    cliente_id: int
    factura: str
    consecutivo: int | None
    remesa: str
    es_reversion: bool
    debito: Decimal
    credito: Decimal
    neto: Decimal


@dataclass(slots=True)
class _AcumuladoCliente:
    neto: Decimal = CERO
    bruto: Decimal = CERO
    facturas: set[str] = field(default_factory=set)
    remesas: set[str] = field(default_factory=set)
    meses: list[Decimal] = field(default_factory=lambda: [CERO] * 12)


@dataclass(slots=True)
class _AcumuladoPlaca:
    neto: Decimal = CERO
    remesas: set[str] = field(default_factory=set)


class TscReportesService:
    def __init__(self, sesion: Session) -> None:
        self._sesion = sesion

    # ── Parámetros ────────────────────────────────────────────────────────────

    def parametros(self, anio: int) -> ParametrosAnioSalida:
        fila = self._sesion.execute(
            select(TscParametrosAnio).where(TscParametrosAnio.anio == anio)
        ).scalar_one_or_none()
        if fila is None:
            return ParametrosAnioSalida(
                anio=anio,
                meta_anual=None,
                descuento_conservador=Decimal("0.10"),
                nota=None,
                actualizado_en=None,
                definido=False,
            )
        return ParametrosAnioSalida(
            anio=anio,
            meta_anual=fila.meta_anual,
            descuento_conservador=fila.descuento_conservador,
            nota=fila.nota,
            actualizado_en=fila.actualizado_en,
            definido=True,
        )

    def guardar_parametros(
        self, anio: int, datos: ParametrosAnioEntrada, usuario: Usuario | None
    ) -> ParametrosAnioSalida:
        fila = self._sesion.execute(
            select(TscParametrosAnio).where(TscParametrosAnio.anio == anio)
        ).scalar_one_or_none()
        if fila is None:
            fila = TscParametrosAnio(anio=anio, meta_anual=datos.meta_anual)
            self._sesion.add(fila)
        fila.meta_anual = datos.meta_anual
        fila.descuento_conservador = datos.descuento_conservador
        fila.nota = datos.nota
        fila.usuario_id = usuario.id if usuario else None
        self._sesion.flush()
        return self.parametros(anio)

    # ── Lectura base ──────────────────────────────────────────────────────────

    def _lineas(self, anio: int) -> list[_Linea]:
        filas = self._sesion.execute(
            select(
                TscFacturaLinea.fecha,
                TscFacturaLinea.cliente_id,
                TscFacturaLinea.factura,
                TscFacturaLinea.consecutivo,
                TscFacturaLinea.remesa,
                TscFacturaLinea.es_reversion,
                TscFacturaLinea.debito,
                TscFacturaLinea.credito,
                TscFacturaLinea.neto,
            ).where(
                TscFacturaLinea.fecha >= date(anio, 1, 1),
                TscFacturaLinea.fecha <= date(anio, 12, 31),
            )
        )
        return [_Linea(*fila) for fila in filas]

    def _clientes(self) -> dict[int, TscCliente]:
        return {c.id: c for c in self._sesion.execute(select(TscCliente)).scalars()}

    def _placas_por_remesa(self) -> dict[str, tuple[int, str]]:
        return {
            remesa: (vehiculo_id, placa)
            for remesa, vehiculo_id, placa in self._sesion.execute(
                select(TscRemesaVehiculo.remesa, TscVehiculo.id, TscVehiculo.placa).join(
                    TscVehiculo, TscVehiculo.id == TscRemesaVehiculo.vehiculo_id
                )
            )
        }

    def _ultima_carga(self) -> TscCorridaIngesta | None:
        return self._sesion.execute(
            select(TscCorridaIngesta)
            .where(TscCorridaIngesta.aceptadas > 0)
            .order_by(TscCorridaIngesta.cuando.desc())
            .limit(1)
        ).scalar_one_or_none()

    # ── Dashboard ─────────────────────────────────────────────────────────────

    def dashboard(self, anio: int, hoy: date | None = None) -> RespuestaDashboardTsc:
        hoy = hoy or date.today()
        parametros = self.parametros(anio)
        lineas = self._lineas(anio)
        placas = self._placas_por_remesa()
        clientes = self._clientes()

        fecha_corte = max((ln.fecha for ln in lineas), default=None)
        # Si el año consultado ya cerró, el corte es el 31-dic; si es el
        # corriente, el día de hoy (no la última factura: los días sin
        # facturar también cuentan contra la meta).
        if anio < hoy.year:
            dia_corte = date(anio, 12, 31)
        elif anio > hoy.year:
            dia_corte = date(anio, 1, 1)
        else:
            dia_corte = hoy
        dias_anio = 366 if calendar.isleap(anio) else 365
        dias_transcurridos = (dia_corte - date(anio, 1, 1)).days + 1
        mes_corte = dia_corte.month if lineas else 0

        meta = parametros.meta_anual
        meta_mensual = _dividir(meta, Decimal(12)) if meta else None

        por_mes: dict[int, list[_Linea]] = defaultdict(list)
        for linea in lineas:
            por_mes[linea.fecha.month].append(linea)

        neto_total = sum((ln.neto for ln in lineas), CERO)
        bruto_total = sum((ln.credito for ln in lineas), CERO)
        debito_total = sum((ln.debito for ln in lineas), CERO)
        facturas_total = len({ln.factura for ln in lineas if not ln.es_reversion})
        remesas_total = len({ln.remesa for ln in lineas if not ln.es_reversion})

        meses: list[MesSalida] = []
        acumulado = CERO
        anterior: Decimal | None = None
        netos_cerrados: list[Decimal] = []
        ultimo_mes_con_dato = max(por_mes) if por_mes else 0
        for numero in range(1, 13):
            grupo = por_mes.get(numero, [])
            neto = sum((ln.neto for ln in grupo), CERO)
            bruto = sum((ln.credito for ln in grupo), CERO)
            debitos = sum((ln.debito for ln in grupo), CERO)
            acumulado += neto
            es_parcial = numero == mes_corte and anio == hoy.year
            cerrado = numero < mes_corte or (anio < hoy.year and numero <= 12)
            if cerrado and numero <= ultimo_mes_con_dato:
                netos_cerrados.append(neto)
            facturas = {ln.factura for ln in grupo if not ln.es_reversion}
            meta_acum = (meta_mensual * numero) if meta_mensual else None
            meses.append(
                MesSalida(
                    mes=numero,
                    etiqueta=MESES[numero - 1],
                    parcial=es_parcial,
                    facturacion_neta=neto,
                    facturacion_bruta=bruto,
                    reversiones=debitos,
                    meta_mensual=meta_mensual,
                    cumplimiento=_dividir(neto, meta_mensual) if grupo else None,
                    variacion_vs_anterior=(
                        _dividir(neto - anterior, anterior) if anterior and grupo else None
                    ),
                    acumulado=acumulado,
                    meta_acumulada=meta_acum,
                    cumplimiento_acumulado=_dividir(acumulado, meta_acum) if grupo else None,
                    tendencia_lineal=None,
                    facturas=len(facturas),
                    remesas=len({ln.remesa for ln in grupo if not ln.es_reversion}),
                    dias_con_facturacion=len({ln.fecha for ln in grupo}),
                    ticket_promedio=_dividir(neto, Decimal(len(facturas))) if facturas else None,
                )
            )
            if grupo:
                anterior = neto

        # Recta de mínimos cuadrados sobre los meses cerrados, como SLOPE/INTERCEPT.
        pendiente, intercepto, r2 = _regresion(netos_cerrados)
        if pendiente is not None and intercepto is not None:
            for mes in meses:
                if mes.mes <= max(ultimo_mes_con_dato, len(netos_cerrados)):
                    mes.tendencia_lineal = _redondear(intercepto + pendiente * mes.mes)

        meta_proporcional = (
            (meta * dias_transcurridos / dias_anio).quantize(Decimal("0.01")) if meta else None
        )
        resumen = ResumenMetaSalida(
            anio=anio,
            fecha_corte=fecha_corte,
            dias_transcurridos=dias_transcurridos,
            dias_del_anio=dias_anio,
            meta_anual=meta,
            meta_mensual=meta_mensual,
            facturacion_bruta=bruto_total,
            reversiones=debito_total,
            facturacion_neta=neto_total,
            cumplimiento_anual=_dividir(neto_total, meta),
            pendiente_por_facturar=(meta - neto_total) if meta else None,
            meta_proporcional=meta_proporcional,
            brecha_vs_proporcional=(
                neto_total - meta_proporcional if meta_proporcional is not None else None
            ),
            indice_avance=_dividir(neto_total, meta_proporcional),
            facturas=facturas_total,
            remesas=remesas_total,
            ticket_promedio=_dividir(neto_total, Decimal(facturas_total))
            if facturas_total
            else None,
        )

        # Concentración de clientes y peso de lo que no va en vehículo.
        por_cliente: dict[int, Decimal] = defaultdict(lambda: CERO)
        for linea in lineas:
            por_cliente[linea.cliente_id] += linea.neto
        participaciones = sorted(
            (p for p in (_dividir(v, neto_total) for v in por_cliente.values()) if p is not None),
            reverse=True,
        )
        hhi = (
            sum(((p * 100) ** 2 for p in participaciones), CERO).quantize(Decimal("0.1"))
            if participaciones
            else None
        )
        neto_sin_placa = sum((ln.neto for ln in lineas if ln.remesa not in placas), CERO)
        neto_admin = sum(
            (ln.neto for ln in lineas if placas.get(ln.remesa, (0, ""))[1] == PLACA_ADMINISTRATIVA),
            CERO,
        )
        promedio = mean(netos_cerrados) if netos_cerrados else None
        desviacion = stdev(netos_cerrados) if len(netos_cerrados) >= 2 else None
        estadistica = EstadisticaMensualSalida(
            meses_cerrados=len(netos_cerrados),
            promedio_mensual=_redondear(promedio),
            desviacion_estandar=_redondear(desviacion),
            coeficiente_variacion=(
                _dividir(Decimal(str(desviacion)), Decimal(str(promedio)))
                if desviacion is not None and promedio
                else None
            ),
            pendiente_tendencia=_redondear(pendiente),
            r2_tendencia=_redondear(r2, 4),
            participacion_cliente_principal=participaciones[0] if participaciones else None,
            participacion_tres_principales=(
                sum(participaciones[:3], CERO) if participaciones else None
            ),
            hhi=hhi,
            participacion_sin_placa=_dividir(neto_sin_placa, neto_total),
            participacion_administrativo=_dividir(neto_admin, neto_total),
        )

        proyeccion = self._proyeccion(
            meta,
            parametros.descuento_conservador,
            netos_cerrados,
            neto_total,
            por_mes,
            mes_corte,
            anio,
            hoy,
        )
        ultima = self._ultima_carga()
        del clientes
        return RespuestaDashboardTsc(
            parametros=parametros,
            resumen=resumen,
            estadistica=estadistica,
            meses=meses,
            proyeccion=proyeccion,
            ultima_carga=ultima.cuando if ultima else None,
        )

    @staticmethod
    def _proyeccion(
        meta: Decimal | None,
        descuento: Decimal,
        netos_cerrados: list[Decimal],
        neto_total: Decimal,
        por_mes: dict[int, list[_Linea]],
        mes_corte: int,
        anio: int,
        hoy: date,
    ) -> ProyeccionSalida:
        meses_reales = len(netos_cerrados)
        real = sum(netos_cerrados, CERO)
        por_proyectar = 12 - meses_reales if anio >= hoy.year else 0
        promedio = (real / meses_reales) if meses_reales else None
        ultimos = netos_cerrados[-MESES_OPTIMISTA:] if meses_reales else []
        promedio_reciente = (sum(ultimos, CERO) / len(ultimos)) if ultimos else None

        def escenario(
            clave: str, nombre: str, supuesto: str, mensual: Decimal | None
        ) -> EscenarioSalida:
            cierre = (real + mensual * por_proyectar) if mensual is not None else None
            return EscenarioSalida(
                clave=clave,
                nombre=nombre,
                supuesto=supuesto,
                real=real,
                proyeccion_mensual=_redondear(mensual),
                meses_proyectados=por_proyectar,
                cierre_proyectado=_redondear(cierre),
                cumplimiento=_dividir(cierre, meta),
                brecha=_redondear(cierre - meta) if cierre is not None and meta else None,
            )

        pct = int((descuento * 100).quantize(Decimal(1)))
        escenarios = [
            escenario(
                "conservador",
                "Conservador",
                f"Meses restantes al promedio de los cerrados menos {pct} %",
                promedio * (1 - descuento) if promedio is not None else None,
            ),
            escenario("base", "Base", "Meses restantes al promedio de los cerrados", promedio),
            escenario(
                "optimista",
                "Optimista",
                f"Meses restantes al promedio de los últimos {len(ultimos)} cerrados",
                promedio_reciente,
            ),
        ]
        requerido = (
            ((meta - real) / por_proyectar).quantize(Decimal("0.01"))
            if meta and por_proyectar
            else None
        )
        return ProyeccionSalida(
            meses_reales=meses_reales,
            meses_por_proyectar=por_proyectar,
            promedio_requerido=requerido,
            escenarios=escenarios,
        )

    # ── Clientes ──────────────────────────────────────────────────────────────

    def clientes(self, anio: int) -> RespuestaClientesTsc:
        lineas = self._lineas(anio)
        catalogo = self._clientes()
        total = sum((ln.neto for ln in lineas), CERO)
        por_cliente: dict[int, _AcumuladoCliente] = {}
        total_por_mes = [CERO] * 12
        for linea in lineas:
            acum = por_cliente.setdefault(linea.cliente_id, _AcumuladoCliente())
            acum.neto += linea.neto
            acum.bruto += linea.credito
            if not linea.es_reversion:
                acum.facturas.add(linea.factura)
                acum.remesas.add(linea.remesa)
            acum.meses[linea.fecha.month - 1] += linea.neto
            total_por_mes[linea.fecha.month - 1] += linea.neto

        orden = sorted(por_cliente.items(), key=lambda par: par[1].neto, reverse=True)
        acumulada = CERO
        salida: list[ClienteSalida] = []
        hhi = CERO
        for cliente_id, acum in orden:
            cliente = catalogo.get(cliente_id)
            participacion = _dividir(acum.neto, total)
            if participacion is not None:
                acumulada += participacion
                hhi += (participacion * 100) ** 2
            salida.append(
                ClienteSalida(
                    nit=cliente.nit if cliente else str(cliente_id),
                    nombre=cliente.nombre if cliente else "Cliente desconocido",
                    facturacion_neta=acum.neto,
                    facturacion_bruta=acum.bruto,
                    participacion=participacion,
                    participacion_acumulada=acumulada if participacion is not None else None,
                    facturas=len(acum.facturas),
                    remesas=len(acum.remesas),
                    por_mes=list(acum.meses),
                )
            )
        return RespuestaClientesTsc(
            anio=anio,
            total_neto=total,
            hhi=hhi.quantize(Decimal("0.1")) if salida and total else None,
            total_por_mes=total_por_mes,
            clientes=salida,
        )

    # ── Vehículos ─────────────────────────────────────────────────────────────

    def listar_vehiculos(self) -> list[VehiculoSalida]:
        filas = self._sesion.execute(select(TscVehiculo).order_by(TscVehiculo.placa)).scalars()
        return [VehiculoSalida.model_validate(v) for v in filas]

    def guardar_vehiculo(
        self, datos: VehiculoEntrada, vehiculo_id: int | None = None
    ) -> VehiculoSalida:
        from app.application.services.tsc_ingesta_service import normalizar_placa

        placa = normalizar_placa(datos.placa)
        repetido = self._sesion.execute(
            select(TscVehiculo).where(TscVehiculo.placa == placa)
        ).scalar_one_or_none()
        if vehiculo_id is None:
            if repetido is not None:
                raise ErrorConflicto(f"La placa {placa} ya existe.")
            vehiculo = TscVehiculo(placa=placa, descripcion=datos.descripcion, activo=datos.activo)
            self._sesion.add(vehiculo)
        else:
            existente = self._sesion.get(TscVehiculo, vehiculo_id)
            if existente is None:
                raise ErrorNoEncontrado(f"No existe el vehículo {vehiculo_id}.")
            if repetido is not None and repetido.id != vehiculo_id:
                raise ErrorConflicto(f"La placa {placa} ya existe.")
            existente.placa = placa
            existente.descripcion = datos.descripcion
            existente.activo = datos.activo
            vehiculo = existente
        self._sesion.flush()
        return VehiculoSalida.model_validate(vehiculo)

    def vehiculos(self, anio: int) -> RespuestaVehiculosTsc:
        lineas = self._lineas(anio)
        placas = self._placas_por_remesa()
        total = sum((ln.neto for ln in lineas), CERO)
        acumulado: dict[tuple[int | None, str], _AcumuladoPlaca] = {}
        for linea in lineas:
            clave = placas.get(linea.remesa, (None, "Sin placa"))
            acum = acumulado.setdefault(clave, _AcumuladoPlaca())
            acum.neto += linea.neto
            if not linea.es_reversion:
                acum.remesas.add(linea.remesa)
        filas = sorted(acumulado.items(), key=lambda par: par[1].neto, reverse=True)
        salida = [
            FacturacionVehiculoSalida(
                vehiculo_id=clave[0],
                placa=clave[1],
                remesas=len(acum.remesas),
                facturacion_neta=acum.neto,
                participacion=_dividir(acum.neto, total),
                promedio_por_remesa=(
                    _dividir(acum.neto, Decimal(len(acum.remesas))) if acum.remesas else None
                ),
            )
            for clave, acum in filas
        ]
        sin = acumulado.get((None, "Sin placa"), _AcumuladoPlaca())
        return RespuestaVehiculosTsc(
            anio=anio,
            total_neto=total,
            remesas_sin_placa=len(sin.remesas),
            neto_sin_placa=sin.neto,
            filas=salida,
        )

    def remesas_sin_placa(self, anio: int, limite: int = 500) -> list[RemesaSinPlacaSalida]:
        catalogo = self._clientes()
        asignadas = select(TscRemesaVehiculo.remesa)
        filas = self._sesion.execute(
            select(TscFacturaLinea)
            .where(
                TscFacturaLinea.fecha >= date(anio, 1, 1),
                TscFacturaLinea.fecha <= date(anio, 12, 31),
                TscFacturaLinea.es_reversion.is_(False),
                TscFacturaLinea.remesa.not_in(asignadas),
            )
            .order_by(TscFacturaLinea.fecha.desc(), TscFacturaLinea.remesa)
            .limit(limite)
        ).scalars()
        return [
            RemesaSinPlacaSalida(
                remesa=f.remesa,
                fecha=f.fecha,
                factura=f.factura,
                cliente=catalogo[f.cliente_id].nombre if f.cliente_id in catalogo else "",
                neto=f.neto,
            )
            for f in filas
        ]

    # ── Control ───────────────────────────────────────────────────────────────

    def control(self, anio: int) -> RespuestaControlTsc:
        lineas = self._lineas(anio)
        catalogo = self._clientes()
        placas = self._placas_por_remesa()
        hallazgos: list[HallazgoSalida] = []
        if not lineas:
            return RespuestaControlTsc(anio=anio, hallazgos=hallazgos)

        # 1. Consecutivos faltantes
        consecutivos = sorted({ln.consecutivo for ln in lineas if ln.consecutivo is not None})
        faltantes: list[int] = []
        if consecutivos:
            presentes = set(consecutivos)
            faltantes = [
                n for n in range(consecutivos[0], consecutivos[-1] + 1) if n not in presentes
            ]
        prefijo = next((ln.factura.rstrip("0123456789") for ln in lineas), "FE")
        hallazgos.append(
            HallazgoSalida(
                clave="consecutivos",
                titulo="Consecutivos faltantes",
                severidad="aviso" if faltantes else "info",
                cantidad=len(faltantes),
                detalle=(
                    f"Entre {prefijo}{consecutivos[0]} y {prefijo}{consecutivos[-1]} no aparecen "
                    f"{len(faltantes)} números."
                    if faltantes
                    else "La numeración de facturas no tiene huecos en el rango cargado."
                ),
                accion=(
                    "Verificar en Avansat si son anuladas, rechazadas por la DIAN u otra cuenta."
                ),
                ejemplos=[f"{prefijo}{n}" for n in faltantes[:12]],
            )
        )

        # 2. Reversiones
        reversiones = [ln for ln in lineas if ln.es_reversion]
        total_rev = sum((ln.debito for ln in reversiones), CERO)
        por_fecha: dict[date, Decimal] = defaultdict(lambda: CERO)
        for ln in reversiones:
            por_fecha[ln.fecha] += ln.debito
        hallazgos.append(
            HallazgoSalida(
                clave="reversiones",
                titulo="Reversiones de facturas",
                severidad="aviso" if reversiones else "info",
                cantidad=len(reversiones),
                detalle=(
                    f"{len(reversiones)} líneas revertidas por {_pesos(total_rev)}; "
                    "el informe reporta siempre el neto."
                    if reversiones
                    else "No hay reversiones en el año."
                ),
                accion="Documentar la causa de cada reversión y confirmar la refacturación.",
                ejemplos=[
                    f"{f.isoformat()}: {_pesos(v)}" for f, v in sorted(por_fecha.items())[:8]
                ],
            )
        )

        # Neto por factura (las reversiones restan a la suya)
        por_factura: dict[str, Decimal] = defaultdict(lambda: CERO)
        for ln in lineas:
            por_factura[ln.factura] += ln.neto
        netos = [v for v in por_factura.values() if v > 0]

        # 3. Valores bajos
        bajas = sorted(
            ((f, v) for f, v in por_factura.items() if 0 < v < UMBRAL_VALOR_BAJO),
            key=lambda p: p[1],
        )
        hallazgos.append(
            HallazgoSalida(
                clave="valores_bajos",
                titulo="Facturas de valor bajo",
                severidad="aviso" if bajas else "info",
                cantidad=len(bajas),
                detalle=f"{len(bajas)} facturas netas por debajo de {_pesos(UMBRAL_VALOR_BAJO)}.",
                accion="Revisar si son ajustes, errores de digitación o cobros simbólicos.",
                ejemplos=[f"{f}: {_pesos(v)}" for f, v in bajas[:8]],
            )
        )

        # 4. Valores altos (media + 3σ)
        altas: list[tuple[str, Decimal]] = []
        if len(netos) >= 3:
            media = mean(netos)
            desv = pstdev(netos)
            umbral = Decimal(str(media + DESVIACIONES_ATIPICO * desv))
            altas = sorted(
                ((f, v) for f, v in por_factura.items() if v > umbral), key=lambda p: -p[1]
            )
        hallazgos.append(
            HallazgoSalida(
                clave="valores_altos",
                titulo="Facturas atípicamente altas",
                severidad="aviso" if altas else "info",
                cantidad=len(altas),
                detalle=(
                    f"{len(altas)} facturas superan la media más "
                    f"{DESVIACIONES_ATIPICO} desviaciones."
                ),
                accion="Validar soportes de las facturas de mayor valor.",
                ejemplos=[f"{f}: {_pesos(v)}" for f, v in altas[:8]],
            )
        )

        # 5. Fechas fuera de secuencia: una factura cuya fecha se aleja más de
        # un mes de la mediana de sus vecinas de numeración (FE406 fechada en
        # octubre entre facturas de enero). Comparar contra el máximo previo
        # marcaría medio consecutivo: los lotes se contabilizan desordenados
        # por unos días y eso no es un hallazgo.
        fecha_minima: dict[str, date] = {}
        for ln in lineas:
            if not ln.es_reversion:
                actual = fecha_minima.get(ln.factura)
                fecha_minima[ln.factura] = ln.fecha if actual is None else min(actual, ln.fecha)
        orden = sorted(
            {
                (ln.consecutivo, ln.factura)
                for ln in lineas
                if ln.consecutivo and not ln.es_reversion
            }
        )
        fuera: list[str] = []
        for indice, (_consecutivo, factura) in enumerate(orden):
            vecinas = [
                fecha_minima[f]
                for _, f in orden[max(0, indice - 4) : indice + 5]
                if f != factura and f in fecha_minima
            ]
            fecha = fecha_minima.get(factura)
            if fecha is None or len(vecinas) < 3:
                continue
            vecinas.sort()
            mediana = vecinas[(len(vecinas) - 1) // 2]
            if abs((fecha - mediana).days) > 30:
                fuera.append(f"{factura} ({fecha.isoformat()}, vecinas ~{mediana.isoformat()})")
        hallazgos.append(
            HallazgoSalida(
                clave="fechas_secuencia",
                titulo="Fechas fuera de secuencia",
                severidad="aviso" if fuera else "info",
                cantidad=len(fuera),
                detalle=(
                    f"{len(fuera)} facturas con fecha alejada más de 30 días de sus "
                    "vecinas de numeración."
                ),
                accion="Verificar fecha de emisión frente a fecha de contabilización.",
                ejemplos=fuera[:10],
            )
        )

        # 6. Facturación en bloques: días que concentran mucha facturación
        por_dia: dict[date, Decimal] = defaultdict(lambda: CERO)
        for ln in lineas:
            por_dia[ln.fecha] += ln.neto
        total = sum(por_dia.values(), CERO)
        dias = sorted(por_dia.items(), key=lambda p: -p[1])
        top5 = sum((v for _, v in dias[:5]), CERO)
        participacion_top5 = _dividir(top5, total)
        hallazgos.append(
            HallazgoSalida(
                clave="bloques",
                titulo="Facturación en bloques",
                severidad="aviso"
                if participacion_top5 and participacion_top5 > Decimal("0.4")
                else "info",
                cantidad=len(por_dia),
                detalle=(
                    f"{len(por_dia)} días con facturación; los cinco mayores concentran "
                    f"{_porcentaje(participacion_top5)} del neto."
                ),
                accion=(
                    "Revisar la causación por fecha de despacho; pasar a ciclos de "
                    "facturación regulares."
                ),
                ejemplos=[f"{d.isoformat()}: {_pesos(v)}" for d, v in dias[:5]],
            )
        )

        # 7. Sin placa
        sin_placa = [ln for ln in lineas if ln.remesa not in placas and not ln.es_reversion]
        neto_sin = sum((ln.neto for ln in sin_placa), CERO)
        hallazgos.append(
            HallazgoSalida(
                clave="sin_placa",
                titulo="Remesas sin placa asignada",
                severidad="aviso" if sin_placa else "info",
                cantidad=len({ln.remesa for ln in sin_placa}),
                detalle=(
                    f"{_porcentaje(_dividir(neto_sin, total))} del neto no tiene vehículo asignado."
                ),
                accion="Asignar placa a las remesas pendientes en la pantalla de Vehículos.",
                ejemplos=[ln.remesa for ln in sin_placa[:10]],
            )
        )

        # 8. Concentración de clientes
        por_cliente: dict[int, Decimal] = defaultdict(lambda: CERO)
        for ln in lineas:
            por_cliente[ln.cliente_id] += ln.neto
        ranking = sorted(por_cliente.items(), key=lambda p: -p[1])
        principal = ranking[0] if ranking else None
        part = _dividir(principal[1], total) if principal else None

        def nombre_cliente(cliente_id: int) -> str:
            cliente = catalogo.get(cliente_id)
            return cliente.nombre if cliente else str(cliente_id)

        hallazgos.append(
            HallazgoSalida(
                clave="concentracion",
                titulo="Concentración de clientes",
                severidad="critico" if part and part > Decimal("0.5") else "info",
                cantidad=len(ranking),
                detalle=(
                    f"{nombre_cliente(principal[0])} representa {_porcentaje(part)} "
                    "de la facturación."
                    if principal
                    else "Sin clientes."
                ),
                accion="Plan comercial de diversificación; validar partes relacionadas.",
                ejemplos=[
                    f"{nombre_cliente(c)}: {_porcentaje(_dividir(v, total))}"
                    for c, v in ranking[:5]
                ],
            )
        )
        return RespuestaControlTsc(anio=anio, hallazgos=hallazgos)

    # ── Facturas ──────────────────────────────────────────────────────────────

    def facturas(
        self,
        anio: int,
        *,
        mes: int | None = None,
        nit: str | None = None,
        busqueda: str | None = None,
        limite: int = 200,
        desplazamiento: int = 0,
    ) -> RespuestaFacturasTsc:
        catalogo = self._clientes()
        consulta = select(
            TscFacturaLinea.factura,
            func.min(TscFacturaLinea.fecha),
            func.min(TscFacturaLinea.cliente_id),
            func.count(func.distinct(TscFacturaLinea.remesa)),
            func.sum(TscFacturaLinea.credito),
            func.sum(TscFacturaLinea.debito),
            func.sum(TscFacturaLinea.neto),
            func.max(TscFacturaLinea.es_reversion),
        ).where(
            TscFacturaLinea.fecha >= date(anio, 1, 1), TscFacturaLinea.fecha <= date(anio, 12, 31)
        )
        if mes:
            consulta = consulta.where(TscFacturaLinea.fecha >= date(anio, mes, 1)).where(
                TscFacturaLinea.fecha <= date(anio, mes, calendar.monthrange(anio, mes)[1])
            )
        if nit:
            consulta = consulta.where(
                TscFacturaLinea.cliente_id.in_(select(TscCliente.id).where(TscCliente.nit == nit))
            )
        if busqueda:
            patron = f"%{busqueda.strip().upper()}%"
            consulta = consulta.where(
                func.upper(TscFacturaLinea.factura).like(patron)
                | func.upper(TscFacturaLinea.remesa).like(patron)
            )
        consulta = consulta.group_by(TscFacturaLinea.factura)
        filas = list(self._sesion.execute(consulta))
        filas.sort(key=lambda f: (f[1], f[0]), reverse=True)
        total_neto = sum((Decimal(f[6] or 0) for f in filas), CERO)
        pagina = filas[desplazamiento : desplazamiento + limite]
        return RespuestaFacturasTsc(
            total=len(filas),
            total_neto=total_neto,
            filas=[
                FacturaSalida(
                    factura=f[0],
                    fecha=f[1],
                    cliente=catalogo[f[2]].nombre if f[2] in catalogo else "",
                    nit=catalogo[f[2]].nit if f[2] in catalogo else "",
                    remesas=int(f[3] or 0),
                    credito=Decimal(f[4] or 0),
                    debito=Decimal(f[5] or 0),
                    neto=Decimal(f[6] or 0),
                    revertida=bool(f[7]),
                )
                for f in pagina
            ],
        )

    def remesas_de_factura(self, factura: str) -> RespuestaRemesasFacturaTsc:
        placas = self._placas_por_remesa()
        filas = self._sesion.execute(
            select(TscFacturaLinea)
            .where(TscFacturaLinea.factura == factura.strip().upper())
            .order_by(TscFacturaLinea.es_reversion, TscFacturaLinea.remesa)
        ).scalars()
        return RespuestaRemesasFacturaTsc(
            factura=factura.strip().upper(),
            filas=[
                RemesaSalida(
                    remesa=f.remesa,
                    fecha=f.fecha,
                    placa=placas.get(f.remesa, (None, None))[1],
                    es_reversion=f.es_reversion,
                    debito=f.debito,
                    credito=f.credito,
                    neto=f.neto,
                )
                for f in filas
            ],
        )


# ── Utilidades ────────────────────────────────────────────────────────────────


def _regresion(valores: list[Decimal]) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
    """Pendiente, intercepto y R² de `valores` contra 1..n, como SLOPE/INTERCEPT/RSQ."""
    n = len(valores)
    if n < 2:
        return None, None, None
    xs = [Decimal(i) for i in range(1, n + 1)]
    x_media = sum(xs, CERO) / n
    y_media = sum(valores, CERO) / n
    sxx = sum(((x - x_media) ** 2 for x in xs), CERO)
    syy = sum(((y - y_media) ** 2 for y in valores), CERO)
    sxy = sum(((x - x_media) * (y - y_media) for x, y in zip(xs, valores, strict=True)), CERO)
    if sxx == 0:
        return None, None, None
    pendiente = sxy / sxx
    intercepto = y_media - pendiente * x_media
    r2 = (sxy * sxy) / (sxx * syy) if syy else None
    return pendiente, intercepto, r2


def _pesos(valor: Decimal | None) -> str:
    if valor is None:
        return "—"
    entero = int(valor.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return "$ " + f"{entero:,}".replace(",", ".")


def _porcentaje(valor: Decimal | None) -> str:
    if valor is None:
        return "—"
    return f"{(valor * 100).quantize(Decimal('0.1'))} %".replace(".", ",")
