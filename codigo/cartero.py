"""
NetAudit CPP - Motor algorítmico del Problema del Cartero Chino No Dirigido.

Implementado exclusivamente con la biblioteca estándar de Python (3.11+).
Consta de 5 etapas claramente separadas:
1. Validación estricta de entrada.
2. Diagnóstico de paridad de grados.
3. Caminos mínimos entre vértices impares (Dijkstra con heapq).
4. Emparejamiento exacto de costo mínimo (DP sobre subconjuntos con bitmask, k <= 18).
5. Construcción y verificación automática del circuito euleriano (Hierholzer iterativo).
"""

from __future__ import annotations

import argparse
import csv
import functools
import heapq
import json
import sys
from collections import Counter, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

LIMITE_VERTICES_IMPARES = 18
LIMITE_ENUMERACION_EMPAREJAMIENTOS = 8


class ErrorValidacionRed(ValueError):
    """Error lanzado cuando la topología o parámetros de entrada no son válidos."""


@dataclass(frozen=True)
class Arista:
    """Representa un enlace bidireccional de red con identificador único."""

    id: int | str
    u: str
    v: str
    costo: int

    def otro_extremo(self, nodo: str) -> str:
        if nodo == self.u:
            return self.v
        if nodo == self.v:
            return self.u
        raise ValueError(f"El nodo '{nodo}' no pertenece a la arista {self.id} ({self.u}-{self.v}).")

    def etiqueta(self) -> str:
        return f"{self.u}-{self.v}"


@dataclass(frozen=True)
class RedValidada:
    """Estructura normalizada e inmutable tras superar la Etapa 1."""

    nodos: tuple[str, ...]
    aristas: tuple[Arista, ...]
    aristas_por_id: dict[int | str, Arista]
    adyacencia: dict[str, list[tuple[str, int, int | str]]]
    inicio: str
    costo_base: int


# ============================================================================
# ETAPA 1: Validación estricta de entrada
# ============================================================================

