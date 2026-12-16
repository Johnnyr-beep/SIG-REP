/**
 * Inteligencia gerencial financiera — instancia Grupo Santacruz.
 *
 * Las mismas cuatro preguntas de la IG comercial, sobre el libro mayor:
 * ¿cómo está el grupo?, ¿qué decidimos?, ¿qué compañía va mal?, ¿qué puede
 * pasar? y ¿cómo está la salud financiera (cartera, proveedores, balance)?
 * Reutiliza los bloques y clases `gerencial__*` de `componentes/inteligenciaGerencial.tsx`.
 */

import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { useInteligenciaFinanciera } from "@/api/consultasFinanciero";
import type {
  AlertaFinanciera,
  DecisionFinanciera,
  ResultadoCompania,
  RespuestaInteligenciaFinanciera,
  SemaforoFinanciero,
  TerceroSaldo,
} from "@/api/tiposFinancieroGerencial";
import type { EstadoGeneral, SeveridadGerencial } from "@/api/tiposGerencial";
import { AvisoError, Cargando, Distintivo, Tarjeta, Vacio } from "@/componentes/comunes";
import type { Tono } from "@/componentes/comunes";
import { ColumnasComparadas } from "@/componentes/graficos";
import type { ColumnaComparada } from "@/componentes/graficos";
import { Indicador } from "@/componentes/indicadores";
import { dinero, dineroCorto, fecha, mesCorto, numero, periodoLargo, porcentaje, puntos } from "@/utilidades/formato";

const ESTADO: Record<EstadoGeneral, { titulo: string; tono: Tono }> = {
  bien: { titulo: "El grupo va bien", tono: "exito" },
  atencion: { titulo: "El grupo necesita atención", tono: "aviso" },
  critico: { titulo: "El grupo está en situación crítica", tono: "peligro" },
  sin_datos: { titulo: "Sin datos en este período", tono: "neutro" },
};

const SEVERIDAD: Record<SeveridadGerencial, { etiqueta: string; tono: Tono }> = {
  alta: { etiqueta: "Alta", tono: "peligro" },
  media: { etiqueta: "Media", tono: "aviso" },
  baja: { etiqueta: "Baja", tono: "neutro" },
};

const SEMAFORO: Record<SemaforoFinanciero, { etiqueta: string; tono: Tono; simbolo: string }> = {
  VERDE: { etiqueta: "Gana", tono: "exito", simbolo: "●" },
  AMARILLO: { etiqueta: "Margen bajo", tono: "aviso", simbolo: "▲" },
  ROJO: { etiqueta: "Pierde", tono: "peligro", simbolo: "■" },
  SIN_DATOS: { etiqueta: "Sin datos", tono: "neutro", simbolo: "—" },
};

const BLOQUE_POR_AMBITO: Record<DecisionFinanciera["ambito"], string> = {
  resultados: "financiero-grupo",
  companias: "financiero-companias",
  cartera: "financiero-cartera",
  proveedores: "financiero-proveedores",
  balance: "financiero-salud",
};

const millones = (valor: string) =>
  `${(Number(valor) / 1_000_000).toLocaleString("es-CO", { maximumFractionDigits: 0 })} M`;

/** `"202611"` → `"2026-11"`, el formato que esperan `mesCorto` y `periodoLargo`. */
function conGuion(periodo: string): string {
  return periodo.length === 6 ? `${periodo.slice(0, 4)}-${periodo.slice(4)}` : periodo;
}

const mes6 = (periodo: string | null | undefined) => (periodo ? mesCorto(conGuion(periodo)) : "");
const periodo6 = (periodo: string) => periodoLargo(conGuion(periodo));

function periodoActual(): string {
  const hoy = new Date();
  return `${hoy.getFullYear()}-${String(hoy.getMonth() + 1).padStart(2, "0")}`;
}

function variacion(valor: string | null | undefined): string {
  if (valor === null || valor === undefined) return "—";
  const texto = porcentaje(valor);
  return Number(valor) > 0 ? `+${texto}` : texto;
}

