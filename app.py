"""
NetAudit CPP - Interfaz Web Interactiva en Python (Streamlit + Plotly).

Sistema de Auditoría y Optimización de Recorridos en Redes de Comunicaciones
mediante el Problema del Cartero Chino No Dirigido.

Ejecución:
    streamlit run app.py
"""

from __future__ import annotations

import copy
import csv
import io
import json
import math
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import plotly.graph_objects as go
import streamlit as st

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from codigo.cartero import (  # noqa: E402
    ErrorValidacionRed,
    cargar_red_json,
    resolver_cartero_chino,
)
from codigo.experimentos import construir_escenarios  # noqa: E402
from pruebas.oraculo import (  # noqa: E402
    SEMILLA_ORACULO,
    generar_redes_aleatorias,
    resolver_por_oraculo,
)

RUTA_RED_BASE = RAIZ / "datos" / "red_base.json"

PRESET_LABELS = {
    "Topología Base": "base",
    "Degradación EF=6": "degradacion_ef6",
    "Caída de enlace Sin CF": "caida_sin_cf",
}


# ============================================================================
# Utilidades de layout y visualización con Plotly
# ============================================================================

def calcular_posiciones(nodos: list[str], posiciones_base: dict[str, list[float]] | None = None) -> dict[str, tuple[float, float]]:
    """Usa posiciones predefinidas si existen y distribuye nodos adicionales en círculo."""
    pos: dict[str, tuple[float, float]] = {}
    base = posiciones_base or {}
    sin_posicion: list[str] = []

    for n in nodos:
        if n in base and len(base[n]) == 2:
            pos[n] = (float(base[n][0]), float(base[n][1]))
        else:
            sin_posicion.append(n)

    if sin_posicion:
        if pos:
            cx = sum(x for x, _ in pos.values()) / len(pos)
            cy = sum(y for _, y in pos.values()) / len(pos)
            radio = max(
                1.8,
                max(math.hypot(x - cx, y - cy) for x, y in pos.values()) + 0.9,
            )
        else:
            cx, cy, radio = 0.0, 0.0, 1.5

        total = len(sin_posicion)
        for idx, n in enumerate(sin_posicion):
            angulo = (2.0 * math.pi * idx) / total + (math.pi / 6.0)
            pos[n] = (cx + radio * math.cos(angulo), cy + radio * math.sin(angulo))

    return pos


def _curva_bezier_cuadratica(
    x0: float, y0: float, x1: float, y1: float, curvatura: float, muestras: int = 21
) -> tuple[list[float], list[float], tuple[float, float]]:
    """Genera puntos (xs, ys) y el punto medio (mx, my) de una curva cuadrática entre dos nodos."""
    mx_base = (x0 + x1) / 2.0
    my_base = (y0 + y1) / 2.0
    dx = x1 - x0
    dy = y1 - y0
    dist = math.hypot(dx, dy) or 1.0
    # Vector normal unitario
    nx = -dy / dist
    ny = dx / dist

    cx = mx_base + nx * curvatura
    cy = my_base + ny * curvatura

    xs: list[float] = []
    ys: list[float] = []
    for k in range(muestras):
        t = k / (muestras - 1)
        one_minus_t = 1.0 - t
        px = one_minus_t * one_minus_t * x0 + 2 * one_minus_t * t * cx + t * t * x1
        py = one_minus_t * one_minus_t * y0 + 2 * one_minus_t * t * cy + t * t * y1
        xs.append(px)
        ys.append(py)

    mid_idx = muestras // 2
    return xs, ys, (xs[mid_idx], ys[mid_idx])


