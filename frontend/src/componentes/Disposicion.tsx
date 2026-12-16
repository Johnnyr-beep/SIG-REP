/** Marco de la aplicación: barra lateral, cabecera y área de contenido. */

import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";

import { MODO_EJEMPLOS } from "@/api/cliente";
import type { Rol } from "@/api/tipos";
import { useAuth } from "@/auth/ContextoAuth";
import { Dialogo } from "@/componentes/comunes";
import { useFiltros } from "@/componentes/filtros";
import { useMarcaElegida } from "@/marca/ContextoMarca";
import { anchoLogo, lemaEmpresa, usaEstiloGerencial } from "@/marca/marcas";
import type { ClaveMarca } from "@/marca/marcas";
import { FormularioCambioClave } from "@/paginas/CambioClave";
import { fechaLarga, periodoLargo } from "@/utilidades/formato";

/** El mismo que fija `.marca__logo` en la hoja. */
const ALTO_LOGO = 40;

interface ItemNav {
  ruta: string;
  etiqueta: string;
  icono: string;
  /** Roles que ven la entrada; ausente significa «todos los autenticados». */
  roles?: Rol[];
  permiso?: string;
}

interface GrupoNav {
  titulo: string;
  items: ItemNav[];
}

/**
 * Las pantallas de carnes: §6 de la especificación.
 *
 * Hay un menú por unidad y no uno solo con todo dentro, porque cada unidad
 * no miden lo mismo. Carnes agrupa por punto de venta y categoría; agropecuaria
 * por centro de operación, especie, tipo comercial y vendedor. Un menú mezclado
 * ofrecería a un gerente de carnes una pantalla de especies que su base no tiene
 * y al revés, y la primera vez que alguien la abriera vería una tabla vacía sin
 * saber si es que no hay venta o es que esa pantalla no era la suya.
 */
const MENU_CARNES: GrupoNav[] = [
  {
    titulo: "Tableros gerenciales",
    items: [
      { ruta: "/", etiqueta: "Tablero", icono: "◱", permiso: "PERMISO_CONSULTAR_TABLERO" },
      { ruta: "/inteligencia-gerencial", etiqueta: "Inteligencia gerencial", icono: "◈", permiso: "PERMISO_CONSULTAR_INTELIGENCIA_GERENCIAL" },
      { ruta: "/cumplimiento", etiqueta: "Cumplimiento por PDV", icono: "▤", permiso: "PERMISO_CONSULTAR_CUMPLIMIENTO" },
      { ruta: "/venta-per-capita", etiqueta: "Venta per cápita", icono: "÷", permiso: "PERMISO_CONSULTAR_CUMPLIMIENTO" },
      { ruta: "/costos", etiqueta: "Costos y margen", icono: "◒", permiso: "PERMISO_CONSULTAR_COSTOS" },
      { ruta: "/precios-pdv", etiqueta: "Lista de precios por PDV", icono: "$", permiso: "PERMISO_CONSULTAR_PRECIOS_PDV" },
      { ruta: "/inventario-pdv", etiqueta: "Inventario por punto de venta", icono: "▦", permiso: "PERMISO_CONSULTAR_INVENTARIO" },
      { ruta: "/venta-diaria", etiqueta: "Venta diaria acumulada", icono: "▦", permiso: "PERMISO_CONSULTAR_VENTA_DIARIA" },
      {
        ruta: "/venta-diaria-asadero",
        etiqueta: "Venta diaria Asadero",
        icono: "▦",
        permiso: "PERMISO_VENTA_DIARIA_ASADERO",
      },
      { ruta: "/clientes", etiqueta: "Clientes y vendedores", icono: "◇", permiso: "PERMISO_CONSULTAR_CLIENTES" },
    ],
  },
  {
    titulo: "Parametrización",
    items: [
      // Los mismos roles que exige el contrato en `PUT /presupuesto`: si la
      // entrada se viera con un rol que el servidor rechaza, el usuario llegaría
      // a un 403 sin entender por qué.

      {
        ruta: "/presupuesto",
        etiqueta: "Presupuesto",
        icono: "≡",
        roles: ["ADMIN", "GERENTE", "ANALISTA"],
        permiso: "PERMISO_CONSULTAR_PRESUPUESTO",
      },
      {
        ruta: "/historia-venta",
        etiqueta: "Venta año anterior",
        icono: "↶",
        roles: ["ADMIN", "GERENTE", "ANALISTA"],
        permiso: "PERMISO_CONSULTAR_HISTORIA",
      },
      { ruta: "/calendario", etiqueta: "Días hábiles", icono: "◷", permiso: "PERMISO_CONSULTAR_CALENDARIO" },
      { ruta: "/ingesta", etiqueta: "Ingesta", icono: "⇄", permiso: "PERMISO_CONSULTAR_INGESTA" },
    ],
  },
  {
    titulo: "Administración",
    items: [
      // El contrato es explícito: los otros cuatro roles reciben 403 en todo el
      // bloque `/usuarios`, `GERENTE` incluido. La entrada no se les muestra.
      { ruta: "/usuarios", etiqueta: "Usuarios", icono: "◉", roles: ["ADMIN"] },
      { ruta: "/permisos", etiqueta: "Permisos", icono: "◈", roles: ["ADMIN"] },
    ],
  },
];