function tonoVariacion(valor: string | null | undefined, invertido = false): "exito" | "peligro" | undefined {
  if (valor === null || valor === undefined) return undefined;
  const n = Number(valor) * (invertido ? -1 : 1);
  if (n >= 0.02) return "exito";
  if (n <= -0.02) return "peligro";
  return undefined;
}

function tonoUtilidad(valor: string | null | undefined): "peligro" | undefined {
  return valor !== null && valor !== undefined && Number(valor) < 0 ? "peligro" : undefined;
}

function irAlBloque(id: string) {
  const bloque = document.getElementById(id);
  if (!bloque) return;
  bloque.scrollIntoView({ behavior: "smooth", block: "start" });
  bloque.classList.add("gerencial__bloque--resaltado");
  window.setTimeout(() => bloque.classList.remove("gerencial__bloque--resaltado"), 1800);
}

export function InteligenciaGerencialFinanciera() {
  const [mes, setMes] = useState(periodoActual());
  const periodo = mes.replace("-", "");
  const { data, isLoading, error } = useInteligenciaFinanciera(periodo);

  return (
    <div className="pila gerencial">
      <form className="filtros filtros--en-tarjeta" onSubmit={(evento) => evento.preventDefault()}>
        <label className="filtros__campo">
          <span>Período contable</span>
          <input className="campo__control" type="month" value={mes} onChange={(evento) => setMes(evento.target.value)} required />
        </label>
        <p className="suave filtros__nota">
          Estado de resultados en vivo de SIESA para las cinco compañías; la primera carga del año puede tardar entre uno y cinco minutos
          y después responde en segundos.
        </p>
      </form>
      <AvisoError error={error} />
      {isLoading ? <Cargando texto="Leyendo el libro mayor de las cinco compañías en SIESA…" /> : null}
      {data ? <Contenido data={data} /> : null}
    </div>
  );
}

