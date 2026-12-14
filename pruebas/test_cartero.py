"""
Suite de pruebas automatizadas para NetAudit CPP.
Compatible tanto con `pytest` como con `python -m unittest`.
"""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from codigo.cartero import (  # noqa: E402
    ErrorValidacionRed,
    cargar_red_json,
    resolver_cartero_chino,
)
from pruebas.oraculo import (  # noqa: E402
    SEMILLA_ORACULO,
    generar_redes_aleatorias,
    resolver_por_oraculo,
)

RUTA_RED_BASE = RAIZ / "datos" / "red_base.json"


def _clonar_red_base() -> dict:
    return copy.deepcopy(cargar_red_json(RUTA_RED_BASE))


class TestNetAuditCPP(unittest.TestCase):
    """Pruebas estructurales, de escenarios y de contraste contra el oráculo."""

    # 1. Caso base y variantes (43, 49, 38) + análisis paramétrico (quiebre en t=4)
    def test_01_escenario_base_y_variantes(self) -> None:
        # Escenario Base
        red_base = _clonar_red_base()
        res_base = resolver_cartero_chino(red_base, inicio="A")
        self.assertEqual(res_base["metricas"]["W"], 34)
        self.assertEqual(res_base["paridad"]["vertices_impares"], ["B", "D", "F", "H"])
        self.assertEqual(res_base["metricas"]["extra"], 9)
        self.assertEqual(res_base["metricas"]["C_optimo"], 43)
        self.assertEqual(res_base["metricas"]["referencia_2W"], 68)
        self.assertAlmostEqual(res_base["metricas"]["reduccion_pct"], 36.76, places=2)
        self.assertEqual(res_base["emparejamiento"]["etiqueta_optima"], "{BF, DH}")
        self.assertTrue(res_base["verificacion"]["valido"])

        # Escenario Degradación de enlace EF = 6
        red_ef6 = _clonar_red_base()
        for a in red_ef6["aristas"]:
            if a["id"] == 6:
                a["costo"] = 6
        res_ef6 = resolver_cartero_chino(red_ef6, inicio="A")
        self.assertEqual(res_ef6["metricas"]["W"], 38)
        self.assertEqual(res_ef6["emparejamiento"]["etiqueta_optima"], "{BD, FH}")
        self.assertEqual(res_ef6["metricas"]["extra"], 11)
        self.assertEqual(res_ef6["metricas"]["C_optimo"], 49)
        self.assertTrue(res_ef6["verificacion"]["valido"])

        # Escenario Caída de enlace Sin CF (id 4)
        red_sin_cf = _clonar_red_base()
        red_sin_cf["aristas"] = [a for a in red_sin_cf["aristas"] if a["id"] != 4]
        res_sin_cf = resolver_cartero_chino(red_sin_cf, inicio="A")
        self.assertEqual(res_sin_cf["metricas"]["W"], 30)
        self.assertEqual(res_sin_cf["paridad"]["vertices_impares"], ["B", "C", "D", "H"])
        self.assertEqual(res_sin_cf["metricas"]["extra"], 8)
        self.assertEqual(res_sin_cf["metricas"]["C_optimo"], 38)
        self.assertTrue(res_sin_cf["verificacion"]["valido"])

        # Análisis paramétrico EF = t para t = 1..10 (punto de quiebre en t = 4)
        for t in range(1, 11):
            red_t = _clonar_red_base()
            for a in red_t["aristas"]:
                if a["id"] == 6:
                    a["costo"] = t
            res_t = resolver_cartero_chino(red_t, inicio="A")
            esperado = (39 + 2 * t) if t <= 4 else (43 + t)
            self.assertEqual(
                res_t["metricas"]["C_optimo"],
                esperado,
                f"Fallo en análisis paramétrico para t={t}",
            )
            self.assertTrue(res_t["verificacion"]["valido"])

    # 2. Coincidencia exacta contra oráculo en caso base y 100 redes aleatorias (seed=20260928)
    def test_02_oraculo_caso_base_y_100_aleatorias(self) -> None:
        # Caso base
        red_base = _clonar_red_base()
        res_base = resolver_cartero_chino(red_base, inicio="A")
        opt_oraculo_base = resolver_por_oraculo(red_base, inicio="A")
        self.assertEqual(res_base["metricas"]["C_optimo"], opt_oraculo_base)
        self.assertEqual(opt_oraculo_base, 43)

        # 100 redes conexas aleatorias (2..5 vértices, <= 7 aristas, seed=20260928)
        redes = generar_redes_aleatorias(cantidad=100, seed=SEMILLA_ORACULO)
        self.assertEqual(len(redes), 100)
        coincidencias = 0
        for red in redes:
            res = resolver_cartero_chino(red)
            opt_oraculo = resolver_por_oraculo(red)
            self.assertEqual(
                res["metricas"]["C_optimo"],
                opt_oraculo,
                f"Discrepancia en {red['nombre']}: solver={res['metricas']['C_optimo']} vs oraculo={opt_oraculo}",
            )
            self.assertTrue(res["verificacion"]["valido"])
            coincidencias += 1
        self.assertEqual(coincidencias, 100)

    # 3. Ciclo triangular de costos 2, 3, 4 -> óptimo 9 (sin duplicaciones)
    def test_03_ciclo_triangular_euleriano(self) -> None:
        red = {
            "nombre": "Ciclo triangular",
            "inicio": "A",
            "nodos": ["A", "B", "C"],
            "aristas": [
                {"id": 0, "u": "A", "v": "B", "costo": 2},
                {"id": 1, "u": "B", "v": "C", "costo": 3},
                {"id": 2, "u": "C", "v": "A", "costo": 4},
            ],
        }
        res = resolver_cartero_chino(red)
        self.assertEqual(res["metricas"]["W"], 9)
        self.assertEqual(res["metricas"]["extra"], 0)
        self.assertEqual(res["metricas"]["C_optimo"], 9)
        self.assertEqual(res["paridad"]["vertices_impares"], [])
        self.assertEqual(res["emparejamiento"]["aristas_duplicadas_ids"], [])
        self.assertEqual(resolver_por_oraculo(red), 9)
        self.assertTrue(res["verificacion"]["valido"])

    # 4. Árbol con suma de costos 9 -> óptimo 18 (C* = 2W)
    def test_04_arbol_duplicacion_total(self) -> None:
        red = {
            "nombre": "Árbol de prueba",
            "inicio": "A",
            "nodos": ["A", "B", "C", "D"],
            "aristas": [
                {"id": 0, "u": "A", "v": "B", "costo": 2},
                {"id": 1, "u": "B", "v": "C", "costo": 3},
                {"id": 2, "u": "B", "v": "D", "costo": 4},
            ],
        }
        res = resolver_cartero_chino(red)
        self.assertEqual(res["metricas"]["W"], 9)
        self.assertEqual(res["metricas"]["extra"], 9)
        self.assertEqual(res["metricas"]["C_optimo"], 18)
        self.assertEqual(res["metricas"]["C_optimo"], 2 * res["metricas"]["W"])
        self.assertEqual(resolver_por_oraculo(red), 18)
        self.assertTrue(res["verificacion"]["valido"])

    # 5. Tres enlaces paralelos redundantes entre dos nodos con costos 2, 5, 7 -> óptimo 16
    def test_05_enlaces_paralelos_redundantes(self) -> None:
        red = {
            "nombre": "Enlaces paralelos redundantes",
            "inicio": "A",
            "nodos": ["A", "B"],
            "aristas": [
                {"id": 10, "u": "A", "v": "B", "costo": 2},
                {"id": 20, "u": "A", "v": "B", "costo": 5},
                {"id": 30, "u": "A", "v": "B", "costo": 7},
            ],
        }
        res = resolver_cartero_chino(red)
        self.assertEqual(res["metricas"]["W"], 14)
        self.assertEqual(res["metricas"]["extra"], 2)
        self.assertEqual(res["metricas"]["C_optimo"], 16)
        self.assertEqual(res["emparejamiento"]["aristas_duplicadas_ids"], [10])
        self.assertEqual(resolver_por_oraculo(red), 16)
        self.assertTrue(res["verificacion"]["valido"])

    # 6. Rechazo correcto de entradas inválidas
    def test_06_rechazo_entradas_invalidas(self) -> None:
        # 6a. Grafo desconectado
        red_desconectada = {
            "nodos": ["A", "B", "C", "D"],
            "inicio": "A",
            "aristas": [
                {"id": 0, "u": "A", "v": "B", "costo": 2},
                {"id": 1, "u": "C", "v": "D", "costo": 3},
            ],
        }
        with self.assertRaises(ErrorValidacionRed):
            resolver_cartero_chino(red_desconectada)

        # 6b. Lazo (u == v)
        red_lazo = {
            "nodos": ["A", "B"],
            "inicio": "A",
            "aristas": [
                {"id": 0, "u": "A", "v": "B", "costo": 2},
                {"id": 1, "u": "A", "v": "A", "costo": 1},
            ],
        }
        with self.assertRaises(ErrorValidacionRed):
            resolver_cartero_chino(red_lazo)

        # 6c. Costo <= 0 (cero y negativo) y no entero
        for costo_invalido in (0, -5, 2.5, True):
            red_costo = {
                "nodos": ["A", "B"],
                "inicio": "A",
                "aristas": [{"id": 0, "u": "A", "v": "B", "costo": costo_invalido}],
            }
            with self.assertRaises(ErrorValidacionRed):
                resolver_cartero_chino(red_costo)

        # 6d. Origen inexistente
        red_origen = {
            "nodos": ["A", "B"],
            "inicio": "Z",
            "aristas": [{"id": 0, "u": "A", "v": "B", "costo": 3}],
        }
        with self.assertRaises(ErrorValidacionRed):
            resolver_cartero_chino(red_origen)

        # 6e. IDs duplicados
        red_id_dup = {
            "nodos": ["A", "B"],
            "inicio": "A",
            "aristas": [
                {"id": 1, "u": "A", "v": "B", "costo": 2},
                {"id": 1, "u": "A", "v": "B", "costo": 3},
            ],
        }
        with self.assertRaises(ErrorValidacionRed):
            resolver_cartero_chino(red_id_dup)

        # 6f. Grafo vacío
        with self.assertRaises(ErrorValidacionRed):
            resolver_cartero_chino({"nodos": [], "aristas": []})

        # 6g. Límite explícito k <= 18 vértices impares (estrella con 20 hojas -> 20 impares)
        nodos_estrella = ["C"] + [f"H{i}" for i in range(20)]
        aristas_estrella = [
            {"id": i, "u": "C", "v": f"H{i}", "costo": 1} for i in range(20)
        ]
        with self.assertRaises(ErrorValidacionRed):
            resolver_cartero_chino({"nodos": nodos_estrella, "inicio": "C", "aristas": aristas_estrella})


if __name__ == "__main__":
    unittest.main(verbosity=2)
