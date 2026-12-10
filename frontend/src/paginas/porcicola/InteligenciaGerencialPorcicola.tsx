import { useMemo } from "react";
import { Link } from "react-router-dom";

import { Distintivo, Tarjeta, Vacio } from "@/componentes/comunes";
import type { Tono } from "@/componentes/comunes";
import { Indicador } from "@/componentes/indicadores";
import { COLORES, GRANJAS, etiquetaPeriodo, fmt, granjaDeAlerta, mesAnterior, mesCorto } from "@/componentes/porcicola/base";
import type { Semaforo } from "@/componentes/porcicola/base";
import { Grafico, opcionLineas } from "@/componentes/porcicola/Grafico";
import { inteligenciaDe } from "@/componentes/porcicola/inteligencia";
import type {
  Decision,
  EstadoGranja,
  Evaluacion,
  LoteEvaluado,
  Prioridad,
  Proyeccion,
} from "@/componentes/porcicola/inteligencia";
import { ListaAlertas, Pastilla, useTablero } from "@/componentes/porcicola/tablero";

const ESTADO: Record<EstadoGranja, { titulo: string; tono: Tono }> = {
  bien: { titulo: "La producción va bien", tono: "exito" },
  atencion: { titulo: "La producción necesita atención", tono: "aviso" },
  critico: { titulo: "La producción está en situación crítica", tono: "peligro" },
  sin_datos: { titulo: "Sin indicadores en este período", tono: "neutro" },
};

const PRIORIDAD: Record<Prioridad, { etiqueta: string; tono: Tono }> = {
  alta: { etiqueta: "Alta", tono: "peligro" },
  media: { etiqueta: "Media", tono: "aviso" },
  baja: { etiqueta: "Baja", tono: "neutro" },
};

const TONO: Record<Semaforo, "exito" | "aviso" | "peligro" | undefined> = {
  ok: "exito",
  warn: "aviso",
  bad: "peligro",
  na: undefined,
};

function irAlBloque(id: string) {
  const bloque = document.getElementById(id);
  if (!bloque) return;
  bloque.scrollIntoView({ behavior: "smooth", block: "start" });
  bloque.classList.add("gerencial__bloque--resaltado");
  window.setTimeout(() => bloque.classList.remove("gerencial__bloque--resaltado"), 1800);
}

const conBusqueda = (ruta: string) => {
  const [camino = "", consulta = ""] = ruta.split("?");
  const actual = new URLSearchParams(window.location.search);
  for (const [k, v] of new URLSearchParams(consulta)) actual.set(k, v);
  const texto = actual.toString();
  return { pathname: camino, search: texto ? `?${texto}` : "" };
};

