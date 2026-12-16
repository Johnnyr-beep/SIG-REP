/** Composición de la aplicación: rutas y guardias de acceso. */

import { Navigate, Route, Routes } from "react-router-dom";
import { Suspense, lazy } from "react";
import type { ReactNode } from "react";

import type { Rol } from "@/api/tipos";
import { useAuth } from "@/auth/ContextoAuth";
import { Cargando, Vacio } from "@/componentes/comunes";
import { Disposicion } from "@/componentes/Disposicion";
import { useMarca } from "@/marca/ContextoMarca";

import { Acceso } from "@/paginas/Acceso";
import { Calendario } from "@/paginas/Calendario";
import { CalendarioAgro } from "@/paginas/CalendarioAgro";
import { ItemsPorUnidadAgro } from "@/paginas/ItemsPorUnidadAgro";
import { CruceAgro } from "@/paginas/CruceAgro";
import { CuboComercialAgro } from "@/paginas/CuboComercialAgro";
import { IngestaAgro } from "@/paginas/IngestaAgro";
import { InteligenciaAgro } from "@/paginas/InteligenciaAgro";
import { InteligenciaGerencialAgro } from "@/paginas/InteligenciaGerencialAgro";
import { InteligenciaGerencialCarnes } from "@/paginas/InteligenciaGerencialCarnes";
import { ObsequiosAgro } from "@/paginas/ObsequiosAgro";
import { PresupuestoAgro } from "@/paginas/PresupuestoAgro";
import { ReportesVentasAgro } from "@/paginas/ReportesVentasAgro";
import { CostosMargenAgro } from "@/paginas/CostosMargenAgro";
import { ResumenAgro } from "@/paginas/ResumenAgro";
import { VentaDiariaAgro } from "@/paginas/VentaDiariaAgro";
import { VentasTat } from "@/paginas/VentasTat";
import { VentasMonteria } from "@/paginas/VentasMonteria";
import { CambioClaveObligatorio } from "@/paginas/CambioClave";
import { Clientes } from "@/paginas/Clientes";
import { Cumplimiento } from "@/paginas/Cumplimiento";
import { Costos } from "@/paginas/Costos";
import { PreciosPdv } from "@/paginas/PreciosPdv";
import { Ingesta } from "@/paginas/Ingesta";
import { InventarioPdv } from "@/paginas/InventarioPdv";
import { InventarioBodegaAgro } from "@/paginas/InventarioBodegaAgro";
import { InventarioHistorico } from "@/paginas/InventarioHistorico";
import { IngresosCostos } from "@/paginas/IngresosCostos";
import { RentabilidadMes } from "@/paginas/RentabilidadMes";
import { RentabilidadDia } from "@/paginas/RentabilidadDia";
import { HistoriaVenta } from "@/paginas/HistoriaVenta";
import { Presupuesto } from "@/paginas/Presupuesto";
import { Permisos } from "@/paginas/Permisos";
import { DetalleCuentas } from "@/paginas/DetalleCuentas";
import { Cartera } from "@/paginas/Cartera";
import { CxcClientes } from "@/paginas/CxcClientes";
import { CxpProveedores } from "@/paginas/CxpProveedores";
import { SelectorMarca } from "@/paginas/SelectorMarca";
import { ClientesTsc } from "@/paginas/transantacruz/ClientesTsc";
import { ControlTsc } from "@/paginas/transantacruz/ControlTsc";
import { DashboardTsc } from "@/paginas/transantacruz/DashboardTsc";
import { FacturasTsc } from "@/paginas/transantacruz/FacturasTsc";
import { IngestaTsc } from "@/paginas/transantacruz/IngestaTsc";
import { VehiculosTsc } from "@/paginas/transantacruz/VehiculosTsc";
import { Tablero } from "@/paginas/Tablero";
import { Usuarios } from "@/paginas/Usuarios";
import { VentaDiaria } from "@/paginas/VentaDiaria";
import { VentaPerCapita } from "@/paginas/VentaPerCapita";