def validar_entrada(datos_red: dict[str, Any], inicio: str | None = None) -> RedValidada:
    """
    Valida estrictamente la topología de red antes de ejecutar el algoritmo.

    Rechaza:
    - Grafos vacíos (sin nodos o sin aristas).
    - Lazos (u == v).
    - Costos no enteros (incluidos booleanos/floats) o <= 0.
    - IDs de aristas faltantes o duplicados.
    - Nodos duplicados o referencias a nodos inexistentes.
    - Nodo de inicio inexistente.
    - Grafos desconectados.
    """
    if not isinstance(datos_red, dict):
        raise ErrorValidacionRed("La entrada de red debe ser un diccionario JSON válido.")

    raw_aristas = datos_red.get("aristas")
    if not isinstance(raw_aristas, list) or len(raw_aristas) == 0:
        raise ErrorValidacionRed("La red no puede estar vacía: debe contener al menos una arista.")

    raw_nodos = datos_red.get("nodos")
    nodos_lista: list[str] = []
    if raw_nodos is not None:
        if not isinstance(raw_nodos, list) or len(raw_nodos) == 0:
            raise ErrorValidacionRed("La red no puede estar vacía: 'nodos' debe ser una lista no vacía.")
        vistos_nodos: set[str] = set()
        for n in raw_nodos:
            if not isinstance(n, str) or not n.strip():
                raise ErrorValidacionRed(f"Nombre de nodo inválido: {n!r}. Debe ser una cadena no vacía.")
            if n in vistos_nodos:
                raise ErrorValidacionRed(f"Nodo duplicado en la definición: '{n}'.")
            vistos_nodos.add(n)
            nodos_lista.append(n)
    else:
        vistos_nodos = set()

    aristas: list[Arista] = []
    aristas_por_id: dict[int | str, Arista] = {}
    ids_vistos: set[int | str] = set()
    nodos_desde_aristas: set[str] = set()

    for idx, item in enumerate(raw_aristas):
        if not isinstance(item, dict):
            raise ErrorValidacionRed(f"La arista en posición {idx} debe ser un objeto/diccionario.")

        if "id" not in item or item["id"] is None:
            raise ErrorValidacionRed(f"La arista en posición {idx} carece de campo 'id'.")
        eid = item["id"]
        if isinstance(eid, bool) or not isinstance(eid, (int, str)):
            raise ErrorValidacionRed(f"El 'id' de la arista en posición {idx} debe ser entero o texto: {eid!r}.")
        if isinstance(eid, str) and not eid.strip():
            raise ErrorValidacionRed(f"El 'id' de la arista en posición {idx} no puede estar vacío.")
        if eid in ids_vistos:
            raise ErrorValidacionRed(f"ID de arista duplicado: {eid!r}.")
        ids_vistos.add(eid)

        u = item.get("u")
        v = item.get("v")
        if not isinstance(u, str) or not u.strip() or not isinstance(v, str) or not v.strip():
            raise ErrorValidacionRed(f"La arista {eid!r} tiene extremos inválidos: u={u!r}, v={v!r}.")
        if u == v:
            raise ErrorValidacionRed(f"Lazo detectado en arista {eid!r}: u == v == '{u}'. No se permiten lazos.")

        costo = item.get("costo")
        if isinstance(costo, bool) or not isinstance(costo, int) or costo <= 0:
            raise ErrorValidacionRed(
                f"Costo inválido en arista {eid!r} ({u}-{v}): {costo!r}. Debe ser un entero positivo (> 0)."
            )

        if raw_nodos is not None:
            if u not in vistos_nodos:
                raise ErrorValidacionRed(f"La arista {eid!r} referencia un nodo inexistente: '{u}'.")
            if v not in vistos_nodos:
                raise ErrorValidacionRed(f"La arista {eid!r} referencia un nodo inexistente: '{v}'.")
        else:
            nodos_desde_aristas.add(u)
            nodos_desde_aristas.add(v)

        arista = Arista(id=eid, u=u, v=v, costo=costo)
        aristas.append(arista)
        aristas_por_id[eid] = arista

    if raw_nodos is None:
        nodos_ordenados = sorted(nodos_desde_aristas)
    else:
        nodos_ordenados = sorted(nodos_lista)

    if len(nodos_ordenados) == 0:
        raise ErrorValidacionRed("La red no contiene nodos.")

    nodo_inicio = inicio if inicio is not None else datos_red.get("inicio")
    if nodo_inicio is None:
        nodo_inicio = nodos_ordenados[0]

    if not isinstance(nodo_inicio, str) or nodo_inicio not in set(nodos_ordenados):
        raise ErrorValidacionRed(
            f"El nodo de inicio '{nodo_inicio}' no existe en la topología. Nodos válidos: {nodos_ordenados}."
        )

    # Construcción de lista de adyacencia determinista
    adyacencia: dict[str, list[tuple[str, int, int | str]]] = {n: [] for n in nodos_ordenados}
    for a in aristas:
        adyacencia[a.u].append((a.v, a.costo, a.id))
        adyacencia[a.v].append((a.u, a.costo, a.id))

    for n in adyacencia:
        adyacencia[n].sort(key=lambda x: (x[1], x[0], str(x[2])))

    # Verificación de conexidad (todos los nodos declarados deben ser alcanzables)
    visitados: set[str] = {nodo_inicio}
    cola: deque[str] = deque([nodo_inicio])
    while cola:
        actual = cola.popleft()
        for vecino, _, _ in adyacencia[actual]:
            if vecino not in visitados:
                visitados.add(vecino)
                cola.append(vecino)

    no_alcanzables = sorted(set(nodos_ordenados) - visitados)
    if no_alcanzables:
        raise ErrorValidacionRed(
            f"El grafo está desconectado: desde '{nodo_inicio}' no se puede alcanzar {no_alcanzables}."
        )

    costo_base = sum(a.costo for a in aristas)

    return RedValidada(
        nodos=tuple(nodos_ordenados),
        aristas=tuple(aristas),
        aristas_por_id=aristas_por_id,
        adyacencia=adyacencia,
        inicio=nodo_inicio,
        costo_base=costo_base,
    )


# ============================================================================
# ETAPA 2: Diagnóstico de paridad
# ============================================================================

def diagnosticar_paridad(red: RedValidada) -> tuple[dict[str, int], list[str]]:
    """
    Calcula el grado de cada nodo y devuelve:
    - grados: diccionario {nodo: grado} ordenado por nodo.
    - vertices_impares: lista ordenada de vértices con grado impar (conjunto T).
    """
    grados: dict[str, int] = {n: len(red.adyacencia[n]) for n in red.nodos}
    vertices_impares = sorted(n for n, g in grados.items() if g % 2 == 1)
    return grados, vertices_impares


