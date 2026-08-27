"""`U9` de la Fase 22 — el nodo dinámico sale vivo del cocinado.

Hasta hoy el cocinado **aplanaba el grafo entero**: una plataforma autorada no
tenía dónde moverse en tiempo de ejecución y había que construirla en Python.
Es la deuda 59 de la Fase 21, y en un género que es fundamentalmente plataformas
móviles no es un detalle.

## Lo que el panel corrigió de este criterio

El v1 pedía «que `R1` siga separando sus cuatro sabotajes». **Medido: roto
`scene_instances` de tres formas distintas, 0 de 4 sabotajes dejan de separar**,
porque el brazo de sabotajes de `R1` reimplementa el aplanado sobre el oráculo y
no sobre el código que esta fase toca. Un criterio de no-regresión que no puede
fallar por el cambio que vigila es un adorno.

Lo que sí vigila es **el brazo principal de `R1`**, y por eso aquí se corre el
fichero entero en un proceso aparte.

## Y el conteo tiene que salir de fuera del cocinado

`U9(d)` compara «estático + dinámico» contra el total. Si el total lo diera el
propio cocinado, la comparación sería una identidad. Sale de los **accessors del
`.glb`**, leídos con `struct` y `json.loads`.
"""

import json
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from games.plataformas.cocinar_nivel import MARCA_MOTOR, MATERIALES, cocinar_escena

from engine.assets import export_scene_glb, import_scene

RAIZ = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def escena():
    return cocinar_escena()


@pytest.fixture(scope="module")
def glb(escena):
    return export_scene_glb(escena, materials=MATERIALES)


def _triangulos_por_nodo(data: bytes) -> dict[int, int]:
    """Triángulos de cada nodo, **leídos del `.glb` y no del cocinado**.

    Suma los `count` de los accessors de índices de cada primitiva. No importa
    nada de `engine.assets`: si el total saliera del mismo sitio que produce las
    mallas, `U9(d)` compararía una cosa consigo misma.
    """
    longitud, _kind = struct.unpack_from("<II", data, 12)
    gltf = json.loads(data[20 : 20 + longitud].decode("utf-8"))
    fuera: dict[int, int] = {}
    for i, node in enumerate(gltf["nodes"]):
        if "mesh" not in node:
            continue
        total = 0
        for prim in gltf["meshes"][node["mesh"]]["primitives"]:
            total += gltf["accessors"][prim["indices"]]["count"]
        fuera[i] = total // 3
    return fuera