def construir_figura_grafo(
    datos_red: dict[str, Any],
    resultado: dict[str, Any],
    paso_actual: int = 0,
) -> go.Figure:
    """Construye la figura interactiva de Plotly con nodos impares, duplicaciones y paso activo."""
    nodos = resultado["nodos"]
    aristas = resultado["aristas"]
    impares = set(resultado["paridad"]["vertices_impares"])
    grados = resultado["paridad"]["grados"]
    inicio = resultado["inicio"]
    duplicaciones = Counter(resultado["emparejamiento"]["aristas_duplicadas_ids"])
    sec_nodos = resultado["circuito"]["secuencia_nodos"]
    sec_aristas = resultado["circuito"]["secuencia_aristas"]

    pos = calcular_posiciones(nodos, datos_red.get("posiciones"))

    # Agrupar aristas paralelas por par no ordenado (min(u,v), max(u,v))
    grupos_paralelos: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for a in aristas:
        clave = (min(a["u"], a["v"]), max(a["u"], a["v"]))
        grupos_paralelos[clave].append(a)

    arista_activa_id = None
    nodo_actual = inicio
    if paso_actual > 0 and paso_actual <= len(sec_aristas):
        arista_activa_id = sec_aristas[paso_actual - 1]
        nodo_actual = sec_nodos[paso_actual]

    fig = go.Figure()

    # Trazas de enlaces originales, duplicados y arista activa
    leyenda_original_agregada = False
    leyenda_duplicada_agregada = False
    leyenda_activa_agregada = False

    etiquetas_x: list[float] = []
    etiquetas_y: list[float] = []
    etiquetas_txt: list[str] = []

    for clave, lista_a in grupos_paralelos.items():
        k = len(lista_a)
        for idx, a in enumerate(lista_a):
            u, v = a["u"], a["v"]
            x0, y0 = pos[u]
            x1, y1 = pos[v]
            # Curvatura simétrica para enlaces paralelos
            if k == 1:
                curv = 0.0
            else:
                curv = (idx - (k - 1) / 2.0) * 0.34

            xs, ys, (mx, my) = _curva_bezier_cuadratica(x0, y0, x1, y1, curv)
            veces_dup = duplicaciones.get(a["id"], 0)
            es_activa = arista_activa_id == a["id"]

            # Traza enlace original
            fig.add_trace(
                go.Scatter(
                    x=xs,
                    y=ys,
                    mode="lines",
                    line=dict(color="#64748B", width=3),
                    name="Enlace original",
                    legendgroup="original",
                    showlegend=not leyenda_original_agregada,
                    hoverinfo="text",
                    hovertext=(
                        f"Enlace ID {a['id']}: {u}-{v}<br>"
                        f"Costo unitario: {a['costo']}<br>"
                        f"Duplicaciones: {veces_dup}"
                    ),
                )
            )
            leyenda_original_agregada = True

            # Traza enlace duplicado (discontinuo, ligeramente desplazado)
            if veces_dup > 0:
                offset_dup = curv + (0.14 if curv >= 0 else -0.14)
                dxs, dys, _ = _curva_bezier_cuadratica(x0, y0, x1, y1, offset_dup)
                fig.add_trace(
                    go.Scatter(
                        x=dxs,
                        y=dys,
                        mode="lines",
                        line=dict(color="#F59E0B", width=3.5, dash="dash"),
                        name="Enlace duplicado",
                        legendgroup="duplicado",
                        showlegend=not leyenda_duplicada_agregada,
                        hoverinfo="text",
                        hovertext=(
                            f"Duplicado ID {a['id']}: {u}-{v}<br>"
                            f"Veces duplicado: {veces_dup} (+{veces_dup * a['costo']})"
                        ),
                    )
                )
                leyenda_duplicada_agregada = True

            # Traza arista activa del simulador paso a paso
            if es_activa:
                fig.add_trace(
                    go.Scatter(
                        x=xs,
                        y=ys,
                        mode="lines",
                        line=dict(color="#10B981", width=7),
                        name="Enlace activo (paso actual)",
                        legendgroup="activo",
                        showlegend=not leyenda_activa_agregada,
                        hoverinfo="text",
                        hovertext=f"Paso {paso_actual}: ID {a['id']} ({u}-{v}), costo {a['costo']}",
                    )
                )
                leyenda_activa_agregada = True

            etiquetas_x.append(mx)
            etiquetas_y.append(my)
            sufijo_dup = f" [x{1 + veces_dup}]" if veces_dup > 0 else ""
            etiquetas_txt.append(f"#{a['id']} ({a['costo']}){sufijo_dup}")

    # Etiquetas de enlaces
    fig.add_trace(
        go.Scatter(
            x=etiquetas_x,
            y=etiquetas_y,
            mode="text",
            text=etiquetas_txt,
            textfont=dict(size=11, color="#0F172A"),
            hoverinfo="skip",
            showlegend=False,
        )
    )

    # Nodos: separar pares vs impares
    nodos_pares = [n for n in nodos if n not in impares]
    nodos_impares = [n for n in nodos if n in impares]

    if nodos_pares:
        fig.add_trace(
            go.Scatter(
                x=[pos[n][0] for n in nodos_pares],
                y=[pos[n][1] for n in nodos_pares],
                mode="markers+text",
                text=nodos_pares,
                textposition="middle center",
                textfont=dict(size=13, color="#FFFFFF"),
                marker=dict(
                    size=34,
                    color="#1E3A8A",
                    line=dict(
                        width=[4 if n == inicio else 2 for n in nodos_pares],
                        color=["#10B981" if n == inicio else "#93C5FD" for n in nodos_pares],
                    ),
                ),
                name="Nodo grado par",
                hoverinfo="text",
                hovertext=[
                    f"Nodo {n} (Par, grado={grados[n]})" + (" [ORIGEN]" if n == inicio else "")
                    for n in nodos_pares
                ],
            )
        )

    if nodos_impares:
        fig.add_trace(
            go.Scatter(
                x=[pos[n][0] for n in nodos_impares],
                y=[pos[n][1] for n in nodos_impares],
                mode="markers+text",
                text=nodos_impares,
                textposition="middle center",
                textfont=dict(size=13, color="#FFFFFF"),
                marker=dict(
                    size=36,
                    color="#DC2626",
                    line=dict(
                        width=[4 if n == inicio else 2 for n in nodos_impares],
                        color=["#10B981" if n == inicio else "#FCA5A5" for n in nodos_impares],
                    ),
                ),
                name="Nodo grado impar (T)",
                hoverinfo="text",
                hovertext=[
                    f"Nodo {n} (Impar, grado={grados[n]})" + (" [ORIGEN]" if n == inicio else "")
                    for n in nodos_impares
                ],
            )
        )

    # Indicador del nodo actual en la simulación paso a paso
    nx_act, ny_act = pos[nodo_actual]
    fig.add_trace(
        go.Scatter(
            x=[nx_act],
            y=[ny_act],
            mode="markers",
            marker=dict(
                size=46,
                color="rgba(16, 185, 129, 0.15)",
                line=dict(color="#10B981", width=3),
            ),
            name=f"Posición actual ({nodo_actual})",
            hoverinfo="text",
            hovertext=f"Posición del auditor en paso {paso_actual}: {nodo_actual}",
        )
    )

    fig.update_layout(
        height=520,
        margin=dict(l=16, r=16, t=30, b=16),
        plot_bgcolor="#F8FAFC",
        paper_bgcolor="#FFFFFF",
        xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
        yaxis=dict(showgrid=False, zeroline=False, showticklabels=False, scaleanchor="x", scaleratio=1),
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0),
    )
    return fig