/** Las de agropecuaria, sobre `/agro`. Mismos roles que exige `api/v1/agro.py`. */
const MENU_AGRO: GrupoNav[] = [
  {
    titulo: "Tableros gerenciales",
    items: [
      { ruta: "/agro", etiqueta: "Dashboard", icono: "◱", permiso: "PERMISO_AGRO_CONSULTAR_RESUMEN" },
      { ruta: "/agro/inteligencia-gerencial", etiqueta: "Inteligencia gerencial", icono: "◈", permiso: "PERMISO_AGRO_CONSULTAR_INTELIGENCIA_GERENCIAL" },
      { ruta: "/agro/reportes-ventas", etiqueta: "Reportes de ventas", icono: "▤", permiso: "PERMISO_AGRO_CONSULTAR_REPORTES_VENTAS" },
      { ruta: "/agro/costos-margen", etiqueta: "Costos y margen", icono: "◒", permiso: "PERMISO_AGRO_CONSULTAR_COSTOS_MARGEN" },
      { ruta: "/agro/cubo-comercial", etiqueta: "Cubo comercial", icono: "▥", permiso: "PERMISO_AGRO_CONSULTAR_CUBO_COMERCIAL" },
      { ruta: "/agro/cruce", etiqueta: "Vendedor, cliente y producto", icono: "◇", permiso: "PERMISO_AGRO_CONSULTAR_CRUCE_COMERCIAL" },
      { ruta: "/agro/venta-diaria", etiqueta: "Venta diaria", icono: "▦", permiso: "PERMISO_AGRO_CONSULTAR_VENTA_DIARIA" },
      { ruta: "/agro/inteligencia", etiqueta: "Inteligencia comercial", icono: "◇", permiso: "PERMISO_AGRO_CONSULTAR_INTELIGENCIA_COMERCIAL" },
      { ruta: "/agro/tat", etiqueta: "Ventas TAT", icono: "▥", permiso: "PERMISO_AGRO_CONSULTAR_TAT" },
      { ruta: "/agro/monteria", etiqueta: "Ventas Montería", icono: "▥", permiso: "PERMISO_AGRO_CONSULTAR_VENTAS_MONTERIA" },
      { ruta: "/agro/obsequios", etiqueta: "Obsequios", icono: "◆", permiso: "PERMISO_AGRO_CONSULTAR_OBSEQUIOS" },
    ],
  },
  {
    titulo: "Parametrización",
    items: [
      {
        ruta: "/agro/presupuesto",
        etiqueta: "Presupuesto",
        icono: "≡",
        roles: ["ADMIN", "GERENTE", "ANALISTA"],
        permiso: "PERMISO_AGRO_CONSULTAR_PRESUPUESTO",
      },
      { ruta: "/agro/calendario", etiqueta: "Días hábiles", icono: "◷", permiso: "PERMISO_AGRO_CONSULTAR_CALENDARIO" },
      {
        ruta: "/agro/items-por-unidad",
        etiqueta: "Ítems por unidad",
        icono: "⚖",
        roles: ["ADMIN", "GERENTE", "ANALISTA"],
        permiso: "PERMISO_AGRO_CONSULTAR_PRESUPUESTO",
      },
      { ruta: "/agro/ingesta", etiqueta: "Ingesta", icono: "⇄", permiso: "PERMISO_AGRO_CONSULTAR_INGESTA" },
    ],
  },
  {
    titulo: "Administración",
    items: [
      { ruta: "/usuarios", etiqueta: "Usuarios", icono: "◉", roles: ["ADMIN"] },
      { ruta: "/permisos", etiqueta: "Permisos", icono: "◈", roles: ["ADMIN"] },
    ],
  },
];