function Contenido({ data }: { data: RespuestaInteligenciaFinanciera }) {
  const { diagnostico, grupo, companias, proyeccion, salud, alertas, decisiones } = data;
  const estado = ESTADO[diagnostico.estado];
  const anterior = grupo.mes_anterior;
  const promedio = grupo.promedio_tres_meses;

  return (
    <>
      <section className={`gerencial__estado gerencial__estado--${estado.tono}`} aria-label="Estado general">
        <div className="gerencial__estado-texto">
          <p className="inteligencia__eyebrow">
            ¿Cómo está el grupo? · {periodo6(data.periodo)} al {fecha(data.fecha_corte)}
            {data.mes_en_curso ? " · mes en curso" : ""}
          </p>
          <h2>{estado.titulo}</h2>
          <p className="gerencial__titular">{diagnostico.titular}</p>
        </div>
        <ul className="gerencial__motivos" aria-label="Por qué">
          {diagnostico.motivos.map((motivo) => (
            <li key={motivo}>{motivo}</li>
          ))}
        </ul>
      </section>

      {data.notas.length > 0 ? (
        <ul className="gerencial__notas" aria-label="Avisos sobre las fuentes">
          {data.notas.map((nota) => (
            <li key={nota} className="suave">{nota}</li>
          ))}
        </ul>
      ) : null}

      <section id="financiero-grupo" className="rejilla rejilla--indicadores" aria-label="Resultado del grupo">
        <Indicador
          etiqueta="Ingresos"
          valor={dinero(grupo.ingresos)}
          tamano="mediano"
          nota={anterior ? `${variacion(anterior.variacion_ingresos)} vs. ${mes6(anterior.periodo)}` : "Sin mes anterior"}
          tono={tonoVariacion(anterior?.variacion_ingresos)}
        />
        <Indicador
          etiqueta="Costos y gastos"
          valor={dinero(String(Number(grupo.costos) + Number(grupo.gastos)))}
          tamano="mediano"
          nota={`Costos ${dineroCorto(grupo.costos)} · gastos ${dineroCorto(grupo.gastos)}${
            anterior ? ` · gastos ${variacion(anterior.variacion_gastos)}` : ""
          }`}
          tono={tonoVariacion(anterior?.variacion_gastos, true)}
        />
        <Indicador
          etiqueta="Utilidad neta"
          valor={dinero(grupo.utilidad)}
          tamano="mediano"
          nota={anterior ? `${variacion(anterior.variacion_utilidad)} vs. mes anterior (${dineroCorto(anterior.utilidad)})` : "Sin mes anterior"}
          tono={tonoUtilidad(grupo.utilidad) ?? tonoVariacion(anterior?.variacion_utilidad)}
        />
        <Indicador
          etiqueta="% utilidad neta"
          valor={porcentaje(grupo.margen_neto)}
          nota={
            anterior?.variacion_margen_puntos !== null && anterior?.variacion_margen_puntos !== undefined
              ? `${puntos(anterior.variacion_margen_puntos)} vs. mes anterior`
              : "Sin comparación"
          }
          tono={tonoUtilidad(grupo.margen_neto)}
        />
        <Indicador
          etiqueta="Vs. promedio 3 meses"
          valor={variacion(promedio?.variacion_utilidad)}
          nota={promedio ? `Utilidad media ${dineroCorto(promedio.utilidad)} · ingresos ${variacion(promedio.variacion_ingresos)}` : "Sin meses anteriores"}
          tono={tonoVariacion(promedio?.variacion_utilidad)}
        />
        <Indicador
          etiqueta="Cierre del año"
          valor={proyeccion.cierre_utilidad !== null ? dinero(proyeccion.cierre_utilidad) : "—"}
          tamano="mediano"
          nota={proyeccion.cierre_ingresos !== null ? `Ingresos ${dineroCorto(proyeccion.cierre_ingresos)} · % utilidad ${porcentaje(proyeccion.margen_cierre)}` : "Sin base para estimar"}
          tono={tonoUtilidad(proyeccion.cierre_utilidad)}
        />
      </section>

      <Tarjeta
        titulo="¿Qué decisiones debemos tomar hoy?"
        descripcion="Acciones deducidas de los bloques de abajo, de mayor a menor prioridad. «Ver» baja al bloque; «Pantalla» abre el detalle con este período."
      >
        <ol className="gerencial__decisiones">
          {decisiones.map((decision) => (
            <Decision key={decision.titulo} decision={decision} />
          ))}
        </ol>
      </Tarjeta>

      <Tarjeta
        id="financiero-companias"
        titulo="¿Qué compañía va mal?"
        descripcion="Estado de resultados del mes por compañía, de mayor a menor utilidad. El nombre abre Balance y resultados en esa compañía."
        sinRelleno
      >
        <TablaCompanias companias={companias} periodo={data.periodo} />
      </Tarjeta>

      <Tarjeta
        titulo="Ingresos frente a costos y gastos, mes a mes"
        descripcion="Las columnas atenuadas son el mes en curso (cifra parcial). La diferencia entre las dos barras es la utilidad neta."
      >
        <SerieGrupo data={data} />
      </Tarjeta>

      <section className="gerencial__alertas" aria-label="Problemas que requieren intervención">
        <Tarjeta titulo="Resultados" descripcion="Pérdidas, caídas de utilidad y gastos que crecen más que los ingresos.">
          <ListaAlertas alertas={alertas.filter((a) => ["utilidad_negativa", "caida_utilidad", "gastos_desbordados"].includes(a.tipo))} vacio="Ninguna compañía pierde ni dispara sus gastos." />
        </Tarjeta>
        <Tarjeta titulo="Cartera, proveedores y balance" descripcion="Saldos vencidos, concentración de deuda, liquidez y endeudamiento.">
          <ListaAlertas alertas={alertas.filter((a) => !["utilidad_negativa", "caida_utilidad", "gastos_desbordados", "fuente"].includes(a.tipo))} vacio="Cartera, proveedores y balance dentro de los umbrales." />
        </Tarjeta>
      </section>

      <Tarjeta titulo="¿Qué puede pasar si seguimos así?" descripcion={proyeccion.metodo} className="gerencial__pronostico">
        <div className="rejilla rejilla--indicadores gerencial__pronostico-cifras">
          <Indicador etiqueta="Ingresos acumulados" valor={dinero(proyeccion.acumulado_ingresos)} tamano="mediano" nota={`${proyeccion.meses_reales} meses reales de ${proyeccion.anio}`} />
          <Indicador etiqueta="Utilidad acumulada" valor={dinero(proyeccion.acumulado_utilidad)} tamano="mediano" tono={tonoUtilidad(proyeccion.acumulado_utilidad)} />
          <Indicador etiqueta="Promedio mensual" valor={proyeccion.promedio_mensual_utilidad !== null ? dinero(proyeccion.promedio_mensual_utilidad) : "—"} tamano="mediano" nota={proyeccion.promedio_mensual_ingresos !== null ? `Ingresos ${dineroCorto(proyeccion.promedio_mensual_ingresos)} al mes` : undefined} tono={tonoUtilidad(proyeccion.promedio_mensual_utilidad)} />
          <Indicador etiqueta="Cierre estimado" valor={proyeccion.cierre_utilidad !== null ? dinero(proyeccion.cierre_utilidad) : "—"} tamano="mediano" nota={proyeccion.cierre_ingresos !== null ? `Ingresos ${dineroCorto(proyeccion.cierre_ingresos)} · % utilidad ${porcentaje(proyeccion.margen_cierre)}` : undefined} tono={tonoUtilidad(proyeccion.cierre_utilidad)} />
        </div>
        <ProyeccionGrafica data={data} />
      </Tarjeta>

      <section id="financiero-salud" className="gerencial__rentabilidad" aria-label="Salud financiera">
        <Tarjeta
          id="financiero-cartera"
          titulo="Cartera de clientes"
          descripcion={salud.cartera ? `${numero(salud.cartera.terceros)} clientes con saldo al ${fecha(salud.cartera.fecha_corte)}. Saldos en magnitud, sumando las compañías 3, 4, 6 y 7.` : undefined}
          sinRelleno
        >
          {salud.cartera ? (
            <>
              <div className="rejilla rejilla--indicadores gerencial__salud-cifras">
                <Indicador etiqueta="Cartera total" valor={dinero(salud.cartera.total)} tamano="mediano" nota={`Corriente ${dineroCorto(salud.cartera.corriente)}`} />
                <Indicador etiqueta="Vencida" valor={porcentaje(salud.cartera.porcentaje_vencido)} nota={dinero(salud.cartera.vencido)} tono={Number(salud.cartera.porcentaje_vencido ?? 0) >= 0.3 ? "peligro" : Number(salud.cartera.porcentaje_vencido ?? 0) >= 0.15 ? "aviso" : undefined} />
                <Indicador etiqueta="Más de 90 días" valor={porcentaje(salud.cartera.porcentaje_mas_90)} nota={dinero(salud.cartera.vencido_mas_90)} tono={Number(salud.cartera.porcentaje_mas_90 ?? 0) >= 0.1 ? "peligro" : undefined} />
              </div>
              <TablaTerceros filas={salud.cartera.top_vencidos} vacio="Ningún cliente con saldo vencido." />
            </>
          ) : (
            <Vacio titulo="Cartera no disponible" detalle={salud.cartera_error ?? "SIESA no entregó la cartera."} />
          )}
        </Tarjeta>
        <Tarjeta
          id="financiero-proveedores"
          titulo="Cuentas por pagar a proveedores"
          descripcion={salud.cuentas_por_pagar ? `${numero(salud.cuentas_por_pagar.proveedores)} proveedores con saldo al ${fecha(salud.cuentas_por_pagar.fecha_corte)}.` : undefined}
          sinRelleno
        >
          {salud.cuentas_por_pagar ? (
            <>
              <div className="rejilla rejilla--indicadores gerencial__salud-cifras">
                <Indicador etiqueta="Saldo total" valor={dinero(salud.cuentas_por_pagar.total)} tamano="mediano" />
                <Indicador etiqueta="Vencido" valor={porcentaje(salud.cuentas_por_pagar.porcentaje_vencido)} nota={dinero(salud.cuentas_por_pagar.vencido)} tono={Number(salud.cuentas_por_pagar.porcentaje_vencido ?? 0) >= 0.4 ? "aviso" : undefined} />
                <Indicador etiqueta="Cinco mayores" valor={porcentaje(salud.cuentas_por_pagar.concentracion_top5)} nota="Participación en el saldo" tono={Number(salud.cuentas_por_pagar.concentracion_top5 ?? 0) >= 0.5 ? "aviso" : undefined} />
              </div>
              <TablaTerceros filas={salud.cuentas_por_pagar.top_saldos} vacio="Sin saldos con proveedores." />
            </>
          ) : (
            <Vacio titulo="Cuentas por pagar no disponibles" detalle={salud.cuentas_por_pagar_error ?? "SIESA no entregó los saldos."} />
          )}
        </Tarjeta>
      </section>

      <Tarjeta
        titulo="Balance"
        descripcion={salud.periodo_indicadores ? `Libro mayor local, período ${periodo6(salud.periodo_indicadores)}. Clasificación corriente pendiente de validar con contabilidad.` : "El libro mayor local no tiene cargado este período ni el anterior; cárguelo con cargar_libro_mayor para ver liquidez y endeudamiento."}
      >
        <div className="rejilla rejilla--indicadores">
          <Indicador etiqueta="Liquidez corriente" valor={salud.liquidez_corriente !== null ? numero(salud.liquidez_corriente, 2) : "—"} nota="Activo corriente / pasivo corriente" tono={salud.liquidez_corriente !== null && Number(salud.liquidez_corriente) < 1 ? "peligro" : undefined} />
          <Indicador etiqueta="Endeudamiento" valor={porcentaje(salud.endeudamiento)} nota="Pasivo / activo" tono={salud.endeudamiento !== null && Number(salud.endeudamiento) > 0.7 ? "aviso" : undefined} />
        </div>
      </Tarjeta>
    </>
  );
}

