import { useMemo } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";

import { useTableroPorcicola } from "@/api/consultasPorcicola";
import type { FasePorcicola } from "@/api/tiposPorcicola";
import { AvisoError, Cargando, Vacio } from "@/componentes/comunes";
import {
  FASES_POR_GRANJA,
  GRANJAS,
  catalogoLotes,
  etiquetaPeriodo,
  loteElegido,
  mesCorto,
  mesesDe,
} from "@/componentes/porcicola/base";
import { FichaLote, ProveedorTablero, useTablero } from "@/componentes/porcicola/tablero";
import { fechaHora } from "@/utilidades/formato";

const VISTAS = [
  { ruta: "/", etiqueta: "Ejecutiva" },
  { ruta: "/inteligencia-gerencial", etiqueta: "Inteligencia gerencial" },
  { ruta: "/cria", etiqueta: "Cría (UCC)" },
  { ruta: "/precebo", etiqueta: "Precebo" },
  { ruta: "/ceba", etiqueta: "Ceba" },
  { ruta: "/alertas", etiqueta: "Alertas y calidad de datos" },
];

/**
 * Marco común de las cinco vistas del tablero porcino: una sola carga del JSON,
 * pestañas, filtros compartidos (período, comparación y, en Precebo/Ceba,
 * unidad) y el sello de frescura. Las vistas se pintan dentro con `Outlet`.
 */
export function TableroPorcicola() {
  const { data, isLoading, error } = useTableroPorcicola();
  return (
    <div className="pila">
      <AvisoError error={error} />
      {isLoading ? <Cargando texto="Cargando tablero de producción…" /> : null}
      {data && !data.disponible ? (
        <Vacio titulo="Sin datos de Agriness todavía" detalle={data.mensaje} />
      ) : null}
      {data?.payload ? (
        <ProveedorTablero datos={data.payload}>
          <Cabecera generadoEn={data.generado_en} />
          <Outlet />
        </ProveedorTablero>
      ) : null}
    </div>
  );
}

function Cabecera({ generadoEn }: { generadoEn: string | null }) {
  const { datos, filtros, cambiar, cambiarVarios } = useTablero();
  const { pathname } = useLocation();
  const meses = [...mesesDe(datos)].reverse();
  const mesActual = datos.generado.slice(0, 7);
  const faseVista: FasePorcicola | null = pathname.endsWith("/precebo")
    ? "precebo"
    : pathname.endsWith("/ceba")
      ? "ceba"
      : null;
  const granja = GRANJAS.includes(filtros.unidad) ? filtros.unidad : "total";
  const catalogo = useMemo(() => catalogoLotes(datos), [datos]);
  const lotes = catalogo.filter(
    (l) =>
      (granja === "total" || l.ficha.unidad === granja) && (faseVista === null || l.fase === faseVista),
  );
  const lote = loteElegido(datos, filtros);
  const elegirGranja = (valor: string) => {
    const quitarLote = lote !== null && valor !== "total" && lote.ficha.unidad !== valor;
    cambiarVarios({ unidad: valor === "total" ? "" : valor, ...(quitarLote ? { lote: "" } : {}) });
  };

  return (
    <>
      <section className="inteligencia__encabezado porcicola__encabezado">
        <div>
          <p className="inteligencia__eyebrow">Producción porcina · Agriness S4 Farm</p>
          <h2>
            Dashboard gerencial · {etiquetaPeriodo(filtros.periodo, datos)}
            {granja !== "total" ? ` · ${datos.unidades[granja as keyof typeof datos.unidades]?.nombre ?? granja}` : ""}
          </h2>
          <p className="suave">
            Datos Agriness hasta <strong>{datos.datos_hasta ?? "—"}</strong> · construido{" "}
            {generadoEn ? fechaHora(generadoEn) : datos.generado}. Agriness consolida a D-1; las
            metas son las de Parametrización.
          </p>
        </div>
      </section>

      <nav className="porcicola__pestanas" aria-label="Vistas del tablero">
        {VISTAS.map((v) => (
          <NavLink
            key={v.ruta}
            to={{ pathname: v.ruta, search: window.location.search }}
            end={v.ruta === "/"}
            className={({ isActive }) =>
              `porcicola__pestana${isActive ? " porcicola__pestana--activa" : ""}`
            }
          >
            {v.etiqueta}
          </NavLink>
        ))}
      </nav>

      <section className="filtros" aria-label="Filtros del tablero">
        <label className="filtros__campo">
          <span>Período</span>
          <select
            className="campo__control"
            value={filtros.periodo}
            onChange={(e) => cambiar("periodo", e.target.value)}
          >
            <option value="anual">{etiquetaPeriodo("anual", datos)}</option>
            {meses.map((m) => (
              <option key={m} value={m}>
                {mesCorto(m)}
                {m === mesActual ? " (en curso)" : ""}
              </option>
            ))}
          </select>
        </label>
        <label className="filtros__campo">
          <span>Comparar con</span>
          <select
            className="campo__control"
            value={filtros.comparar}
            onChange={(e) => cambiar("comparar", e.target.value)}
          >
            <option value="meta">Meta</option>
            <option value="prev">Mes anterior</option>
          </select>
        </label>
        <label className="filtros__campo">
          <span>Granja</span>
          <select className="campo__control" value={granja} onChange={(e) => elegirGranja(e.target.value)}>
            <option value="total">Todas las granjas</option>
            {GRANJAS.map((g) => {
              const u = datos.unidades[g as keyof typeof datos.unidades];
              const fases = (FASES_POR_GRANJA[g] ?? []).map((f) => (f === "precebo" ? "precebo" : "ceba"));
              return (
                <option key={g} value={g}>
                  {u?.nombre ?? g} · {g === "ucc" ? "cría y precebo" : fases.join(" y ")}
                </option>
              );
            })}
          </select>
        </label>
        <label className="filtros__campo">
          <span>Lote</span>
          <select
            className="campo__control"
            value={lote && lotes.some((l) => l.ficha.uuid === lote.ficha.uuid) ? lote.ficha.uuid : ""}
            onChange={(e) => cambiar("lote", e.target.value)}
          >
            <option value="">Todos los lotes ({lotes.length})</option>
            {lotes.map((l) => (
              <option key={l.ficha.uuid} value={l.ficha.uuid}>
                {l.ficha.lote} · {l.fase === "precebo" ? "Precebo" : "Ceba"}{" "}
                {l.ficha.unidad ? (datos.unidades[l.ficha.unidad]?.corto ?? "") : ""} ·{" "}
                {l.ficha.fecha_entrada ?? "s/f"} · {l.ficha.transito ? "tránsito" : l.ficha.estado.toLowerCase()}
              </option>
            ))}
          </select>
        </label>
      </section>

      {lote ? <FichaLote lote={lote} /> : null}
    </>
  );
}