export function InteligenciaGerencialPorcicola() {
  const { datos, filtros } = useTablero();
  const granja = GRANJAS.includes(filtros.unidad) ? filtros.unidad : "total";
  const nombreGranja = granja === "total" ? null : (datos.unidades[granja as keyof typeof datos.unidades]?.nombre ?? granja);
  const etiqueta = `${etiquetaPeriodo(filtros.periodo, datos)}${nombreGranja ? ` · ${nombreGranja}` : ""}`;
  const ig = useMemo(
    () => inteligenciaDe(datos, filtros.periodo, etiqueta, granja),
    [datos, filtros.periodo, etiqueta, granja],
  );
  const estado = ESTADO[ig.diagnostico.estado];
  const previo = mesAnterior(filtros.periodo, datos);
  const operativas = datos.alertas.filter(
    (a) => granja === "total" || granjaDeAlerta(a.titulo, datos) === granja,
  );
  const calidad = datos.calidad.anomalias.filter((a) => a.nivel !== "ok");
  const { conteo } = ig.diagnostico;

  return (
    <>
      <section
        className={`gerencial__estado gerencial__estado--${estado.tono}`}
        aria-label="Estado general"
      >
        <div className="gerencial__estado-texto">
          <p className="inteligencia__eyebrow">
            ¿Cómo está la granja? · {etiqueta} · datos hasta {datos.datos_hasta ?? "—"}
          </p>
          <h2>{estado.titulo}</h2>
          <p className="gerencial__titular">{ig.diagnostico.titular}</p>
        </div>
        <ul className="gerencial__motivos" aria-label="Por qué">
          {ig.diagnostico.motivos.map((motivo) => (
            <li key={motivo}>{motivo}</li>
          ))}
        </ul>
      </section>

      <section className="rejilla rejilla--indicadores" aria-label="Resumen del período">
        <Indicador
          etiqueta="Fuera de meta"
          valor={conteo.bad}
          nota="Indicadores por fuera de la franja de tolerancia"
          tono={conteo.bad > 0 ? "peligro" : "exito"}
          alHacerClic={() => irAlBloque("porc-incumplimientos")}
        />
        <Indicador
          etiqueta="En tolerancia"
          valor={conteo.warn}
          nota="Cerca de la meta, sin alcanzarla"
          tono={conteo.warn > 0 ? "aviso" : undefined}
          alHacerClic={() => irAlBloque("porc-incumplimientos")}
        />
        <Indicador
          etiqueta="En meta"
          valor={conteo.ok}
          nota={`${conteo.na} sin dato o sin meta en el período`}
          tono={conteo.ok > 0 && conteo.bad === 0 ? "exito" : undefined}
        />
        {ig.proyeccion.incluyeCria ? (
          <Indicador
            etiqueta="Destetados"
            valor={fmt(ig.proyeccion.destetadosAcumulado, 0)}
            tamano="mediano"
            nota={
              ig.proyeccion.destetadosMes !== null
                ? `${fmt(ig.proyeccion.destetadosMes, 0)} por mes en los últimos cerrados`
                : "Acumulado del año"
            }
          />
        ) : null}
        {ig.proyeccion.incluyeCeba ? (
          <Indicador
            etiqueta="Vendidos a planta"
            valor={fmt(ig.proyeccion.vendidosAcumulado, 0)}
            tamano="mediano"
            nota={`${fmt(ig.proyeccion.kgAcumulado, 0)} kg en el año`}
          />
        ) : null}
        <Indicador
          etiqueta="Lotes a revisar"
          valor={ig.peoresLotes.length}
          nota="Lotes cerrados del período con GDP, CA o mortalidad fuera de meta"
          tono={ig.peoresLotes.some((l) => l.global === "bad") ? "peligro" : ig.peoresLotes.length ? "aviso" : undefined}
          alHacerClic={() => irAlBloque("porc-lotes")}
        />
      </section>

      <Tarjeta
        titulo="¿Qué decisiones debemos tomar hoy?"
        descripcion="Acciones deducidas de los indicadores y metas de este período, de mayor a menor prioridad. «Ver» baja al bloque con las cifras; «Pantalla» abre la vista de detalle."
      >
        <ol className="gerencial__decisiones">
          {ig.decisiones.map((decision) => (
            <FilaDecision key={decision.titulo} decision={decision} />
          ))}
        </ol>
      </Tarjeta>

      <Tarjeta
        id="porc-incumplimientos"
        titulo="¿Qué indicadores incumplen su meta?"
        descripcion={`Indicadores de Cría, Precebo y Ceba en amarillo o rojo frente a la meta de Parametrización, ordenados por cuánto se salen de su tolerancia. ${previo ? `La tendencia compara con ${mesCorto(previo)}.` : "En el acumulado anual no hay mes anterior con el que comparar."}`}
        sinRelleno
      >
        <Incumplimientos filas={ig.incumplimientos} previo={previo} />
      </Tarjeta>

      <section className="gerencial__alertas" aria-label="Alertas">
        <Tarjeta
          id="porc-alertas"
          titulo="Alertas operativas"
          descripcion={`Lo que el tablero marca sobre el último mes cerrado y los lotes del año. ${operativas.length} en total.`}
        >
          <ListaAlertas alertas={operativas} />
        </Tarjeta>
        <Tarjeta
          id="porc-calidad"
          titulo="Calidad del registro en Agriness"
          descripcion={`Anomalías de captura que restan confianza a los indicadores. ${calidad.length} abiertas.`}
        >
          {calidad.length ? (
            <ListaAlertas alertas={calidad} />
          ) : (
            <p className="tenue">El registro en Agriness está completo y a tiempo.</p>
          )}
        </Tarjeta>
      </section>

      <Tarjeta
        titulo="¿Qué puede pasar si seguimos así?"
        descripcion="Cierre del año estimado con el ritmo de los tres últimos meses cerrados aplicado a los meses que faltan. El potencial es lo que daría el plantel actual a la meta de D/H/A."
        className="gerencial__pronostico"
      >
        <Pronostico p={ig.proyeccion} />
      </Tarjeta>

      <Tarjeta
        id="porc-lotes"
        titulo="Lotes cerrados que piden explicación"
        descripcion="Lotes evaluables cerrados en el período con GDP, CA o mortalidad fuera de la meta de su fase; primero los que fallan en más frentes. El lote abre su fase filtrada en la unidad."
        sinRelleno
      >
        <PeoresLotes filas={ig.peoresLotes} />
      </Tarjeta>
    </>
  );
}

