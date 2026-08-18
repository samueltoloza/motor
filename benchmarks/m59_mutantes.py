"""Los mutantes de los criterios de la Fase 16 — P1 a P8.

    .venv/Scripts/python.exe benchmarks/m59_mutantes.py [nombre]

## Por qué existe, y por qué llegó tarde

El §2 del diseño v2 lo declaró **normativo para esta fase**: «todo criterio entra
con su mutante en `benchmarks/m59_mutantes.py`, y el mutante corre antes de dar
el criterio por cerrado». La revisión adversarial midió que **el fichero no
existía**: `ls benchmarks/m59*` → *no such file*. Ocho criterios cerrados, cero
entradas en el fichero que la propia fase declaró obligatorio.

Que la regla estuviera escrita y sin cumplir es peor que no haberla escrito: el
informe la habría citado como cobertura.

## Qué mutantes hay, y de dónde salen

**No son variaciones inventadas.** Cada uno es un defecto que la revisión midió
como pasando desapercibido, con su número:

| mutante | lo que dejaba pasar |
|---|---|
| `p1-solo-pos` | corromper `accion`, `fatiga`, `carga` y `objetivo`: **0 de 52** divergencias |
| `p1-solo-el-final` | entregar 1 de 8 ticks: **0 de 52**, peor error idéntico al honesto |
| `p8-indulto-por-nombre` | una puerta nueva reusando un nombre indultado en otro fichero |
| `p8-otra-palabra` | un banco que imprime «CUMPLE» en vez de «SUPERADO» |
| `p8-nombre-duplicado` | `ecs_cubes.py` publicando `partida_ecs_3ms`, nombre de una puerta ajena |
| `u3-suelo-no-gobierna` | subir `SUELO_ITERACIONES` sin que el JSON lo refleje |
| `u3-presupuesto-regalado` | un cociente que afloja el absoluto de la Constitución |

Y **dos controles** que NO deben morir, porque un arnés que falle con todo se lee
como cobertura perfecta.

## Dos mutantes que no mutaban nada, y hay que decirlo

La primera campaña dio tres supervivientes, y **dos eran defectos del arnés, no
cobertura que faltara**:

- `u3-suelo-no-gobierna` cambiaba `iters = SUELO_ITERACIONES` por el retorno de
  la sonda. Ejecutado: la sonda devuelve **12** y la constante vale **12** — un
  no-op que sobrevivía por vacío. Hoy muta la constante, que es lo que gobierna.
- `p8-sin-carpetas` quitaba `scripts/` y `examples/` de `CARPETAS`. Ejecutado:
  **ningún fichero de esas dos carpetas imprime una palabra de veredicto**, así
  que ampliarlas no compró nada. El agujero real era otro y no se cierra
  ampliando —`ecs_cubes.py` publica el nombre sin imprimir veredicto—, así que
  el mutante se sustituye por `p8-nombre-duplicado`, contra el test de unicidad.

## El aislamiento, y las CUATRO trampas que costaron una medición cada una

Tres son las de `m58_mutantes_sesion.py`: `PYTHONPATH` al `src` de la copia —el
`.pth` del entorno apunta al principal con ruta absoluta—, volcado del árbol de
trabajo encima del worktree —`git worktree add HEAD` saca el último commit—, y el
control inocuo.

La cuarta es nueva y es la misma en la otra mitad del árbol: **`games` no vive en
`src`**. `pyproject.toml` declara `packages = ["src/engine", "games"]`, así que
el editable install lo resuelve con ruta absoluta al repositorio principal.
`p1-solo-pos` mutaba `games/colonia/red.py` de la copia mientras el banco
importaba el original: **SOBREVIVE con 0 fallos sin haberse ejecutado jamás**. Y
de paso invalidaba `CONTROL-inocuo`, que sobrevivía por esa razón y no por ser
inocuo — un control que no controla es peor que no tener control.
"""

import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

RAIZ = pathlib.Path(__file__).resolve().parents[1]
PY = RAIZ / ".venv" / "Scripts" / "python.exe"