function Decision({ decision }: { decision: DecisionFinanciera }) {
  const severidad = SEVERIDAD[decision.prioridad];
  return (
    <li className="gerencial__decision">
      <Distintivo tono={severidad.tono}>{severidad.etiqueta}</Distintivo>
      <div className="gerencial__decision-texto">
        <strong>{decision.titulo}</strong>
        <span>{decision.detalle}</span>
      </div>
      <div className="gerencial__decision-acciones">
        <button type="button" className="boton boton--pequeno" onClick={() => irAlBloque(BLOQUE_POR_AMBITO[decision.ambito])} title="Bajar al bloque relacionado">
          Ver
        </button>
        {decision.ruta ? (
          <Link className="boton boton--sutil boton--pequeno" to={decision.ruta} title="Abrir la pantalla de detalle">
            Pantalla
          </Link>
        ) : null}
      </div>
    </li>
  );
}

function TablaCompanias({ companias, periodo }: { companias: ResultadoCompania[]; periodo: string }) {
  return (
    <div className="tabla-envoltorio">
      <table className="tabla">
        <thead>
          <tr>
            <th>Compañía</th>
            <th>Estado</th>
            <th className="numero">Ingresos</th>
            <th className="numero">Costos</th>
            <th className="numero">Gastos</th>
            <th className="numero">Utilidad neta</th>
            <th className="numero">% utilidad</th>
            <th className="numero">Part. ingresos</th>
            <th className="numero">Utilidad vs. mes ant.</th>
            <th className="numero">Gastos vs. mes ant.</th>
          </tr>
        </thead>
        <tbody>
          {companias.map((c) => {
            const semaforo = SEMAFORO[c.semaforo];
            return (
              <tr key={c.cia}>
                <th scope="row">
                  <Link to={`/resumen-financiero?periodo=${periodo}&empresa=${c.cia}`} className="enlace" title="Abrir Balance y resultados en esta compañía">
                    {c.nombre}
                  </Link>
                  {c.error ? <span className="tenue"> · {c.error}</span> : null}
                </th>
                <td>
                  <span className={`semaforo semaforo--${semaforo.tono}`} title={semaforo.etiqueta}>
                    <span className="semaforo__simbolo" aria-hidden="true">{semaforo.simbolo}</span>
                    <span>{semaforo.etiqueta}</span>
                  </span>
                </td>
                <td className="numero">{dinero(c.ingresos)}</td>
                <td className="numero">{dinero(c.costos)}</td>
                <td className={`numero${c.gastos_desbordados ? " negativo" : ""}`} title={c.gastos_desbordados ? "Gastos crecen más que los ingresos" : undefined}>{dinero(c.gastos)}</td>
                <td className={`numero${Number(c.utilidad) < 0 ? " negativo" : ""}`}><strong>{dinero(c.utilidad)}</strong></td>
                <td className={`numero${Number(c.margen_neto ?? 0) < 0 ? " negativo" : ""}`}>{porcentaje(c.margen_neto)}</td>
                <td className="numero">{porcentaje(c.participacion_ingresos)}</td>
                <td className="numero">{variacion(c.mes_anterior?.variacion_utilidad)}</td>
                <td className={`numero${c.gastos_desbordados ? " negativo" : ""}`}>{variacion(c.mes_anterior?.variacion_gastos)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function SerieGrupo({ data }: { data: RespuestaInteligenciaFinanciera }) {
  const columnas = useMemo<ColumnaComparada[]>(
    () =>
      data.grupo.serie.map((p) => ({
        clave: p.periodo,
        etiqueta: mes6(p.periodo),
        valor: p.ingresos,
        referencia: String(Number(p.costos) + Number(p.gastos)),
        atenuada: p.parcial,
      })),
    [data.grupo.serie],
  );
  return (
    <ColumnasComparadas
      columnas={columnas}
      titulo="Ingresos y egresos del grupo por mes"
      formatear={dinero}
      etiquetaValor="Ingresos"
      etiquetaReferencia="Costos + gastos"
      notaSinReferencia=""
      mostrarValores
      formatearCifra={millones}
    />
  );
}

function ProyeccionGrafica({ data }: { data: RespuestaInteligenciaFinanciera }) {
  const columnas = useMemo<ColumnaComparada[]>(
    () =>
      data.proyeccion.meses.map((m) => ({
        clave: m.periodo,
        etiqueta: mes6(m.periodo),
        valor: m.ingresos ?? m.ingresos_estimado,
        atenuada: m.ingresos === null,
      })),
    [data.proyeccion.meses],
  );
  return (
    <div className="gerencial__mensual">
      <h3>Ingresos del año: reales y estimados</h3>
      <p className="suave">Las columnas atenuadas son meses estimados al promedio de los últimos tres completos.</p>
      <ColumnasComparadas columnas={columnas} titulo="Ingresos mensuales reales y estimados" formatear={dinero} etiquetaValor="Ingresos" notaSinReferencia="" mostrarValores formatearCifra={millones} />
    </div>
  );
}

function ListaAlertas({ alertas, vacio }: { alertas: AlertaFinanciera[]; vacio: string }) {
  if (alertas.length === 0) return <p className="tenue">{vacio}</p>;
  return (
    <ul className="gerencial__lista">
      {alertas.map((alerta) => {
        const severidad = SEVERIDAD[alerta.severidad];
        return (
          <li key={`${alerta.tipo}-${alerta.clave}`} className="gerencial__alerta">
            <div className="gerencial__alerta-cabecera">
              <strong>{alerta.nombre}</strong>
              <Distintivo tono={severidad.tono}>{alerta.titulo}</Distintivo>
            </div>
            <p className="gerencial__alerta-detalle">{alerta.detalle}</p>
            {alerta.impacto !== null ? <span className="gerencial__alerta-impacto numero">En juego {dinero(alerta.impacto)}</span> : null}
          </li>
        );
      })}
    </ul>
  );
}

function TablaTerceros({ filas, vacio }: { filas: TerceroSaldo[]; vacio: string }) {
  if (filas.length === 0) return <p className="tenue gerencial__salud-vacio">{vacio}</p>;
  return (
    <div className="tabla-envoltorio">
      <table className="tabla tabla--compacta">
        <thead>
          <tr>
            <th>Tercero</th>
            <th>Cía</th>
            <th className="numero">Saldo total</th>
            <th className="numero">Vencido</th>
          </tr>
        </thead>
        <tbody>
          {filas.map((f) => (
            <tr key={`${f.compania}-${f.nit ?? f.nombre}`}>
              <th scope="row">{f.nombre}{f.nit ? <span className="tenue"> · {f.nit}</span> : null}</th>
              <td>{f.compania ?? "—"}</td>
              <td className="numero">{dinero(f.total)}</td>
              <td className="numero">{dinero(f.vencido)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