// Carga diferida a prop\u00f3sito: es la \u00fanica pantalla que usa Recharts, y
// cargarla est\u00e1tica meter\u00eda esa librer\u00eda entera en el paquete de todas las
// unidades, incluida Carnes, que nunca la abre.
const ResumenFinanciero = lazy(() =>
  import("@/paginas/ResumenFinanciero").then((modulo) => ({ default: modulo.ResumenFinanciero })),
);
const InteligenciaGerencialFinanciera = lazy(() =>
  import("@/paginas/InteligenciaGerencialFinanciera").then((modulo) => ({
    default: modulo.InteligenciaGerencialFinanciera,
  })),
);
// Agroporcícola es la única unidad con ECharts (sankey, embudo, paretos del
// tablero porcino): va en su propio trozo para que nadie más lo descargue.
const TableroPorcicola = lazy(() =>
  import("@/paginas/porcicola/TableroPorcicola").then((m) => ({ default: m.TableroPorcicola })),
);
const EjecutivaPorcicola = lazy(() =>
  import("@/paginas/porcicola/EjecutivaPorcicola").then((m) => ({ default: m.EjecutivaPorcicola })),
);
const InteligenciaGerencialPorcicola = lazy(() =>
  import("@/paginas/porcicola/InteligenciaGerencialPorcicola").then((m) => ({
    default: m.InteligenciaGerencialPorcicola,
  })),
);
const CriaPorcicola = lazy(() =>
  import("@/paginas/porcicola/CriaPorcicola").then((m) => ({ default: m.CriaPorcicola })),
);
const LotesPorcicola = lazy(() =>
  import("@/paginas/porcicola/LotesPorcicola").then((m) => ({ default: m.LotesPorcicola })),
);
const AlertasPorcicola = lazy(() =>
  import("@/paginas/porcicola/AlertasPorcicola").then((m) => ({ default: m.AlertasPorcicola })),
);
const MetasPorcicola = lazy(() =>
  import("@/paginas/porcicola/MetasPorcicola").then((m) => ({ default: m.MetasPorcicola })),
);
const IngestaPorcicola = lazy(() =>
  import("@/paginas/porcicola/IngestaPorcicola").then((m) => ({ default: m.IngestaPorcicola })),
);

/**
 * Guardia por rol.
 *
 * No sustituye a la autorización del backend —esa es la que cuenta— pero evita
 * que un usuario llegue por enlace directo a una pantalla que solo le va a
 * devolver 403 sin explicación.
 */
function Restringido({
  roles,
  children,
}: {
  roles: Rol[];
  children: ReactNode;
}) {
  const { tieneRol } = useAuth();

  if (!tieneRol(...roles)) {
    return (
      <Vacio
        titulo="No tiene permiso para esta pantalla"
        detalle={`Requiere uno de estos roles: ${roles.join(", ")}.`}
      />
    );
  }

  return <>{children}</>;
}

const RUTAS_POR_PERMISO: Record<string, string> = {
  PERMISO_AGRO_CONSULTAR_RESUMEN: "/agro",
  PERMISO_AGRO_CONSULTAR_INTELIGENCIA_GERENCIAL: "/agro/inteligencia-gerencial",
  PERMISO_AGRO_CONSULTAR_REPORTES_VENTAS: "/agro/reportes-ventas",
  PERMISO_AGRO_CONSULTAR_COSTOS_MARGEN: "/agro/costos-margen",
  PERMISO_AGRO_CONSULTAR_CUBO_COMERCIAL: "/agro/cubo-comercial",
  PERMISO_AGRO_CONSULTAR_CRUCE_COMERCIAL: "/agro/cruce",
  PERMISO_AGRO_CONSULTAR_VENTA_DIARIA: "/agro/venta-diaria",
  PERMISO_AGRO_CONSULTAR_INTELIGENCIA_COMERCIAL: "/agro/inteligencia",
  PERMISO_AGRO_CONSULTAR_TAT: "/agro/tat",
  PERMISO_AGRO_CONSULTAR_VENTAS_MONTERIA: "/agro/monteria",
  PERMISO_AGRO_CONSULTAR_PRESUPUESTO: "/agro/presupuesto",
  PERMISO_AGRO_CONSULTAR_CALENDARIO: "/agro/calendario",
  PERMISO_AGRO_CONSULTAR_INGESTA: "/agro/ingesta",
  PERMISO_AGRO_CONSULTAR_OBSEQUIOS: "/agro/obsequios",
  PERMISO_PORCICOLA_CONSULTAR_TABLERO: "/",
  PERMISO_PORCICOLA_CONSULTAR_INGESTA: "/ingesta",
  PERMISO_CONSULTAR_TABLERO: "/",
  PERMISO_CONSULTAR_CUMPLIMIENTO: "/cumplimiento",
  PERMISO_CONSULTAR_COSTOS: "/costos",
  PERMISO_CONSULTAR_PRECIOS_PDV: "/precios-pdv",
  PERMISO_CONSULTAR_INVENTARIO: "/inventario-pdv",
  PERMISO_CONSULTAR_VENTA_DIARIA: "/venta-diaria",
  PERMISO_VENTA_DIARIA_ASADERO: "/venta-diaria-asadero",
  PERMISO_CONSULTAR_CLIENTES: "/clientes",
  PERMISO_CONSULTAR_PRESUPUESTO: "/presupuesto",
  PERMISO_CONSULTAR_CALENDARIO: "/calendario",
  PERMISO_CONSULTAR_INGESTA: "/ingesta",
  PERMISO_CONSULTAR_HISTORIA: "/historia-venta",
};