#: **Este arnes se descubre a si mismo**, porque sus mutantes llevan la palabra
#: «SUPERADO» dentro de literales --son el texto que van a sustituir--. Declarar
#: `PUERTAS` es mas honesto que ensenarle al descubridor a saltarse ficheros: un
#: descubridor con excepciones es un descubridor con agujeros, y P8 existe
#: precisamente porque los tenia.
PUERTAS = {
    "m59/mutantes": {"magnitud": "cuenta", "denominador": None, "umbral": 0},
}

#: `nombre -> (fichero, original, mutado, bancos)`. **Cada mutante declara contra
#: qué bancos corre**, porque la campaña de `m58` cuesta 67,75 s por mutante y
#: lanzarlos contra la batería entera serían ~49 min.
MUTANTES = {
    # --- P1: el testigo que la revision midio en 0 de 52 ---------------------
    "p1-solo-pos": (
        "games/colonia/red.py",
        "            mal = False\n            for nombre, col in columnas.items():",
        '            mal = False\n            for nombre, col in [("pos", columnas["pos"])]:',
        ["tests/test_lazo_colonia.py"],
    ),
    "p1-solo-el-final": (
        "tests/test_lazo_colonia.py",
        "        lazo.acumular_divergencia(0)",
        "        pass  # la divergencia solo al final, como antes de la revision",
        ["tests/test_lazo_colonia.py"],
    ),
    # --- P8: las vias por las que la revision colo una puerta -----------------
    "p8-indulto-por-nombre": (
        "tests/test_publicabilidad.py",
        '            (e["fichero"], clave) for clave, e in ABSOLUTOS_HEREDADOS.items()',
        '            ("cualquiera", clave) for clave, e in ABSOLUTOS_HEREDADOS.items()',
        ["tests/test_publicabilidad.py"],
    ),
    "p8-otra-palabra": (
        "tests/test_publicabilidad.py",
        'MARCAS = ("SUPERADO", "VEREDICTO", "CUMPLE", "NO PASA", "-> PASA")',
        'MARCAS = ("SUPERADO", "SIN VEREDICTO")',
        ["tests/test_publicabilidad.py"],
    ),
    # **El mutante muta el PRODUCTO, no el assert que lo detecta.** La primera
    # version desactivaba el propio `assert` y sobrevivia por construccion: un
    # mutante que apaga a su detector siempre sobrevive y no mide nada. Lo que
    # hay que reintroducir es el defecto real --la puerta de `ecs_cubes.py`
    # llamandose como la de la colonia-- y ver si el test lo caza.
    "p8-nombre-duplicado": (
        "examples/ecs_cubes.py",
        '"ecs_cubes_sim_3ms": sim.p50_ms <= 3.0,',
        '"partida_ecs_3ms": sim.p50_ms <= 3.0,',
        ["tests/test_publicabilidad.py"],
    ),
    # --- U3: el suelo y el presupuesto ---------------------------------------
    # **Cambiar `iters = SUELO_ITERACIONES` por el retorno de la sonda NO muta
    # nada**: la sonda devuelve 12 y la constante vale 12, asi que el mutante era
    # un no-op y sobrevivia por vacio. Lo que hay que mutar es la CONSTANTE, que
    # es lo que gobierna el trabajo: si el JSON no la sigue, subirla infla el
    # suelo y abre las dos puertas en silencio.
    "u3-suelo-no-gobierna": (
        "games/colonia/__main__.py",
        "SUELO_ITERACIONES = 12",
        "SUELO_ITERACIONES = 50",
        ["tests/test_publicabilidad.py"],
    ),
    "u3-presupuesto-regalado": (
        "games/colonia/__main__.py",
        "PARTIDA_ECS_SOBRE_SUELO = 15.6",
        "PARTIDA_ECS_SOBRE_SUELO = 156.0",
        ["tests/test_publicabilidad.py"],
    ),
    # --- Los controles: NO deben morir ---------------------------------------
    "CONTROL-registro-encoge": (
        "tests/test_publicabilidad.py",
        "SALIDAS_MINIMAS = 2",
        'ABSOLUTOS_HEREDADOS.pop("TICK_MS")\nSALIDAS_MINIMAS = 2',
        ["tests/test_publicabilidad.py"],
    ),
    "CONTROL-inocuo": (
        "games/colonia/red.py",
        "        distintas = 0",
        "        distintas = 0 + 0",
        ["tests/test_lazo_colonia.py"],
    ),
}