# ============================================================================
# ETAPA 3: Caminos mínimos entre vértices impares (Dijkstra con heapq)
# ============================================================================

def dijkstra_desde_origen(
    red: RedValidada, origen: str
) -> tuple[dict[str, int], dict[str, tuple[str, int | str, int] | None]]:
    """
    Ejecuta Dijkstra con montículo de prioridad (heapq) desde un vértice origen.

    Retorna:
    - distancias: {nodo: costo_minimo}
    - predecesores: {nodo: (nodo_anterior, arista_id, costo_arista) | None}
    """
    distancias: dict[str, int] = {origen: 0}
    predecesores: dict[str, tuple[str, int | str, int] | None] = {origen: None}
    heap: list[tuple[int, str]] = [(0, origen)]

    while heap:
        dist_actual, u = heapq.heappop(heap)
        if dist_actual > distancias.get(u, sys.maxsize):
            continue

        for v, costo, eid in red.adyacencia[u]:
            nueva_dist = dist_actual + costo
            if nueva_dist < distancias.get(v, sys.maxsize):
                distancias[v] = nueva_dist
                predecesores[v] = (u, eid, costo)
                heapq.heappush(heap, (nueva_dist, v))

    return distancias, predecesores


def reconstruir_camino(
    origen: str,
    destino: str,
    predecesores: dict[str, tuple[str, int | str, int] | None],
) -> tuple[list[str], list[int | str]]:
    """Reconstruye la secuencia de nodos y de IDs de aristas desde origen hasta destino."""
    nodos_camino: list[str] = [destino]
    aristas_camino: list[int | str] = []
    actual = destino

    while actual != origen:
        pred = predecesores.get(actual)
        if pred is None:
            raise ErrorValidacionRed(f"No existe camino entre '{origen}' y '{destino}'.")
        anterior, eid, _ = pred
        aristas_camino.append(eid)
        nodos_camino.append(anterior)
        actual = anterior

    nodos_camino.reverse()
    aristas_camino.reverse()
    return nodos_camino, aristas_camino


def calcular_caminos_minimos_impares(
    red: RedValidada, vertices_impares: list[str]
) -> tuple[dict[str, dict[str, int]], dict[tuple[str, str], dict[str, Any]]]:
    """
    Ejecuta Dijkstra desde cada vértice impar u in T y construye:
    - matriz_distancias: {u: {v: dist_min}} para u, v in T.
    - caminos_impares: {(u, v): {"costo": d, "nodos": [...], "aristas": [...]}}.
    """
    matriz_distancias: dict[str, dict[str, int]] = {}
    caminos_impares: dict[tuple[str, str], dict[str, Any]] = {}

    for u in vertices_impares:
        dists, preds = dijkstra_desde_origen(red, u)
        matriz_distancias[u] = {v: dists[v] for v in vertices_impares}
        for v in vertices_impares:
            if u == v:
                continue
            nodos_camino, aristas_camino = reconstruir_camino(u, v, preds)
            caminos_impares[(u, v)] = {
                "costo": dists[v],
                "nodos": nodos_camino,
                "aristas": aristas_camino,
            }

    return matriz_distancias, caminos_impares


# ============================================================================
# ETAPA 4: Emparejamiento exacto de costo mínimo (DP bitmask, k <= 18)
# ============================================================================

def _enumerar_emparejamientos(
    vertices_impares: list[str],
    matriz_distancias: dict[str, dict[str, int]],
) -> list[dict[str, Any]]:
    """Enumera todos los emparejamientos perfectos cuando k es pequeño (auditoría)."""
    k = len(vertices_impares)
    resultados: list[dict[str, Any]] = []

    def backtrack(pendientes: list[int], actual: list[tuple[str, str]], costo_acum: int) -> None:
        if not pendientes:
            resultados.append(
                {
                    "parejas": [[u, v] for u, v in actual],
                    "etiqueta": "{" + ", ".join(f"{u}{v}" for u, v in actual) + "}",
                    "costo": costo_acum,
                }
            )
            return
        primero = pendientes[0]
        u = vertices_impares[primero]
        for idx in range(1, len(pendientes)):
            segundo = pendientes[idx]
            v = vertices_impares[segundo]
            resto = pendientes[1:idx] + pendientes[idx + 1 :]
            actual.append((u, v))
            backtrack(resto, actual, costo_acum + matriz_distancias[u][v])
            actual.pop()

    backtrack(list(range(k)), [], 0)
    resultados.sort(key=lambda r: (r["costo"], r["etiqueta"]))
    return resultados


