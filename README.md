# NetAudit CPP

Sistema de Auditoría y Optimización de Recorridos en Redes de Comunicaciones mediante el **Problema del Cartero Chino No Dirigido**, desarrollado **100% en Python (3.11+)**.

## Estructura del Proyecto

```text
.
├── app.py                     # Interfaz web interactiva (Streamlit + Plotly)
├── codigo/
│   ├── cartero.py             # Núcleo algorítmico y CLI (solo biblioteca estándar de Python)
│   └── experimentos.py        # Generación reproducible de resultados (JSON y CSV)
├── datos/
│   └── red_base.json          # Topología base de 9 nodos (A-I) y 12 enlaces
├── pruebas/
│   ├── oraculo.py             # Oráculo independiente (Dijkstra en espacio de estados)
│   └── test_cartero.py        # Suite de pruebas automatizadas (pytest / unittest)
├── resultados/                # Salidas JSON y CSV generadas por experimentos y CLI
├── requirements.txt           # Dependencias opcionales para UI y pytest
└── README.md
```

## Arquitectura del Núcleo Algorítmico (`codigo/cartero.py`)

Implementado exclusivamente con la biblioteca estándar de Python (`heapq`, `json`, `csv`, `argparse`, `functools`, etc.) en 5 etapas separadas:

1. **Validación estricta de entrada:** rechaza grafos vacíos, desconectados, lazos (`u == v`), costos no enteros o `<= 0`, IDs duplicados y nodo origen inexistente, conservando el `id` único de cada enlace (incluidos enlaces paralelos).
2. **Diagnóstico de paridad:** calcula los grados y obtiene la lista ordenada de vértices impares `T`.
3. **Caminos mínimos:** Dijkstra con montículo de prioridad (`heapq`) desde cada vértice impar, registrando distancias y predecesores con el `id` exacto de arista.
4. **Emparejamiento exacto de costo mínimo:** programación dinámica con bitmask y memoización fijando el primer vértice pendiente, con límite explícito de `k <= 18` vértices impares.
5. **Construcción del circuito euleriano:** algoritmo iterativo de Hierholzer con pila y marcado por instancia de copia de arista, acompañado de verificación interna automática (cierre, continuidad, cobertura total, uso único de copias y coincidencia `W + extra == C*`).

## Instalación de Dependencias (para la interfaz web y pytest)

El núcleo algorítmico, los experimentos y las pruebas con `unittest` no requieren dependencias externas. Para ejecutar la aplicación web en Streamlit y `pytest`:

```bash
pip install -r requirements.txt
```

## Comandos de Ejecución

### 1. Ejecutar el motor desde consola (CLI)

```bash
python codigo/cartero.py --entrada datos/red_base.json --inicio A --salida resultados/salida.json
```

Opcionalmente, también puedes exportar directamente la tabla de auditoría en CSV:

```bash
python codigo/cartero.py --entrada datos/red_base.json --inicio A --salida resultados/salida.json --csv resultados/auditoria_cli.csv
```

### 2. Ejecutar los experimentos reproducibles

Genera los archivos JSON y CSV de los escenarios **Base (`C* = 43`)**, **Degradación `EF = 6` (`C* = 49`)**, **Caída `Sin CF` (`C* = 38`)** y el **Análisis paramétrico `EF = t` (`t = 1..10`, quiebre en `t = 4`)** dentro de `resultados/`:

```bash
python codigo/experimentos.py
```

### 3. Ejecutar la suite de pruebas y validación contra el oráculo

Con `pytest`:

```bash
pytest -v
```

O sin dependencias externas usando `unittest` de la biblioteca estándar:

```bash
python -m unittest discover -s pruebas -v
```

### 4. Lanzar la aplicación web interactiva (Streamlit + Plotly)

```bash
streamlit run app.py
```

La interfaz incluye 4 pestañas:
1. **Topología y Simulador de Recorrido:** presets, editor en vivo de nodos/enlaces (incluidos paralelos), grafo interactivo en Plotly y simulación paso a paso del circuito euleriano.
2. **Auditoría Matemática y Exportación:** métricas (`W`, `Extra`, `C*`, `2W`, `% Reducción`), matriz de distancias entre impares, emparejamientos evaluados, tabla de multiplicidades y descarga en `JSON`/`CSV`.
3. **Análisis Paramétrico (`EF = t`):** variación interactiva de `t = 1..10`, tabla y gráfica lineal a trozos `C*(t)` con el punto de quiebre marcado en `t = 4`.
4. **Verificación y Oráculo:** ejecución en vivo de las 6 pruebas estructurales y el contraste contra 100 redes conexas aleatorias (`seed=20260928`).
