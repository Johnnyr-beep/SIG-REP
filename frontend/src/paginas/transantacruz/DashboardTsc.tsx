/**
 * Dashboard de facturación de Transantacruz.
 *
 * Reproduce las hojas «Resumen», «Gráficos», «Mensual» y «Escenarios» del
 * informe que llevaba el negocio en Excel: la meta anual y su cumplimiento,
 * el mes a mes contra la meta mensual, el acumulado contra la meta acumulada,
 * facturas y ticket, y los tres escenarios de cierre.
 */

import { useState } from "react";
import type { FormEvent } from "react";

import {
  useDashboardTsc,
  useGuardarParametrosTsc,
} from "@/api/consultasTsc";
import type { MesTsc, RespuestaDashboardTsc } from "@/api/tiposTsc";
import { useAuth } from "@/auth/ContextoAuth";
import { AvisoError, Campo, Cargando, Dialogo, Tarjeta, Vacio } from "@/componentes/comunes";
import {
  BarraContraIdeal,
  ColumnasComparadas,
  TendenciaAcumulada,
} from "@/componentes/graficos";
import { Indicador } from "@/componentes/indicadores";
import { dinero, dineroCorto, fechaHora, fechaLarga, numero, porcentaje } from "@/utilidades/formato";

import { FiltrosTsc, MESES_CORTOS, millones, useAnioTsc } from "./comunesTsc";

export function DashboardTsc() {
  const [anio, setAnio] = useAnioTsc();
  const { tieneRol } = useAuth();
  const { data, isLoading, error } = useDashboardTsc(anio);
  const [editandoMeta, setEditandoMeta] = useState(false);
  const puedeParametrizar = tieneRol("ADMIN", "GERENTE", "ANALISTA");

  return (
    <div className="pila pila--dashboard-agro">
      <FiltrosTsc
        anio={anio}
        onAnio={setAnio}
        acciones={
          puedeParametrizar ? (
            <button type="button" className="boton boton--pequeno" onClick={() => setEditandoMeta(true)}>
              {data?.parametros.definido ? "Cambiar meta anual" : "Fijar meta anual"}
            </button>
          ) : null
        }
      />
      <AvisoError error={error} />
      {isLoading ? <Cargando texto="Calculando el informe de facturación…" /> : null}

      {data ? <CuerpoDashboard data={data} /> : null}

      {editandoMeta && data ? (
        <DialogoMeta
          anio={anio}
          metaActual={data.parametros.meta_anual}
          descuentoActual={data.parametros.descuento_conservador}
          onCerrar={() => setEditandoMeta(false)}
        />
      ) : null}
    </div>
  );
}