/** Grupo Santacruz: el tablero financiero consolidado, sobre el libro mayor. */
const MENU_FINANCIERO: GrupoNav[] = [
  {
    titulo: "Tableros gerenciales",
    items: [
      { ruta: "/", etiqueta: "Resumen financiero", icono: "◱", permiso: "PERMISO_CONSULTAR_FINANCIERO" },
      { ruta: "/inteligencia-gerencial", etiqueta: "Inteligencia gerencial", icono: "◈", permiso: "PERMISO_CONSULTAR_FINANCIERO" },
      { ruta: "/rentabilidad-mes", etiqueta: "Rentabilidad mes", icono: "◷", permiso: "PERMISO_CONSULTAR_FINANCIERO" },
      { ruta: "/rentabilidad-dia", etiqueta: "Rentabilidad día", icono: "▦", permiso: "PERMISO_CONSULTAR_FINANCIERO" },
      { ruta: "/cxp-proveedores", etiqueta: "CXP proveedores", icono: "◈", permiso: "PERMISO_CONSULTAR_FINANCIERO" },
      { ruta: "/cxc-clientes", etiqueta: "CXC clientes", icono: "◈", permiso: "PERMISO_CONSULTAR_FINANCIERO" },
      { ruta: "/resumen-financiero", etiqueta: "Balance y resultados", icono: "▤", permiso: "PERMISO_CONSULTAR_FINANCIERO" },
      { ruta: "/detalle-cuentas", etiqueta: "Detalle de cuentas", icono: "▤", permiso: "PERMISO_CONSULTAR_FINANCIERO" },
      { ruta: "/cartera", etiqueta: "Cartera por cliente", icono: "◈", permiso: "PERMISO_CONSULTAR_FINANCIERO" },
    ],
  },
  {
    titulo: "Inventario",
    items: [
      { ruta: "/inventario-agropecuaria", etiqueta: "Inventario Agropecuaria", icono: "▦", permiso: "PERMISO_CONSULTAR_INVENTARIO" },
      { ruta: "/inventario-historico", etiqueta: "Inventario histórico", icono: "◷", permiso: "PERMISO_CONSULTAR_INVENTARIO" },
    ],
  },
  {
    titulo: "Administración",
    items: [{ ruta: "/usuarios", etiqueta: "Usuarios", icono: "◉", roles: ["ADMIN"] }],
  },
];

