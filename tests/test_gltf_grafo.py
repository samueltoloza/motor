"""Criterio `R1` de la Fase 21: el grafo coloca la geometría donde dice la escena.

El `v1` de este criterio tenía tres defectos que el panel midió, y los tres están
corregidos aquí:

1. **El umbral era absoluto sobre una magnitud float32.** 1e-4 daba margen ×14 en
   un nivel de 40 m, **×1,01 en uno de 1.000**, y una implementación **correcta
   suspendía en uno de 5.000** (5,707e-04). Ahora es **relativo a la extensión
   declarada del nivel**.
2. **No miraba las normales**, así que el defecto de transformarlas con `M` en vez
   de `M⁻ᵀ` era invisible — las posiciones salen idénticas.
3. **Su asset era el régimen donde el defecto no existe**: pedía «rotación y
   traslación», y para una rotación pura `M⁻ᵀ = M`. Ahora el `.glb` trae escala no
   uniforme, un espejo, una malla instanciada dos veces y otra huérfana.

Y ese tercer defecto **volvió a aparecer aquí**, medido: con escala no uniforme
pero geometría de ejes —un suelo (0,1,0) y una pared (0,0,1)—, el sabotaje de la
normal seguía dando **0,000 rad**, porque una normal alineada con un eje es vector
propio de una escala diagonal y los dos caminos coinciden. Por eso el asset lleva
**una rampa**: es lo único que separa, y separa 36,87°.

Y la referencia **no comparte una línea** con el importador: `gltf_oraculo` lee el
`.glb` con `struct` y `json.loads`. El `v1` decía «sin usar el importador», que no
prohibía reusar su helper de TRS — y un helper compartido cancela el error entero.
"""

import numpy as np
import pytest

from engine.assets.gltf import import_glb, scene_instances
from engine.collision.mesh import CollisionMesh
from glb_escenas import (
    escena_con_ciclo,
    escena_con_grafo,
    escena_con_rombos,
    escena_sin_grafo,
    escena_singular,
)
from gltf_oraculo import geometria_en_mundo, leer_glb

#: Desviación angular admitida en una normal.
#:
#: El suelo de esta magnitud **no es float32 a secas**: el criterio compara con
#: `arccos`, y `arccos` amplifica por raíz cuadrada cerca de 1 — con `1 − cos` del
#: orden del épsilon de float32 (1,2e-07), el ángulo sale `sqrt(2·eps) ≈ 1,5e-04`.
#: Medido: una normal correcta pero inclinada da **1,548e-04 rad**, mil veces el
#: épsilon. Un umbral «obvio» de 1e-05 habría suspendido al importador correcto.
#: A 1e-03 la puerta queda ×6,5 sobre el ruido y ×643,5 bajo el defecto (0,6435 rad).
TOLERANCIA_NORMAL_RAD = 1e-3

#: El umbral de posición es **relativo**: `FACTOR × extensión del nivel`.
#:
#: A 1e-06 la puerta quedaba a ×32 del suelo medido, y ese suelo es intrínseco:
#: el motor guarda vértices en float32 y la referencia calcula en float64, así que
#: una coordenada cerca del borde del nivel redondea a ~1,2e-07 **relativo** pase
#: lo que pase. A 1e-05 hay ×322 sobre el ruido y el defecto sigue a ×10⁵
#: (13,5 m sobre 12,5 de extensión). Un cambio real de transformada mueve metros,
#: no 0,125 mm.
FACTOR_POSICION = 1e-5


def _extension(posiciones: np.ndarray) -> float:
    return float(np.max(posiciones.max(axis=0) - posiciones.min(axis=0)))


