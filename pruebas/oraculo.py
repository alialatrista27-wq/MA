"""
Oráculo independiente para NetAudit CPP.

Resuelve el Problema del Cartero Chino No Dirigido mediante búsqueda de camino
mínimo (Dijkstra) sobre el espacio de estados (nodo_actual, bitmask_aristas_cubiertas),
iniciando en (inicio, 0) y terminando en (inicio, (1 << m) - 1).

No utiliza ninguna lógica de emparejamiento, paridad ni circuito euleriano de cartero.py.
"""

from __future__ import annotations

import heapq
import random
import sys
from typing import Any

SEMILLA_ORACULO = 20260928


def resolver_por_oraculo(datos_red: dict[str, Any], inicio: str | None = None) -> int:
    """
    Calcula el costo mínimo exacto de un recorrido cerrado que inicia y termina
    en `inicio` cubriendo todas las aristas al menos una vez, usando Dijkstra
    directamente sobre estados (nodo, mascara_aristas).
    """
    aristas = datos_red["aristas"]
    m = len(aristas)
    if m == 0:
        raise ValueError("La red no contiene aristas.")

    if datos_red.get("nodos"):
        nodos = list(datos_red["nodos"])
    else:
        nodos = sorted({a["u"] for a in aristas} | {a["v"] for a in aristas})

    nodo_inicio = inicio if inicio is not None else datos_red.get("inicio", nodos[0])
    if nodo_inicio not in nodos:
        raise ValueError(f"Nodo origen '{nodo_inicio}' no existe en la red.")

    nodo_a_idx = {n: i for i, n in enumerate(nodos)}
    inicio_idx = nodo_a_idx[nodo_inicio]
    n = len(nodos)

    # Lista de adyacencia: (vecino_idx, costo, bit_arista)
    ady: list[list[tuple[int, int, int]]] = [[] for _ in range(n)]
    for bit_idx, a in enumerate(aristas):
        u = nodo_a_idx[a["u"]]
        v = nodo_a_idx[a["v"]]
        costo = a["costo"]
        bit = 1 << bit_idx
        ady[u].append((v, costo, bit))
        ady[v].append((u, costo, bit))

    meta_mask = (1 << m) - 1
    estado_inicial = (inicio_idx, 0)
    dist: dict[tuple[int, int], int] = {estado_inicial: 0}
    heap: list[tuple[int, int, int]] = [(0, inicio_idx, 0)]

    while heap:
        d, u, mask = heapq.heappop(heap)
        if u == inicio_idx and mask == meta_mask:
            return d
        if d > dist.get((u, mask), sys.maxsize):
            continue

        for v, costo, bit in ady[u]:
            nueva_mask = mask | bit
            nd = d + costo
            estado = (v, nueva_mask)
            if nd < dist.get(estado, sys.maxsize):
                dist[estado] = nd
                heapq.heappush(heap, (nd, v, nueva_mask))

    raise ValueError("No existe un recorrido cerrado que cubra todas las aristas (grafo desconectado).")


def generar_redes_aleatorias(
    cantidad: int = 100,
    seed: int = SEMILLA_ORACULO,
    min_nodos: int = 2,
    max_nodos: int = 5,
    max_aristas: int = 7,
) -> list[dict[str, Any]]:
    """
    Genera `cantidad` redes conexas aleatorias reproducibles con 2..5 vértices
    y máximo 7 aristas (incluyendo posibles enlaces paralelos redundantes),
    usando semilla fija `seed`.
    """
    rng = random.Random(seed)
    redes: list[dict[str, Any]] = []

    for idx in range(cantidad):
        num_nodos = rng.randint(min_nodos, max_nodos)
        nodos = [chr(ord("A") + i) for i in range(num_nodos)]

        # 1. Construir un árbol generador aleatorio para garantizar conexidad
        aristas: list[dict[str, Any]] = []
        arista_id = 0
        for i in range(1, num_nodos):
            padre = rng.randint(0, i - 1)
            u, v = nodos[padre], nodos[i]
            if rng.random() < 0.5:
                u, v = v, u
            aristas.append(
                {
                    "id": arista_id,
                    "u": u,
                    "v": v,
                    "costo": rng.randint(1, 15),
                }
            )
            arista_id += 1

        # 2. Agregar aristas adicionales (pueden ser paralelas, nunca lazos)
        max_extra = max_aristas - len(aristas)
        num_extra = rng.randint(0, max_extra) if max_extra > 0 else 0
        for _ in range(num_extra):
            u = rng.choice(nodos)
            v = rng.choice([n for n in nodos if n != u])
            aristas.append(
                {
                    "id": arista_id,
                    "u": u,
                    "v": v,
                    "costo": rng.randint(1, 15),
                }
            )
            arista_id += 1

        inicio = rng.choice(nodos)
        redes.append(
            {
                "nombre": f"Red aleatoria #{idx + 1}",
                "inicio": inicio,
                "nodos": nodos,
                "aristas": aristas,
            }
        )

    return redes