def corre(nombre: str, fichero: str, viejo: str, nuevo: str, bancos: list[str]):
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="m59-"))
    destino = tmp / "arbol"
    subprocess.run(
        ["git", "worktree", "add", "--detach", str(destino), "HEAD"],
        cwd=RAIZ,
        capture_output=True,
        check=True,
    )
    try:
        # **Las mismas carpetas que `CARPETAS` mira, y esto costo una campana.**
        # Faltaba `examples/`, asi que el worktree conservaba el de HEAD --con
        # el `partida_ecs_3ms` duplicado ya corregido en el arbol de trabajo-- y
        # `test_cada_puerta_registrada_vive_en_UN_fichero` fallaba en TODOS los
        # mutantes, incluido el control. Un arnes que falla con todo no arbitra.
        for carpeta in ("src", "tests", "benchmarks", "games", "examples", "scripts"):
            shutil.rmtree(destino / carpeta, ignore_errors=True)
            shutil.copytree(
                RAIZ / carpeta,
                destino / carpeta,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
        objetivo = destino / fichero
        texto = objetivo.read_text(encoding="utf-8")
        if texto.count(viejo) != 1:
            return nombre, "NO APLICA", f"el patron aparece {texto.count(viejo)} veces"
        objetivo.write_text(texto.replace(viejo, nuevo), encoding="utf-8")
        r = subprocess.run(
            [str(PY), "-m", "pytest", *bancos, "-q", "--tb=no", "-p", "no:cacheprovider"],
            cwd=destino,
            capture_output=True,
            text=True,
            # **`src` NO basta, y esto costo un mutante entero.** `PYTHONPATH`
            # apuntando solo a `src` hace que `engine` venga de la copia, pero
            # `games` **no vive en `src`**: `pyproject.toml` declara `packages =
            # ["src/engine", "games"]`, asi que el editable install lo resuelve
            # con **ruta absoluta al repositorio principal**. `p1-solo-pos`
            # mutaba `games/colonia/red.py` de la copia y el banco importaba el
            # original: SOBREVIVE con 0 fallos, sin haber corrido nunca. Y de
            # paso invalidaba `CONTROL-inocuo`, que sobrevivia por esa razon y no
            # por ser inocuo — un control que no controla es peor que no tenerlo.
            env={**os.environ, "PYTHONPATH": os.pathsep.join((str(destino / "src"), str(destino)))},
        )
        fallos = re.findall(r"^FAILED (\S+)", r.stdout + r.stderr, re.M)
        return (
            nombre,
            "MUERE" if r.returncode else "SOBREVIVE",
            f"{len(fallos)} fallos: {', '.join(f.split('::')[-1] for f in fallos[:3])}",
        )
    finally:
        subprocess.run(
            ["git", "worktree", "remove", "--force", str(destino)], cwd=RAIZ, capture_output=True
        )
        shutil.rmtree(tmp, ignore_errors=True)


def main(solo: str | None = None) -> int:
    antes = subprocess.run(["git", "status", "--short"], cwd=RAIZ, capture_output=True, text=True)
    print("== mutantes de los criterios de la Fase 16 ==\n")
    inesperados = 0
    for nombre, (fichero, viejo, nuevo, bancos) in MUTANTES.items():
        if solo and solo not in nombre:
            continue
        n, veredicto, detalle = corre(nombre, fichero, viejo, nuevo, bancos)
        esperado = "SOBREVIVE" if n.startswith("CONTROL") else "MUERE"
        if veredicto != esperado:
            inesperados += 1
        print(f"  {'ok ' if veredicto == esperado else '!! '}{n:26} {veredicto:10} {detalle}")
    despues = subprocess.run(["git", "status", "--short"], cwd=RAIZ, capture_output=True, text=True)
    print(f"\ngit status igual antes y despues: {antes.stdout == despues.stdout}")
    print(f"mutantes con veredicto inesperado: {inesperados}")
    return 1 if inesperados else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else None))