def _evaluar(posiciones, normales, triangulos, ref) -> dict:
    """Las cuatro condiciones de `R1`, como números.

    Es una función pura sobre geometría: así el criterio se puede aplicar tanto
    al importador como a una versión saboteada, y **se ve cuánto separa cada
    sabotaje** en vez de suponerlo.
    """
    extension = _extension(ref["posiciones"])
    puerta = FACTOR_POSICION * extension

    if len(posiciones) != len(ref["posiciones"]):
        return {
            "extension": extension,
            "puerta": puerta,
            "posicion": float("inf"),
            "normal_rad": float("inf"),
            "opuestas": -1,
            "instancias": len(posiciones),
            "instancias_ref": len(ref["posiciones"]),
        }

    posicion = float(np.abs(np.asarray(posiciones, dtype=np.float64) - ref["posiciones"]).max())

    a = np.asarray(normales, dtype=np.float64)
    b = ref["normales"]
    coseno = np.clip(np.einsum("ij,ij->i", a, b), -1.0, 1.0)
    normal_rad = float(np.arccos(coseno).max())

    # La coherencia entre la normal geométrica —la que decide la clase de
    # superficie— y la del vértice. Es lo único que ve el winding invertido: las
    # posiciones son correctas y los recuentos por clase salen idénticos.
    tris = np.asarray(triangulos, dtype=np.int64).reshape(-1, 3)
    v0, v1, v2 = (np.asarray(posiciones, dtype=np.float64)[tris[:, i]] for i in range(3))
    geometrica = np.cross(v1 - v0, v2 - v0)
    del_vertice = a[tris[:, 0]]
    opuestas = int((np.einsum("ij,ij->i", geometrica, del_vertice) < 0).sum())

    return {
        "extension": extension,
        "puerta": puerta,
        "posicion": posicion,
        "normal_rad": normal_rad,
        "opuestas": opuestas,
        "instancias": len(posiciones),
        "instancias_ref": len(ref["posiciones"]),
    }


def _suspende(v: dict) -> bool:
    return (
        v["posicion"] > v["puerta"]
        or v["normal_rad"] > TOLERANCIA_NORMAL_RAD
        or v["opuestas"] > 0
        or v["instancias"] != v["instancias_ref"]
    )


# --- los cuatro sabotajes, cada uno una forma real de escribirlo mal --------


def _saboteado(data: bytes, cual: str):
    """Reimplementa el aplanado **con un defecto concreto**.

    Se reescribe en vez de mutar el importador porque `_evaluar` es una función
    pura sobre geometría: así el mismo criterio juzga al motor y al defecto, y el
    número que separa queda publicado.

    **El aplanado sale de `scene_instances`, el del MOTOR, y no del oráculo.**
    Lo cambió la Fase 22 porque el panel lo midió: con el oráculo como base,
    romper `scene_instances` de tres formas distintas dejaba **0 de 4 sabotajes**
    sin separar — el brazo estaba aislado del código que decía vigilar. Ahora el
    defecto se aplica *encima* de lo que el motor produce, así que si el motor
    cambia, el sabotaje lo nota.
    """
    from engine.assets.gltf import scene_instances
    from gltf_oraculo import accessor, matriz_de_nodo

    gltf, binario = leer_glb(data)
    del_motor = scene_instances(gltf)
    posiciones, normales, triangulos = [], [], []
    base = 0

    if cual == "recorrer_mallas":
        # El camino de antes de la Fase 21: itera `meshes` y no toca el grafo.
        trabajo = [(i, np.eye(4)) for i in range(len(gltf["meshes"]))]
    elif cual == "sin_padre":
        # Solo la matriz local del nodo: la cadena de padres se pierde.
        trabajo = [(int(mesh), matriz_de_nodo(gltf["nodes"][nodo])) for nodo, mesh, _m in del_motor]
    else:
        trabajo = [(mesh, mundo) for _nodo, mesh, mundo in del_motor]

    for mesh_index, mundo in trabajo:
        det = float(np.linalg.det(mundo[:3, :3]))
        if cual == "normal_con_m":
            normal_m = mundo[:3, :3]  # lo correcto es la inversa traspuesta
        else:
            normal_m = np.linalg.inv(mundo[:3, :3]).T

        for prim in gltf["meshes"][mesh_index]["primitives"]:
            pos = accessor(gltf, binario, prim["attributes"]["POSITION"])
            nrm = accessor(gltf, binario, prim["attributes"]["NORMAL"])
            idx = accessor(gltf, binario, prim["indices"]).reshape(-1).astype(np.int64)

            pos_m = pos @ mundo[:3, :3].T + mundo[:3, 3]
            nrm_m = nrm @ normal_m.T
            largo = np.linalg.norm(nrm_m, axis=1, keepdims=True)
            nrm_m = np.where(largo > 0, nrm_m / np.where(largo > 0, largo, 1.0), 0.0)

            tris = idx.reshape(-1, 3)
            if det < 0 and cual != "sin_winding":
                tris = tris[:, ::-1]

            posiciones.append(pos_m)
            normales.append(nrm_m)
            triangulos.append(tris + base)
            base += len(pos)

    return (
        np.concatenate(posiciones),
        np.concatenate(normales),
        np.concatenate(triangulos),
    )