function CuerpoDashboard({ data }: { data: RespuestaDashboardTsc }) {
  const { resumen, estadistica, meses, proyeccion, parametros } = data;
  if (resumen.facturas === 0 && !data.ultima_carga) {
    return (
      <Vacio
        titulo="Todavía no hay facturación cargada"
        detalle="Suba la exportación de Avansat en la pantalla de Ingesta para ver el informe."
      />
    );
  }

  const tonoAvance =
    resumen.indice_avance === null
      ? undefined
      : Number(resumen.indice_avance) >= 1
        ? "exito"
        : Number(resumen.indice_avance) >= 0.9
          ? "aviso"
          : "peligro";
  const cumplimientoVisual = Math.max(0, Math.min(100, Number(resumen.cumplimiento_anual ?? 0) * 100));
  const idealAnual =
    resumen.meta_anual && resumen.meta_proporcional
      ? String(Number(resumen.meta_proporcional) / Number(resumen.meta_anual))
      : null;

  const mesesConDato = meses.filter((m) => m.facturas > 0 || m.parcial);
  const ultimoMes = mesesConDato.at(-1)?.mes ?? 0;
  const etiquetaMes = (mes: number, parcial = false) => `${MESES_CORTOS[mes - 1] ?? mes}${parcial ? "*" : ""}`;

  return (
    <>
      <div className="dashboard-agro__metricas" aria-label="Indicadores de facturación">
        <Indicador
          etiqueta="Meta anual"
          valor={dinero(resumen.meta_anual)}
          nota={resumen.meta_mensual ? `${dineroCorto(resumen.meta_mensual)} al mes` : "Sin meta fijada"}
        />
        <Indicador
          etiqueta="Facturación neta"
          valor={dinero(resumen.facturacion_neta)}
          nota={`${numero(resumen.facturas)} facturas · ${numero(resumen.remesas)} remesas`}
          tono="exito"
        />
        <Indicador
          etiqueta="Pendiente por facturar"
          valor={dinero(resumen.pendiente_por_facturar)}
          nota={resumen.cumplimiento_anual ? `${porcentaje(resumen.cumplimiento_anual)} de la meta` : "Necesita meta"}
          tono="aviso"
        />
        <Indicador
          etiqueta="Meta proporcional al corte"
          valor={dinero(resumen.meta_proporcional)}
          nota={`${resumen.dias_transcurridos} de ${resumen.dias_del_anio} días`}
        />
        <Indicador
          etiqueta="Brecha vs ritmo"
          valor={dinero(resumen.brecha_vs_proporcional)}
          nota={resumen.indice_avance ? `Índice de avance ${numero(resumen.indice_avance, 2)}` : "—"}
          tono={tonoAvance}
        />
        <Indicador
          etiqueta="Ticket promedio"
          valor={dinero(resumen.ticket_promedio)}
          nota={`Por factura · corte ${fechaLarga(resumen.fecha_corte)}`}
          tono="exito"
        />
      </div>

      <Tarjeta className="dashboard-agro__cumplimiento" titulo="Cumplimiento de la meta anual">
        <div className="consolidado">
          <div className="consolidado__foco">
            <div
              className={`cumplimiento-agro__anillo${tonoAvance ? ` cumplimiento-agro__anillo--${tonoAvance}` : ""}`}
              style={{
                background: `conic-gradient(var(--anillo-color) ${cumplimientoVisual}%, var(--anillo-surco) ${cumplimientoVisual}% 100%)`,
              }}
            >
              <div className="cumplimiento-agro__anillo-interior">
                <p className={`consolidado__cifra${tonoAvance ? ` consolidado__cifra--${tonoAvance}` : ""}`}>
                  {porcentaje(resumen.cumplimiento_anual)}
                </p>
                <span className="tenue">{parametros.definido ? "de la meta" : "sin meta"}</span>
              </div>
            </div>
          </div>
          <div className="consolidado__barra">
            {resumen.brecha_vs_proporcional ? (
              <p className={`consolidado__brecha${tonoAvance ? ` consolidado__brecha--${tonoAvance}` : ""}`}>
                <strong>{dinero(resumen.brecha_vs_proporcional)}</strong>{" "}
                {Number(resumen.brecha_vs_proporcional) >= 0 ? "por encima" : "por debajo"} del ritmo
              </p>
            ) : null}
            <p className="consolidado__ideal">
              {idealAnual
                ? `Ideal al corte: ${porcentaje(idealAnual)} del año transcurrido`
                : "Fije la meta anual para medir el ritmo"}
            </p>
            <BarraContraIdeal
              cumplimiento={resumen.cumplimiento_anual}
              ideal={idealAnual}
              semaforo={
                tonoAvance === "exito"
                  ? "VERDE"
                  : tonoAvance === "aviso"
                    ? "AMARILLO"
                    : tonoAvance === "peligro"
                      ? "ROJO"
                      : "SIN_PRESUPUESTO"
              }
              etiqueta="Cumplimiento anual"
            />
          </div>
        </div>
      </Tarjeta>

      <div className="rejilla rejilla--panel">
        <Tarjeta
          className="tarjeta--tendencia"
          titulo="Facturación mensual vs meta"
          descripcion={`Neto de cada mes contra la meta mensual (${dineroCorto(resumen.meta_mensual)}). ${
            estadistica.pendiente_tendencia
              ? `Tendencia: ${millones(estadistica.pendiente_tendencia)} por mes (R² ${numero(estadistica.r2_tendencia, 2)}).`
              : ""
          }`}
        >
          <ColumnasComparadas
            columnas={meses
              .filter((m) => m.mes <= Math.max(ultimoMes, 1))
              .map((m) => ({
                clave: String(m.mes),
                etiqueta: etiquetaMes(m.mes, m.parcial),
                valor: m.facturacion_neta,
                referencia: m.meta_mensual,
                atenuada: m.parcial,
              }))}
            titulo="Facturación neta mensual contra meta mensual"
            formatear={dinero}
            etiquetaValor="Facturación neta"
            etiquetaReferencia="Meta mensual"
            notaSinReferencia="Sin meta anual fijada"
            mostrarValores
            formatearCifra={(valor) => millones(valor, 0)}
          />
        </Tarjeta>

        <Tarjeta
          className="tarjeta--ranking"
          titulo="Acumulado vs meta acumulada"
          descripcion="La distancia entre las dos líneas es lo que falta (o sobra) frente a la meta."
        >
          <TendenciaAcumulada
            puntos={meses
              .filter((m) => m.mes <= Math.max(ultimoMes, 1))
              .map((m) => ({
                fecha: `${resumen.anio}-${String(m.mes).padStart(2, "0")}-01`,
                acumulado: m.acumulado,
                meta: m.meta_acumulada,
                etiqueta: etiquetaMes(m.mes),
              }))}
            titulo="Facturación acumulada contra meta acumulada"
            formatear={dinero}
            formatearEje={(valor) => millones(valor, 0)}
          />
        </Tarjeta>
      </div>

      <div className="rejilla rejilla--panel">
        <Tarjeta
          className="tarjeta--tendencia"
          titulo="Facturas por mes"
          descripcion="Número de facturas emitidas cada mes. El ticket promedio está en la tabla mensual."
        >
          <ColumnasComparadas
            columnas={meses
              .filter((m) => m.mes <= Math.max(ultimoMes, 1))
              .map((m) => ({
                clave: String(m.mes),
                etiqueta: etiquetaMes(m.mes),
                valor: String(m.facturas),
                atenuada: m.parcial,
              }))}
            titulo="Facturas emitidas por mes"
            formatear={(v) => numero(v)}
            etiquetaValor="Facturas"
            notaSinReferencia=""
            mostrarValores
            formatearCifra={(valor) => numero(valor)}
          />
        </Tarjeta>

        <Tarjeta
          className="tarjeta--ranking"
          titulo="Cierre proyectado por escenario"
          descripcion={
            proyeccion.meses_por_proyectar > 0
              ? `${proyeccion.meses_reales} meses cerrados; se proyectan ${proyeccion.meses_por_proyectar}. ${
                  proyeccion.promedio_requerido
                    ? `Para cumplir hacen falta ${dineroCorto(proyeccion.promedio_requerido)} al mes.`
                    : ""
                }`
              : "Año cerrado: no queda nada por proyectar."
          }
        >
          <div className="rejilla rejilla--indicadores">
            {proyeccion.escenarios.map((e) => (
              <Indicador
                key={e.clave}
                etiqueta={e.nombre}
                valor={dineroCorto(e.cierre_proyectado)}
                nota={`${porcentaje(e.cumplimiento)} de la meta · brecha ${dineroCorto(e.brecha)}`}
                tono={
                  e.cumplimiento !== null && Number(e.cumplimiento) < 0.95 ? "peligro" : undefined
                }
                tamano="mediano"
              />
            ))}
          </div>
          <ul className="lista-simple" style={{ marginTop: 12 }}>
            {proyeccion.escenarios.map((e) => (
              <li key={e.clave}>
                <strong>{e.nombre}:</strong> {e.supuesto} ({dineroCorto(e.proyeccion_mensual)} al mes).
              </li>
            ))}
          </ul>
        </Tarjeta>
      </div>

      <Tarjeta
        titulo="Detalle mensual"
        descripcion="Neto de cada mes contra la meta, acumulado, facturas, días con facturación y ticket promedio."
        sinRelleno
      >
        <TablaMensual meses={meses.filter((m) => m.mes <= Math.max(ultimoMes, 1))} />
      </Tarjeta>

      <Tarjeta
        titulo="Tendencia, volatilidad y concentración"
        descripcion={`Estadística sobre los ${estadistica.meses_cerrados} meses cerrados. Última carga: ${fechaHora(data.ultima_carga)}.`}
      >
        <div className="rejilla rejilla--indicadores">
          <Indicador etiqueta="Promedio mensual" valor={dineroCorto(estadistica.promedio_mensual)} tamano="mediano" />
          <Indicador
            etiqueta="Desviación estándar"
            valor={dineroCorto(estadistica.desviacion_estandar)}
            nota={`CV ${porcentaje(estadistica.coeficiente_variacion)} · > 30 % es alta variabilidad`}
            tamano="mediano"
            tono={Number(estadistica.coeficiente_variacion ?? 0) > 0.3 ? "aviso" : undefined}
          />
          <Indicador
            etiqueta="Cliente principal"
            valor={porcentaje(estadistica.participacion_cliente_principal)}
            nota={`3 principales: ${porcentaje(estadistica.participacion_tres_principales)}`}
            tamano="mediano"
            tono={Number(estadistica.participacion_cliente_principal ?? 0) > 0.5 ? "peligro" : undefined}
          />
          <Indicador
            etiqueta="HHI (concentración)"
            valor={numero(estadistica.hhi, 0)}
            nota="> 2.500 = concentración alta"
            tamano="mediano"
            tono={Number(estadistica.hhi ?? 0) > 2500 ? "aviso" : undefined}
          />
          <Indicador
            etiqueta="Sin placa asignada"
            valor={porcentaje(estadistica.participacion_sin_placa)}
            nota={`Administrativo: ${porcentaje(estadistica.participacion_administrativo)}`}
            tamano="mediano"
            tono={Number(estadistica.participacion_sin_placa ?? 0) > 0.05 ? "aviso" : undefined}
          />
        </div>
      </Tarjeta>
    </>
  );
}