/** Agroporcícola: tablero de producción porcina desde Agriness S4 Farm. */
const MENU_PORCICOLA: GrupoNav[] = [
  {
    titulo: "Tableros gerenciales",
    items: [
      { ruta: "/", etiqueta: "Ejecutiva", icono: "◱", permiso: "PERMISO_PORCICOLA_CONSULTAR_TABLERO" },
      { ruta: "/inteligencia-gerencial", etiqueta: "Inteligencia gerencial", icono: "◎", permiso: "PERMISO_PORCICOLA_CONSULTAR_TABLERO" },
      { ruta: "/cria", etiqueta: "Cría (UCC)", icono: "◈", permiso: "PERMISO_PORCICOLA_CONSULTAR_TABLERO" },
      { ruta: "/precebo", etiqueta: "Precebo", icono: "▤", permiso: "PERMISO_PORCICOLA_CONSULTAR_TABLERO" },
      { ruta: "/ceba", etiqueta: "Ceba", icono: "▦", permiso: "PERMISO_PORCICOLA_CONSULTAR_TABLERO" },
      { ruta: "/alertas", etiqueta: "Alertas y calidad de datos", icono: "◇", permiso: "PERMISO_PORCICOLA_CONSULTAR_TABLERO" },
    ],
  },
  {
    titulo: "Parametrización",
    items: [
      { ruta: "/metas", etiqueta: "Metas", icono: "≡", roles: ["ADMIN", "GERENTE", "ANALISTA"] },
      { ruta: "/ingesta", etiqueta: "Ingesta Agriness", icono: "⇄", permiso: "PERMISO_PORCICOLA_CONSULTAR_INGESTA" },
    ],
  },
  {
    titulo: "Administración",
    items: [{ ruta: "/usuarios", etiqueta: "Usuarios", icono: "◉", roles: ["ADMIN"] }],
  },
];

/** Transantacruz: facturación de transporte, cargada desde Avansat. */
const MENU_TRANSANTACRUZ: GrupoNav[] = [
  {
    titulo: "Tableros gerenciales",
    items: [
      { ruta: "/", etiqueta: "Dashboard", icono: "◱" },
      { ruta: "/clientes", etiqueta: "Clientes", icono: "◇" },
      { ruta: "/vehiculos", etiqueta: "Vehículos", icono: "▦" },
      { ruta: "/facturas", etiqueta: "Facturas", icono: "▤" },
      { ruta: "/control", etiqueta: "Control de calidad", icono: "◈" },
    ],
  },
  {
    titulo: "Parametrización",
    items: [
      { ruta: "/ingesta", etiqueta: "Ingesta desde Avansat", icono: "⇄", roles: ["ADMIN", "GERENTE", "ANALISTA"] },
    ],
  },
  {
    titulo: "Administración",
    items: [{ ruta: "/usuarios", etiqueta: "Usuarios", icono: "◉", roles: ["ADMIN"] }],
  },
];

const MENU_CARNES_FRIAS: GrupoNav[] = [
  {
    titulo: "Tableros gerenciales",
    items: [
      { ruta: "/frias", etiqueta: "Resumen de ventas", icono: "◱" },
      { ruta: "/frias/reportes-ventas", etiqueta: "Reportes de ventas", icono: "▤" },
      { ruta: "/frias/cubo-comercial", etiqueta: "Cubo comercial", icono: "▥" },
      { ruta: "/frias/cruce", etiqueta: "Vendedor, cliente y producto", icono: "◇" },
      { ruta: "/frias/venta-diaria", etiqueta: "Venta diaria", icono: "▦" },
    ],
  },
  {
    titulo: "Parametrización",
    items: [
      {
        ruta: "/frias/presupuesto",
        etiqueta: "Presupuesto",
        icono: "≡",
        roles: ["ADMIN", "GERENTE", "ANALISTA"],
      },
      { ruta: "/frias/calendario", etiqueta: "Días hábiles", icono: "◷" },
      { ruta: "/frias/ingesta", etiqueta: "Ingesta desde SIESA", icono: "⇄" },
    ],
  },
  {
    titulo: "Administración",
    items: [{ ruta: "/usuarios", etiqueta: "Usuarios", icono: "◉", roles: ["ADMIN"] }],
  },
];

/**
 * El menú que corresponde a la marca elegida.
 *
 * Carnes Frías usa el conjunto general de reportes y queda separado por la
 * unidad firmada en sesión y por su base de datos exclusiva.
 */