def generar_csv_bytes(tabla_auditoria: list[dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    campos = ["id", "enlace", "u", "v", "costo_unitario", "veces_recorrido", "duplicaciones", "aporte"]
    writer = csv.DictWriter(buf, fieldnames=campos)
    writer.writeheader()
    for fila in tabla_auditoria:
        writer.writerow({c: fila[c] for c in campos})
    return buf.getvalue().encode("utf-8")


# ============================================================================
# Estado de sesión
# ============================================================================

def inicializar_estado() -> None:
    if "red_actual" not in st.session_state:
        red_base = cargar_red_json(RUTA_RED_BASE)
        st.session_state.red_base = red_base
        st.session_state.escenarios = construir_escenarios(red_base)
        st.session_state.preset_seleccionado = "Topología Base"
        st.session_state.red_actual = copy.deepcopy(st.session_state.escenarios["base"])
        st.session_state.paso_actual = 0


def cargar_preset(nombre_preset: str) -> None:
    clave = PRESET_LABELS[nombre_preset]
    st.session_state.preset_seleccionado = nombre_preset
    st.session_state.red_actual = copy.deepcopy(st.session_state.escenarios[clave])
    st.session_state.paso_actual = 0


def siguiente_id_arista(aristas: list[dict[str, Any]]) -> int:
    enteros = [a["id"] for a in aristas if isinstance(a["id"], int) and not isinstance(a["id"], bool)]
    return (max(enteros) + 1) if enteros else 0


# ============================================================================
# Pestaña 1: Topología y Simulador de Recorrido
# ============================================================================

def render_tab_topologia(resultado: dict[str, Any] | None, error_validacion: str | None) -> None:
    red = st.session_state.red_actual

    col_izq, col_der = st.columns([1.05, 1.95], gap="large")

    with col_izq:
        st.subheader("Configuración de Topología")

        preset = st.selectbox(
            "Escenario preconfigurado",
            options=list(PRESET_LABELS.keys()),
            index=list(PRESET_LABELS.keys()).index(st.session_state.preset_seleccionado),
        )
        if st.button("Cargar preset seleccionado", use_container_width=True):
            cargar_preset(preset)
            st.rerun()

        nodos_disponibles = list(red.get("nodos", []))
        if nodos_disponibles:
            idx_inicio = nodos_disponibles.index(red["inicio"]) if red.get("inicio") in nodos_disponibles else 0
            nuevo_inicio = st.selectbox("Nodo origen / depósito", options=nodos_disponibles, index=idx_inicio)
            if nuevo_inicio != red.get("inicio"):
                red["inicio"] = nuevo_inicio
                st.session_state.paso_actual = 0
                st.rerun()

        st.markdown("---")
        with st.expander("Gestionar nodos (switches / racks)", expanded=False):
            nuevo_nodo = st.text_input("Nombre del nuevo nodo (ej. J)", key="input_nuevo_nodo").strip()
            if st.button("Agregar nodo", use_container_width=True):
                if not nuevo_nodo:
                    st.warning("Ingresa un nombre válido para el nodo.")
                elif nuevo_nodo in red["nodos"]:
                    st.warning(f"El nodo '{nuevo_nodo}' ya existe.")
                else:
                    red["nodos"].append(nuevo_nodo)
                    st.session_state.paso_actual = 0
                    st.rerun()

            if len(red["nodos"]) > 1:
                nodo_eliminar = st.selectbox("Eliminar nodo", options=red["nodos"], key="sel_del_nodo")
                if st.button("Eliminar nodo y sus enlaces", use_container_width=True):
                    red["nodos"] = [n for n in red["nodos"] if n != nodo_eliminar]
                    red["aristas"] = [a for a in red["aristas"] if a["u"] != nodo_eliminar and a["v"] != nodo_eliminar]
                    if red.get("inicio") == nodo_eliminar and red["nodos"]:
                        red["inicio"] = red["nodos"][0]
                    st.session_state.paso_actual = 0
                    st.rerun()

        with st.expander("Agregar enlace (admite paralelos)", expanded=False):
            if len(red["nodos"]) >= 2:
                c1, c2 = st.columns(2)
                u_new = c1.selectbox("Extremo U", options=red["nodos"], key="new_edge_u")
                v_new = c2.selectbox(
                    "Extremo V",
                    options=red["nodos"],
                    index=1 if len(red["nodos"]) > 1 else 0,
                    key="new_edge_v",
                )
                costo_new = st.number_input("Costo entero (> 0)", min_value=1, value=2, step=1, key="new_edge_cost")
                if st.button("Agregar enlace", use_container_width=True):
                    if u_new == v_new:
                        st.error("No se permiten lazos (U == V).")
                    else:
                        red["aristas"].append(
                            {
                                "id": siguiente_id_arista(red["aristas"]),
                                "u": u_new,
                                "v": v_new,
                                "costo": int(costo_new),
                            }
                        )
                        st.session_state.paso_actual = 0
                        st.rerun()

        with st.expander("Modificar o eliminar enlace existente", expanded=True):
            if red["aristas"]:
                opciones_aristas = {
                    f"ID {a['id']} | {a['u']}-{a['v']} (costo={a['costo']})": idx
                    for idx, a in enumerate(red["aristas"])
                }
                etiqueta_sel = st.selectbox("Seleccionar enlace", options=list(opciones_aristas.keys()))
                idx_sel = opciones_aristas[etiqueta_sel]
                arista_sel = red["aristas"][idx_sel]

                nuevo_costo = st.number_input(
                    f"Nuevo costo para ID {arista_sel['id']} ({arista_sel['u']}-{arista_sel['v']})",
                    min_value=1,
                    value=int(arista_sel["costo"]),
                    step=1,
                    key=f"edit_cost_{arista_sel['id']}",
                )
                b1, b2 = st.columns(2)
                if b1.button("Actualizar costo", use_container_width=True):
                    red["aristas"][idx_sel]["costo"] = int(nuevo_costo)
                    st.session_state.paso_actual = 0
                    st.rerun()
                if b2.button("Eliminar enlace", use_container_width=True):
                    red["aristas"].pop(idx_sel)
                    st.session_state.paso_actual = 0
                    st.rerun()
            else:
                st.info("No hay enlaces en la topología.")

    with col_der:
        st.subheader("Visualización Interactiva y Simulador Paso a Paso")
        if error_validacion:
            st.error(f"Error de validación en la topología actual: {error_validacion}")
            return
        assert resultado is not None

        sec_nodos = resultado["circuito"]["secuencia_nodos"]
        sec_aristas = resultado["circuito"]["secuencia_aristas"]
        total_pasos = len(sec_aristas)

        if st.session_state.paso_actual > total_pasos:
            st.session_state.paso_actual = 0

        # Controles de paso
        b_prev, b_next, b_reset, col_slider = st.columns([1, 1, 1, 3])
        if b_prev.button("Paso anterior", use_container_width=True, disabled=st.session_state.paso_actual <= 0):
            st.session_state.paso_actual -= 1
            st.rerun()
        if b_next.button("Paso siguiente", use_container_width=True, disabled=st.session_state.paso_actual >= total_pasos):
            st.session_state.paso_actual += 1
            st.rerun()
        if b_reset.button("Reiniciar", use_container_width=True):
            st.session_state.paso_actual = 0
            st.rerun()

        paso_slider = col_slider.slider(
            "Paso del circuito euleriano",
            min_value=0,
            max_value=total_pasos,
            value=st.session_state.paso_actual,
            label_visibility="collapsed",
        )
        if paso_slider != st.session_state.paso_actual:
            st.session_state.paso_actual = paso_slider
            st.rerun()

        paso = st.session_state.paso_actual
        aristas_por_id = {a["id"]: a for a in resultado["aristas"]}
        costo_acumulado = sum(aristas_por_id[eid]["costo"] for eid in sec_aristas[:paso])

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Paso actual", f"{paso} / {total_pasos}")
        m2.metric("Nodo actual", sec_nodos[paso])
        m3.metric("Costo acumulado", f"{costo_acumulado} / {resultado['metricas']['C_optimo']}")
        if paso > 0:
            eid_act = sec_aristas[paso - 1]
            m4.metric("Enlace activo", f"ID {eid_act} ({sec_nodos[paso - 1]}→{sec_nodos[paso]})")
        else:
            m4.metric("Enlace activo", "Inicio en depósito")

        fig = construir_figura_grafo(red, resultado, paso_actual=paso)
        st.plotly_chart(fig, use_container_width=True)

        st.caption(
            f"**Recorrido óptimo completo ({total_pasos} tramos):** "
            + " → ".join(sec_nodos)
        )


# ============================================================================
# Pestaña 2: Auditoría Matemática y Exportación
# ============================================================================

def render_tab_auditoria(resultado: dict[str, Any] | None, error_validacion: str | None) -> None:
    if error_validacion or resultado is None:
        st.error(f"No es posible auditar la topología actual: {error_validacion}")
        return

    m = resultado["metricas"]
    p = resultado["paridad"]
    emp = resultado["emparejamiento"]
    ver = resultado["verificacion"]

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Costo base (W)", m["W"])
    c2.metric("Costo extra", m["extra"])
    c3.metric("Óptimo (C*)", m["C_optimo"])
    c4.metric("Referencia (2W)", m["referencia_2W"])
    c5.metric("Reducción vs 2W", f"{m['reduccion_pct']:.2f}%")

    if ver["valido"]:
        st.success(
            "Verificación interna automática: **PASS** — "
            "Cierre ✓ | Continuidad ✓ | Cobertura total ✓ | Uso único de copias ✓ | "
            f"Exactitud W + extra == C* ({m['W']} + {m['extra']} == {m['C_optimo']}) ✓"
        )
    else:
        st.error("Verificación interna automática: FAIL")

    col_mat, col_emp = st.columns(2, gap="large")
    with col_mat:
        st.subheader("Matriz de Distancias Mínimas entre Impares (T)")
        impares = p["vertices_impares"]
        if not impares:
            st.info("La red es euleriana (0 vértices de grado impar). No se requieren duplicaciones.")
        else:
            filas_matriz = []
            for u in impares:
                fila = {"Nodo": u}
                for v in impares:
                    fila[v] = resultado["matriz_distancias_impares"][u][v]
                filas_matriz.append(fila)
            st.dataframe(filas_matriz, use_container_width=True, hide_index=True)

    with col_emp:
        st.subheader("Emparejamientos Evaluados")
        if not emp["emparejamientos_evaluados"]:
            st.info("Sin emparejamientos necesarios.")
        else:
            filas_emp = []
            for item in emp["emparejamientos_evaluados"]:
                es_opt = item["etiqueta"] == emp["etiqueta_optima"] and item["costo"] == emp["costo_extra"]
                filas_emp.append(
                    {
                        "Emparejamiento": item["etiqueta"],
                        "Costo extra": item["costo"],
                        "C* resultante": m["W"] + item["costo"],
                        "Estado": "ÓPTIMO" if es_opt else "Subóptimo / Alternativo",
                    }
                )
            st.dataframe(filas_emp, use_container_width=True, hide_index=True)

        if emp["detalle_duplicaciones"]:
            st.caption("Rutas mínimas duplicadas:")
            for det in emp["detalle_duplicaciones"]:
                st.write(
                    f"- Pareja **{det['etiqueta']}** (costo {det['costo']}): "
                    f"`{' -> '.join(det['nodos'])}` | IDs duplicados: `{det['aristas_ids']}`"
                )

    st.subheader("Tabla de Auditoría de Multiplicidades por Enlace")
    tabla_vista = [
        {
            "ID": f["id"],
            "Enlace": f["enlace"],
            "Costo": f["costo_unitario"],
            "Veces": f["veces_recorrido"],
            "Duplicaciones": f["duplicaciones"],
            "Aporte": f["aporte"],
        }
        for f in resultado["tabla_auditoria"]
    ]
    st.dataframe(tabla_vista, use_container_width=True, hide_index=True)

    st.subheader("Exportación Directa")
    col_d1, col_d2 = st.columns(2)
    json_bytes = json.dumps(resultado, indent=2, ensure_ascii=False).encode("utf-8")
    csv_bytes = generar_csv_bytes(resultado["tabla_auditoria"])

    col_d1.download_button(
        label="Descargar reporte completo (JSON)",
        data=json_bytes,
        file_name="netaudit_resultado.json",
        mime="application/json",
        use_container_width=True,
    )
    col_d2.download_button(
        label="Descargar tabla de auditoría (CSV)",
        data=csv_bytes,
        file_name="netaudit_auditoria.csv",
        mime="text/csv",
        use_container_width=True,
    )


# ============================================================================
# Pestaña 3: Análisis Paramétrico (EF = t)
# ============================================================================

def render_tab_parametrico() -> None:
    st.subheader("Análisis Paramétrico de Sensibilidad de Enlace (t = 1..10)")

    red_actual = st.session_state.red_actual
    if not red_actual.get("aristas"):
        st.warning("La topología actual no tiene enlaces para analizar.")
        return

    opciones_aristas = {
        f"ID {a['id']} ({a['u']}-{a['v']}, costo actual={a['costo']})": a["id"]
        for a in red_actual["aristas"]
    }
    etiquetas = list(opciones_aristas.keys())
    idx_ef = next((i for i, lbl in enumerate(etiquetas) if lbl.startswith("ID 6 (E-F")), 0)

    col_sel, col_t = st.columns([1.4, 1.6])
    etiqueta_elegida = col_sel.selectbox(
        "Enlace a variar",
        options=etiquetas,
        index=idx_ef,
    )
    arista_id_obj = opciones_aristas[etiqueta_elegida]
    t_seleccionado = col_t.slider("Valor de inspección t", min_value=1, max_value=10, value=4, step=1)

    filas: list[dict[str, Any]] = []
    try:
        for t in range(1, 11):
            red_t = copy.deepcopy(red_actual)
            for a in red_t["aristas"]:
                if a["id"] == arista_id_obj:
                    a["costo"] = t
            res_t = resolver_cartero_chino(red_t, inicio=red_t.get("inicio"))
            m = res_t["metricas"]
            filas.append(
                {
                    "t": t,
                    "W": m["W"],
                    "Extra": m["extra"],
                    "C*(t)": m["C_optimo"],
                    "2W": m["referencia_2W"],
                    "Reducción (%)": m["reduccion_pct"],
                    "Emparejamiento": res_t["emparejamiento"]["etiqueta_optima"],
                }
            )
    except ErrorValidacionRed as exc:
        st.error(f"No se pudo ejecutar el análisis paramétrico: {exc}")
        return

    # Detectar puntos de quiebre (cambio de pendiente en C*(t))
    ts = [f["t"] for f in filas]
    cs = [f["C*(t)"] for f in filas]
    quiebres: list[int] = []
    for i in range(1, len(ts) - 1):
        pend_izq = cs[i] - cs[i - 1]
        pend_der = cs[i + 1] - cs[i]
        if pend_izq != pend_der:
            quiebres.append(ts[i])

    fila_sel = next(f for f in filas if f["t"] == t_seleccionado)
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Costo t seleccionado", t_seleccionado)
    k2.metric("Costo óptimo C*(t)", fila_sel["C*(t)"])
    k3.metric("Costo extra", fila_sel["Extra"])
    k4.metric("Emparejamiento óptimo", fila_sel["Emparejamiento"])

    # Gráfica lineal a trozos
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=ts,
            y=cs,
            mode="lines+markers",
            name="C*(t)",
            line=dict(color="#1D4ED8", width=3),
            marker=dict(size=9),
            hovertemplate="t = %{x}<br>C*(t) = %{y}<extra></extra>",
        )
    )

    # Resaltar el valor t seleccionado
    fig.add_trace(
        go.Scatter(
            x=[t_seleccionado],
            y=[fila_sel["C*(t)"]],
            mode="markers",
            name=f"t seleccionado ({t_seleccionado})",
            marker=dict(size=14, color="#10B981", line=dict(color="#064E3B", width=2)),
        )
    )

    # Marcar puntos de quiebre
    for qb in quiebres:
        c_qb = next(f["C*(t)"] for f in filas if f["t"] == qb)
        fig.add_vline(x=qb, line_dash="dash", line_color="#DC2626", line_width=2)
        fig.add_annotation(
            x=qb,
            y=c_qb,
            text=f"Punto de quiebre (t = {qb}, C* = {c_qb})",
            showarrow=True,
            arrowhead=2,
            ay=-40,
            bgcolor="#FEF2F2",
            bordercolor="#DC2626",
            font=dict(color="#991B1B", size=12),
        )

    fig.update_layout(
        title=f"Curva paramétrica lineal a trozos C*(t) — {etiqueta_elegida}",
        xaxis_title="Costo del enlace (t)",
        yaxis_title="Costo óptimo del recorrido C*(t)",
        xaxis=dict(dtick=1),
        height=420,
        plot_bgcolor="#F8FAFC",
        paper_bgcolor="#FFFFFF",
    )
    st.plotly_chart(fig, use_container_width=True)

    if arista_id_obj == 6 and st.session_state.preset_seleccionado == "Topología Base":
        st.info(
            "Para la topología base variando **EF = t**: "
            "`C*(t) = 39 + 2t` para `t <= 4` (emparejamiento `{BF, DH}`) y "
            "`C*(t) = 43 + t` para `t >= 4` (emparejamiento `{BD, FH}`). "
            "El punto de quiebre exacto ocurre en **t = 4** (`C*(4) = 47`)."
        )

    st.dataframe(filas, use_container_width=True, hide_index=True)


