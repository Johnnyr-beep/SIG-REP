import { createContext, useContext, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { useSearchParams } from "react-router-dom";

import type { DatosTablero, MetaTablero } from "@/api/tiposPorcicola";
import { Dialogo } from "@/componentes/comunes";
import { Indicador } from "@/componentes/indicadores";

import { COLORES, fmt, mesAnterior, mesCorto, mesesDe, semaforo } from "./base";
import type { Comparacion, DefTarjeta, FiltrosTablero, Semaforo } from "./base";
import { Grafico } from "./Grafico";

// ── Contexto ─────────────────────────────────────────────────────────────────

export interface Detalle {
  titulo: string;
  fuente: string;
  claveMeta: string | null;
  decimales: number;
  /** Serie mensual a dibujar: [mes, valor]. */
  serie: [string, number | null][];
}

interface Contexto {
  datos: DatosTablero;
  filtros: FiltrosTablero;
  cambiar: (clave: keyof FiltrosTablero, valor: string) => void;
  abrirDetalle: (detalle: Detalle) => void;
}

const ContextoTablero = createContext<Contexto | null>(null);

export function useTablero(): Contexto {
  const ctx = useContext(ContextoTablero);
  if (!ctx) throw new Error("useTablero fuera de ProveedorTablero");
  return ctx;
}

export function ProveedorTablero({ datos, children }: { datos: DatosTablero; children: ReactNode }) {
  const [parametros, setParametros] = useSearchParams();
  const [detalle, setDetalle] = useState<Detalle | null>(null);
  const filtros = useMemo<FiltrosTablero>(
    () => ({
      periodo: parametros.get("periodo") ?? "anual",
      comparar: (parametros.get("comparar") as Comparacion | null) ?? "meta",
      unidad: parametros.get("unidad") ?? "total",
    }),
    [parametros],
  );
  const cambiar = (clave: keyof FiltrosTablero, valor: string) => {
    const siguientes = new URLSearchParams(parametros);
    if (valor) siguientes.set(clave, valor);
    else siguientes.delete(clave);
    setParametros(siguientes, { replace: true });
  };
  const valor = useMemo(
    () => ({ datos, filtros, cambiar, abrirDetalle: setDetalle }),
    // `cambiar` depende solo de `parametros`, ya cubiertos por `filtros`.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [datos, filtros],
  );
  return (
    <ContextoTablero.Provider value={valor}>
      {children}
      <DialogoDetalle detalle={detalle} metas={datos.metas} onCerrar={() => setDetalle(null)} />
    </ContextoTablero.Provider>
  );
}

// ── Tarjeta KPI ──────────────────────────────────────────────────────────────

const TONO: Record<Semaforo, "exito" | "aviso" | "peligro" | undefined> = {
  ok: "exito",
  warn: "aviso",
  bad: "peligro",
  na: undefined,
};

/**
 * Tarjeta de indicador con semáforo frente a la meta y comparación opcional
 * con el mes anterior. Clic → tendencia mensual en un diálogo.
 */
export function TarjetaKpi({
  titulo,
  valor,
  unidad,
  claveMeta,
  decimales,
  fuente,
  anterior,
  serie,
}: {
  titulo: string;
  valor: number | null | undefined;
  unidad: string;
  claveMeta: string | null;
  decimales: number;
  fuente: string;
  anterior?: number | null;
  serie: [string, number | null][];
}) {
  const { datos, filtros, abrirDetalle } = useTablero();
  const meta = claveMeta ? datos.metas[claveMeta] : undefined;
  const estado = semaforo(valor, meta);
  const previo = mesAnterior(filtros.periodo, datos);
  let delta: ReactNode = null;
  if (filtros.comparar === "prev" && anterior != null && valor != null) {
    const d = valor - anterior;
    const bien = meta ? (meta.mayor ? d >= 0 : d <= 0) : true;
    delta = (
      <span className={`porcicola__delta porcicola__delta--${d === 0 ? "igual" : bien ? "ok" : "bad"}`}>
        {d === 0 ? "→" : d > 0 ? "▲" : "▼"} {fmt(Math.abs(d), decimales)}
        {previo ? ` vs ${mesCorto(previo)}` : ""}
      </span>
    );
  } else if (filtros.comparar === "meta" && meta && valor != null) {
    const d = valor - meta.meta;
    delta = (
      <span className={`porcicola__delta porcicola__delta--${estado}`}>
        {d > 0 ? "+" : ""}
        {fmt(d, decimales)} vs meta
      </span>
    );
  }
  const esAgriness = fuente.startsWith("A:");
  return (
    <Indicador
      etiqueta={esAgriness ? `${titulo} (A)` : titulo}
      valor={
        <>
          {fmt(valor, decimales)}
          {unidad ? <small className="porcicola__unidad"> {unidad}</small> : null}
        </>
      }
      tono={TONO[estado]}
      tamano="mediano"
      nota={
        <span className="porcicola__nota">
          {delta ?? <span />}
          {meta ? <span className="porcicola__meta">meta {fmt(meta.meta, decimales)}</span> : null}
        </span>
      }
      alHacerClic={() => abrirDetalle({ titulo, fuente, claveMeta, decimales, serie })}
    />
  );
}

/** Fila de tarjetas de Cría a partir de las definiciones compartidas. */
export function TarjetasCria({
  defs,
  actual,
  anterior,
}: {
  defs: DefTarjeta[];
  actual: Record<string, number | null>;
  anterior: Record<string, number | null> | null;
}) {
  const { datos } = useTablero();
  const meses = mesesDe(datos);
  return (
    <section className="rejilla rejilla--indicadores porcicola__kpis">
      {defs.map(([titulo, clave, unidad, claveMeta, decimales, fuente]) => (
        <TarjetaKpi
          key={clave}
          titulo={titulo}
          valor={actual[clave]}
          unidad={unidad}
          claveMeta={claveMeta}
          decimales={decimales}
          fuente={fuente}
          anterior={anterior ? anterior[clave] : null}
          serie={meses.map((m) => [m, datos.cria.mensual[m]?.[clave] ?? null])}
        />
      ))}
    </section>
  );
}

// ── Detalle (drill-down) ─────────────────────────────────────────────────────

function DialogoDetalle({
  detalle,
  metas,
  onCerrar,
}: {
  detalle: Detalle | null;
  metas: Record<string, MetaTablero>;
  onCerrar: () => void;
}) {
  const meta = detalle?.claveMeta ? metas[detalle.claveMeta] : undefined;
  const x = detalle?.serie.map(([m]) => mesCorto(m)) ?? [];
  return (
    <Dialogo abierto={detalle !== null} titulo={detalle?.titulo ?? ""} onCerrar={onCerrar} ancho>
      {detalle ? (
        <>
          <p className="suave">Fuente: {detalle.fuente || "cálculo propio"} · serie mensual</p>
          <Grafico
            alto={320}
            opcion={{
              tooltip: { trigger: "axis" },
              grid: { left: 50, right: 20, bottom: 30, top: 20 },
              xAxis: { type: "category", data: x },
              yAxis: { scale: true },
              series: [
                {
                  name: detalle.titulo,
                  type: "line",
                  smooth: true,
                  connectNulls: true,
                  data: detalle.serie.map(([, v]) => v),
                  color: COLORES.marca,
                  areaStyle: { opacity: 0.08 },
                  label: {
                    show: true,
                    fontSize: 10,
                    formatter: (p: { value: unknown }) =>
                      p.value == null ? "" : fmt(Number(p.value), detalle.decimales),
                  },
                },
                ...(meta
                  ? [
                      {
                        name: "Meta",
                        type: "line" as const,
                        data: x.map(() => meta.meta),
                        lineStyle: { type: "dashed" as const },
                        symbol: "none",
                        color: COLORES.gris,
                      },
                    ]
                  : []),
              ],
            }}
          />
        </>
      ) : null}
    </Dialogo>
  );
}

// ── Piezas pequeñas ──────────────────────────────────────────────────────────

export function Pastilla({ estado, texto }: { estado: Semaforo; texto?: string }) {
  const etiqueta =
    texto ?? (estado === "ok" ? "En meta" : estado === "warn" ? "Atención" : estado === "bad" ? "Crítico" : "s/d");
  return <span className={`semaforo semaforo--${TONO[estado] ?? "neutro"}`}>{etiqueta}</span>;
}

export function ListaAlertas({ alertas }: { alertas: { nivel: string; titulo: string; detalle: string }[] }) {
  if (!alertas.length) return <p className="suave porcicola__sin-alertas">Sin alertas</p>;
  return (
    <ul className="porcicola__alertas">
      {alertas.map((a, i) => (
        <li key={`${a.titulo}-${i}`} className={`porcicola__alerta porcicola__alerta--${a.nivel}`}>
          <span className="porcicola__alerta-icono" aria-hidden="true">
            {a.nivel === "bad" ? "!" : a.nivel === "ok" ? "✓" : "▲"}
          </span>
          <div>
            <strong>{a.titulo}</strong>
            {a.detalle ? <span className="suave">{a.detalle}</span> : null}
          </div>
        </li>
      ))}
    </ul>
  );
}

export function PuntoUnidad({ unidad }: { unidad: string | null }) {
  const color = unidad === "ucc" ? COLORES.marca : unidad === "magua" ? COLORES.azul : COLORES.verde;
  return <span className="porcicola__punto" style={{ background: color }} aria-hidden="true" />;
}