function menuDe(marca: ClaveMarca): GrupoNav[] {
  if (marca === "agropecuaria") return MENU_AGRO;
  if (marca === "carnes-frias") return MENU_CARNES_FRIAS;
  if (marca === "grupo-santacruz") return MENU_FINANCIERO;
  if (marca === "transantacruz") return MENU_TRANSANTACRUZ;
  if (marca === "agroporcicola") return MENU_PORCICOLA;
  return MENU_CARNES;
}

const TITULOS: Record<string, string> = {
  "/agro": "Dashboard Gerencial",
  "/agro/inteligencia-gerencial": "Inteligencia gerencial",
  "/agro/reportes-ventas": "Reportes de ventas",
  "/agro/costos-margen": "Costos y margen",
  "/agro/cubo-comercial": "Cubo comercial",
  "/agro/cruce": "Vendedor, cliente y producto",
  "/agro/venta-diaria": "Venta diaria",
  "/agro/inteligencia": "Inteligencia comercial",
  "/agro/tat": "Ventas TAT",
  "/agro/monteria": "Ventas Montería",
  "/agro/obsequios": "Obsequios",
  "/agro/presupuesto": "Presupuesto",
  "/agro/calendario": "Días hábiles",
  "/agro/items-por-unidad": "Ítems por unidad",
  "/agro/ingesta": "Ingesta",
  "/frias": "Resumen de ventas de Carnes Frías",
  "/frias/reportes-ventas": "Reportes de ventas de Carnes Frías",
  "/frias/cubo-comercial": "Cubo comercial de Carnes Frías",
  "/frias/cruce": "Vendedor, cliente y producto de Carnes Frías",
  "/frias/venta-diaria": "Venta diaria de Carnes Frías",
  "/frias/presupuesto": "Presupuesto de Carnes Frías",
  "/frias/calendario": "Días hábiles de Carnes Frías",
  "/frias/ingesta": "Ingesta de Carnes Frías",
  "/": "Tablero gerencial",
  "/inteligencia-gerencial": "Inteligencia gerencial",
  "/cumplimiento": "Cumplimiento por punto de venta",
  "/venta-per-capita": "Venta per cápita",
  "/costos": "Costos y margen",
  "/precios-pdv": "Lista de precios por punto de venta",
  "/inventario-pdv": "Inventario por punto de venta",
  "/inventario-agropecuaria": "Inventario de Agropecuaria por bodega",
  "/inventario-historico": "Inventario histórico",
  "/venta-diaria": "Venta diaria acumulada",
  "/venta-diaria-asadero": "Venta diaria Asadero",
  "/clientes": "Clientes y vendedores",
  "/presupuesto": "Parametrización de presupuesto",
  "/historia-venta": "Venta del año anterior",

  "/calendario": "Calendario de días hábiles",
  "/ingesta": "Ingesta desde SIESA",
  "/usuarios": "Administración de usuarios",
  "/permisos": "Permisos de consulta",
  "/detalle-cuentas": "Detalle de cuentas",
  "/resumen-financiero": "Balance y resultados",
  "/rentabilidad-mes": "Rentabilidad mes",
  "/cartera": "Cartera por cliente",
  "/cxp-proveedores": "CXP proveedores",
  "/cxc-clientes": "CXC clientes",
};

/** Rutas del tablero porcino de Agroporcícola. */
const TITULOS_PORCICOLA: Record<string, string> = {
  "/": "Dashboard gerencial de producción",
  "/inteligencia-gerencial": "Inteligencia gerencial",
  "/cria": "Cría · UCC",
  "/precebo": "Precebo",
  "/ceba": "Ceba",
  "/alertas": "Alertas y calidad de datos",
  "/metas": "Metas de los indicadores",
  "/ingesta": "Ingesta desde Agriness",
};

/** Rutas que en Transantacruz significan otra cosa que en Carnes. */
const TITULOS_TRANSANTACRUZ: Record<string, string> = {
  "/clientes": "Clientes",
  "/vehiculos": "Vehículos y placas",
  "/facturas": "Facturas y remesas",
  "/control": "Control de calidad",
  "/ingesta": "Ingesta desde Avansat",
};

