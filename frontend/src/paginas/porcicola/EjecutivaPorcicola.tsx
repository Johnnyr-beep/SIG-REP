import { Tarjeta } from "@/componentes/comunes";
import {
  COLORES,
  CRIA_EJECUTIVA,
  FASES_POR_GRANJA,
  GRANJAS,
  bloqueCria,
  bloqueCriaAnterior,
  bloqueLotes,
  etiquetaPeriodo,
  faseUnidad,
  fmt,
  granjaDeAlerta,
  granjaIncluye,
  mesAnterior,
  mesCorto,
  mesesDe,
  peorSemaforo,
  semaforo,
} from "@/componentes/porcicola/base";
import type { Semaforo } from "@/componentes/porcicola/base";
import { Grafico, opcionLineas } from "@/componentes/porcicola/Grafico";
import {
  ListaAlertas,
  Pastilla,
  PuntoUnidad,
  TarjetaKpi,
  TarjetasCria,
  useTablero,
} from "@/componentes/porcicola/tablero";

type Fase = "precebo" | "ceba";

export function EjecutivaPorcicola() {
  const { datos, filtros } = useTablero();
  const granja = GRANJAS.includes(filtros.unidad) ? filtros.unidad : "total";
  const verCria = granja === "total" || granja === "ucc";
  const c = bloqueCria(filtros.periodo, datos);
  const p = bloqueCriaAnterior(filtros.periodo, datos);
  const previo = mesAnterior(filtros.periodo, datos);
  const meses = mesesDe(datos);

  const bloque = (f: Fase, u: string) => bloqueLotes(datos, f, u, filtros.periodo);
  const bloquePrevio = (f: Fase, u: string) =>
    previo ? (faseUnidad(datos, f, u).mensual[previo] ?? {}) : null;
  const serieLote = (f: Fase, u: string, clave: string): [string, number | null][] => {
    const mensual = faseUnidad(datos, f, u).mensual;
    return Object.keys(mensual)
      .sort()
      .map((m) => [m, mensual[m]?.[clave] ?? null]);
  };

  const tarjetaLote = (
    titulo: string,
    f: Fase,
    u: string,
    clave: string,
    unidad: string,
    claveMeta: string,
    decimales: number,
  ) => (
    <TarjetaKpi
      key={titulo}
      titulo={titulo}
      valor={bloque(f, u)[clave]}
      unidad={unidad}
      claveMeta={claveMeta}
      decimales={decimales}
      fuente={`lotes evaluables ${f} ${u}`}
      anterior={bloquePrevio(f, u)?.[clave] ?? null}
      serie={serieLote(f, u, clave)}
    />
  );

  // Sankey
  const colorNodo = (n: string) =>
    n.includes("UCC")
      ? COLORES.marca
      : n.includes("La Magua")
        ? COLORES.azul
        : n.includes("La Gloria")
          ? COLORES.verde
          : n.includes("Vendidos")
            ? "#1f7a44"
            : n.includes("Reposición")
              ? COLORES.morado
              : COLORES.gris;
  const nodos = [...new Set(datos.flujo.flatMap((l) => [l[0], l[1]]))];

  // Tabla por unidad
  type Celda = [string, string, Semaforo];
  const filas: {
    unidad: string;
    fase: string;
    volumen: string;
    i1: Celda;
    i2: Celda;
    i3: Celda;
    mort: [string, Semaforo];
  }[] = verCria
    ? [
        {
          unidad: "ucc",
          fase: "Sitio 1 · Cría",
          volumen: `${fmt(c.madres, 0)} madres`,
          i1: ["D/H/A", fmt(c.dha, 1), semaforo(c.dha, datos.metas.dha)],
          i2: ["Tasa parición", `${fmt(c.tasa_paricion, 1)} %`, semaforo(c.tasa_paricion, datos.metas.tasa_paricion)],
          i3: ["Nac. vivos", fmt(c.nacidos_vivos, 1), semaforo(c.nacidos_vivos, datos.metas.nacidos_vivos)],
          mort: [`${fmt(c.pct_mort_predestete, 1)} % pre-destete`, semaforo(c.pct_mort_predestete, datos.metas.pct_mort_predestete)],
        },
      ]
    : [];
  const ejes: [Fase, string, string, string, string, string][] = [
    ["precebo", "ucc", "Sitio 2 · Precebo", "nursery_gdp", "nursery_ca", "nursery_mort"],
    ["precebo", "magua", "Sitio 2 · Precebo", "nursery_gdp", "nursery_ca", "nursery_mort"],
    ["ceba", "magua", "Sitio 3 · Ceba", "finishing_gdp", "finishing_ca", "finishing_mort"],
    ["ceba", "gloria", "Sitio 3 · Ceba", "finishing_gdp", "finishing_ca", "finishing_mort"],
  ];
  for (const [f, u, etiqueta, mg, mca, mm] of ejes) {
    if (!granjaIncluye(granja, u, f)) continue;
    const b = bloque(f, u);
    filas.push({
      unidad: u,
      fase: etiqueta,
      volumen: `${fmt(b.entradas, 0)} entr. · ${fmt(b.salidas, 0)} sal.`,
      i1: ["GDP", `${fmt(b.gdp, 0)} g/d`, semaforo(b.gdp, datos.metas[mg])],
      i2: ["CA", fmt(b.ca, 2), semaforo(b.ca, datos.metas[mca])],
      i3: ["Peso salida", `${fmt(b.peso_salida_lotes ?? b.peso_salida, 1)} kg`, "na"],
      mort: [`${fmt(b.pct_mortalidad, 1)} %`, semaforo(b.pct_mortalidad, datos.metas[mm])],
    });
  }

  const ka = datos.cria.kpi_agriness;
  const tarjetasLotes: [string, Fase, string, string, string, string, number][] = [
    ["Precebo · GDP", "precebo", "total", "gdp", "g/d", "nursery_gdp", 0],
    ["Precebo · CA", "precebo", "total", "ca", "", "nursery_ca", 2],
    ["Precebo · % Mortalidad", "precebo", "total", "pct_mortalidad", "%", "nursery_mort", 1],
    ["Ceba La Gloria · GDP", "ceba", "gloria", "gdp", "g/d", "finishing_gdp", 0],
    ["Ceba La Gloria · % Mort.", "ceba", "gloria", "pct_mortalidad", "%", "finishing_mort", 1],
    ["Ceba La Magua · GDP", "ceba", "magua", "gdp", "g/d", "finishing_gdp", 0],
    ["Ceba La Magua · % Mort.", "ceba", "magua", "pct_mortalidad", "%", "finishing_mort", 1],
  ];
  // Con una granja elegida, las tarjetas de precebo son las de esa granja, no el total.
  const tarjetasVisibles = tarjetasLotes
    .filter(([, f, u]) => (u === "total" ? (FASES_POR_GRANJA[granja] ?? []).includes(f) : granjaIncluye(granja, u, f)))
    .map((t): typeof t => {
      const [titulo, f, u, ...resto] = t;
      if (u !== "total" || granja === "total") return t;
      const corto = datos.unidades[granja as keyof typeof datos.unidades]?.corto ?? granja;
      return [titulo.replace("Precebo", `Precebo ${corto}`), f, granja, ...resto];
    });
  const nombreGranja = granja === "total" ? null : (datos.unidades[granja as keyof typeof datos.unidades]?.nombre ?? granja);

  return (
    <>
      {verCria ? (
        <>
          <h2 className="porcicola__titulo-seccion">Cría — UCC (Granja Sabrosa)</h2>
          <TarjetasCria defs={CRIA_EJECUTIVA} actual={c} anterior={p} />
        </>
      ) : null}

      <h2 className="porcicola__titulo-seccion">
        Precebo y Ceba{nombreGranja ? ` · ${nombreGranja}` : ""} (lotes evaluables cerrados en el periodo)
      </h2>
      <section className="rejilla rejilla--indicadores porcicola__kpis">
        {tarjetasVisibles.map(([t, f, u, clave, un, cm, dec]) => tarjetaLote(t, f, u, clave, un, cm, dec))}
      </section>

      <div className="inteligencia__dos-columnas">
        <Tarjeta titulo="Flujo de animales · UCC → La Magua → La Gloria / La Magua → planta">
          <Grafico
            alto={340}
            opcion={{
              tooltip: { trigger: "item" },
              series: [
                {
                  type: "sankey",
                  left: 10,
                  right: 140,
                  top: 10,
                  bottom: 10,
                  nodeWidth: 14,
                  lineStyle: { color: "gradient", opacity: 0.35 },
                  label: { fontSize: 12 },
                  data: nodos.map((n) => ({ name: n, itemStyle: { color: colorNodo(n) } })),
                  links: datos.flujo.map((l) => ({ source: l[0], target: l[1], value: l[2] })),
                },
              ],
            }}
          />
        </Tarjeta>
        <Tarjeta titulo={`Resumen por unidad productiva · ${etiquetaPeriodo(filtros.periodo, datos)}`} sinRelleno>
          <div className="tabla-envoltorio">
            <table className="tabla tabla--compacta porcicola__tabla porcicola__tabla--resumen">
              <thead>
                <tr>
                  <th>Unidad</th>
                  <th>Fase</th>
                  <th>Volumen</th>
                  <th>Indicador 1</th>
                  <th>Indicador 2</th>
                  <th>Indicador 3</th>
                  <th>Mortalidad</th>
                  <th>Estado</th>
                </tr>
              </thead>
              <tbody>
                {filas.map((r, i) => {
                  const global = peorSemaforo(r.i1[2], r.i2[2], r.mort[1]);
                  return (
                    <tr key={`${r.unidad}-${i}`}>
                      <td>
                        <PuntoUnidad unidad={r.unidad} />
                        <strong>{datos.unidades[r.unidad as keyof typeof datos.unidades]?.corto ?? r.unidad}</strong>
                      </td>
                      <td>{r.fase}</td>
                      <td>{r.volumen}</td>
                      {[r.i1, r.i2, r.i3].map(([e, v, s], j) => (
                        <td key={j} className={`porcicola__celda--${s}`}>
                          <small>{e}</small> <strong>{v}</strong>
                        </td>
                      ))}
                      <td className={`porcicola__celda--${r.mort[1]}`}>
                        <strong>{r.mort[0]}</strong>
                      </td>
                      <td>
                        <Pastilla estado={global} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Tarjeta>
      </div>

      <div className="inteligencia__dos-columnas">
        {verCria ? (
          <Tarjeta titulo="UCC · D/H/A y tasa de parición (KPI Agriness)">
            <Grafico
              opcion={opcionLineas(
                meses.map(mesCorto),
                [
                  { name: "D/H/A", data: meses.map((m) => ka.PIGS_WEANED_MATED_FEMALE_YEAR?.[m] ?? null), color: COLORES.marca },
                  { name: "Tasa parición %", data: meses.map((m) => ka.FARROWING_RATE?.[m] ?? null), yAxisIndex: 1, color: COLORES.azul },
                ],
                [{ name: "D/H/A", scale: true }, { name: "%", scale: true }],
                [
                  ...(datos.metas.dha ? [{ name: "D/H/A", y: datos.metas.dha.meta, color: COLORES.marca }] : []),
                  ...(datos.metas.tasa_paricion ? [{ name: "parición", y: datos.metas.tasa_paricion.meta, yi: 1, color: COLORES.azul }] : []),
                ],
              )}
            />
          </Tarjeta>
        ) : (
          <Tarjeta titulo={`${nombreGranja} · GDP de lotes cerrados por mes`}>
            <Grafico
              opcion={opcionLineas(
                meses.map(mesCorto),
                (FASES_POR_GRANJA[granja] ?? []).map((f) => ({
                  name: f === "precebo" ? "Precebo" : "Ceba",
                  data: meses.map((m) => faseUnidad(datos, f, granja).mensual[m]?.gdp ?? null),
                  color: f === "precebo" ? COLORES.azul : COLORES.marca,
                })),
                [{ name: "g/d", scale: true }],
                (FASES_POR_GRANJA[granja] ?? []).flatMap((f) => {
                  const meta = datos.metas[f === "precebo" ? "nursery_gdp" : "finishing_gdp"];
                  return meta ? [{ name: f === "precebo" ? "precebo" : "ceba", y: meta.meta, color: f === "precebo" ? COLORES.azul : COLORES.marca }] : [];
                }),
              )}
            />
          </Tarjeta>
        )}
        <Tarjeta titulo={`Alertas activas${nombreGranja ? ` · ${nombreGranja}` : ""}`}>
          <ListaAlertas
            alertas={datos.alertas
              .filter((a) => granja === "total" || granjaDeAlerta(a.titulo, datos) === granja)
              .slice(0, 7)}
          />
        </Tarjeta>
      </div>
    </>
  );
}
