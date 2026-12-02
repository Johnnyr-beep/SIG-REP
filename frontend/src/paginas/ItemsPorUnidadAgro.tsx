/**
 * Ítems de Agropecuaria que el negocio vende por unidad, no por kilo.
 *
 * SIESA mueve algunos ítems en `U` (vísceras completas, cabezas, empacados) y
 * aun así les pone a `KilosTotal` un peso por unidad: 23 kg por víscera de res
 * es un peso nominal, 0,8 kg por butifarra es el peso del paquete. Qué cuenta
 * como kilo lo decide el negocio aquí: un ítem marcado aporta cero a la medida
 * Kilos y publica precio y costo por unidad en Costos y margen e Inteligencia
 * gerencial. La UM de SIESA y el peso por unidad que asumió son la pista, no la
 * regla.
 */

import { useMemo, useState } from "react";

import { useItemsPorUnidadAgro, useMarcarItemPorUnidadAgro } from "@/api/consultasAgro";
import type { ItemUnidadAgro } from "@/api/tiposAgro";
import { useAuth } from "@/auth/ContextoAuth";
import { AvisoError, Cargando, Distintivo, Tarjeta, Vacio } from "@/componentes/comunes";
import { numero } from "@/utilidades/formato";

const ROLES_EDITAN = new Set(["ADMIN", "GERENTE", "ANALISTA"]);

function normalizar(valor: string): string {
  return valor.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase();
}

export function ItemsPorUnidadAgro() {
  const { data, isLoading, error } = useItemsPorUnidadAgro();
  const marcar = useMarcarItemPorUnidadAgro();
  const { usuario } = useAuth();
  const puedeEditar = usuario !== null && ROLES_EDITAN.has(usuario.rol);
  const [busqueda, setBusqueda] = useState("");
  const [soloMarcados, setSoloMarcados] = useState(false);

  const filas = useMemo(() => {
    const texto = normalizar(busqueda.trim());
    return (data ?? [])
      .filter((fila) => !soloMarcados || fila.vendido_por_unidad)
      .filter(
        (fila) =>
          texto === "" ||
          normalizar(fila.nombre).includes(texto) ||
          normalizar(fila.clave).includes(texto),
      )
      .sort((a, b) =>
        a.vendido_por_unidad === b.vendido_por_unidad
          ? Number(b.unidades_vendidas ?? 0) - Number(a.unidades_vendidas ?? 0)
          : a.vendido_por_unidad
            ? -1
            : 1,
      );
  }, [data, busqueda, soloMarcados]);
  const marcados = (data ?? []).filter((fila) => fila.vendido_por_unidad).length;

  function alternar(fila: ItemUnidadAgro) {
    marcar.mutate({ clave: fila.clave, vendido_por_unidad: !fila.vendido_por_unidad });
  }

  return (
    <div className="pila">
      <AvisoError error={error} />
      <AvisoError error={marcar.error} />
      <Tarjeta
        titulo="Ítems vendidos por unidad"
        descripcion={
          <>
            Los ítems que SIESA mueve en unidades. Un ítem marcado no suma kilos en ningún reporte
            de Agropecuaria y publica su precio y su costo por unidad en Costos y margen e
            Inteligencia gerencial. «Kg por unidad» es el peso que SIESA asignó por unidad en los
            últimos 90 días: un peso nominal en las vísceras, el peso del paquete en los
            empacados. {marcados} marcado{marcados === 1 ? "" : "s"}.
          </>
        }
        sinRelleno
        acciones={
          <form className="formulario formulario--linea" onSubmit={(evento) => evento.preventDefault()}>
            <label className="campo">
              <span>Buscar</span>
              <input
                className="campo__control"
                type="search"
                placeholder="Nombre o referencia…"
                value={busqueda}
                onChange={(evento) => setBusqueda(evento.target.value)}
              />
            </label>
            <label className="casilla">
              <input
                type="checkbox"
                checked={soloMarcados}
                onChange={(evento) => setSoloMarcados(evento.target.checked)}
              />{" "}
              Solo marcados
            </label>
          </form>
        }
      >
        {isLoading ? <Cargando texto="Leyendo el catálogo…" /> : null}
        {data && data.length === 0 ? (
          <Vacio
            titulo="Sin ítems en unidades"
            detalle="SIESA no reporta ningún ítem con unidad de medida distinta de kilos, o aún no se ha capturado el maestro de ítems (Ingesta → costos de inventario)."
          />
        ) : null}
        {data && data.length > 0 ? (
          filas.length === 0 ? (
            <Vacio titulo="Sin coincidencias" detalle="Cambia la búsqueda o quita el filtro de marcados." />
          ) : (
            <div className="tabla-envoltorio">
              <table className="tabla">
                <caption className="solo-lectores">
                  Ítems medidos en unidades por SIESA y si SIGREP los trata por unidad.
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Por unidad</th>
                    <th scope="col">Referencia</th>
                    <th scope="col">Ítem</th>
                    <th scope="col">UM SIESA</th>
                    <th scope="col" className="numero" title="Unidades vendidas en los últimos 90 días">
                      Unidades (90 d)
                    </th>
                    <th scope="col" className="numero" title="Kilos que SIESA asignó en los últimos 90 días">
                      Kilos SIESA
                    </th>
                    <th scope="col" className="numero" title="Kilos SIESA ÷ unidades: el peso por unidad que SIESA asume">
                      Kg por unidad
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {filas.map((fila) => (
                    <tr key={fila.clave}>
                      <td>
                        <label className="casilla">
                          <input
                            type="checkbox"
                            checked={fila.vendido_por_unidad}
                            disabled={!puedeEditar || marcar.isPending}
                            onChange={() => alternar(fila)}
                            aria-label={`${fila.vendido_por_unidad ? "Dejar de tratar" : "Tratar"} ${fila.nombre} por unidad`}
                          />{" "}
                          {fila.vendido_por_unidad ? (
                            <Distintivo tono="exito">Por unidad</Distintivo>
                          ) : (
                            <span className="tenue">Por kilo</span>
                          )}
                        </label>
                      </td>
                      <td className="mono">{fila.clave}</td>
                      <th scope="row">{fila.nombre}</th>
                      <td>{fila.unidad_siesa ?? "—"}</td>
                      <td className="numero">{numero(fila.unidades_vendidas)}</td>
                      <td className="numero">{numero(fila.kilos_siesa)}</td>
                      <td className="numero">{numero(fila.kilos_por_unidad, 2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        ) : null}
      </Tarjeta>
    </div>
  );
}