def emparejamiento_exacto_minimo(
    vertices_impares: list[str],
    matriz_distancias: dict[str, dict[str, int]],
    limite_impares: int = LIMITE_VERTICES_IMPARES,
) -> tuple[int, list[tuple[str, str]], list[dict[str, Any]]]:
    """
    Encuentra el emparejamiento perfecto de costo mínimo sobre los vértices impares
    mediante programación dinámica sobre subconjuntos (bitmask con memoización).

    Fija siempre el primer vértice pendiente del subconjunto para evitar
    permutaciones redundantes. Impone un límite explícito de k <= 18.
    """
    k = len(vertices_impares)
    if k % 2 != 0:
        raise ErrorValidacionRed(
            f"Cantidad impar de vértices con grado impar ({k}): violación del lema de apretones de manos."
        )

    if k > limite_impares:
        raise ErrorValidacionRed(
            f"La red tiene {k} vértices de grado impar, lo cual supera el límite máximo "
            f"soportado de k <= {limite_impares} para el emparejamiento exacto por bitmask DP."
        )

    if k == 0:
        return 0, [], []

    dist = [
        [matriz_distancias[vertices_impares[i]][vertices_impares[j]] for j in range(k)]
        for i in range(k)
    ]

    eleccion: dict[int, tuple[int, int]] = {}

    @functools.lru_cache(maxsize=None)
    def dp(mask: int) -> int:
        if mask == 0:
            return 0
        # Fijar el primer vértice pendiente (bit menos significativo activo)
        lsb = mask & -mask
        i = lsb.bit_length() - 1
        resto_sin_i = mask ^ lsb

        mejor_costo = sys.maxsize
        mejor_j = -1

        sub = resto_sin_i
        while sub:
            bit_j = sub & -sub
            j = bit_j.bit_length() - 1
            costo = dist[i][j] + dp(resto_sin_i ^ bit_j)
            if costo < mejor_costo:
                mejor_costo = costo
                mejor_j = j
            sub ^= bit_j

        eleccion[mask] = (i, mejor_j)
        return mejor_costo

    mascara_completa = (1 << k) - 1
    costo_extra = dp(mascara_completa)

    # Reconstruir las parejas óptimas
    parejas: list[tuple[str, str]] = []
    mask = mascara_completa
    while mask:
        i, j = eleccion[mask]
        parejas.append((vertices_impares[i], vertices_impares[j]))
        mask ^= (1 << i) | (1 << j)

    if k <= LIMITE_ENUMERACION_EMPAREJAMIENTOS:
        emparejamientos_evaluados = _enumerar_emparejamientos(vertices_impares, matriz_distancias)
    else:
        emparejamientos_evaluados = [
            {
                "parejas": [[u, v] for u, v in parejas],
                "etiqueta": "{" + ", ".join(f"{u}{v}" for u, v in parejas) + "}",
                "costo": costo_extra,
            }
        ]

    return costo_extra, parejas, emparejamientos_evaluados


# ============================================================================
# ETAPA 5: Construcción del circuito euleriano (Hierholzer iterativo) y verificación
# ============================================================================