function FilaDecision({ decision }: { decision: Decision }) {
  const prioridad = PRIORIDAD[decision.prioridad];
  return (
    <li className="gerencial__decision">
      <Distintivo tono={prioridad.tono}>{prioridad.etiqueta}</Distintivo>
      <div className="gerencial__decision-texto">
        <strong>{decision.titulo}</strong>
        <span>{decision.detalle}</span>
      </div>
      <div className="gerencial__decision-acciones">
        <button
          type="button"
          className="boton boton--pequeno"
          onClick={() => irAlBloque(decision.bloque)}
          title="Bajar al bloque con las cifras"
        >
          Ver
        </button>
        {decision.ruta ? (
          <Link
            className="boton boton--sutil boton--pequeno"
            to={conBusqueda(decision.ruta)}
            title="Abrir la vista de detalle con este período"
          >
            Pantalla
          </Link>
        ) : null}
      </div>
    </li>
  );
}

function Tendencia({ e }: { e: Evaluacion }) {
  if (e.valor === null || e.anterior === null) return <span className="suave">—</span>;
  const d = e.valor - e.anterior;
  if (d === 0) return <span className="suave">→ igual</span>;
  const mejora = e.meta.mayor ? d > 0 : d < 0;
  return (
    <span className={`porcicola__delta porcicola__delta--${mejora ? "ok" : "bad"}`}>
      {d > 0 ? "▲" : "▼"} {fmt(Math.abs(d), e.decimales)}
    </span>
  );
}