class TestU9NodoDinamico:
    def test_el_nodo_dinamico_no_se_funde_en_el_nivel(self, glb, capsys) -> None:
        instancias = import_scene(glb)
        marcados = [i for i in instancias if i.marked(MARCA_MOTOR)]
        with capsys.disabled():
            print(
                f"\nU9 - {len(instancias)} instancias, {len(marcados)} marcadas: "
                f"{[(i.node, i.extras) for i in marcados]}"
            )
        assert len(instancias) >= 2, (
            "el cocinado emite una sola instancia: el nodo dinámico se fundió en "
            "el nivel, que es exactamente la deuda 59"
        )
        assert len(marcados) == 1, f"{len(marcados)} nodos marcados, se esperaba 1"

    def test_la_transformada_inicial_es_la_de_la_escena(self, escena, glb) -> None:
        """Sin esto la plataforma sale viva pero en el sitio equivocado."""
        esperado = {e.name: e.translation for e in escena if e.extras is not None}
        assert esperado, "la escena no tiene ningún nodo marcado: el brazo no mide nada"
        for instancia in import_scene(glb):
            if not instancia.marked(MARCA_MOTOR):
                continue
            traslacion = tuple(float(c) for c in instancia.world[:3, 3])
            assert traslacion == pytest.approx(next(iter(esperado.values())), abs=1e-5)

    def test_el_conteo_cuadra_contra_los_accessors_del_fichero(self, escena, glb, capsys) -> None:
        """**El brazo que caza la geometría fantasma.** Ver el encabezado."""
        del_fichero = _triangulos_por_nodo(glb)
        del_cocinado = {e.name: e.mesh.triangle_count for e in escena}
        with capsys.disabled():
            print(
                f"U9/conteo - del fichero {sorted(del_fichero.values())} · "
                f"del cocinado {sorted(del_cocinado.values())}"
            )
        assert sum(del_fichero.values()) == sum(del_cocinado.values())
        assert sorted(del_fichero.values()) == sorted(del_cocinado.values())

    def test_el_sabotaje_de_la_geometria_fantasma_separa(self, escena, capsys) -> None:
        """Emitir la malla dinámica **también** dentro del nivel estático.

        Es el defecto que la Fase 21 encontró entrando por la puerta de al lado:
        geometría que el importador carga dos veces sin que nada falle.
        """
        from engine.assets.formats import MeshAsset

        estatico = escena[0].mesh
        dinamico = escena[1].mesh
        # El sabotaje: concatenar la plataforma al nivel Y dejarla como nodo.
        vertices = np.concatenate([estatico.vertices, dinamico.vertices])
        indices = np.concatenate(
            [estatico.indices, dinamico.indices + np.uint32(len(estatico.vertices))]
        )
        submallas = (*estatico.submeshes, (len(estatico.indices), len(dinamico.indices), 0))
        fantasma = MeshAsset(vertices=vertices, indices=indices, submeshes=submallas)

        saboteada = [type(escena[0])(mesh=fantasma, name="nivel"), escena[1]]
        datos = export_scene_glb(saboteada, materials=MATERIALES)
        del_fichero = sum(_triangulos_por_nodo(datos).values())
        sano = sum(e.mesh.triangle_count for e in escena)
        with capsys.disabled():
            print(
                f"U9/sabotaje - geometria fantasma: {del_fichero} triangulos contra "
                f"{sano} del sano -> separa {del_fichero - sano}"
            )
        assert del_fichero != sano, (
            "duplicar la malla dinámica dentro del nivel estático no cambia el "
            "conteo: el criterio no arbitraría"
        )
        assert del_fichero - sano == dinamico.triangle_count

    def test_el_grafo_de_la_fase_21_sigue_entero(self, capsys) -> None:
        """**La no-regresión de verdad, y en un proceso aparte.**

        El v1 la ponía sobre los sabotajes de `R1`, y el panel midió que esos
        sabotajes no ven `scene_instances`. El brazo que sí lo ve es el
        principal, así que se corre el fichero completo.
        """
        salida = subprocess.run(
            [sys.executable, "-m", "pytest", "tests/test_gltf_grafo.py", "-q", "-p", "no:randomly"],
            cwd=RAIZ,
            capture_output=True,
            text=True,
            check=False,
        )
        with capsys.disabled():
            print(f"U9/R1 - {salida.stdout.strip().splitlines()[-1] if salida.stdout else '?'}")
        assert salida.returncode == 0, (
            f"`R1` se ha roto con el nodo dinámico:\n{salida.stdout[-2000:]}"
        )