def construir_circuito_euleriano(
    red: RedValidada,
    aristas_duplicadas_ids: list[int | str],
    costo_extra: int,
) -> tuple[list[str], list[int | str], list[dict[str, Any]], dict[str, Any]]:
    """
    Construye un circuito euleriano cerrado iniciando y terminando en red.inicio
    mediante el algoritmo iterativo de Hierholzer con pila y marcado por instancia
    de copia de arista.

    Ejecuta una verificación interna automática de:
    1. Cierre del circuito.
    2. Continuidad arista a arista.
    3. Cobertura total de las aristas originales.
    4. Uso único de cada copia (original + duplicadas).
    5. Coincidencia exacta de costos: W + extra == C*.
    """
    # Instancias de aristas: copia original (copia=0) + cada duplicación
    instancias: list[Arista] = list(red.aristas)
    for eid in aristas_duplicadas_ids:
        instancias.append(red.aristas_por_id[eid])

    total_instancias = len(instancias)
    adj_multi: dict[str, list[tuple[str, int, int | str]]] = {n: [] for n in red.nodos}
    for inst_idx, arista in enumerate(instancias):
        adj_multi[arista.u].append((arista.v, inst_idx, arista.id))
        adj_multi[arista.v].append((arista.u, inst_idx, arista.id))

    # Orden determinista para reproducibilidad
    for n in adj_multi:
        adj_multi[n].sort(key=lambda x: (x[0], str(x[2]), x[1]))

    usada = [False] * total_instancias
    puntero: dict[str, int] = {n: 0 for n in red.nodos}

    # Pila guarda tuplas (nodo, edge_id_que_llevo_a_este_nodo | None)
    pila: list[tuple[str, int | str | None]] = [(red.inicio, None)]
    nodos_rev: list[str] = []
    aristas_rev: list[int | str] = []

    while pila:
        u, _ = pila[-1]
        lista_vecinos = adj_multi[u]
        idx = puntero[u]

        while idx < len(lista_vecinos) and usada[lista_vecinos[idx][1]]:
            idx += 1
        puntero[u] = idx

        if idx < len(lista_vecinos):
            v, inst_idx, eid = lista_vecinos[idx]
            usada[inst_idx] = True
            puntero[u] = idx + 1
            pila.append((v, eid))
        else:
            nodo_pop, eid_pop = pila.pop()
            nodos_rev.append(nodo_pop)
            if eid_pop is not None:
                aristas_rev.append(eid_pop)

    secuencia_nodos = list(reversed(nodos_rev))
    secuencia_aristas = list(reversed(aristas_rev))

    # Tabla de auditoría de multiplicidades por enlace
    conteo_recorrido = Counter(secuencia_aristas)
    tabla_auditoria: list[dict[str, Any]] = []
    for a in sorted(red.aristas, key=lambda x: (str(type(x.id)), x.id)):
        veces = conteo_recorrido.get(a.id, 0)
        tabla_auditoria.append(
            {
                "id": a.id,
                "u": a.u,
                "v": a.v,
                "enlace": a.etiqueta(),
                "costo_unitario": a.costo,
                "veces_recorrido": veces,
                "duplicaciones": max(0, veces - 1),
                "aporte": a.costo * veces,
            }
        )

    # Verificación interna automática
    verificacion = verificar_circuito(
        red=red,
        aristas_duplicadas_ids=aristas_duplicadas_ids,
        costo_extra=costo_extra,
        secuencia_nodos=secuencia_nodos,
        secuencia_aristas=secuencia_aristas,
        tabla_auditoria=tabla_auditoria,
    )
    if not verificacion["valido"]:
        raise RuntimeError(f"Falló la verificación interna del circuito euleriano: {verificacion}")

    return secuencia_nodos, secuencia_aristas, tabla_auditoria, verificacion


def verificar_circuito(
    red: RedValidada,
    aristas_duplicadas_ids: list[int | str],
    costo_extra: int,
    secuencia_nodos: list[str],
    secuencia_aristas: list[int | str],
    tabla_auditoria: list[dict[str, Any]],
) -> dict[str, Any]:
    """Verifica matemáticamente las 5 invariantes del circuito euleriano."""
    cierre = (
        len(secuencia_nodos) == len(secuencia_aristas) + 1
        and secuencia_nodos[0] == red.inicio
        and secuencia_nodos[-1] == red.inicio
    )

    continuidad = True
    costo_recorrido = 0
    for idx, eid in enumerate(secuencia_aristas):
        if eid not in red.aristas_por_id:
            continuidad = False
            break
        arista = red.aristas_por_id[eid]
        u_paso = secuencia_nodos[idx]
        v_paso = secuencia_nodos[idx + 1]
        if not ((u_paso == arista.u and v_paso == arista.v) or (u_paso == arista.v and v_paso == arista.u)):
            continuidad = False
            break
        costo_recorrido += arista.costo

    ids_originales = {a.id for a in red.aristas}
    cobertura_total = ids_originales.issubset(set(secuencia_aristas))

    esperado_multiset = Counter([a.id for a in red.aristas] + list(aristas_duplicadas_ids))
    obtenido_multiset = Counter(secuencia_aristas)
    uso_unico_copias = (
        len(secuencia_aristas) == len(red.aristas) + len(aristas_duplicadas_ids)
        and esperado_multiset == obtenido_multiset
    )

    costo_optimo_esperado = red.costo_base + costo_extra
    suma_tabla = sum(fila["aporte"] for fila in tabla_auditoria)
    coincidencia_costo = (
        costo_recorrido == costo_optimo_esperado
        and suma_tabla == costo_optimo_esperado
    )

    valido = all([cierre, continuidad, cobertura_total, uso_unico_copias, coincidencia_costo])

    return {
        "valido": valido,
        "cierre": cierre,
        "continuidad": continuidad,
        "cobertura_total": cobertura_total,
        "uso_unico_copias": uso_unico_copias,
        "coincidencia_costo": coincidencia_costo,
        "costo_recorrido": costo_recorrido,
        "costo_esperado": costo_optimo_esperado,
    }


