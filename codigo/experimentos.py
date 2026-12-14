"""
Script reproducible de experimentos para NetAudit CPP.

Ejecuta los escenarios obligatorios sobre `datos/red_base.json`:
1. Escenario Base (topología nominal)
2. Escenario Degradación de enlace (EF = 6)
3. Escenario Caída de enlace (Sin CF)
4. Análisis paramétrico (EF = t, para t = 1..10)

Genera archivos JSON y CSV detallados en `resultados/`.
"""

from __future__ import annotations

import copy
import csv
import json
import sys
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from codigo.cartero import (  # noqa: E402
    cargar_red_json,
    exportar_auditoria_csv,
    exportar_resultado_json,
    resolver_cartero_chino,
)

RUTA_RED_BASE = RAIZ / "datos" / "red_base.json"
DIR_RESULTADOS = RAIZ / "resultados"


def construir_escenarios(red_base: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Construye los tres escenarios estructurales a partir de la topología base."""
    escenario_base = copy.deepcopy(red_base)
    escenario_base["nombre"] = "Escenario Base (Topología nominal)"

    escenario_ef6 = copy.deepcopy(red_base)
    escenario_ef6["nombre"] = "Escenario Degradación de enlace (EF = 6)"
    for arista in escenario_ef6["aristas"]:
        if arista["id"] == 6:
            arista["costo"] = 6

    escenario_sin_cf = copy.deepcopy(red_base)
    escenario_sin_cf["nombre"] = "Escenario Caída de enlace (Sin CF)"
    escenario_sin_cf["aristas"] = [a for a in escenario_sin_cf["aristas"] if a["id"] != 4]

    return {
        "base": escenario_base,
        "degradacion_ef6": escenario_ef6,
        "caida_sin_cf": escenario_sin_cf,
    }


def ejecutar_analisis_parametrico(
    red_base: dict[str, Any],
    arista_id: int | str = 6,
    rango_t: range = range(1, 11),
) -> list[dict[str, Any]]:
    """Evalúa C*(t) variando el costo de `arista_id` (EF por defecto) en `rango_t`."""
    filas: list[dict[str, Any]] = []
    for t in rango_t:
        red_t = copy.deepcopy(red_base)
        red_t["nombre"] = f"Paramétrico EF = {t}"
        for a in red_t["aristas"]:
            if a["id"] == arista_id:
                a["costo"] = t
        res = resolver_cartero_chino(red_t, inicio=red_t.get("inicio", "A"))
        m = res["metricas"]
        emp = res["emparejamiento"]
        formula_teorica = (39 + 2 * t) if t <= 4 else (43 + t)
        filas.append(
            {
                "t": t,
                "W": m["W"],
                "extra": m["extra"],
                "C_optimo": m["C_optimo"],
                "C_teorico": formula_teorica,
                "coincide_teorico": m["C_optimo"] == formula_teorica,
                "referencia_2W": m["referencia_2W"],
                "reduccion_pct": m["reduccion_pct"],
                "emparejamiento": emp["etiqueta_optima"],
                "aristas_duplicadas": emp["aristas_duplicadas_ids"],
                "tramo": "t <= 4 (39 + 2t)" if t <= 4 else "t >= 4 (43 + t)",
            }
        )
    return filas


def ejecutar_experimentos() -> dict[str, Any]:
    """Ejecuta todos los experimentos, guarda JSON/CSV en `resultados/` y retorna el resumen."""
    DIR_RESULTADOS.mkdir(parents=True, exist_ok=True)
    red_base = cargar_red_json(RUTA_RED_BASE)
    escenarios = construir_escenarios(red_base)

    resumen_escenarios: list[dict[str, Any]] = []
    resultados_completos: dict[str, Any] = {}

    for clave, datos_esc in escenarios.items():
        res = resolver_cartero_chino(datos_esc, inicio="A")
        resultados_completos[clave] = res

        exportar_resultado_json(res, DIR_RESULTADOS / f"escenario_{clave}.json")
        exportar_auditoria_csv(res, DIR_RESULTADOS / f"auditoria_{clave}.csv")

        m = res["metricas"]
        p = res["paridad"]
        emp = res["emparejamiento"]
        resumen_escenarios.append(
            {
                "clave": clave,
                "escenario": datos_esc["nombre"],
                "W": m["W"],
                "impares": ",".join(p["vertices_impares"]),
                "emparejamiento": emp["etiqueta_optima"],
                "extra": m["extra"],
                "C_optimo": m["C_optimo"],
                "referencia_2W": m["referencia_2W"],
                "reduccion_pct": m["reduccion_pct"],
                "verificacion": "PASS" if res["verificacion"]["valido"] else "FAIL",
            }
        )

    # Guardar resumen comparativo de escenarios en CSV y JSON
    ruta_resumen_csv = DIR_RESULTADOS / "resumen_escenarios.csv"
    campos_resumen = [
        "clave",
        "escenario",
        "W",
        "impares",
        "emparejamiento",
        "extra",
        "C_optimo",
        "referencia_2W",
        "reduccion_pct",
        "verificacion",
    ]
    with ruta_resumen_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=campos_resumen)
        writer.writeheader()
        writer.writerows(resumen_escenarios)

    # Análisis paramétrico EF = t (t = 1..10)
    parametrico = ejecutar_analisis_parametrico(red_base, arista_id=6, rango_t=range(1, 11))

    ruta_param_json = DIR_RESULTADOS / "parametrico_ef.json"
    with ruta_param_json.open("w", encoding="utf-8") as f:
        json.dump(
            {
                "enlace_variado": "E-F (id=6)",
                "punto_quiebre": 4,
                "formula_tramo_1": "C*(t) = 39 + 2t para t <= 4",
                "formula_tramo_2": "C*(t) = 43 + t para t >= 4",
                "datos": parametrico,
            },
            f,
            indent=2,
            ensure_ascii=False,
        )

    ruta_param_csv = DIR_RESULTADOS / "parametrico_ef.csv"
    campos_param = [
        "t",
        "W",
        "extra",
        "C_optimo",
        "C_teorico",
        "coincide_teorico",
        "referencia_2W",
        "reduccion_pct",
        "emparejamiento",
        "tramo",
    ]
    with ruta_param_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=campos_param)
        writer.writeheader()
        for fila in parametrico:
            writer.writerow({c: fila[c] for c in campos_param})

    # También guardar salida.json del caso base para comodidad
    exportar_resultado_json(resultados_completos["base"], DIR_RESULTADOS / "salida.json")

    return {
        "escenarios": resumen_escenarios,
        "parametrico": parametrico,
    }


def imprimir_reporte(salida: dict[str, Any]) -> None:
    print("=" * 84)
    print("NetAudit CPP - Reporte de Experimentos Reproducibles")
    print("=" * 84)
    print(f"{'Escenario':<42} | {'W':>3} | {'Extra':>5} | {'C*':>3} | {'2W':>3} | {'Red.%':>6} | {'Emparej.'}")
    print("-" * 84)
    for e in salida["escenarios"]:
        print(
            f"{e['escenario']:<42} | {e['W']:>3} | {e['extra']:>5} | {e['C_optimo']:>3} | "
            f"{e['referencia_2W']:>3} | {e['reduccion_pct']:>5.2f}% | {e['emparejamiento']}"
        )
    print("=" * 84)
    print("\nAnálisis Paramétrico (EF = t, t = 1..10) — Punto de quiebre en t = 4:")
    print(f"{'t':>2} | {'W':>3} | {'Extra':>5} | {'C*(t)':>5} | {'Teórico':>7} | {'Emparejamiento':<14} | {'Tramo'}")
    print("-" * 74)
    for fila in salida["parametrico"]:
        marca = " <-- QUIEBRE" if fila["t"] == 4 else ""
        print(
            f"{fila['t']:>2} | {fila['W']:>3} | {fila['extra']:>5} | {fila['C_optimo']:>5} | "
            f"{fila['C_teorico']:>7} | {fila['emparejamiento']:<14} | {fila['tramo']}{marca}"
        )
    print(f"\nArchivos generados en: {DIR_RESULTADOS}")


if __name__ == "__main__":
    resultado_exp = ejecutar_experimentos()
    imprimir_reporte(resultado_exp)