# ============================================================================
# Pestaña 4: Verificación y Oráculo
# ============================================================================

def _ejecutar_suite_en_vivo() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Ejecuta las 6 pruebas estructurales y las 100 redes aleatorias contra el oráculo."""
    red_base = cargar_red_json(RUTA_RED_BASE)
    escenarios = construir_escenarios(red_base)
    pruebas: list[dict[str, Any]] = []

    def registrar(nombre: str, fn) -> None:
        t0 = time.perf_counter()
        try:
            detalle = fn()
            estado = "PASS"
        except Exception as exc:
            detalle = str(exc)
            estado = "FAIL"
        ms = (time.perf_counter() - t0) * 1000.0
        pruebas.append(
            {
                "Prueba": nombre,
                "Estado": estado,
                "Tiempo (ms)": round(ms, 2),
                "Detalle": detalle,
            }
        )

    def p1() -> str:
        r_base = resolver_cartero_chino(escenarios["base"], inicio="A")
        r_ef6 = resolver_cartero_chino(escenarios["degradacion_ef6"], inicio="A")
        r_cf = resolver_cartero_chino(escenarios["caida_sin_cf"], inicio="A")
        assert r_base["metricas"]["C_optimo"] == 43
        assert r_ef6["metricas"]["C_optimo"] == 49
        assert r_cf["metricas"]["C_optimo"] == 38
        return "Base=43, EF=6→49, Sin CF→38"

    def p2() -> str:
        r_base = resolver_cartero_chino(escenarios["base"], inicio="A")
        o_base = resolver_por_oraculo(escenarios["base"], inicio="A")
        assert r_base["metricas"]["C_optimo"] == o_base == 43
        return "Solver=43 == Oráculo=43 en topología base"

    def p3() -> str:
        tri = {
            "inicio": "A",
            "nodos": ["A", "B", "C"],
            "aristas": [
                {"id": 0, "u": "A", "v": "B", "costo": 2},
                {"id": 1, "u": "B", "v": "C", "costo": 3},
                {"id": 2, "u": "C", "v": "A", "costo": 4},
            ],
        }
        r = resolver_cartero_chino(tri)
        assert r["metricas"]["C_optimo"] == 9 and r["metricas"]["extra"] == 0
        return "Ciclo triangular (2,3,4) → C*=9 sin duplicaciones"

    def p4() -> str:
        arb = {
            "inicio": "A",
            "nodos": ["A", "B", "C", "D"],
            "aristas": [
                {"id": 0, "u": "A", "v": "B", "costo": 2},
                {"id": 1, "u": "B", "v": "C", "costo": 3},
                {"id": 2, "u": "B", "v": "D", "costo": 4},
            ],
        }
        r = resolver_cartero_chino(arb)
        assert r["metricas"]["W"] == 9 and r["metricas"]["C_optimo"] == 18
        return "Árbol W=9 → C*=18 (2W)"

    def p5() -> str:
        par = {
            "inicio": "A",
            "nodos": ["A", "B"],
            "aristas": [
                {"id": 10, "u": "A", "v": "B", "costo": 2},
                {"id": 20, "u": "A", "v": "B", "costo": 5},
                {"id": 30, "u": "A", "v": "B", "costo": 7},
            ],
        }
        r = resolver_cartero_chino(par)
        assert r["metricas"]["C_optimo"] == 16 and r["emparejamiento"]["aristas_duplicadas_ids"] == [10]
        return "3 enlaces paralelos (2,5,7) → C*=16 (duplica id=10)"

    def p6() -> str:
        casos_inv = [
            {"nodos": ["A", "B", "C"], "inicio": "A", "aristas": [{"id": 0, "u": "A", "v": "B", "costo": 2}]},
            {"nodos": ["A", "B"], "inicio": "A", "aristas": [{"id": 0, "u": "A", "v": "A", "costo": 2}]},
            {"nodos": ["A", "B"], "inicio": "A", "aristas": [{"id": 0, "u": "A", "v": "B", "costo": 0}]},
            {"nodos": ["A", "B"], "inicio": "Z", "aristas": [{"id": 0, "u": "A", "v": "B", "costo": 2}]},
        ]
        for c in casos_inv:
            try:
                resolver_cartero_chino(c)
                raise AssertionError("Debió rechazar entrada inválida.")
            except ErrorValidacionRed:
                pass
        return "Desconectado, lazo, costo<=0 y origen inexistente rechazados"

    registrar("1. Caso base y variantes (43, 49, 38)", p1)
    registrar("2. Coincidencia con oráculo en red base", p2)
    registrar("3. Ciclo triangular (2, 3, 4) -> 9", p3)
    registrar("4. Árbol (W=9) -> 18", p4)
    registrar("5. Enlaces paralelos (2, 5, 7) -> 16", p5)
    registrar("6. Rechazo de entradas inválidas", p6)

    # Contraste masivo contra 100 redes aleatorias (seed=20260928)
    t0_rand = time.perf_counter()
    redes = generar_redes_aleatorias(cantidad=100, seed=SEMILLA_ORACULO)
    coincidencias = 0
    for red in redes:
        r = resolver_cartero_chino(red)
        o = resolver_por_oraculo(red)
        if r["metricas"]["C_optimo"] == o and r["verificacion"]["valido"]:
            coincidencias += 1
    ms_rand = (time.perf_counter() - t0_rand) * 1000.0

    resumen_oraculo = {
        "semilla": SEMILLA_ORACULO,
        "total": len(redes),
        "coincidencias": coincidencias,
        "estado": "PASS" if coincidencias == len(redes) else "FAIL",
        "tiempo_ms": round(ms_rand, 2),
    }
    return pruebas, resumen_oraculo


def render_tab_verificacion() -> None:
    st.subheader("Verificación Automatizada y Contraste contra Oráculo Independiente")
    st.write(
        "El oráculo resuelve el problema mediante búsqueda de camino mínimo (Dijkstra) "
        "sobre el espacio de estados `(nodo_actual, bitmask_aristas_cubiertas)` sin usar "
        "la lógica de emparejamiento ni Hierholzer de `codigo/cartero.py`."
    )

    if st.button("Ejecutar las 6 pruebas estructurales + 100 redes aleatorias (seed=20260928)", type="primary"):
        with st.spinner("Ejecutando pruebas y contraste con oráculo..."):
            pruebas, resumen_oraculo = _ejecutar_suite_en_vivo()
            st.session_state.ultima_verificacion = (pruebas, resumen_oraculo)

    if "ultima_verificacion" in st.session_state:
        pruebas, resumen_oraculo = st.session_state.ultima_verificacion

        todo_pass = all(p["Estado"] == "PASS" for p in pruebas) and resumen_oraculo["estado"] == "PASS"
        if todo_pass:
            st.success(
                f"Suite completa: **PASS** — 6/6 pruebas estructurales y "
                f"{resumen_oraculo['coincidencias']}/{resumen_oraculo['total']} redes aleatorias "
                f"(seed={resumen_oraculo['semilla']}) en {resumen_oraculo['tiempo_ms']} ms."
            )
        else:
            st.error("Se detectaron fallos en la verificación.")

        c1, c2, c3 = st.columns(3)
        c1.metric("Pruebas estructurales", f"{sum(1 for p in pruebas if p['Estado'] == 'PASS')} / {len(pruebas)}")
        c2.metric("Oráculo 100 aleatorias", f"{resumen_oraculo['coincidencias']} / {resumen_oraculo['total']}")
        c3.metric("Tiempo 100 aleatorias", f"{resumen_oraculo['tiempo_ms']} ms")

        st.dataframe(pruebas, use_container_width=True, hide_index=True)


# ============================================================================
# Aplicación principal
# ============================================================================

def main() -> None:
    st.set_page_config(
        page_title="NetAudit CPP | Auditoría de Redes",
        page_icon="🕸️",
        layout="wide",
    )
    inicializar_estado()

    st.title("NetAudit CPP")
    st.caption(
        "Sistema de Auditoría y Optimización de Recorridos en Redes de Comunicaciones "
        "mediante el Problema del Cartero Chino No Dirigido (100% Python)"
    )

    resultado: dict[str, Any] | None = None
    error_validacion: str | None = None
    try:
        resultado = resolver_cartero_chino(
            st.session_state.red_actual,
            inicio=st.session_state.red_actual.get("inicio"),
        )
    except ErrorValidacionRed as exc:
        error_validacion = str(exc)

    tab1, tab2, tab3, tab4 = st.tabs(
        [
            "1. Topología y Simulador de Recorrido",
            "2. Auditoría Matemática y Exportación",
            "3. Análisis Paramétrico (EF = t)",
            "4. Verificación y Oráculo",
        ]
    )

    with tab1:
        render_tab_topologia(resultado, error_validacion)
    with tab2:
        render_tab_auditoria(resultado, error_validacion)
    with tab3:
        render_tab_parametrico()
    with tab4:
        render_tab_verificacion()


if __name__ == "__main__":
    main()