# ============================================================================
# Orquestador completo (5 etapas)
# ============================================================================

def resolver_cartero_chino(
    datos_red: dict[str, Any],
    inicio: str | None = None,
    limite_impares: int = LIMITE_VERTICES_IMPARES,
) -> dict[str, Any]:
    """
    Ejecuta las 5 etapas del Problema del Cartero Chino No Dirigido y devuelve
    un diccionario serializable a JSON con todos los resultados y auditoría.
    """
    # Etapa 1: Validación estricta
    red = validar_entrada(datos_red, inicio=inicio)

    # Etapa 2: Diagnóstico de paridad
    grados, vertices_impares = diagnosticar_paridad(red)

    # Etapa 3: Caminos mínimos entre impares
    matriz_distancias, caminos_impares = calcular_caminos_minimos_impares(red, vertices_impares)

    # Etapa 4: Emparejamiento exacto de costo mínimo
    costo_extra, parejas_optimas, emparejamientos_evaluados = emparejamiento_exacto_minimo(
        vertices_impares=vertices_impares,
        matriz_distancias=matriz_distancias,
        limite_impares=limite_impares,
    )

    # Reconstruir enlaces duplicados a partir de las parejas óptimas
    aristas_duplicadas_ids: list[int | str] = []
    detalle_duplicaciones: list[dict[str, Any]] = []
    for u, v in parejas_optimas:
        camino = caminos_impares[(u, v)]
        aristas_duplicadas_ids.extend(camino["aristas"])
        detalle_duplicaciones.append(
            {
                "pareja": [u, v],
                "etiqueta": f"{u}{v}",
                "costo": camino["costo"],
                "nodos": camino["nodos"],
                "aristas_ids": camino["aristas"],
                "enlaces": [red.aristas_por_id[eid].etiqueta() for eid in camino["aristas"]],
            }
        )

    # Etapa 5: Construcción y verificación del circuito euleriano
    secuencia_nodos, secuencia_aristas, tabla_auditoria, verificacion = construir_circuito_euleriano(
        red=red,
        aristas_duplicadas_ids=aristas_duplicadas_ids,
        costo_extra=costo_extra,
    )

    costo_optimo = red.costo_base + costo_extra
    referencia_2w = 2 * red.costo_base
    reduccion_pct = round(((referencia_2w - costo_optimo) / referencia_2w) * 100.0, 2)

    return {
        "nombre": datos_red.get("nombre", "Red sin nombre"),
        "inicio": red.inicio,
        "num_nodos": len(red.nodos),
        "num_aristas": len(red.aristas),
        "nodos": list(red.nodos),
        "aristas": [
            {"id": a.id, "u": a.u, "v": a.v, "costo": a.costo}
            for a in red.aristas
        ],
        "metricas": {
            "W": red.costo_base,
            "extra": costo_extra,
            "C_optimo": costo_optimo,
            "referencia_2W": referencia_2w,
            "reduccion_pct": reduccion_pct,
            "pasos_totales": len(secuencia_aristas),
            "enlaces_duplicados_count": len(aristas_duplicadas_ids),
        },
        "paridad": {
            "grados": grados,
            "vertices_impares": vertices_impares,
            "es_euleriano_original": len(vertices_impares) == 0,
        },
        "matriz_distancias_impares": matriz_distancias,
        "emparejamiento": {
            "parejas_optimas": [[u, v] for u, v in parejas_optimas],
            "etiqueta_optima": "{" + ", ".join(f"{u}{v}" for u, v in parejas_optimas) + "}" if parejas_optimas else "{}",
            "costo_extra": costo_extra,
            "detalle_duplicaciones": detalle_duplicaciones,
            "aristas_duplicadas_ids": aristas_duplicadas_ids,
            "emparejamientos_evaluados": emparejamientos_evaluados,
        },
        "circuito": {
            "secuencia_nodos": secuencia_nodos,
            "secuencia_aristas": secuencia_aristas,
        },
        "tabla_auditoria": tabla_auditoria,
        "verificacion": verificacion,
    }