def _del_importador(data: bytes):
    malla = import_glb(data)
    return malla.vertices[:, :3], malla.vertices[:, 3:6], malla.indices.reshape(-1, 3)


class TestR1Grafo:
    def test_el_importador_coloca_la_geometria_donde_dice_la_escena(self) -> None:
        data = escena_con_grafo()
        ref = geometria_en_mundo(data)
        v = _evaluar(*_del_importador(data), ref)

        gltf, _ = leer_glb(data)
        emitidas = scene_instances(gltf)
        con_malla = {int(m) for m in range(len(gltf["meshes"]))}
        huerfanas = sorted(con_malla - {m for _n, m, _w in emitidas})

        print(
            f"{chr(10)}R1 - nodos {len(gltf['nodes'])} - mallas {len(gltf['meshes'])} - "
            f"instancias emitidas {len(emitidas)} - mallas huerfanas descartadas {huerfanas}"
        )
        margen = v["puerta"] / max(v["posicion"], 1e-30)
        print(
            f"\nR1 · extensión del nivel {v['extension']:.3f} m · puerta {v['puerta']:.3e}"
            f"\n     posición {v['posicion']:.3e} (margen ×{margen:.0f})"
            f"\n     normal   {v['normal_rad']:.3e} rad"
            f"\n     triángulos con normal opuesta: {v['opuestas']}"
        )
        assert not _suspende(v), v
        # Rango dinámico: sin decir cuánta geometría se movió, un «0 discrepancias»
        # puede venir de una escena que no tenía nada que aplanar.
        assert v["extension"] > 5.0, "la escena apenas se extiende: el criterio no ejerce nada"

    @pytest.mark.parametrize(
        "cual",
        ["sin_padre", "normal_con_m", "sin_winding", "recorrer_mallas"],
    )
    def test_cada_sabotaje_separa(self, cual) -> None:
        """Los cuatro, **ejecutados**, con el número que separan publicado.

        El `v1` de la fase declaraba cinco sabotajes y **cuatro no separaban**.
        Aquí cada uno tiene que suspender el criterio, y se imprime por cuánto.
        """
        data = escena_con_grafo()
        ref = geometria_en_mundo(data)
        v = _evaluar(*_saboteado(data, cual), ref)

        print(
            f"\nR1 sabotaje «{cual}»: posición {v['posicion']:.4g} · "
            f"normal {v['normal_rad']:.4g} rad · opuestas {v['opuestas']} · "
            f"instancias {v['instancias']} de {v['instancias_ref']}"
        )
        assert _suspende(v), f"el sabotaje «{cual}» no suspendió el criterio: {v}"

    def test_las_puertas_caen_entre_el_ruido_y_el_defecto(self) -> None:
        """Que los dos umbrales **arbitren**, y no de palabra.

        Es el defecto que este proyecto ha pagado más veces: una puerta puesta en
        el suelo de ruido no distingue nada, y una puesta por encima del defecto
        tampoco. Aquí se mide el suelo con el importador correcto, se mide el
        defecto con el sabotaje, y se comprueba que la puerta cae **entre** los
        dos con margen por los dos lados.

        Los otros dos brazos —normales opuestas e instancias— son recuentos
        exactos: no tienen suelo de ruido y por eso no llevan umbral.
        """
        data = escena_con_grafo()
        ref = geometria_en_mundo(data)
        sano = _evaluar(*_del_importador(data), ref)
        puerta_pos = sano["puerta"]

        defecto_pos = _evaluar(*_saboteado(data, "sin_padre"), ref)["posicion"]
        defecto_nrm = _evaluar(*_saboteado(data, "normal_con_m"), ref)["normal_rad"]

        margenes = {
            "posicion": (sano["posicion"], puerta_pos, defecto_pos),
            "normal": (sano["normal_rad"], TOLERANCIA_NORMAL_RAD, defecto_nrm),
        }
        for nombre, (ruido, puerta, defecto) in margenes.items():
            print(
                f"{chr(10)}R1 · puerta de {nombre}: ruido {ruido:.4g} -> puerta {puerta:.4g} "
                f"-> defecto {defecto:.4g} (×{puerta / max(ruido, 1e-30):.1f} sobre el "
                f"ruido, ×{defecto / puerta:.1f} bajo el defecto)"
            )
            assert puerta > ruido * 5, f"la puerta de {nombre} está en el suelo de ruido"
            assert defecto > puerta * 100, f"la puerta de {nombre} no queda bajo el defecto"

    def test_el_winding_no_lo_ven_los_recuentos_por_clase(self) -> None:
        """Por qué `R1` necesita el brazo de coherencia y no basta con contar.

        Es el hallazgo del panel: con un nodo espejo, las clases de superficie
        salen **idénticas** con el defecto y sin él, así que un criterio que
        publique «tantos suelos, tantas paredes» pasa en verde con la geometría
        invertida. Lo que separa es la normal.
        """
        data = escena_con_grafo()
        sano = _del_importador(data)
        roto = _saboteado(data, "sin_winding")

        def clases(pos, tris):
            verts = np.zeros((len(pos), 8), dtype=np.float32)
            verts[:, :3] = pos
            cm = CollisionMesh(verts, np.asarray(tris, dtype=np.uint32).reshape(-1))
            return np.bincount(cm.surface, minlength=3).tolist()

        clases_sano = clases(sano[0], sano[2])
        clases_roto = clases(roto[0], roto[2])
        ref = geometria_en_mundo(data)
        opuestas_roto = _evaluar(*roto, ref)["opuestas"]

        print(
            f"\nR1 · clases sano {clases_sano} · clases con el winding roto {clases_roto}"
            f"\n     normales opuestas con el defecto: {opuestas_roto}"
        )
        assert opuestas_roto > 0, "el defecto del winding no produjo ni una normal opuesta"

    def test_la_malla_huerfana_no_entra_y_la_compartida_sale_dos_veces(self) -> None:
        """El grafo es el mecanismo de instanciación, y hoy se perdía casi todo.

        Antes de esta fase, una escena con cuarenta nodos que reusan mallas
        importaba **el 2,5 % de su geometría**. Y las mallas que ningún nodo
        referencia entraban como geometría fantasma en la colisión.
        """
        data = escena_con_grafo()
        gltf, _ = leer_glb(data)
        instancias = scene_instances(gltf)

        usadas = [m for _n, m, _w in instancias]
        assert usadas.count(0) == 3, f"la malla 0 la usan tres nodos y salió {usadas.count(0)}"
        assert 2 not in usadas, "la malla huérfana entró en la escena"
        assert len(instancias) == 6, f"se esperaban 6 instancias y salieron {len(instancias)}"

        malla = import_glb(data)
        assert len(malla.vertices) == 24
        # La huérfana es un quad de lado 50: si entrara, la caja se dispararía.
        assert float(np.abs(malla.vertices[:, :3]).max()) < 20.0

    def test_el_glb_sin_escenas_conserva_el_camino_de_antes(self) -> None:
        """Los dos `.glb` del repositorio no traen grafo, y tienen tres consumidores."""
        gltf, _ = leer_glb(escena_sin_grafo())
        assert scene_instances(gltf) == []
        assert len(import_glb(escena_sin_grafo()).vertices) == 4

    def test_un_ciclo_no_cuelga(self) -> None:
        """El JSON admite ciclos aunque la spec los prohíba.

        Un recorrido recursivo revienta el límite de recursión a los 1.000 nodos;
        con pila explícita y visitados por camino, el ciclo se corta.
        """
        malla = import_glb(escena_con_ciclo())
        assert len(malla.vertices) == 4

    def test_una_transformada_singular_no_mata_la_importacion(self) -> None:
        """Un objeto aplastado por un artista no puede tumbar el nivel entero.

        `np.linalg.inv` lanza `LinAlgError` con escala 0 en un eje. Sin guarda,
        eso aborta la importación completa.
        """
        malla = import_glb(escena_singular())
        assert len(malla.vertices) == 4
        assert np.all(np.isfinite(malla.vertices))