type Tema = "sistema" | "claro" | "oscuro";

function useTema(): [Tema, (tema: Tema) => void] {
  const [tema, setTema] = useState<Tema>(
    () => (localStorage.getItem("sigrep_tema") as Tema | null) ?? "sistema",
  );

  useEffect(() => {
    const raiz = document.documentElement;
    if (tema === "sistema") raiz.removeAttribute("data-tema");
    else raiz.setAttribute("data-tema", tema);
    localStorage.setItem("sigrep_tema", tema);
  }, [tema]);

  return [tema, setTema];
}

function SelectorTema() {
  const [tema, setTema] = useTema();
  const siguiente: Record<Tema, Tema> = {
    sistema: "claro",
    claro: "oscuro",
    oscuro: "sistema",
  };
  const iconos: Record<Tema, string> = {
    sistema: "◐",
    claro: "☀",
    oscuro: "☾",
  };

  return (
    <button
      type="button"
      className="boton boton--sutil boton--pequeno"
      onClick={() => setTema(siguiente[tema])}
      aria-label={`Cambiar tema. Actual: ${tema}`}
      title={`Tema: ${tema}. Pulse para cambiar.`}
    >
      {iconos[tema]}
    </button>
  );
}

/**
 * Menú de usuario del pie de la barra lateral.
 *
 * Desde aquí sale el cambio de clave voluntario: el mismo formulario que impone
 * la pantalla obligatoria, disponible siempre para quien quiera cambiarla sin
 * que se lo exijan. Se apoya en `<details>`, como el resto de desplegables de
 * la interfaz, para no reimplementar el foco ni el cierre con Escape.
 */

function MenuUsuario({ enCabecera = false }: { enCabecera?: boolean }) {
  const { usuario, salir } = useAuth();
  const [menuAbierto, setMenuAbierto] = useState(false);
  const [dialogoAbierto, setDialogoAbierto] = useState(false);
  const [cambiada, setCambiada] = useState(false);

  if (!usuario) return null;

  function cerrarDialogo() {
    setDialogoAbierto(false);
    setCambiada(false);
  }

  return (
    <div className={enCabecera ? "cabecera__usuario" : "barra-lateral__usuario"}>
      <details
        className={`menu-usuario${enCabecera ? " menu-usuario--cabecera" : ""}`}
        open={menuAbierto}
        onToggle={(evento) => setMenuAbierto(evento.currentTarget.open)}
      >
        <summary className="menu-usuario__disparador">
          {enCabecera ? (
            <span className="cabecera__avatar" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor">
                <circle cx="12" cy="8" r="4" />
                <path d="M4 20c0-4 3.6-6.5 8-6.5s8 2.5 8 6.5v1H4z" />
              </svg>
            </span>
          ) : null}
          <span className="menu-usuario__identidad">
            <span className="barra-lateral__nombre">{usuario.nombre}</span>
            {enCabecera ? null : (
              <span className="tenue">
                {usuario.rol.replaceAll("_", " ").toLowerCase()}
              </span>
            )}
          </span>
          <span className="menu-usuario__signo" aria-hidden="true">
            ▾
          </span>
        </summary>

        <div className="menu-usuario__panel">
          <p className="tenue">Sesión de «{usuario.usuario}»</p>
          <button
            type="button"
            className="boton boton--pequeno boton--bloque"
            onClick={() => {
              setMenuAbierto(false);
              setCambiada(false);
              setDialogoAbierto(true);
            }}
          >
            Cambiar mi clave
          </button>
          {enCabecera ? (
            <>
              <div className="menu-usuario__fila">
                <span className="tenue">Tema</span>
                <SelectorTema />
              </div>
              <button
                type="button"
                className="boton boton--pequeno boton--bloque"
                onClick={salir}
              >
                Cerrar sesión
              </button>
            </>
          ) : null}
        </div>
      </details>

      <Dialogo
        abierto={dialogoAbierto}
        titulo="Cambiar mi clave"
        onCerrar={cerrarDialogo}
        pie={
          cambiada ? (
            <button
              type="button"
              className="boton boton--principal"
              onClick={cerrarDialogo}
            >
              Listo
            </button>
          ) : undefined
        }
      >
        {cambiada ? (
          <div className="aviso aviso--exito" role="status">
            <div>
              <strong>Clave cambiada.</strong>
              <p>
                La próxima vez que entre use la nueva. No hace falta volver a
                iniciar sesión.
              </p>
            </div>
          </div>
        ) : (
          <FormularioCambioClave onListo={() => setCambiada(true)} />
        )}
      </Dialogo>
    </div>
  );
}

