/**
 * Piezas compartidas de las pantallas de Transantacruz.
 *
 * El único filtro del módulo es el año: el informe se lee siempre de enero al
 * corte, igual que el libro del que nace. Vive en la URL (`?anio=2026`) para
 * que un enlace a «los clientes de 2025» siga valiendo al pegarlo.
 */

import type { ReactNode } from "react";
import { useSearchParams } from "react-router-dom";

import { fechaHoy } from "@/utilidades/formato";

export const MESES_CORTOS = [
  "Ene",
  "Feb",
  "Mar",
  "Abr",
  "May",
  "Jun",
  "Jul",
  "Ago",
  "Sep",
  "Oct",
  "Nov",
  "Dic",
];

export function useAnioTsc(): [number, (anio: number) => void] {
  const [parametros, setParametros] = useSearchParams();
  const actual = Number(fechaHoy().slice(0, 4));
  const valor = Number(parametros.get("anio") ?? actual);
  const anio = Number.isInteger(valor) && valor >= 2020 && valor <= 2100 ? valor : actual;
  const fijar = (nuevo: number) => {
    const siguientes = new URLSearchParams(parametros);
    siguientes.set("anio", String(nuevo));
    setParametros(siguientes, { replace: true });
  };
  return [anio, fijar];
}

/** Del año que viene hacia atrás hasta 2025, más el elegido si cae fuera. */
export function aniosDisponibles(anio: number): number[] {
  const actual = Number(fechaHoy().slice(0, 4));
  const anios: number[] = [];
  for (let a = actual + 1; a >= 2025; a -= 1) anios.push(a);
  if (!anios.includes(anio)) anios.push(anio);
  return anios;
}

export function FiltrosTsc({
  anio,
  onAnio,
  acciones,
}: {
  anio: number;
  onAnio: (anio: number) => void;
  acciones?: ReactNode;
}) {
  const anios = aniosDisponibles(anio);
  return (
    <section className="filtros" aria-label="Filtros del informe">
      <label className="filtros__campo">
        <span>Año</span>
        <select
          className="campo__control"
          value={anio}
          onChange={(evento) => onAnio(Number(evento.target.value))}
        >
          {anios.map((a) => (
            <option key={a} value={a}>
              {a}
            </option>
          ))}
        </select>
      </label>
      {acciones ? <div className="filtros__acciones">{acciones}</div> : null}
    </section>
  );
}

/** Importe abreviado para ejes y notas: 461,6 M. */
export function millones(valor: string | null | undefined, decimales = 1): string {
  if (valor === null || valor === undefined) return "—";
  const numero = Number(valor);
  if (!Number.isFinite(numero)) return "—";
  return `${(numero / 1_000_000).toLocaleString("es-CO", {
    minimumFractionDigits: decimales,
    maximumFractionDigits: decimales,
  })} M`;
}