function AccesoModulo({ permiso, children }: { permiso: string; children: ReactNode }) {
  const { tienePermiso, esAdmin, usuario } = useAuth();
  const rutaInicial =
    usuario?.permisos.map((codigo) => RUTAS_POR_PERMISO[codigo]).find(Boolean) ?? "/";
  const tienePermisosGranulares =
    usuario?.rol === "CONSULTA" &&
    usuario.permisos.some((codigo) =>
      permiso.startsWith("PERMISO_AGRO_")
        ? codigo.startsWith("PERMISO_AGRO_")
        : !codigo.startsWith("PERMISO_AGRO_"),
    );

  if (esAdmin || !tienePermisosGranulares || tienePermiso(permiso)) return <>{children}</>;
  return <Navigate to={rutaInicial} replace />;
}

export function App() {
  const { marca } = useMarca();
  const {
    autenticado,
    cargando,
    debeCambiarClave,
    falloValidacionSesion,
    reintentarValidacionSesion,
    salir,
    usuario,
  } = useAuth();

  // Primer corte, antes que ninguno: sin unidad de negocio elegida no hay logo
  // que enseñar ni paleta que aplicar, y el acceso pediría credenciales sin
  // decir a qué. Va delante del resto de guardias, no dentro del enrutador.
  if (!marca) return <SelectorMarca />;

  // Mientras se resuelve el perfil no se decide nada: renderizar el acceso por
  // un instante y sacarlo después produce un parpadeo desconcertante.
  if (cargando) return <Cargando texto="Verificando sesión…" />;

  if (falloValidacionSesion) {
    return (
      <div className="acceso">
        <section className="acceso__tarjeta" role="alert">
          <h1>No se pudo verificar la sesión</h1>
          <p>Compruebe la conexión e intente nuevamente.</p>
          <div className="acceso__formulario">
            <button
              type="button"
              className="boton boton--principal boton--bloque"
              onClick={reintentarValidacionSesion}
            >
              Reintentar
            </button>
            <button
              type="button"
              className="boton boton--sutil boton--bloque"
              onClick={salir}
            >
              Volver al acceso
            </button>
          </div>
        </section>
      </div>
    );
  }

  if (!autenticado) return <Acceso />;

  // La clave provisional bloquea la aplicación entera, y el corte va **antes**
  // del enrutador: no hay `<Routes>` montado, así que escribir «/presupuesto» en
  // la barra de direcciones tampoco lleva a ninguna parte. Un guardia por ruta
  // habría dejado abierta cualquier ruta que alguien añada mañana sin acordarse
  // de envolverla.
  if (debeCambiarClave) return <CambioClaveObligatorio />;

  // Cada unidad monta **solo sus rutas**. No es cosmetica: agropecuaria es otra
  // compania, con su propia API de origen (`id_cia=3`) y sus propias cifras, y
  // las unidades no se mezclan.
  //
  // Antes las rutas de carnes estaban montadas siempre y solo cambiaba el menu,
  // con tres consecuencias que nadie veia hasta teclear una direccion: `/` era
  // el tablero de carnes —justo donde aterriza quien acaba de entrar—, el
  // comodin mandaba alli, y escribir `/cumplimiento` desde agropecuaria abria
  // las cifras de la otra compania. Un menu que no enlaza no es una puerta
  // cerrada.
  const esAgro = marca.clave === "agropecuaria";
  const esCarnesFrias = marca.clave === "carnes-frias";
  const esGrupoSantacruz = marca.clave === "grupo-santacruz";
  // Solo tienen acceso habilitado: el tipo de módulo todavía no está definido,
  // así que tras iniciar sesión no hay más que un aviso, no pantallas prestadas
  // de otra unidad.
  const esTransantacruz = marca.clave === "transantacruz";
  const esPorcicola = marca.clave === "agroporcicola";
  const permisosGranulares =
    usuario?.rol === "CONSULTA" &&
    usuario.permisos.some((codigo) => !codigo.startsWith("PERMISO_AGRO_"));
  const rutaInicialPermisos =
    usuario?.permisos.map((codigo) => RUTAS_POR_PERMISO[codigo]).find(Boolean) ?? "/";
  const rutaInicialAgro =
    usuario?.permisos
      .filter((codigo) => codigo.startsWith("PERMISO_AGRO_"))
      .map((codigo) => RUTAS_POR_PERMISO[codigo])
      .find(Boolean) ?? "/agro";

  return (
    <Routes>
      <Route element={<Disposicion />}>
        {esGrupoSantacruz ? (
          <>
            <Route index element={<IngresosCostos />} />
            <Route
              path="inteligencia-gerencial"
              element={
                <AccesoModulo permiso="PERMISO_CONSULTAR_FINANCIERO">
                  <Suspense fallback={<Cargando texto="Cargando la inteligencia gerencial…" />}>
                    <InteligenciaGerencialFinanciera />
                  </Suspense>
                </AccesoModulo>
              }
            />
            <Route
              path="rentabilidad-mes"
              element={
                <AccesoModulo permiso="PERMISO_CONSULTAR_FINANCIERO">
                  <RentabilidadMes />
                </AccesoModulo>
              }
            />
            <Route
              path="rentabilidad-dia"
              element={
                <AccesoModulo permiso="PERMISO_CONSULTAR_FINANCIERO">
                  <RentabilidadDia />
                </AccesoModulo>
              }
            />
            <Route
              path="inventario-agropecuaria"
              element={
                <AccesoModulo permiso="PERMISO_CONSULTAR_INVENTARIO">
                  <InventarioBodegaAgro />
                </AccesoModulo>
              }
            />
            <Route
              path="inventario-historico"
              element={
                <AccesoModulo permiso="PERMISO_CONSULTAR_INVENTARIO">
                  <InventarioHistorico />
                </AccesoModulo>
              }
            />
            <Route
              path="resumen-financiero"
              element={
                <Suspense fallback={<Cargando texto="Cargando el resumen financiero…" />}>
                  <ResumenFinanciero />
                </Suspense>
              }
            />
            <Route path="detalle-cuentas" element={<DetalleCuentas />} />
            <Route path="cartera" element={<Cartera />} />
            <Route path="cxp-proveedores" element={<CxpProveedores />} />
            <Route path="cxc-clientes" element={<CxcClientes />} />
          </>
        ) : esTransantacruz ? (
          <>
            <Route index element={<DashboardTsc />} />
            <Route path="clientes" element={<ClientesTsc />} />
            <Route path="vehiculos" element={<VehiculosTsc />} />
            <Route path="facturas" element={<FacturasTsc />} />
            <Route path="control" element={<ControlTsc />} />
            <Route
              path="ingesta"
              element={
                <Restringido roles={["ADMIN", "GERENTE", "ANALISTA"]}>
                  <IngestaTsc />
                </Restringido>
              }
            />
          </>
        ) : esPorcicola ? (
          <>
            <Route
              element={
                <AccesoModulo permiso="PERMISO_PORCICOLA_CONSULTAR_TABLERO">
                  <Suspense fallback={<Cargando texto="Cargando el tablero porcino…" />}>
                    <TableroPorcicola />
                  </Suspense>
                </AccesoModulo>
              }
            >
              <Route index element={<EjecutivaPorcicola />} />
              <Route path="inteligencia-gerencial" element={<InteligenciaGerencialPorcicola />} />
              <Route path="cria" element={<CriaPorcicola />} />
              <Route path="precebo" element={<LotesPorcicola fase="precebo" />} />
              <Route path="ceba" element={<LotesPorcicola fase="ceba" />} />
              <Route path="alertas" element={<AlertasPorcicola />} />
            </Route>
            <Route
              path="metas"
              element={
                <Restringido roles={["ADMIN", "GERENTE", "ANALISTA"]}>
                  <Suspense fallback={<Cargando />}>
                    <MetasPorcicola />
                  </Suspense>
                </Restringido>
              }
            />
            <Route
              path="ingesta"
              element={
                <AccesoModulo permiso="PERMISO_PORCICOLA_CONSULTAR_INGESTA">
                  <Suspense fallback={<Cargando />}>
                    <IngestaPorcicola />
                  </Suspense>
                </AccesoModulo>
              }
            />
          </>
        ) : esAgro || esCarnesFrias ? (
          <>
            {/* Las pantallas conservan el prefijo `/agro` en vez de subir a la
                raiz: un enlace pegado en un correo dice a que unidad pertenece,
                y sigue abriendo lo mismo manana. */}
            <Route
              index
              element={<Navigate to={esCarnesFrias ? "/frias" : rutaInicialAgro} replace />}
            />
            <Route path={esCarnesFrias ? "frias" : "agro"}>
              <Route index element={<AccesoModulo permiso="PERMISO_AGRO_CONSULTAR_RESUMEN"><ResumenAgro /></AccesoModulo>} />
              <Route path="inteligencia-gerencial" element={<AccesoModulo permiso="PERMISO_AGRO_CONSULTAR_INTELIGENCIA_GERENCIAL"><InteligenciaGerencialAgro /></AccesoModulo>} />
              <Route path="cruce" element={<AccesoModulo permiso="PERMISO_AGRO_CONSULTAR_CRUCE_COMERCIAL"><CruceAgro /></AccesoModulo>} />
              <Route path="cubo-comercial" element={<AccesoModulo permiso="PERMISO_AGRO_CONSULTAR_CUBO_COMERCIAL"><CuboComercialAgro /></AccesoModulo>} />
              <Route path="venta-diaria" element={<AccesoModulo permiso="PERMISO_AGRO_CONSULTAR_VENTA_DIARIA"><VentaDiariaAgro /></AccesoModulo>} />
              <Route path="reportes-ventas" element={<AccesoModulo permiso="PERMISO_AGRO_CONSULTAR_REPORTES_VENTAS"><ReportesVentasAgro /></AccesoModulo>} />
              <Route path="costos-margen" element={<AccesoModulo permiso="PERMISO_AGRO_CONSULTAR_COSTOS_MARGEN"><CostosMargenAgro /></AccesoModulo>} />
              <Route
                path="presupuesto"
                element={
                  <AccesoModulo permiso="PERMISO_AGRO_CONSULTAR_PRESUPUESTO">
                    <PresupuestoAgro />
                  </AccesoModulo>
                }
              />
              <Route path="calendario" element={<AccesoModulo permiso="PERMISO_AGRO_CONSULTAR_CALENDARIO"><CalendarioAgro /></AccesoModulo>} />
              <Route path="items-por-unidad" element={<AccesoModulo permiso="PERMISO_AGRO_CONSULTAR_PRESUPUESTO"><ItemsPorUnidadAgro /></AccesoModulo>} />
              <Route path="ingesta" element={<AccesoModulo permiso="PERMISO_AGRO_CONSULTAR_INGESTA"><IngestaAgro /></AccesoModulo>} />
              <Route path="inteligencia" element={<AccesoModulo permiso="PERMISO_AGRO_CONSULTAR_INTELIGENCIA_COMERCIAL"><InteligenciaAgro /></AccesoModulo>} />
              {esAgro ? <Route path="tat" element={<AccesoModulo permiso="PERMISO_AGRO_CONSULTAR_TAT"><VentasTat /></AccesoModulo>} /> : null}
              {esAgro ? <Route path="monteria" element={<AccesoModulo permiso="PERMISO_AGRO_CONSULTAR_VENTAS_MONTERIA"><VentasMonteria /></AccesoModulo>} /> : null}
              {esAgro ? <Route path="obsequios" element={<AccesoModulo permiso="PERMISO_AGRO_CONSULTAR_OBSEQUIOS"><ObsequiosAgro /></AccesoModulo>} /> : null}
            </Route>
          </>
        ) : (
          <>
            <Route
              index
              element={
                permisosGranulares ? (
                  <Navigate to={rutaInicialPermisos} replace />
                ) : (
                  <Tablero />
                )
              }
            />
            <Route
              path="venta-diaria-asadero"
              element={
                <AccesoModulo permiso="PERMISO_VENTA_DIARIA_ASADERO">
                  <VentaDiaria asadero />
                </AccesoModulo>
              }
            />
            <Route
              path="inteligencia-gerencial"
              element={<AccesoModulo permiso="PERMISO_CONSULTAR_INTELIGENCIA_GERENCIAL"><InteligenciaGerencialCarnes /></AccesoModulo>}
            />
            <Route
              path="cumplimiento"
              element={<AccesoModulo permiso="PERMISO_CONSULTAR_CUMPLIMIENTO"><Cumplimiento /></AccesoModulo>}
            />
            <Route
              path="venta-per-capita"
              element={<AccesoModulo permiso="PERMISO_CONSULTAR_CUMPLIMIENTO"><VentaPerCapita /></AccesoModulo>}
            />
            <Route path="costos" element={<AccesoModulo permiso="PERMISO_CONSULTAR_COSTOS"><Costos /></AccesoModulo>} />
            <Route path="precios-pdv" element={<AccesoModulo permiso="PERMISO_CONSULTAR_PRECIOS_PDV"><PreciosPdv /></AccesoModulo>} />
            <Route path="inventario-pdv" element={<AccesoModulo permiso="PERMISO_CONSULTAR_INVENTARIO"><InventarioPdv /></AccesoModulo>} />
            <Route path="venta-diaria" element={<AccesoModulo permiso="PERMISO_CONSULTAR_VENTA_DIARIA"><VentaDiaria /></AccesoModulo>} />
            <Route path="clientes" element={<AccesoModulo permiso="PERMISO_CONSULTAR_CLIENTES"><Clientes /></AccesoModulo>} />
            <Route
              path="presupuesto"
              element={
                <AccesoModulo permiso="PERMISO_CONSULTAR_PRESUPUESTO">
                  <Presupuesto />
                </AccesoModulo>
              }
            />
            <Route
              path="calendario"
              element={
                <AccesoModulo permiso="PERMISO_CONSULTAR_CALENDARIO">
                  <Calendario />
                </AccesoModulo>
              }
            />
            <Route
              path="ingesta"
              element={
                <AccesoModulo permiso="PERMISO_CONSULTAR_INGESTA">
                  <Ingesta />
                </AccesoModulo>
              }
            />
            <Route
              path="historia-venta"
              element={
                <AccesoModulo permiso="PERMISO_CONSULTAR_HISTORIA">
                  <HistoriaVenta />
                </AccesoModulo>
              }
            />
          </>
        )}

        {/* Administración de cuentas: `ADMIN` y nadie más, y la única pantalla
            común a las dos unidades porque las cuentas son del sistema, no de
            una compañía. El guardia no sustituye al 403 del backend —esa es la
            autorización que cuenta—, pero evita que un `JEFE_PDV` que teclea la
            URL vea una pantalla rota en lugar de una explicación. */}
        <Route
          path="usuarios"
          element={
            <Restringido roles={["ADMIN"]}>
              <Usuarios />
            </Restringido>
          }
        />
        <Route
          path="permisos"
          element={
            <Restringido roles={["ADMIN"]}>
              <Permisos />
            </Restringido>
          }
        />

        {/* El comodín devuelve a la portada **de la unidad**. Mandarlo siempre a
            «/» era como se llegaba al tablero de carnes desde agropecuaria sin
            haberlo pedido. */}
        <Route
          path="*"
          element={
            <Navigate
              to={esAgro ? "/agro" : esCarnesFrias ? "/frias" : "/"}
              replace
            />
          }
        />
      </Route>
    </Routes>
  );
}
