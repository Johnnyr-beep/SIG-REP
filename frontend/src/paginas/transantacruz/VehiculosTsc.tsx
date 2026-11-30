/**
 * Vehículos y placas: facturación por centro de costo y asignación de remesas.
 *
 * La exportación de Avansat no trae la placa, así que la asignación remesa →
 * vehículo se mantiene aquí. Hay tres formas de llenarla: a mano, remesa a
 * remesa desde la lista de pendientes; en lote, marcando varias y eligiendo
 * la placa; o importando el libro histórico (hoja `Datos` con las columnas
 * Remesa y Centro de costo) la primera vez, para no perder lo ya asignado.
 */

import { useMemo, useState } from "react";
import type { FormEvent } from "react";

import {
  useAsignarPlacaTsc,
  useFacturacionVehiculosTsc,
  useGuardarVehiculoTsc,
  useImportarPlacasTsc,
  useRemesasSinPlacaTsc,
  useVehiculosTsc,
} from "@/api/consultasTsc";
import type { VehiculoTsc } from "@/api/tiposTsc";
import { useAuth } from "@/auth/ContextoAuth";
import { AvisoError, Campo, Cargando, Dialogo, Tarjeta, Vacio } from "@/componentes/comunes";
import { BarrasRanking } from "@/componentes/graficos";
import { Indicador } from "@/componentes/indicadores";
import { dinero, fechaLarga, numero, porcentaje } from "@/utilidades/formato";

import { FiltrosTsc, useAnioTsc } from "./comunesTsc";

