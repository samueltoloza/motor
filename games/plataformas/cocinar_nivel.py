"""Cocina el nivel del slice a un `.glb` — subsistema 74 de la Fase 21.

**Por qué existe.** El observable del 74 es
`triangulos_del_nivel_procedentes_del_glb`, y el diseño lo eligió justo porque es
la única propiedad que ninguno de los otros cuatro subsistemas produce: vale
**cero** si el nivel se sigue construyendo en Python. Hasta esta fase el slice
llamaba a `build_level()` y el importador de glTF no tocaba una sola línea del
producto, así que los subsistemas 70, 71 y 72 estaban entregados y **sin usar**.

**Qué NO cambia.** La geometría es la misma que `build_level()` produce, triángulo
a triángulo. Eso es deliberado: si el nivel cambiara a la vez que el camino por el
que llega, los siete observables de física del slice se moverían y no habría forma
de saber cuál de las dos cosas los movió.

**Qué sí añade.** Materiales y submallas, que `build_level()` no tenía:

- los triángulos se **reordenan por clase de superficie** —suelo, pared, techo—
  para que cada clase sea una submalla contigua. Sin eso el `.glb` tendría una
  sola primitiva y el camino por submalla del 72 no se ejercería en el producto;
- cada clase lleva su material con su `baseColorFactor`, así que el nivel se ve
  de tres colores y no blanco;
- se emiten **normales geométricas** y UV planares, que la sopa de triángulos de
  `build_level()` no traía.

Se ejecuta a mano y el `.glb` se versiona:

    .venv\\Scripts\\python.exe -m games.plataformas.cocinar_nivel
"""

import pathlib

import numpy as np

from engine.assets import GltfMaterial, MeshAsset, SceneEntry, export_scene_glb
from engine.collision import CollisionMesh, SurfaceClass
from games.plataformas.nivel import PLATAFORMA_CENTRO, build_level, build_platform

#: Dónde vive el nivel cocinado. Se versiona: es un asset del producto, no un
#: intermedio de compilación, y un slice que no arranca sin cocinar antes es un
#: slice que nadie corre.
DESTINO = pathlib.Path(__file__).resolve().parent / "assets" / "nivel.glb"

#: Metros de mundo por unidad de UV. 4 m da un tamaño de baldosa que se ve sin
#: acercarse y no repite tanto como para leerse como ruido.
METROS_POR_UV = 4.0

#: Un material por clase de superficie, con colores **bien separados**: si los
#: tres fueran tonos del mismo canal, un shader que se dejara el color base y
#: pintara por iluminación podría dar tres valores distintos igualmente y el
#: criterio no distinguiría una cosa de la otra.
MATERIALES = (
    GltfMaterial(name="suelo", base_color=(0.42, 0.55, 0.28, 1.0), metallic=0.0, roughness=0.90),
    GltfMaterial(name="pared", base_color=(0.62, 0.34, 0.26, 1.0), metallic=0.0, roughness=0.75),
    GltfMaterial(name="techo", base_color=(0.28, 0.32, 0.52, 1.0), metallic=0.0, roughness=0.60),
)


def _uv_planar(posiciones: np.ndarray, normales: np.ndarray) -> np.ndarray:
    """UV por proyección planar sobre el eje dominante de la normal.

    Proyectar siempre sobre XZ deja las paredes con la textura estirada hasta
    ser una raya de color, que se lee como «la textura está mal» y no como «la
    proyección está mal». Elegir el plano por el eje dominante cuesta lo mismo.
    """
    dominante = np.argmax(np.abs(normales), axis=1)
    u = np.where(dominante == 0, posiciones[:, 2], posiciones[:, 0])
    v = np.where(dominante == 1, posiciones[:, 2], posiciones[:, 1])
    return np.stack([u, v], axis=1).astype(np.float32) / METROS_POR_UV


def cocinar() -> MeshAsset:
    """El `MeshAsset` del nivel, con sus tres submallas por clase de superficie."""
    return _cocinar(*build_level())


#: La marca que el motor transporta y el juego interpreta. **El motor no sabe
#: que significa «dinamico»**: solo lleva el diccionario del nodo hasta aqui.
MARCA_MOTOR = "motor"