function TablaMensual({ meses }: { meses: MesTsc[] }) {
  return (
    <div className="tabla-envoltorio">
      <table className="tabla tabla--compacta">
        <thead>
          <tr>
            <th>Mes</th>
            <th className="numero">Facturación neta</th>
            <th className="numero">Meta mensual</th>
            <th className="numero">Cumpl.</th>
            <th className="numero">Var. vs anterior</th>
            <th className="numero">Acumulado</th>
            <th className="numero">Meta acum.</th>
            <th className="numero">Facturas</th>
            <th className="numero">Días</th>
            <th className="numero">Ticket promedio</th>
          </tr>
        </thead>
        <tbody>
          {meses.map((m) => (
            <tr key={m.mes} className={m.parcial ? "tenue" : undefined}>
              <th scope="row">
                {m.etiqueta}
                {m.parcial ? " (parcial)" : ""}
              </th>
              <td className="numero">{dinero(m.facturacion_neta)}</td>
              <td className="numero">{dinero(m.meta_mensual)}</td>
              <td className="numero">{porcentaje(m.cumplimiento)}</td>
              <td className="numero">{porcentaje(m.variacion_vs_anterior)}</td>
              <td className="numero">{dinero(m.acumulado)}</td>
              <td className="numero">{dinero(m.meta_acumulada)}</td>
              <td className="numero">{numero(m.facturas)}</td>
              <td className="numero">{numero(m.dias_con_facturacion)}</td>
              <td className="numero">{dinero(m.ticket_promedio)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function DialogoMeta({
  anio,
  metaActual,
  descuentoActual,
  onCerrar,
}: {
  anio: number;
  metaActual: string | null;
  descuentoActual: string;
  onCerrar: () => void;
}) {
  const guardar = useGuardarParametrosTsc(anio);
  const [meta, setMeta] = useState(metaActual ? String(Math.round(Number(metaActual))) : "");
  const [descuento, setDescuento] = useState(String(Math.round(Number(descuentoActual) * 100)));

  function enviar(evento: FormEvent) {
    evento.preventDefault();
    guardar.mutate(
      {
        meta_anual: meta.replace(/[^\d.]/g, ""),
        descuento_conservador: String(Number(descuento) / 100),
      },
      { onSuccess: onCerrar },
    );
  }

  return (
    <Dialogo abierto titulo={`Meta anual ${anio}`} onCerrar={onCerrar}>
      <form className="pila" onSubmit={enviar}>
        <Campo etiqueta="Meta anual (pesos)" ayuda="La meta mensual es la anual dividida entre doce.">
          <input
            className="campo__control"
            type="number"
            min={1}
            step={1}
            value={meta}
            onChange={(evento) => setMeta(evento.target.value)}
            required
          />
        </Campo>
        <Campo
          etiqueta="Descuento del escenario conservador (%)"
          ayuda="Se resta al promedio mensual de los meses cerrados."
        >
          <input
            className="campo__control"
            type="number"
            min={0}
            max={99}
            step={1}
            value={descuento}
            onChange={(evento) => setDescuento(evento.target.value)}
            required
          />
        </Campo>
        <AvisoError error={guardar.error} />
        <div className="fila fila--derecha">
          <button type="button" className="boton" onClick={onCerrar}>
            Cancelar
          </button>
          <button type="submit" className="boton boton--principal" disabled={guardar.isPending}>
            {guardar.isPending ? "Guardando…" : "Guardar"}
          </button>
        </div>
      </form>
    </Dialogo>
  );
}