function BarraLateral() {
  const { tieneRol, tienePermiso, usuario } = useAuth();
  const marca = useMarcaElegida();
  const [menuMovilAbierto, setMenuMovilAbierto] = useState(false);
  const permisosGranulares =
    usuario?.rol === "CONSULTA" &&
    usuario.permisos.some((codigo) =>
      marca.clave === "agropecuaria"
        ? codigo.startsWith("PERMISO_AGRO_")
        : !codigo.startsWith("PERMISO_AGRO_"),
    );

  return (
    <aside className="barra-lateral">
      {usaEstiloGerencial(marca) ? (
        <>
          <div className="marca marca--sigrep">
            <span className="marca__grafico" aria-hidden="true">
              <i />
              <i />
              <i />
            </span>
            <span>
              <span className="marca__nombre">SIGREP</span>
              <span className="marca__lema">Sistema Gerencial de Reportes</span>
            </span>
          </div>
          <div className="marca__empresa">
            <img
              src={marca.logo}
              alt=""
              width={54}
              height={54}
            />
            <span>
              <strong>{marca.nombre}</strong>
              <small>{lemaEmpresa(marca)}</small>
            </span>
          </div>
        </>
      ) : (
        <div className="marca">
          <img
            className="marca__logo"
            src={marca.logo}
            alt=""
            width={anchoLogo(marca, ALTO_LOGO)}
            height={ALTO_LOGO}
          />
          <span>
            <span className="marca__nombre">SIGREP</span>
            <br />
            {/* El nombre de la unidad, no el del grupo: es lo que distingue a
                esta instancia de las otras dos, y el logo de al lado ya lo dice
                en imagen —por eso su `alt` va vacío, para no repetirlo—. */}
            <span className="marca__lema">{marca.nombre}</span>
          </span>
        </div>
      )}

      <button
        type="button"
        className="barra-lateral__menu-movil"
        aria-expanded={menuMovilAbierto}
        aria-controls="navegacion-principal"
        onClick={() => setMenuMovilAbierto((abierto) => !abierto)}
      >
        <span aria-hidden="true">{menuMovilAbierto ? "×" : "☰"}</span>
        {menuMovilAbierto ? "Cerrar menú" : "Menú"}
      </button>

      <nav
        id="navegacion-principal"
        className={`navegacion${menuMovilAbierto ? " navegacion--abierta" : ""}`}
        aria-label="Navegación principal"
      >
        {menuDe(marca.clave).map((grupo) => {
          const visibles = grupo.items.filter(
            (item) => {
              if (permisosGranulares) {
                return Boolean(item.permiso && tienePermiso(item.permiso));
              }
              return !item.roles || tieneRol(...item.roles);
            },
          );
          if (visibles.length === 0) return null;

          return (
            <div key={grupo.titulo}>
              <p className="navegacion__grupo">{grupo.titulo}</p>
              {visibles.map((item) => (
                <NavLink
                  key={item.ruta}
                  to={item.ruta}
                  end={item.ruta === "/"}
                  className="enlace-nav"
                >
                  <span className="enlace-nav__icono" aria-hidden="true">
                    {item.icono}
                  </span>
                  {item.etiqueta}
                </NavLink>
              ))}
            </div>
          );
        })}
      </nav>

      {/* En el estilo gerencial el usuario vive en la cabecera, junto al corte,
          y la barra lateral termina en la ola decorativa. */}
      {usaEstiloGerencial(marca) ? (
        <span className="barra-lateral__ola" aria-hidden="true" />
      ) : (
        <MenuUsuario />
      )}
    </aside>
  );
}

