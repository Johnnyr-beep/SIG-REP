import { useState } from "react";

import {
  useGuardarMetaPorcicola,
  useMetasPorcicola,
  useReconstruirTableroPorcicola,
} from "@/api/consultasPorcicola";
import type { MetaPorcicola } from "@/api/tiposPorcicola";
import { AvisoError, Cargando, Tarjeta } from "@/componentes/comunes";
import { fechaHora } from "@/utilidades/formato";

/** Nombre legible y unidad de cada meta; lo que no esté aquí sale con su clave. */
const NOMBRES: Record<string, [string, string]> = {
  madres: ["# Madres activas", ""],
  dha: ["D/H/A (destetados/hembra/año)", ""],
  partos_hembra_anio: ["Partos/hembra/año", ""],
  nacidos_totales: ["Nacidos totales", ""],
  nacidos_vivos: ["Nacidos vivos", ""],
  pct_nacidos_muertos: ["% Nacidos muertos", "%"],
  pct_momias: ["% Momias", "%"],
  pct_perdidas_nac: ["% Pérdidas al nacimiento", "%"],
  destetados_hembra: ["Destetados/hembra", ""],
  pct_mort_predestete: ["% Mortalidad pre-destete", "%"],
  peso_nacimiento: ["Peso al nacimiento", "kg"],
  peso_destete: ["Peso al destete", "kg"],
  gdp_lactancia: ["GDP en lactancia", "g/d"],
  edad_destete: ["Edad al destete", "d"],
  peso_camada_destete: ["Peso camada al destete", "kg"],
  tasa_paricion: ["Tasa de parición", "%"],
  pct_repeticion: ["% Repetición de celo", "%"],
  pct_aborto: ["% Aborto", "%"],
  pct_detectada_vacia: ["% Detectada vacía", "%"],
  dnp: ["Días no productivos", "d"],
  ids: ["Intervalo destete–servicio", "d"],
  dias_gestacion: ["Días de gestación", "d"],
  dias_lactancia: ["Días de lactancia", "d"],
  pct_reposicion: ["% Reposición", "%"],
  pct_mortalidad_hembras: ["% Mortalidad de hembras", "%"],
  nursery_gdp: ["Precebo · GDP", "g/d"],
  nursery_ca: ["Precebo · Conversión alimenticia", ""],
  nursery_mort: ["Precebo · % Mortalidad", "%"],
  finishing_gdp: ["Ceba · GDP", "g/d"],
  finishing_ca: ["Ceba · Conversión alimenticia", ""],
  finishing_mort: ["Ceba · % Mortalidad", "%"],
};

const GRUPOS: [string, (clave: string) => boolean][] = [
  ["Cría (UCC)", (k) => !k.startsWith("nursery_") && !k.startsWith("finishing_")],
  ["Precebo", (k) => k.startsWith("nursery_")],
  ["Ceba", (k) => k.startsWith("finishing_")],
];

export function MetasPorcicola() {
  const { data, isLoading, error } = useMetasPorcicola();
  const reconstruir = useReconstruirTableroPorcicola();
  const [pendiente, setPendiente] = useState(false);

  return (
    <div className="pila">
      <section className="inteligencia__encabezado">
        <div>
          <p className="inteligencia__eyebrow">Parametrización</p>
          <h2>Metas de los indicadores</h2>
          <p className="suave">
            Meta y franja de tolerancia (amarillo) de cada indicador, con el sentido en que se lee.
            Arrancan con los valores sugeridos en el diseño y los ajusta Zootecnia. Tras cambiarlas,
            recalcule el tablero para que el semáforo las aplique.
          </p>
        </div>
      </section>
      <AvisoError error={error} />
      <AvisoError error={reconstruir.error} />
      {isLoading ? <Cargando texto="Cargando metas…" /> : null}
      {data
        ? GRUPOS.map(([titulo, filtro]) => (
            <Tarjeta
              key={titulo}
              titulo={titulo}
              sinRelleno
              acciones={
                titulo === "Cría (UCC)" ? (
                  <button
                    type="button"
                    className="boton boton--principal"
                    disabled={reconstruir.isPending}
                    onClick={() => {
                      reconstruir.mutate(undefined, { onSuccess: () => setPendiente(false) });
                    }}
                  >
                    {reconstruir.isPending ? "Recalculando…" : pendiente ? "Recalcular tablero (hay cambios)" : "Recalcular tablero"}
                  </button>
                ) : undefined
              }
            >
              <div className="tabla-envoltorio">
                <table className="tabla porcicola__tabla">
                  <thead>
                    <tr>
                      <th>Indicador</th>
                      <th className="numero">Meta</th>
                      <th className="numero">Tolerancia</th>
                      <th>Sentido</th>
                      <th>Actualizada</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {data.filter((m) => filtro(m.clave)).map((m) => (
                      <FilaMeta key={m.clave} meta={m} alGuardar={() => setPendiente(true)} />
                    ))}
                  </tbody>
                </table>
              </div>
            </Tarjeta>
          ))
        : null}
    </div>
  );
}

function FilaMeta({ meta, alGuardar }: { meta: MetaPorcicola; alGuardar: () => void }) {
  const guardar = useGuardarMetaPorcicola();
  const [valor, setValor] = useState(meta.meta);
  const [tolerancia, setTolerancia] = useState(meta.tolerancia);
  const [mayor, setMayor] = useState(meta.mayor_es_mejor);
  const [nombre, unidad] = NOMBRES[meta.clave] ?? [meta.clave, ""];
  const cambiado = valor !== meta.meta || tolerancia !== meta.tolerancia || mayor !== meta.mayor_es_mejor;
  return (
    <tr>
      <th scope="row">
        {nombre}
        <small className="suave mono"> {meta.clave}</small>
      </th>
      <td className="numero">
        <input
          className="campo__control porcicola__campo-meta"
          type="number"
          step="any"
          value={valor}
          onChange={(e) => setValor(e.target.value)}
          aria-label={`Meta de ${nombre}`}
        />
        {unidad ? <span className="suave"> {unidad}</span> : null}
      </td>
      <td className="numero">
        <input
          className="campo__control porcicola__campo-meta"
          type="number"
          step="any"
          min="0"
          value={tolerancia}
          onChange={(e) => setTolerancia(e.target.value)}
          aria-label={`Tolerancia de ${nombre}`}
        />
      </td>
      <td>
        <select
          className="campo__control"
          value={mayor ? "mayor" : "menor"}
          onChange={(e) => setMayor(e.target.value === "mayor")}
          aria-label={`Sentido de ${nombre}`}
        >
          <option value="mayor">Mayor es mejor</option>
          <option value="menor">Menor es mejor</option>
        </select>
      </td>
      <td className="suave">
        {fechaHora(meta.actualizado_en)}
        {meta.actualizado_por ? ` · ${meta.actualizado_por}` : ""}
      </td>
      <td>
        <button
          type="button"
          className="boton boton--pequeno"
          disabled={!cambiado || guardar.isPending}
          onClick={() =>
            guardar.mutate(
              { clave: meta.clave, meta: valor, tolerancia, mayor_es_mejor: mayor },
              { onSuccess: alGuardar },
            )
          }
        >
          {guardar.isPending ? "Guardando…" : "Guardar"}
        </button>
        {guardar.error ? <span className="texto-peligro"> Error</span> : null}
      </td>
    </tr>
  );
}