function Incumplimientos({ filas, previo }: { filas: Evaluacion[]; previo: string | null }) {
  if (filas.length === 0) {
    return (
      <Vacio
        titulo="Ningún indicador en amarillo o rojo"
        detalle="Todos los que tienen meta y dato en el período están dentro de ella."
      />
    );
  }
  return (
    <div className="tabla-envoltorio">
      <table className="tabla">
        <thead>
          <tr>
            <th>Área</th>
            <th>Indicador</th>
            <th className="numero">Valor</th>
            <th className="numero">Meta</th>
            <th className="numero">Desvío</th>
            <th className="numero">Tolerancia</th>
            <th className="numero">{previo ? `Vs. ${mesCorto(previo)}` : "Tendencia"}</th>
            <th>Estado</th>
          </tr>
        </thead>
        <tbody>
          {filas.map((e) => (
            <tr key={e.clave}>
              <td className="suave">{e.area}</td>
              <th scope="row">
                <Link to={conBusqueda(e.ruta)} className="enlace" title="Abrir la vista de detalle">
                  {e.indicador}
                </Link>
              </th>
              <td className={`numero porcicola__celda--${e.estado}`}>
                <strong>
                  {fmt(e.valor, e.decimales)}
                  {e.unidad ? ` ${e.unidad}` : ""}
                </strong>
              </td>
              <td className="numero">
                {e.meta.mayor ? "≥ " : "≤ "}
                {fmt(e.meta.meta, e.decimales)}
              </td>
              <td className="numero">
                <strong>
                  {e.meta.mayor ? "−" : "+"}
                  {fmt(e.desvio, e.decimales)}
                </strong>
              </td>
              <td className="numero suave">± {fmt(e.meta.tol, e.decimales)}</td>
              <td className="numero">
                <Tendencia e={e} />
              </td>
              <td>
                <Pastilla estado={e.estado} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Pronostico({ p }: { p: Proyeccion }) {
  const brecha =
    p.destetadosCierre !== null && p.destetadosPotencial !== null
      ? p.destetadosPotencial - p.destetadosCierre
      : null;
  return (
    <>
      <div className="rejilla rejilla--indicadores gerencial__pronostico-cifras">
        {p.incluyeCria ? (
          <>
            <Indicador
              etiqueta="Destetados · cierre estimado"
              valor={fmt(p.destetadosCierre, 0)}
              tamano="mediano"
              nota={
                p.mesesCerrados.length
                  ? `${fmt(p.destetadosAcumulado, 0)} a la fecha · ${p.mesesRestantes} meses por cerrar`
                  : "Sin meses cerrados para estimar"
              }
            />
            <Indicador
              etiqueta="Destetados · potencial a meta"
              valor={fmt(p.destetadosPotencial, 0)}
              tamano="mediano"
              nota={
                brecha !== null
                  ? brecha > 0
                    ? `${fmt(brecha, 0)} destetados por debajo del potencial del plantel`
                    : "El ritmo actual alcanza el potencial del plantel"
                  : "Madres activas × meta de D/H/A"
              }
              tono={brecha !== null ? (brecha > 0 ? "aviso" : "exito") : undefined}
            />
          </>
        ) : null}
        {p.incluyeCeba ? (
          <>
            <Indicador
              etiqueta="Vendidos a planta · cierre"
              valor={fmt(p.vendidosCierre, 0)}
              tamano="mediano"
              nota={`${fmt(p.vendidosAcumulado, 0)} a la fecha${p.vendidosMes !== null ? ` · ${fmt(p.vendidosMes, 0)} por mes` : ""}`}
            />
            <Indicador
              etiqueta="Kilos a planta · cierre"
              valor={fmt(p.kgCierre, 0)}
              tamano="mediano"
              nota={`${fmt(p.kgAcumulado, 0)} kg a la fecha`}
            />
          </>
        ) : null}
      </div>
      {!p.incluyeCria && !p.incluyeCeba ? (
        <p className="tenue">Esta granja no desteta ni vende a planta: su proyección se lee en Precebo.</p>
      ) : null}
      <Grafico
        alto={280}
        opcion={opcionLineas(
          p.serie.map((s) => (s.enCurso ? `${mesCorto(s.mes)} (en curso)` : mesCorto(s.mes))),
          [
            ...(p.incluyeCria
              ? [{ name: "Destetados", data: p.serie.map((s) => s.destetados), color: COLORES.marca }]
              : []),
            ...(p.incluyeCeba
              ? [{ name: "Vendidos a planta", data: p.serie.map((s) => s.vendidos), color: COLORES.verde }]
              : []),
          ],
          [{ scale: true }],
          [
            ...(p.incluyeCria && p.destetadosMes !== null
              ? [{ name: "ritmo destete", y: Math.round(p.destetadosMes), color: COLORES.marca }]
              : []),
            ...(p.incluyeCeba && p.vendidosMes !== null
              ? [{ name: "ritmo venta", y: Math.round(p.vendidosMes), color: COLORES.verde }]
              : []),
          ],
        )}
      />
    </>
  );
}

function PeoresLotes({ filas }: { filas: LoteEvaluado[] }) {
  if (filas.length === 0) {
    return (
      <Vacio
        titulo="Ningún lote cerrado fuera de meta"
        detalle="Los lotes evaluables cerrados en el período cumplen GDP, CA y mortalidad."
      />
    );
  }
  return (
    <div className="tabla-envoltorio">
      <table className="tabla tabla--compacta porcicola__tabla">
        <thead>
          <tr>
            <th>Lote</th>
            <th>Área</th>
            <th>Cierre</th>
            <th className="numero">Animales</th>
            <th className="numero">Días</th>
            <th className="numero">GDP</th>
            <th className="numero">CA</th>
            <th className="numero">% Mort.</th>
            <th>Estado</th>
          </tr>
        </thead>
        <tbody>
          {filas.map((f) => (
            <tr key={f.lote.uuid}>
              <th scope="row">
                <Link to={conBusqueda(f.ruta)} className="enlace" title="Abrir la fase filtrada en la unidad">
                  {f.lote.lote}
                </Link>
              </th>
              <td>{f.area}</td>
              <td className="suave">{f.lote.mes_cierre ? mesCorto(f.lote.mes_cierre) : "—"}</td>
              <td className="numero">{fmt(f.lote.entradas, 0)}</td>
              <td className="numero">{fmt(f.lote.dias, 0)}</td>
              <td className={`numero porcicola__celda--${f.gdp}`}>{fmt(f.lote.gdp, 0)}</td>
              <td className={`numero porcicola__celda--${f.ca}`}>{fmt(f.lote.ca, 2)}</td>
              <td className={`numero porcicola__celda--${f.mort}`}>{fmt(f.lote.pct_mortalidad, 1)}</td>
              <td>
                <Pastilla estado={f.global} texto={TONO[f.global] === "peligro" ? "Crítico" : "Atención"} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