/**
 * Período y fecha de corte, siempre visibles.
 *
 * §6 lo pide sin excepciones y con razón: un reporte sin fecha de corte es un
 * reporte que alguien va a malinterpretar. Va en la cabecera fija, así que
 * acompaña al usuario en las siete pantallas y en cualquier punto del scroll.
 */
function Corte() {
  const { filtros } = useFiltros();
  const hoy = new Date();
  const corteEfectivo =
    filtros.hasta ??
    `${hoy.getFullYear()}-${String(hoy.getMonth() + 1).padStart(2, "0")}-${String(hoy.getDate()).padStart(2, "0")}`;

  return (
    <div className="corte">
      <span className="corte__periodo">{periodoLargo(filtros.periodo)}</span>
      <span className="corte__fecha">
        Corte: <strong>{fechaLarga(corteEfectivo)}</strong>
        {filtros.hasta ? null : <span className="corte__hoy"> (hoy)</span>}
      </span>
    </div>
  );
}

export function Disposicion({ children }: { children?: ReactNode }) {
  const { salir } = useAuth();
  const { pathname } = useLocation();
  const marca = useMarcaElegida();
  // "/" es el índice de varias unidades distintas: el título no puede salir de
  // un mapa indexado solo por ruta o Grupo Santacruz heredaría "Tablero
  // gerencial", que es el título de otra compañía.
  const titulo =
    pathname === "/" && marca.clave === "grupo-santacruz"
      ? "Resumen financiero"
      : pathname === "/" && marca.clave === "transantacruz"
        ? "Dashboard de facturación"
        : marca.clave === "agroporcicola"
          ? (TITULOS_PORCICOLA[pathname] ?? TITULOS[pathname] ?? "SIGREP")
          : marca.clave === "transantacruz"
            ? (TITULOS_TRANSANTACRUZ[pathname] ?? TITULOS[pathname] ?? "SIGREP")
            : (TITULOS[pathname] ?? "SIGREP");
  const subtitulo =
    pathname === "/agro"
      ? "Seguimiento de ventas, presupuesto y desempeño comercial"
      : pathname === "/" && marca.clave === "transantacruz"
        ? "Facturación de transporte frente a la meta anual"
        : null;

  return (
    <div className="disposicion">
      <BarraLateral />

      <div className="principal">
        <header className="cabecera">
          <div className="cabecera__identidad">
            <h1 className="cabecera__titulo">{titulo}</h1>
            {subtitulo ? <p className="cabecera__subtitulo">{subtitulo}</p> : null}
          </div>
          <Corte />
          <div className="cabecera__acciones">
            {MODO_EJEMPLOS ? (
              <span
                className="distintivo distintivo--aviso"
                title="La aplicación no está consultando el backend: las cifras son ficticias."
              >
                ⚠ Datos de ejemplo
              </span>
            ) : null}
            {usaEstiloGerencial(marca) ? (
              <>
                <span
                  className="cabecera__notificacion"
                  title="Sin notificaciones pendientes"
                  aria-label="Sin notificaciones pendientes"
                >
                  <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z" />
                    <path d="M10 20a2 2 0 0 0 4 0" />
                  </svg>
                  <i aria-hidden="true" />
                </span>
                <MenuUsuario enCabecera />
              </>
            ) : (
              <>
                <SelectorTema />
                <button
                  type="button"
                  className="boton boton--pequeno"
                  onClick={salir}
                >
                  Cerrar sesión
                </button>
              </>
            )}
          </div>
        </header>

        <main className="contenido">{children ?? <Outlet />}</main>
      </div>
    </div>
  );
}