# ============================================================================
# Utilidades de E/S (JSON / CSV) y CLI
# ============================================================================

def cargar_red_json(ruta: str | Path) -> dict[str, Any]:
    with Path(ruta).open("r", encoding="utf-8") as f:
        return json.load(f)


def exportar_resultado_json(resultado: dict[str, Any], ruta: str | Path) -> Path:
    destino = Path(ruta)
    destino.parent.mkdir(parents=True, exist_ok=True)
    with destino.open("w", encoding="utf-8") as f:
        json.dump(resultado, f, indent=2, ensure_ascii=False)
    return destino


def exportar_auditoria_csv(resultado: dict[str, Any], ruta: str | Path) -> Path:
    destino = Path(ruta)
    destino.parent.mkdir(parents=True, exist_ok=True)
    campos = ["id", "enlace", "u", "v", "costo_unitario", "veces_recorrido", "duplicaciones", "aporte"]
    with destino.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=campos)
        writer.writeheader()
        for fila in resultado["tabla_auditoria"]:
            writer.writerow({c: fila[c] for c in campos})
    return destino


def formatear_resumen_texto(resultado: dict[str, Any]) -> str:
    m = resultado["metricas"]
    p = resultado["paridad"]
    emp = resultado["emparejamiento"]
    v = resultado["verificacion"]
    lineas = [
        f"=== NetAudit CPP | {resultado['nombre']} ===",
        f"Nodo origen         : {resultado['inicio']}",
        f"Nodos / Enlaces     : {resultado['num_nodos']} / {resultado['num_aristas']}",
        f"Vértices impares T  : {p['vertices_impares']}",
        f"Emparejamiento opt. : {emp['etiqueta_optima']} (extra = {emp['costo_extra']})",
        f"Costo base W        : {m['W']}",
        f"Costo óptimo C*     : {m['C_optimo']}  (2W = {m['referencia_2W']}, reducción = {m['reduccion_pct']:.2f}%)",
        f"Recorrido cerrado   : {' -> '.join(resultado['circuito']['secuencia_nodos'])}",
        f"IDs de aristas      : {resultado['circuito']['secuencia_aristas']}",
        f"Verificación interna: {'PASS' if v['valido'] else 'FAIL'}",
    ]
    return "\n".join(lineas)


def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="NetAudit CPP: Solver exacto del Problema del Cartero Chino No Dirigido."
    )
    parser.add_argument(
        "--entrada",
        required=True,
        help="Ruta al archivo JSON de la topología de red (ej. datos/red_base.json).",
    )
    parser.add_argument(
        "--inicio",
        default=None,
        help="Nodo origen/depósito del recorrido cerrado (si se omite, usa el definido en el JSON).",
    )
    parser.add_argument(
        "--salida",
        default=None,
        help="Ruta de salida para guardar el resultado completo en JSON.",
    )
    parser.add_argument(
        "--csv",
        default=None,
        help="Ruta opcional para exportar la tabla de auditoría de enlaces en CSV.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = construir_parser()
    args = parser.parse_args(argv)

    try:
        datos = cargar_red_json(args.entrada)
        resultado = resolver_cartero_chino(datos, inicio=args.inicio)
    except (OSError, json.JSONDecodeError, ErrorValidacionRed) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    print(formatear_resumen_texto(resultado))

    if args.salida:
        ruta_json = exportar_resultado_json(resultado, args.salida)
        print(f"Resultado JSON guardado en: {ruta_json}")

    if args.csv:
        ruta_csv = exportar_auditoria_csv(resultado, args.csv)
        print(f"Auditoría CSV guardada en : {ruta_csv}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