export function VehiculosTsc() {
  const [anio, setAnio] = useAnioTsc();
  const { tieneRol } = useAuth();
  const puedeParametrizar = tieneRol("ADMIN", "GERENTE", "ANALISTA");
  const facturacion = useFacturacionVehiculosTsc(anio);
  const vehiculos = useVehiculosTsc();
  const pendientes = useRemesasSinPlacaTsc(anio);
  const asignar = useAsignarPlacaTsc();
  const importar = useImportarPlacasTsc();

  const [editando, setEditando] = useState<VehiculoTsc | "nuevo" | null>(null);
  const [seleccion, setSeleccion] = useState<Set<string>>(new Set());
  const [destino, setDestino] = useState<string>("");
  const [archivo, setArchivo] = useState<File | null>(null);

  const activos = useMemo(() => (vehiculos.data ?? []).filter((v) => v.activo), [vehiculos.data]);

  function alternar(remesa: string) {
    setSeleccion((previa) => {
      const siguiente = new Set(previa);
      if (siguiente.has(remesa)) siguiente.delete(remesa);
      else siguiente.add(remesa);
      return siguiente;
    });
  }

  function asignarSeleccion(evento: FormEvent) {
    evento.preventDefault();
    if (!destino || seleccion.size === 0) return;
    asignar.mutate(
      { remesas: [...seleccion], vehiculo_id: Number(destino) },
      { onSuccess: () => setSeleccion(new Set()) },
    );
  }

  return (
    <div className="pila">
      <FiltrosTsc
        anio={anio}
        onAnio={setAnio}
        acciones={
          puedeParametrizar ? (
            <button type="button" className="boton boton--pequeno" onClick={() => setEditando("nuevo")}>
              Nuevo vehículo
            </button>
          ) : null
        }
      />
      <AvisoError error={facturacion.error ?? vehiculos.error ?? pendientes.error} />
      {facturacion.isLoading ? <Cargando texto="Agrupando la facturación por placa…" /> : null}

      {facturacion.data ? (
        <>
          <section className="rejilla rejilla--indicadores" aria-label="Resumen por placa">
            <Indicador etiqueta="Facturación neta" valor={dinero(facturacion.data.total_neto)} />
            <Indicador
              etiqueta="Vehículos con facturación"
              valor={numero(facturacion.data.filas.filter((f) => f.vehiculo_id !== null).length)}
              nota={`${activos.length} activos en el catálogo`}
            />
            <Indicador
              etiqueta="Remesas sin placa"
              valor={numero(facturacion.data.remesas_sin_placa)}
              nota={`${dinero(facturacion.data.neto_sin_placa)} · ${porcentaje(
                Number(facturacion.data.total_neto) ? String(Number(facturacion.data.neto_sin_placa) / Number(facturacion.data.total_neto)) : null,
              )}`}
              tono={facturacion.data.remesas_sin_placa > 0 ? "aviso" : "exito"}
            />
          </section>

          <div className="rejilla rejilla--panel rejilla--dos rejilla--dos-ancha">
            <Tarjeta
              className="tarjeta--ranking"
              titulo="Facturación por centro de costo / placa"
              descripcion="Neto del año por vehículo. «Administrativo» agrupa las remesas sin vehículo propio."
              sinRelleno
            >
              <BarrasRanking
                filas={facturacion.data.filas.map((f) => ({
                  clave: f.placa,
                  etiqueta: f.placa,
                  valor: f.facturacion_neta,
                  participacion: f.participacion,
                }))}
                titulo="Facturación por placa"
                formatear={dinero}
              />
            </Tarjeta>

            <Tarjeta className="tarjeta--tendencia" titulo="Detalle por placa" sinRelleno>
              <div className="tabla-envoltorio">
                <table className="tabla tabla--compacta">
                  <thead>
                    <tr>
                      <th>Placa</th>
                      <th className="numero">Remesas</th>
                      <th className="numero">Neto</th>
                      <th className="numero">% total</th>
                      <th className="numero">Promedio / remesa</th>
                    </tr>
                  </thead>
                  <tbody>
                    {facturacion.data.filas.map((f) => (
                      <tr key={f.placa} className={f.vehiculo_id === null ? "tenue" : undefined}>
                        <th scope="row">{f.placa}</th>
                        <td className="numero">{numero(f.remesas)}</td>
                        <td className="numero">{dinero(f.facturacion_neta)}</td>
                        <td className="numero">{porcentaje(f.participacion)}</td>
                        <td className="numero">{dinero(f.promedio_por_remesa)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Tarjeta>
          </div>
        </>
      ) : null}

      {puedeParametrizar ? (
        <Tarjeta
          titulo="Remesas sin placa"
          descripcion="Marque las remesas, elija el vehículo y asigne. O importe el libro histórico con las columnas Remesa y Centro de costo."
          acciones={
            <form
              className="fila fila--envolvente"
              onSubmit={(evento) => {
                evento.preventDefault();
                if (archivo) importar.mutate(archivo, { onSuccess: () => setArchivo(null) });
              }}
            >
              <input
                className="campo__control"
                type="file"
                accept=".xlsx,.xlsm"
                onChange={(evento) => setArchivo(evento.target.files?.[0] ?? null)}
              />
              <button type="submit" className="boton boton--pequeno" disabled={!archivo || importar.isPending}>
                {importar.isPending ? "Importando…" : "Importar placas"}
              </button>
            </form>
          }
          sinRelleno
        >
          <div style={{ padding: "0 20px 10px" }}>
            <AvisoError error={importar.error ?? asignar.error} />
            {importar.data ? (
              <p className="aviso aviso--exito" role="status">
                Importación lista: {numero(importar.data.remesas_asignadas)} remesas asignadas,{" "}
                {numero(importar.data.vehiculos_creados)} vehículos nuevos,{" "}
                {numero(importar.data.remesas_sin_vehiculo)} filas sin placa en el libro.
              </p>
            ) : null}
            <form className="fila fila--envolvente" onSubmit={asignarSeleccion}>
              <label className="campo">
                <span className="campo__etiqueta">Asignar {seleccion.size} remesa(s) a</span>
                <select className="campo__control" value={destino} onChange={(evento) => setDestino(evento.target.value)}>
                  <option value="">Elija un vehículo…</option>
                  {activos.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.placa}
                      {v.descripcion ? ` · ${v.descripcion}` : ""}
                    </option>
                  ))}
                </select>
              </label>
              <button
                type="submit"
                className="boton boton--principal boton--pequeno"
                disabled={!destino || seleccion.size === 0 || asignar.isPending}
              >
                {asignar.isPending ? "Asignando…" : "Asignar"}
              </button>
              {pendientes.data && pendientes.data.length > 0 ? (
                <button
                  type="button"
                  className="boton boton--pequeno"
                  onClick={() =>
                    setSeleccion(
                      seleccion.size === pendientes.data.length
                        ? new Set()
                        : new Set(pendientes.data.map((r) => r.remesa)),
                    )
                  }
                >
                  {seleccion.size === pendientes.data.length ? "Quitar selección" : "Seleccionar todas"}
                </button>
              ) : null}
            </form>
          </div>
          {pendientes.isLoading ? <Cargando texto="Buscando remesas sin placa…" /> : null}
          {pendientes.data && pendientes.data.length === 0 ? (
            <Vacio titulo="Todas las remesas del año tienen placa" />
          ) : null}
          {pendientes.data && pendientes.data.length > 0 ? (
            <div className="tabla-envoltorio matriz-categorias__detalle-tabla">
              <table className="tabla tabla--compacta">
                <thead>
                  <tr>
                    <th />
                    <th>Remesa</th>
                    <th>Fecha</th>
                    <th>Factura</th>
                    <th>Cliente</th>
                    <th className="numero">Neto</th>
                  </tr>
                </thead>
                <tbody>
                  {pendientes.data.map((r) => (
                    <tr key={r.remesa}>
                      <td>
                        <input
                          type="checkbox"
                          checked={seleccion.has(r.remesa)}
                          onChange={() => alternar(r.remesa)}
                          aria-label={`Seleccionar ${r.remesa}`}
                        />
                      </td>
                      <th scope="row" className="mono">
                        {r.remesa}
                      </th>
                      <td>{fechaLarga(r.fecha)}</td>
                      <td className="mono">{r.factura}</td>
                      <td>{r.cliente}</td>
                      <td className="numero">{dinero(r.neto)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </Tarjeta>
      ) : null}

      <Tarjeta titulo="Catálogo de vehículos" descripcion="Las placas se guardan sin espacios ni guiones." sinRelleno>
        {vehiculos.data && vehiculos.data.length === 0 ? (
          <Vacio titulo="Sin vehículos registrados" detalle="Cree el primero o importe el libro histórico." />
        ) : null}
        {vehiculos.data && vehiculos.data.length > 0 ? (
          <div className="tabla-envoltorio">
            <table className="tabla tabla--compacta">
              <thead>
                <tr>
                  <th>Placa</th>
                  <th>Descripción</th>
                  <th>Estado</th>
                  {puedeParametrizar ? <th /> : null}
                </tr>
              </thead>
              <tbody>
                {vehiculos.data.map((v) => (
                  <tr key={v.id} className={v.activo ? undefined : "tenue"}>
                    <th scope="row">{v.placa}</th>
                    <td>{v.descripcion ?? "—"}</td>
                    <td>{v.activo ? "Activo" : "Inactivo"}</td>
                    {puedeParametrizar ? (
                      <td>
                        <button type="button" className="boton boton--pequeno" onClick={() => setEditando(v)}>
                          Editar
                        </button>
                      </td>
                    ) : null}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </Tarjeta>

      {editando ? (
        <DialogoVehiculo vehiculo={editando === "nuevo" ? null : editando} onCerrar={() => setEditando(null)} />
      ) : null}
    </div>
  );
}

function DialogoVehiculo({ vehiculo, onCerrar }: { vehiculo: VehiculoTsc | null; onCerrar: () => void }) {
  const guardar = useGuardarVehiculoTsc();
  const [placa, setPlaca] = useState(vehiculo?.placa ?? "");
  const [descripcion, setDescripcion] = useState(vehiculo?.descripcion ?? "");
  const [activo, setActivo] = useState(vehiculo?.activo ?? true);

  function enviar(evento: FormEvent) {
    evento.preventDefault();
    guardar.mutate(
      { id: vehiculo?.id, datos: { placa, descripcion: descripcion || null, activo } },
      { onSuccess: onCerrar },
    );
  }

  return (
    <Dialogo abierto titulo={vehiculo ? `Editar ${vehiculo.placa}` : "Nuevo vehículo"} onCerrar={onCerrar}>
      <form className="pila" onSubmit={enviar}>
        <Campo etiqueta="Placa">
          <input className="campo__control" value={placa} onChange={(evento) => setPlaca(evento.target.value)} required minLength={3} />
        </Campo>
        <Campo etiqueta="Descripción" ayuda="Opcional: tipo de vehículo, conductor habitual…">
          <input className="campo__control" value={descripcion} onChange={(evento) => setDescripcion(evento.target.value)} />
        </Campo>
        <label className="fila">
          <input type="checkbox" checked={activo} onChange={(evento) => setActivo(evento.target.checked)} /> Activo
        </label>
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