def cocinar_escena():
    """Las dos mallas del nivel: la estatica y la plataforma **movil**.

    Hasta la Fase 22 el cocinado aplanaba el grafo entero, asi que una
    plataforma autorada no tenia donde moverse en tiempo de ejecucion y habia
    que construirla en Python. Ahora sale como **nodo propio**, con su malla en
    espacio local, su transformada inicial y su marca.

    La plataforma va centrada en su origen a proposito: una malla con su
    posicion horneada en los vertices obligaria a reindexarla cada vez que se
    mueve, y el 93 % del coste de reinsertar es reconstruir el indice.
    """
    return [
        SceneEntry(mesh=cocinar(), name="nivel"),
        SceneEntry(
            mesh=_cocinar(*build_platform()),
            name="plataforma",
            translation=tuple(float(c) for c in PLATAFORMA_CENTRO),
            extras={MARCA_MOTOR: {"dynamic": True, "source_id": 1}},
        ),
    ]


def _cocinar(vertices, faces) -> MeshAsset:
    """Una malla cocinada: sopa plana, reordenada por clase de superficie."""
    malla = CollisionMesh(vertices, faces)

    v0 = np.asarray(malla.v0, dtype=np.float32)
    v1 = np.asarray(malla.v1, dtype=np.float32)
    v2 = np.asarray(malla.v2, dtype=np.float32)
    normales = np.asarray(malla.normal, dtype=np.float32)
    clases = np.asarray(malla.surface)

    bloques_v: list[np.ndarray] = []
    bloques_i: list[np.ndarray] = []
    submallas: list[tuple[int, int, int]] = []
    base_v = 0
    base_i = 0

    for clase in (SurfaceClass.FLOOR, SurfaceClass.WALL, SurfaceClass.CEILING):
        cuales = np.flatnonzero(clases == int(clase))
        if not len(cuales):
            # Una clase vacía **no** emite una submalla vacía: la RHI rechaza un
            # draw de cero índices dentro del frame, con el frame ya abierto.
            continue
        # Sopa plana, tres vértices por triángulo. No se indexa a propósito: el
        # sombreado es plano —cada cara con su normal geométrica— y compartir
        # vértices entre caras con normales distintas obligaría a promediarlas,
        # que redondearía justo las aristas que este nivel usa como plataformas.
        esquinas = np.stack([v0[cuales], v1[cuales], v2[cuales]], axis=1).reshape(-1, 3)
        n = np.repeat(normales[cuales], 3, axis=0)

        bloque = np.empty((len(esquinas), 8), dtype=np.float32)
        bloque[:, 0:3] = esquinas
        bloque[:, 3:6] = n
        bloque[:, 6:8] = _uv_planar(esquinas, n)

        indices = np.arange(len(esquinas), dtype=np.uint32) + np.uint32(base_v)
        bloques_v.append(bloque)
        bloques_i.append(indices)
        submallas.append((base_i, len(indices), int(clase)))
        base_v += len(bloque)
        base_i += len(indices)

    return MeshAsset(
        vertices=np.concatenate(bloques_v),
        indices=np.concatenate(bloques_i),
        submeshes=tuple(submallas),
    )


def main() -> int:
    escena = cocinar_escena()
    datos = export_scene_glb(escena, materials=MATERIALES)
    DESTINO.parent.mkdir(parents=True, exist_ok=True)
    DESTINO.write_bytes(datos)

    print(f"escena cocinada en {DESTINO.relative_to(pathlib.Path.cwd())}")
    print(f"  {len(datos):,} B de .glb - {len(escena)} nodos")
    for entrada in escena:
        malla = entrada.mesh
        marca = "" if entrada.extras is None else f" - extras {entrada.extras}"
        print(
            f"  nodo {entrada.name!r}: {malla.triangle_count} triangulos, "
            f"{len(malla.vertices)} vertices, en {entrada.translation}{marca}"
        )
        for primero, cuantos, material in malla.submeshes:
            nombre = MATERIALES[material].name if 0 <= material < len(MATERIALES) else "?"
            print(
                f"    submalla {nombre:>6}: {cuantos // 3:4d} triangulos "
                f"desde el indice {primero} - material {material}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