class TestGrafoLineal:
    """El recorrido del grafo es **lineal**, no exponencial.

    Lo destapó la revisión adversarial: los visitados eran **por camino**, así
    que un nodo alcanzable por *k* caminos se recorría *k* veces. Con una cadena
    de rombos —cada nivel con dos hijos que apuntan al mismo nodo— eso da `2ⁿ`:

        nodos 25 -> 256 instancias -> 7,3 ms
        nodos 37 -> 4.096          -> 104,8 ms
        nodos 43 -> 16.384         -> 392,4 ms

    Un `.glb` de **3,3 KB** colgaba el importador. Y el defecto estaba **también
    en el oráculo**, así que `R1` —que compara los dos— no podía arbitrarlo:
    un punto ciego compartido es justo lo que una referencia independiente
    existe para evitar.
    """

    def test_un_grafo_compartido_no_explota(self) -> None:
        import time

        from engine.assets.gltf import scene_instances

        datos = escena_con_rombos(niveles=14)
        gltf, _ = leer_glb(datos)
        inicio = time.perf_counter()
        instancias_motor = scene_instances(gltf)
        ms = (time.perf_counter() - inicio) * 1000.0

        print(
            f"{chr(10)}grafo · {len(gltf['nodes'])} nodos, {len(datos)} B · "
            f"{len(instancias_motor)} instancia(s) en {ms:.2f} ms"
        )
        # Con el defecto salían 16.384. La cota es estructural, no de reloj: un
        # nodo se visita **una vez**, así que las instancias no pueden pasar del
        # número de nodos con malla.
        con_malla = sum(1 for n in gltf["nodes"] if "mesh" in n)
        assert len(instancias_motor) <= con_malla, (
            f"{len(instancias_motor)} instancias para {con_malla} nodos con malla: "
            f"el recorrido está repitiendo ramas"
        )
        # Rango dinámico: si el asset no compartiera nodos, el criterio no
        # ejercería nada. Aquí 2^14 es lo que salía antes.
        assert len(gltf["nodes"]) >= 40, "la escena no tiene profundidad suficiente"

    def test_el_oraculo_tampoco_explota(self) -> None:
        """El mismo límite sobre la referencia. **Compartían el defecto.**"""
        from gltf_oraculo import instancias as instancias_oraculo

        gltf, _ = leer_glb(escena_con_rombos(niveles=14))
        del_oraculo = instancias_oraculo(gltf)
        con_malla = sum(1 for n in gltf["nodes"] if "mesh" in n)
        print(f"{chr(10)}grafo · el oráculo emite {len(del_oraculo)} instancia(s)")
        assert len(del_oraculo) <= con_malla

    def test_motor_y_oraculo_coinciden_en_el_grafo_compartido(self) -> None:
        """Y coinciden: es lo que hace que este régimen quede arbitrado."""
        from engine.assets.gltf import scene_instances
        from gltf_oraculo import instancias as instancias_oraculo

        gltf, _ = leer_glb(escena_con_rombos(niveles=10))
        motor = [(n, m) for n, m, _w in scene_instances(gltf)]
        oraculo = [(i["nodo"], i["mesh"]) for i in instancias_oraculo(gltf)]
        assert motor == oraculo, f"motor {motor} contra oráculo {oraculo}"
