import { NavLink, Outlet, useLocation } from "react-router-dom";

import { useTableroPorcicola } from "@/api/consultasPorcicola";
import { AvisoError, Cargando, Vacio } from "@/componentes/comunes";
import { etiquetaPeriodo, mesCorto, mesesDe } from "@/componentes/porcicola/base";
import { ProveedorTablero, useTablero } from "@/componentes/porcicola/tablero";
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
  const { datos, filtros, cambiar } = useTablero();
  const { pathname } = useLocation();
  const meses = [...mesesDe(datos)].reverse();
  const mesActual = datos.generado.slice(0, 7);
  const vistaLotes = pathname.endsWith("/precebo") || pathname.endsWith("/ceba");
  const fase = pathname.endsWith("/precebo") ? "precebo" : "ceba";
  const unidades: string[] =
    fase === "precebo" ? ["total", "ucc", "magua"] : ["total", "gloria", "magua"];

  return (
    <>
      <section className="inteligencia__encabezado porcicola__encabezado">
        <div>
          <p className="inteligencia__eyebrow">Producción porcina · Agriness S4 Farm</p>
          <h2>Dashboard gerencial · {etiquetaPeriodo(filtros.periodo, datos)}</h2>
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
        {vistaLotes ? (
          <label className="filtros__campo">
            <span>Unidad</span>
            <select
              className="campo__control"
              value={unidades.includes(filtros.unidad) ? filtros.unidad : "total"}
              onChange={(e) => cambiar("unidad", e.target.value === "total" ? "" : e.target.value)}
            >
              {unidades.map((u) => (
                <option key={u} value={u}>
                  {u === "total" ? "Todas las unidades" : (datos.unidades[u as keyof typeof datos.unidades]?.nombre ?? u)}
                </option>
              ))}
            </select>
          </label>
        ) : null}
      </section>
    </>
  );
}