class TestU9LaPosicionDelNodoEsUnDatoVIVO:
    """**El dato cocinado tiene que mover un observable, o es decoración.**

    Este criterio existe porque la revisión adversarial midió lo contrario:
    desplazar el nodo dinámico **24 m** en el `.glb` no movía **ninguno** de los
    siete observables de física del slice. El bucle escribía `PLATAFORMA_CENTRO`,
    una constante de Python, encima de la transformada en cada frame, así que la
    posición del fichero sólo vivía el frame cero.

    Es exactamente el modo de fallo del subsistema 48 —código con llamante y sin
    efecto— con la forma de un dato cocinado que el producto ignora. Y el
    subsistema 74 de la Fase 21 se abrió por lo mismo: el importador entregado y
    sin tocar una línea del producto.

    ## Por qué corre el slice entero y no una maqueta

    Porque lo que se comprueba es que el dato llegue **hasta el observable**. Una
    maqueta que llamara a `set_transform` con la posición del nodo comprobaría
    que la función acepta un argumento, que es lo que ya no estaba en duda. Y
    cuesta poco: 0,8 s por corrida de 1.200 frames.

    ## Por qué 1.200 frames y no 600

    Porque a 600 el cuerpo **no ha llegado** a la plataforma y `66` sale 0,0. Con
    el observable a cero, mover la plataforma no puede cambiar nada y el brazo
    pasaría por la razón equivocada. La primera versión de esta medida corrió a
    600 y concluyó que el arreglo no funcionaba. El brazo de precondición de
    abajo cierra esa puerta.
    """

    FRAMES = 1200

    #: **El observable que decide, y lo publica el MOTOR** — `source_origin`, no
    #: la cuenta que el bucle lleva en Python. Los otros tres son informativos
    #: aquí, y la razón es un mutante: cablear la plataforma a la constante en
    #: vez de a su casa del `.glb` **sobrevivía** a la primera versión de este
    #: criterio, porque el guion sigue persiguiendo la casa y eso mueve los tres
    #: por otra vía. El criterio detectaba que el dato afectaba a *algo*, no que
    #: la plataforma estuviera donde el fichero dice.
    DECIDE = "_plataformas"
    INFORMATIVOS = (
        "65_contactos_resueltos",
        "66_metros_transportados",
        "_posicion_final",
    )

    @staticmethod
    def _correr(dx: float) -> dict:
        import games.plataformas.__main__ as slice_

        original = slice_._nivel_del_glb

        def desplazado():
            malla, gltf, binario, materiales, moviles = original()
            return (
                malla,
                gltf,
                binario,
                materiales,
                [(m, (c[0] + dx, c[1], c[2]), marca) for m, c, marca in moviles],
            )

        slice_._nivel_del_glb = desplazado
        try:
            return slice_.correr(TestU9LaPosicionDelNodoEsUnDatoVIVO.FRAMES, verbose=False)
        finally:
            slice_._nivel_del_glb = original

    def test_la_corrida_de_referencia_SI_llega_a_la_plataforma(self, capsys) -> None:
        """**Precondición, y corre antes que la medida.** Ver el encabezado."""
        obs = self._correr(0.0)
        with capsys.disabled():
            print(
                f"\nU9/precondicion - {self.FRAMES} frames sin desplazar: "
                f"66 = {obs['66_metros_transportados']:.4f} m transportados"
            )
        assert obs["66_metros_transportados"] > 1.0, (
            f"el cuerpo transporta {obs['66_metros_transportados']:.4f} m: no llega "
            f"a la plataforma, así que moverla no puede cambiar nada y el brazo de "
            f"abajo pasaría por la razón equivocada"
        )

    @pytest.mark.parametrize("dx", (6.0, 24.0))
    def test_desplazar_el_nodo_mueve_los_observables(self, dx, capsys) -> None:
        base = self._correr(0.0)
        movido = self._correr(dx)
        antes = base[self.DECIDE]
        despues = movido[self.DECIDE]
        cambian = [k for k in self.INFORMATIVOS if base[k] != movido[k]]
        with capsys.disabled():
            print(
                f"U9/dato-vivo - nodo dinamico desplazado {dx} m en el .glb\n"
                f"  la plataforma, SEGUN EL MOTOR: {antes} -> {despues}\n"
                f"  informativos que cambian: {len(cambian)} de "
                f"{len(self.INFORMATIVOS)} -> {cambian}"
            )
        assert antes and despues, "el slice no publica ninguna plataforma"
        for (x0, y0, z0), (x1, y1, z1) in zip(antes, despues, strict=True):
            assert abs((x1 - x0) - dx) < 1e-6, (
                f"la plataforma acabó en x={x1:.4f} y con el nodo desplazado {dx} m "
                f"tenía que acabar en {x0 + dx:.4f}. La posición del `.glb` es dato "
                f"muerto: el producto la está sustituyendo por otra cosa"
            )
            assert (y1, z1) == (y0, z0), (
                "desplazar el nodo en X ha movido también Y o Z: el producto no "
                "está usando la casa del fichero, está calculando otra"
            )
