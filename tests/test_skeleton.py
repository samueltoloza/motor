"""Criterio C13 de la Fase 11 — importador de esqueletos y clips.

C13: sobre un `.glb` con esqueleto conocido, la jerarquía de nodos, las
`inverseBindMatrices`, los `JOINTS_0`/`WEIGHTS_0` y los canales de animación se
leen **con identidad exacta** contra los datos del fichero. Sabotaje: ignorar la
transformación de nodo padre desplaza los huesos hijos de forma medible.

El fichero de prueba se **construye aquí**, y eso es lo que hace posible la
palabra «exacta»: se sabe qué entró porque lo escribió este módulo. Un `.glb`
descargado permitiría comprobar que el importador es autoconsistente, no que
acierta.

## El esqueleto es asimétrico y de cuatro niveles, a propósito

C14 lo exige para el skinning y aquí ya hace falta: con una cadena simétrica, el
sabotaje «huesos en el orden equivocado» produce **exactamente la misma pose**.
El proyecto encontró cuatro veces en la Fase 10 un banco que elegía el caso
donde su propio defecto era indetectable, y la regla que salió de ahí es elegir
el caso que hace que el defecto se note.

```
raiz ──┬── brazo ── antebrazo ── mano      (cadena larga, con traslación y giro)
       └── cola                            (rama corta: rompe la simetría)
```
"""

import json
import math
import struct

import numpy as np
import pytest

from engine.assets.formats import AssetError
from engine.assets.skeleton import (
    INFLUENCES,
    SkeletonAsset,
    global_poses,
    import_skeleton,
    normalize_weights,
    read_skeleton,
    sample_clip,
    skin_matrices,
    write_skeleton,
)
from engine.render import transform as T

# ── el fichero de prueba, y su verdad ─────────────────────────────────────

#: Traslación local de cada nodo. La cadena crece en +X y la cola en −Z, así que
#: ninguna rotación sobre Y deja las dos ramas donde estaban.
LOCALES = {
    "raiz": (0.0, 0.0, 0.0),
    "brazo": (1.0, 0.0, 0.0),
    "antebrazo": (2.0, 0.0, 0.0),
    "mano": (1.5, 0.0, 0.0),
    "cola": (0.0, 0.0, -0.75),
}
#: Orden en el .glb: **deliberadamente NO topológico**. `mano` aparece antes que
#: su abuelo `brazo`. Un importador que no reordene compone con basura.
ORDEN_EN_EL_FICHERO = ["mano", "cola", "raiz", "antebrazo", "brazo"]
HIJOS = {
    "raiz": ["brazo", "cola"],
    "brazo": ["antebrazo"],
    "antebrazo": ["mano"],
    "mano": [],
    "cola": [],
}
#: Los joints, en el orden del skin (que NO es el de los nodos: es el orden al
#: que apuntan los JOINTS_0 de la malla).
JOINTS = ["raiz", "brazo", "antebrazo", "mano", "cola"]


def _padre_de(nombre: str) -> str | None:
    for p, hs in HIJOS.items():
        if nombre in hs:
            return p
    return None


def _global_esperada(nombre: str) -> np.ndarray:
    """Posición global de un nodo en reposo, sumando la cadena a mano.

    Con rotaciones a identidad, componer es sumar. Es el oráculo del criterio y
    **no usa `global_poses`**: un oráculo que llame a lo que verifica no
    verifica nada.
    """
    p = np.zeros(3, dtype=np.float64)
    actual: str | None = nombre
    while actual is not None:
        p += np.asarray(LOCALES[actual], dtype=np.float64)
        actual = _padre_de(actual)
    return p


def _accessor(blob: bytearray, views: list, accessors: list, datos: np.ndarray, tipo: str) -> int:
    tipos = {np.dtype(np.float32): 5126, np.dtype(np.uint16): 5123, np.dtype(np.uint8): 5121}
    while len(blob) % 4:
        blob.append(0)
    views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": datos.nbytes})
    blob += datos.tobytes()
    accessors.append(
        {
            "bufferView": len(views) - 1,
            "componentType": tipos[datos.dtype],
            "count": len(datos),
            "type": tipo,
        }
    )
    return len(accessors) - 1


def make_glb_skinned(*, con_animacion: bool = True, interp: str = "LINEAR") -> tuple[bytes, dict]:
    """Genera un `.glb` con skin y animación. Devuelve (bytes, verdad).

    La `verdad` es el diccionario con lo que se metió, para que los asertos
    comparen contra el dato del fichero y no contra otra lectura del fichero.
    """
    blob = bytearray()
    views: list = []
    accessors: list = []

    indices = {n: i for i, n in enumerate(ORDEN_EN_EL_FICHERO)}
    nodes = []
    for nombre in ORDEN_EN_EL_FICHERO:
        node: dict = {"name": nombre, "translation": list(LOCALES[nombre])}
        hijos = HIJOS[nombre]
        if hijos:
            node["children"] = [indices[h] for h in hijos]
        nodes.append(node)

    # inverseBindMatrices: la inversa de la global de reposo. Se escriben en
    # COLUMNA-mayor, que es lo que manda glTF.
    ibm = np.zeros((len(JOINTS), 16), dtype=np.float32)
    for k, nombre in enumerate(JOINTS):
        m = np.eye(4, dtype=np.float64)
        m[3, :3] = _global_esperada(nombre)
        inv = np.linalg.inv(m)
        ibm[k] = inv.T.reshape(16)  # .T → columna-mayor
    ibm_acc = _accessor(blob, views, accessors, ibm.astype(np.float32), "MAT4")

    # Una malla mínima con pesos: cuatro vértices, cada uno pegado a un joint
    # distinto y con un peso SIN NORMALIZAR a propósito (0,7 + 0,2 = 0,9).
    v = 4
    pos = np.array([[0, 0, 0], [1, 0, 0], [3, 0, 0], [4.5, 0, 0]], dtype=np.float32)
    nrm = np.tile(np.array([[0, 0, 1]], dtype=np.float32), (v, 1))
    joints_v = np.array([[0, 0, 0, 0], [0, 1, 0, 0], [1, 2, 0, 0], [2, 3, 0, 0]], dtype=np.uint16)
    weights_v = np.array(
        [[1.0, 0, 0, 0], [0.7, 0.2, 0, 0], [0.5, 0.5, 0, 0], [0.3, 0.6, 0, 0]], dtype=np.float32
    )
    idx = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint16)
    pos_acc = _accessor(blob, views, accessors, pos, "VEC3")
    nrm_acc = _accessor(blob, views, accessors, nrm, "VEC3")
    j_acc = _accessor(blob, views, accessors, joints_v, "VEC4")
    w_acc = _accessor(blob, views, accessors, weights_v, "VEC4")
    i_acc = _accessor(blob, views, accessors, idx, "SCALAR")

    gltf: dict = {
        "asset": {"version": "2.0"},
        "nodes": nodes,
        "skins": [{"joints": [indices[n] for n in JOINTS], "inverseBindMatrices": ibm_acc}],
        "meshes": [
            {
                "primitives": [
                    {
                        "attributes": {
                            "POSITION": pos_acc,
                            "NORMAL": nrm_acc,
                            "JOINTS_0": j_acc,
                            "WEIGHTS_0": w_acc,
                        },
                        "indices": i_acc,
                    }
                ]
            }
        ],
        "bufferViews": views,
        "accessors": accessors,
    }

    verdad: dict = {
        "inverse_bind_columna_mayor": ibm.copy(),
        "joints_v": joints_v.copy(),
        "weights_v": weights_v.copy(),
    }

    if con_animacion:
        times = np.array([0.0, 0.5, 1.0], dtype=np.float32)
        # El brazo gira 0 → 90° → 180° sobre +Y. Con esos valores, el slerp en
        # t=0,25 tiene que dar 45° exactos, que es un número comprobable.
        rot = np.stack(
            [T.from_axis_angle([0.0, 1.0, 0.0], a)[0] for a in (0.0, math.pi / 2, math.pi)]
        ).astype(np.float32)
        t_acc = _accessor(blob, views, accessors, times.reshape(-1, 1), "SCALAR")
        r_acc = _accessor(blob, views, accessors, rot, "VEC4")
        gltf["animations"] = [
            {
                "name": "saludo",
                "samplers": [{"input": t_acc, "output": r_acc, "interpolation": interp}],
                "channels": [
                    {"sampler": 0, "target": {"node": indices["brazo"], "path": "rotation"}}
                ],
            }
        ]
        verdad["times"] = times
        verdad["rotaciones"] = rot

    gltf["buffers"] = [{"byteLength": len(blob)}]
    js = json.dumps(gltf).encode("utf-8")
    js += b" " * ((4 - len(js) % 4) % 4)
    bin_pad = bytes(blob) + b"\x00" * ((4 - len(blob) % 4) % 4)
    total = 12 + 8 + len(js) + 8 + len(bin_pad)
    out = struct.pack("<4sII", b"glTF", 2, total)
    out += struct.pack("<I4s", len(js), b"JSON") + js
    out += struct.pack("<I4s", len(bin_pad), b"BIN\x00") + bin_pad
    return out, verdad


# ── C13 ───────────────────────────────────────────────────────────────────


class TestJerarquia:
    def test_los_nodos_salen_en_orden_topologico(self) -> None:
        """`padres[i] < i` para todo `i`. El invariante que permite un bucle.

        El `.glb` de prueba trae los nodos **desordenados** a propósito: `mano`
        aparece antes que su abuelo `brazo`. Sin reordenar, componer poses de
        una pasada usa la matriz del frame anterior para el padre, y el hueso se
        arrastra un frame por detrás — que se diagnostica como «la animación va
        a destiempo», nunca como «el orden está mal».
        """
        skel, _, _ = import_skeleton(make_glb_skinned()[0])
        for i, p in enumerate(skel.parents):
            assert p < i, f"nodo {i} ({skel.names[i]}) tiene padre {p}"

    def test_la_jerarquia_es_la_del_fichero(self) -> None:
        skel, _, _ = import_skeleton(make_glb_skinned()[0])
        por_nombre = {n: i for i, n in enumerate(skel.names)}
        for nombre, esperado in (
            ("raiz", None),
            ("brazo", "raiz"),
            ("antebrazo", "brazo"),
            ("mano", "antebrazo"),
            ("cola", "raiz"),
        ):
            p = int(skel.parents[por_nombre[nombre]])
            real = None if p < 0 else skel.names[p]
            assert real == esperado, f"{nombre}: padre {real}, se esperaba {esperado}"

    def test_las_poses_globales_componen_con_el_padre(self) -> None:
        """El criterio. Comparado contra la suma de la cadena hecha a mano."""
        skel, _, _ = import_skeleton(make_glb_skinned()[0])
        g = global_poses(skel)
        por_nombre = {n: i for i, n in enumerate(skel.names)}
        for nombre in LOCALES:
            medido = g[por_nombre[nombre], 3, :3]
            assert medido == pytest.approx(_global_esperada(nombre), abs=1e-5), nombre

    def test_sabotaje_ignorar_al_padre_desplaza_los_hijos(self) -> None:
        """Sin componer, cada hueso se queda en su traslación local.

        La separación no es sutil: `mano` está a 4,5 de la raíz y su local es
        1,5, así que el sabotaje la deja **3 unidades** fuera de sitio. Con un
        esqueleto de un solo nivel la diferencia sería cero, que es la razón de
        que este banco tenga cuatro.
        """
        skel, _, _ = import_skeleton(make_glb_skinned()[0])
        bien = global_poses(skel)
        por_nombre = {n: i for i, n in enumerate(skel.names)}
        i = por_nombre["mano"]
        # El sabotaje: la global es la local, sin mirar al padre.
        saboteada = skel.rest_t[i]
        error = float(np.linalg.norm(bien[i, 3, :3] - saboteada))
        assert error == pytest.approx(3.0, abs=1e-5), f"separación {error}"

    def test_un_ciclo_en_la_jerarquia_se_rechaza(self) -> None:
        """Colgarse sería el otro final posible, y es el peor.

        **Cambiado por H1.** Antes este test construía el asset con el ciclo
        dentro y comprobaba solo el importador, porque «`global_poses` no puede
        detectarlo — confía en el invariante». Desde que los niveles se derivan
        en `__post_init__`, el orden topológico se comprueba **al construir**: un
        `SkeletonAsset` con un ciclo ya no existe, y el invariante en el que
        `global_poses` confía deja de ser una convención.
        """
        with pytest.raises(AssetError, match="orden topológico"):
            SkeletonAsset(
                names=("a", "b"),
                parents=np.array([1, 0], dtype=np.int32),
                rest_t=np.zeros((2, 3), dtype=np.float32),
                rest_r=np.tile(T.IDENTITY, (2, 1)),
                rest_s=np.ones((2, 3), dtype=np.float32),
                joints=np.array([0], dtype=np.int32),
                inverse_bind=np.tile(np.eye(4, dtype=np.float32), (1, 1, 1)),
            )
        # Y el importador sigue teniendo la suya, que es la que da el mensaje
        # bueno cuando el ciclo viene de un fichero.
        from engine.assets.skeleton import _topological_order

        with pytest.raises(AssetError, match="ciclo"):
            _topological_order([1, 0])

    def test_dos_padres_para_un_nodo_se_rechazan(self) -> None:
        glb, _ = make_glb_skinned()
        roto = glb.replace(b'"children": [4, 1]', b'"children": [4, 4]')
        if roto == glb:  # el json compacto no lleva espacios
            roto = glb.replace(b'"children":[4,1]', b'"children":[4,4]')
        assert roto != glb, "el sabotaje no llegó a aplicarse"
        with pytest.raises(AssetError, match="dos padres"):
            import_skeleton(roto)


class TestDatosDelFichero:
    def test_las_matrices_de_bind_son_las_del_fichero_traspuestas(self) -> None:
        """glTF las escribe en COLUMNA-mayor; el motor trabaja en fila-mayor.

        Sin trasponer, los huesos salen colocados **y girados**, que es un fallo
        que se ve como «el modelo está roto» y no como «falta una traspuesta».
        """
        glb, verdad = make_glb_skinned()
        skel, _, _ = import_skeleton(glb)
        esperado = verdad["inverse_bind_columna_mayor"].reshape(-1, 4, 4).transpose(0, 2, 1)
        # El orden de `skel.joints` es el del skin, igual que el de las IBM.
        assert skel.inverse_bind == pytest.approx(esperado, abs=1e-6)

    def test_bind_por_global_da_la_identidad_en_reposo(self) -> None:
        """La comprobación que ata las dos mitades: en reposo, no deforma.

        Es más fuerte que comparar las matrices una a una, porque cazaría
        también un error de orden en el producto `inverse_bind @ global` — que
        es el error clásico y da una matriz que también existe.
        """
        skel, _, _ = import_skeleton(make_glb_skinned()[0])
        skin = skin_matrices(skel, global_poses(skel))
        assert skin == pytest.approx(np.tile(np.eye(4), (skel.n_joints, 1, 1)), abs=1e-5)

    def test_los_pesos_llegan_sin_normalizar(self) -> None:
        """El importador **no** normaliza, y eso es el contrato.

        C14 sabotea con «pesos sin normalizar». Un importador que normalizara
        por su cuenta haría ese sabotaje irreproducible: el defecto quedaría
        tapado por el importador en vez de detectado por el criterio.
        """
        glb, verdad = make_glb_skinned()
        _, _, skin = import_skeleton(glb)
        assert skin is not None
        assert skin.weights == pytest.approx(verdad["weights_v"])
        assert skin.joints.tolist() == verdad["joints_v"].tolist()
        sumas = skin.weights.sum(axis=1)
        assert not np.allclose(sumas, 1.0), "el fichero traía 0,9 y llegó normalizado"
        assert normalize_weights(skin.weights).sum(axis=1) == pytest.approx(1.0)

    def test_un_fichero_sin_skin_se_rechaza(self) -> None:
        from tests.test_assets import make_glb

        with pytest.raises(AssetError, match="skin"):
            import_skeleton(make_glb(1))


class TestClips:
    def test_los_canales_son_los_del_fichero(self) -> None:
        glb, verdad = make_glb_skinned()
        skel, clips, _ = import_skeleton(glb)
        assert len(clips) == 1 and clips[0].name == "saludo"
        canal = clips[0].channels[0]
        assert canal.path == "rotation"
        assert skel.names[canal.node] == "brazo"
        assert canal.times == pytest.approx(verdad["times"])
        assert canal.values == pytest.approx(verdad["rotaciones"])
        assert clips[0].duration == pytest.approx(1.0)

    def test_el_slerp_da_el_angulo_intermedio_exacto(self) -> None:
        """t = 0,25 entre 0° y 90° tiene que dar 45°, no «algo entre medias».

        Un lerp de cuaterniones da 45,00° de ángulo *aparente* pero con módulo
        distinto de 1, y sobre todo acelera y frena a mitad de camino. Se fija
        el número para que sustituir slerp por lerp falle.
        """
        skel, clips, _ = import_skeleton(make_glb_skinned()[0])
        por_nombre = {n: i for i, n in enumerate(skel.names)}
        _, r, _ = sample_clip(clips[0], skel, 0.25)
        q = r[por_nombre["brazo"]]
        assert float(np.linalg.norm(q)) == pytest.approx(1.0, abs=1e-6)
        angulo = 2.0 * math.degrees(math.acos(min(1.0, abs(float(q[3])))))
        assert angulo == pytest.approx(45.0, abs=0.01)

    def test_step_no_interpola(self) -> None:
        skel, clips, _ = import_skeleton(make_glb_skinned(interp="STEP")[0])
        por_nombre = {n: i for i, n in enumerate(skel.names)}
        _, r, _ = sample_clip(clips[0], skel, 0.25)
        assert r[por_nombre["brazo"]] == pytest.approx(T.IDENTITY, abs=1e-6)

    def test_muestrear_parte_del_reposo_y_no_de_ceros(self) -> None:
        """Un clip que solo rota un brazo no puede mover el resto del cuerpo.

        Partir de ceros teletransporta al origen todo lo que el clip no anima, y
        el síntoma —el personaje se dobla sobre sí mismo— no señala al muestreo.
        """
        skel, clips, _ = import_skeleton(make_glb_skinned()[0])
        t, _, s = sample_clip(clips[0], skel, 0.5)
        assert t == pytest.approx(skel.rest_t)
        assert s == pytest.approx(skel.rest_s)

    def test_la_animacion_mueve_de_verdad_al_hueso_hijo(self) -> None:
        """El brazo gira 180° y la mano tiene que acabar al otro lado.

        Es el test que ata clip + jerarquía: en reposo la mano está en x = +4,5
        y tras girar el brazo 180° sobre Y, la parte de la cadena que cuelga del
        brazo se refleja. Sin composición de padre, la mano no se enteraría.
        """
        skel, clips, _ = import_skeleton(make_glb_skinned()[0])
        por_nombre = {n: i for i, n in enumerate(skel.names)}
        t, r, s = sample_clip(clips[0], skel, 1.0)
        g = global_poses(skel, t, r, s)
        mano = g[por_nombre["mano"], 3, :3]
        # raiz(0) + brazo(1) girado 180° arrastra antebrazo(2) y mano(1,5):
        # 1 − 2 − 1,5 = −2,5 en x.
        assert mano[0] == pytest.approx(-2.5, abs=1e-4), f"mano en {mano}"
        # Y la cola, que cuelga de la raíz, NO se mueve. Es la mitad asimétrica
        # del banco: sin ella, «todo gira» y «lo que cuelga del brazo gira» son
        # indistinguibles.
        cola = g[por_nombre["cola"], 3, :3]
        assert cola == pytest.approx(_global_esperada("cola"), abs=1e-5)

    def test_la_interpolacion_cubica_se_rechaza(self) -> None:
        with pytest.raises(AssetError, match="CUBICSPLINE"):
            import_skeleton(make_glb_skinned(interp="CUBICSPLINE")[0])


class TestCocinado:
    def test_el_ciclo_de_escritura_y_lectura_es_exacto(self, tmp_path) -> None:
        skel, _, _ = import_skeleton(make_glb_skinned()[0])
        path = tmp_path / "x.mskel"
        write_skeleton(path, skel)
        vuelta = read_skeleton(path)
        assert vuelta.names == skel.names
        assert vuelta.parents.tolist() == skel.parents.tolist()
        assert vuelta.joints.tolist() == skel.joints.tolist()
        for a, b in (
            (vuelta.rest_t, skel.rest_t),
            (vuelta.rest_r, skel.rest_r),
            (vuelta.rest_s, skel.rest_s),
            (vuelta.inverse_bind, skel.inverse_bind),
        ):
            assert np.array_equal(a, b), "el cocinado no es bit a bit"

    def test_una_version_vieja_se_rechaza_con_instruccion(self, tmp_path) -> None:
        skel, _, _ = import_skeleton(make_glb_skinned()[0])
        path = tmp_path / "x.mskel"
        write_skeleton(path, skel)
        crudo = bytearray(path.read_bytes())
        crudo[8:12] = (99).to_bytes(4, "little")
        path.write_bytes(bytes(crudo))
        with pytest.raises(AssetError, match="re-cocinar"):
            read_skeleton(path)

    def test_el_orden_topologico_es_estable(self) -> None:
        """Dos importaciones del mismo fichero dan el mismo orden.

        Si no lo fuera, el `.mskel` dejaría de ser función de su fuente y la
        caché por contenido —que es por hash del fuente— devolvería un cocinado
        que no corresponde con lo que el runtime espera.
        """
        glb, _ = make_glb_skinned()
        a, _, _ = import_skeleton(glb)
        b, _, _ = import_skeleton(glb)
        assert a.names == b.names
        assert a.parents.tolist() == b.parents.tolist()


class TestUnFuenteDosCocinados:
    """La relación 1:N fuente→cocinado, que C13 exige explícitamente.

    Hasta el subsistema 23a el servidor no podía expresarla: handles,
    secuencias y trabajos de IO estaban indexados por `asset_id`, así que pedir
    el mismo `.glb` como `mesh` y como `skeleton` devolvía **el mismo handle** y
    el segundo pisaba al primero — sin error, y con el tipo equivocado dentro.
    """

    def _servidor(self, tmp_path):
        from engine.assets import AssetServer

        (tmp_path / "figura.glb").write_bytes(make_glb_skinned()[0])
        server = AssetServer(tmp_path)
        server.start()
        return server

    def _esperar(self, server, *handles, intentos: int = 400):
        import time as _t

        from engine.assets.handle import AssetState

        terminado = (AssetState.READY, AssetState.FAILED, AssetState.CANCELLED)
        for _ in range(intentos):
            server.poll(budget_ms=100.0)
            if all(h.state in terminado for h in handles):
                return
            _t.sleep(0.005)

    def test_el_mismo_glb_da_malla_y_esqueleto_a_la_vez(self, tmp_path) -> None:
        from engine.assets.formats import MeshAsset

        server = self._servidor(tmp_path)
        try:
            malla = server.load("figura.glb")
            esqueleto = server.load("figura.glb", kind="skeleton")
            assert malla is not esqueleto, "un solo handle para dos cocinados"
            self._esperar(server, malla, esqueleto)
            assert malla.ready and esqueleto.ready, (malla.state, esqueleto.state)
            assert isinstance(malla.get(), MeshAsset)
            assert isinstance(esqueleto.get(), SkeletonAsset)
            assert esqueleto.get().n_joints == len(JOINTS)
        finally:
            server.stop()

    def test_los_dos_cocinados_son_ficheros_distintos(self, tmp_path) -> None:
        """Mismo hash de fuente, sufijo distinto: no pueden compartir nombre.

        Si lo compartieran, el segundo en cocinar leería el fichero del primero
        —existe, así que la caché por contenido lo daría por bueno— y devolvería
        una malla donde se pidió un esqueleto.
        """
        server = self._servidor(tmp_path)
        try:
            a = server.load("figura.glb")
            b = server.load("figura.glb", kind="skeleton")
            self._esperar(server, a, b)
            cocinados = sorted(p.suffix for p in (tmp_path / ".motor" / "cooked").iterdir())
            assert cocinados == [".mmesh", ".mskel"], cocinados
        finally:
            server.stop()

    def test_pedirlo_dos_veces_devuelve_el_mismo_handle(self, tmp_path) -> None:
        server = self._servidor(tmp_path)
        try:
            assert server.load("figura.glb", kind="skeleton") is server.load(
                "figura.glb", kind="skeleton"
            )
        finally:
            server.stop()

    def test_un_tipo_desconocido_se_rechaza(self, tmp_path) -> None:
        from engine.assets.errors import AssetError as _AE

        server = self._servidor(tmp_path)
        try:
            with pytest.raises(_AE, match="desconocido"):
                server.load("figura.glb", kind="animacion")
        finally:
            server.stop()


class TestH1:
    """**H1.** `levels=()` no componía con el padre y no lo decía.

    `global_poses` hacía `skel.levels or ((0, n),)`: con el default de la
    dataclass eso compone TODO como un solo nivel, que es exactamente no
    componer, y devuelve las matrices **locales** en silencio.

    Estaba muerto —los dos constructores del motor pasan `levels`— pero
    `SkeletonAsset` está en `__all__` y el campo tiene default. Medido sobre una
    cadena de tres huesos con la raíz girada 90° en Z: con niveles
    `[[0,0,0], [-0,10,0], [-5,10,0]]`; con `levels=()`,
    `[[0,0,0], [10,0,0], [0,5,0]]` — desviación **7,071069240570068** y error
    máximo de matriz **10,0**.

    El arreglo no es que el fallback componga: es que **no haya fallback**. Los
    niveles se derivan de `parents` en `__post_init__`.
    """

    def _cadena(self, *, levels=None):
        """Raíz girada 90° en Z, y dos hijos desplazados en +X."""
        kw = {} if levels is None else {"levels": levels}
        return SkeletonAsset(
            names=("raiz", "medio", "punta"),
            parents=np.array([-1, 0, 1], dtype=np.int32),
            rest_t=np.array([[0, 0, 0], [10, 0, 0], [5, 0, 0]], dtype=np.float32),
            rest_r=np.stack(
                [
                    T.from_axis_angle([0.0, 0.0, 1.0], math.pi / 2)[0],
                    T.IDENTITY,
                    T.IDENTITY,
                ]
            ).astype(np.float32),
            rest_s=np.ones((3, 3), dtype=np.float32),
            joints=np.arange(3, dtype=np.int32),
            inverse_bind=np.tile(np.eye(4, dtype=np.float32), (3, 1, 1)),
            **kw,
        )

    def test_un_esqueleto_construido_a_mano_compone_con_el_padre(self) -> None:
        """Sin pasar `levels`, que es lo que hace quien usa la API pública."""
        g = global_poses(self._cadena())
        pos = g[:, 3, :3]
        # La raíz gira +90° en Z. El hijo a (10,0,0) local acaba en (0,10,0), y
        # el nieto a (5,0,0) local en (0,15,0): hereda **la misma** rotación
        # acumulada, porque el medio no aporta ninguna propia. Sin componer, los
        # tres se quedarían en su local: (0,0,0), (10,0,0) y (5,0,0).
        assert pos[1] == pytest.approx([0.0, 10.0, 0.0], abs=1e-4)
        assert pos[2] == pytest.approx([0.0, 15.0, 0.0], abs=1e-4)

    def test_los_niveles_derivados_son_los_del_importador(self) -> None:
        """Derivar y recibir tienen que dar lo mismo, o hay dos verdades."""
        from engine.assets.skeleton import _levels_from_parents

        skel = self._cadena()
        assert skel.levels == _levels_from_parents(skel.parents)
        assert skel.levels == ((0, 1), (1, 2), (2, 3))

    def test_el_banco_separa_componer_de_no_componer(self) -> None:
        """El control: con el fallback viejo el resultado sería el LOCAL, y hay
        que comprobar que el caso elegido los distingue."""
        skel = self._cadena()
        locales = np.stack(
            [
                np.eye(4, dtype=np.float32),
                np.eye(4, dtype=np.float32),
                np.eye(4, dtype=np.float32),
            ]
        )
        locales[:, 3, :3] = skel.rest_t
        g = global_poses(skel)
        desvio = float(np.linalg.norm(g[:, 3, :3] - locales[:, 3, :3]))
        assert desvio > 5.0, f"componer y no componer solo se separan {desvio:.3f}"

    def test_un_esqueleto_de_cero_nodos_no_lanza(self) -> None:
        """Secundario de H1: `global_poses` de 0 nodos daba `IndexError`.

        Un esqueleto vacío es un dato posible —un glTF sin skin— y reventar con
        un error de indexación manda a mirar el sitio equivocado.
        """
        vacio = SkeletonAsset(
            names=(),
            parents=np.zeros(0, dtype=np.int32),
            rest_t=np.zeros((0, 3), dtype=np.float32),
            rest_r=np.zeros((0, 4), dtype=np.float32),
            rest_s=np.zeros((0, 3), dtype=np.float32),
            joints=np.zeros(0, dtype=np.int32),
            inverse_bind=np.zeros((0, 4, 4), dtype=np.float32),
        )
        assert vacio.levels == ()
        assert global_poses(vacio).shape == (0, 4, 4)

    def test_el_camino_de_lote_compone_igual(self) -> None:
        """`global_poses_many` tenía el mismo fallback y el mismo agujero."""
        from engine.assets.skeleton import global_poses_many

        skel = self._cadena()
        uno = global_poses(skel)
        m = global_poses_many(
            skel,
            np.tile(skel.rest_t, (2, 1, 1)),
            np.tile(skel.rest_r, (2, 1, 1)),
            np.tile(skel.rest_s, (2, 1, 1)),
        )
        assert m[0] == pytest.approx(uno, abs=1e-5)
        assert m[1] == pytest.approx(uno, abs=1e-5)


class TestH3:
    """**H3.** El cocinado tiraba los clips y los pesos.

    `import_skeleton` lee y **valida** los canales de animación y los
    `JOINTS_0`/`WEIGHTS_0`, y el cocinador los descartaba en la asignación:
    `esqueleto, _clips, _piel = import_skeleton(...)`. El `.mskel` salía de 616
    bytes y `read_skeleton` devolvía 8 nodos, **0 clips y 0 pesos**. Un personaje
    cargado por `AssetServer` se posaba en reposo y no se animaba ni se
    deformaba.

    Con el logger raíz en DEBUG durante un cocinado completo, **0 líneas**
    mencionaban clip, anim, peso o descarte: era silencioso al 100 %. Y el
    mensaje del commit U3 (`0ecf3e7`) decía que el importador «cocina a un
    `.mskel`» los canales de animación, que era **factualmente falso**.
    """

    def test_el_mskel_conserva_los_clips(self, tmp_path) -> None:
        skel, clips, skin = import_skeleton(make_glb_skinned()[0])
        assert clips, "el glb de banco no trae clips: el test no probaría nada"
        ruta = tmp_path / "p.mskel"
        write_skeleton(ruta, skel, clips, skin)
        leido = read_skeleton(ruta)
        assert len(leido.clips) == len(clips)
        assert leido.clips[0].name == clips[0].name
        assert leido.clips[0].duration == pytest.approx(clips[0].duration)

    def test_los_canales_vuelven_con_su_dato_exacto(self, tmp_path) -> None:
        """Identidad, no parecido: es lo que C13 pide del importador y lo que
        hay que exigirle también al cocinado."""
        skel, clips, skin = import_skeleton(make_glb_skinned()[0])
        ruta = tmp_path / "p.mskel"
        write_skeleton(ruta, skel, clips, skin)
        leido = read_skeleton(ruta)
        for antes, ahora in zip(clips[0].channels, leido.clips[0].channels, strict=True):
            assert ahora.node == antes.node
            assert ahora.path == antes.path
            assert ahora.interpolation == antes.interpolation
            assert np.array_equal(ahora.times, antes.times)
            assert np.array_equal(ahora.values, antes.values)

    def test_el_mskel_conserva_los_pesos(self, tmp_path) -> None:
        skel, clips, skin = import_skeleton(make_glb_skinned()[0])
        assert skin is not None
        ruta = tmp_path / "p.mskel"
        write_skeleton(ruta, skel, clips, skin)
        leido = read_skeleton(ruta)
        assert leido.skin is not None, "el cocinado sigue tirando la piel"
        assert np.array_equal(leido.skin.joints, skin.joints)
        assert np.array_equal(leido.skin.weights, skin.weights)
        # SIN normalizar, igual que el importador: normalizar aquí haría
        # irreproducible el sabotaje 1 de C14.
        assert float(leido.skin.weights[1].sum()) == pytest.approx(0.9)

    def test_un_esqueleto_sin_animacion_ni_piel_sigue_cabiendo(self, tmp_path) -> None:
        """Cero clips y cero pesos es un caso legítimo, no un fichero corto."""
        skel, _c, _p = import_skeleton(make_glb_skinned(con_animacion=False)[0])
        ruta = tmp_path / "q.mskel"
        write_skeleton(ruta, skel, (), None)
        leido = read_skeleton(ruta)
        assert leido.clips == ()
        assert leido.skin is None
        assert leido.n_nodes == skel.n_nodes

    def test_escribir_lo_leido_es_la_identidad(self, tmp_path) -> None:
        """Sin esto, `write_skeleton(p, read_skeleton(p))` vaciaría el fichero:
        los defaults de los parámetros nuevos tienen que salir del asset."""
        skel, clips, skin = import_skeleton(make_glb_skinned()[0])
        a, b = tmp_path / "a.mskel", tmp_path / "b.mskel"
        write_skeleton(a, skel, clips, skin)
        write_skeleton(b, read_skeleton(a))
        assert a.read_bytes() == b.read_bytes()

    def test_el_esqueleto_que_publica_el_servidor_se_puede_animar(self, tmp_path) -> None:
        """El camino que estaba cerrado, y el único que el defecto rompía.

        Los tests de arriba miden el FORMATO; este mide el cocinador, que era
        quien tiraba el dato en la asignación. Sin él, la mutación
        `esqueleto, _clips, _piel = ...` pasa el banco entero.
        """
        from engine.assets import AssetServer

        (tmp_path / "figura.glb").write_bytes(make_glb_skinned()[0])
        server = AssetServer(tmp_path)
        server.start()
        try:
            h = server.load("figura.glb", kind="skeleton")
            TestUnFuenteDosCocinados()._esperar(server, h)
            assert h.ready, h.state
            asset = h.get()
        finally:
            server.stop()
        assert asset.clips, "el servidor publica un esqueleto SIN clips: no se puede animar"
        assert asset.skin is not None, "sin pesos: no se puede deformar"
        assert asset.skin.joints.shape[1] == INFLUENCES
        # Y se puede posar de verdad, que es para lo que sirve: muestrear el
        # clip a la mitad tiene que dar una pose distinta de la de reposo.
        _tt, rr, _ss = sample_clip(asset.clips[0], asset, asset.clips[0].duration * 0.5)
        assert not np.allclose(rr, asset.rest_r), "el clip no mueve nada"

    def test_los_bytes_publicados_cuentan_el_dato_nuevo(self, tmp_path) -> None:
        """`bytes_loaded` del servidor sale de aquí; un asset que no cuenta lo
        que trae hace que el presupuesto de memoria mienta."""
        skel, clips, skin = import_skeleton(make_glb_skinned()[0])
        ruta = tmp_path / "p.mskel"
        write_skeleton(ruta, skel, clips, skin)
        completo = read_skeleton(ruta)
        write_skeleton(ruta, skel, (), None)
        pelado = read_skeleton(ruta)
        assert completo.nbytes > pelado.nbytes


class TestH2:
    """**H2.** La relación 1:N no llegaba a `assets.json`.

    `AssetRecord` tenía UN `kind` y UN `cooked` por fuente. Con un `.glb` que
    produce malla **y** esqueleto, el segundo pisaba al primero en el registro;
    al arrancar de nuevo, la poda veía huérfano el cocinado del otro tipo y lo
    borraba, así que se re-importaba en **cada sesión**.

    Medido con 6 sesiones secuenciales sobre un `.glb` que no cambia: escrituras
    `['mesh','skel']` y luego `['mesh']` **cinco veces** — re-cocinado en 5 de 5
    arranques posteriores. Control de un solo tipo: sesiones 2-4, **0
    escrituras**. Coste 1,415 ms por arranque en el glb de banco.

    No hay corrupción: el asset publicado es correcto siempre. Es desperdicio
    silencioso. El test que lo rozaba sin cogerlo
    —`test_los_dos_cocinados_son_ficheros_distintos`— mira el directorio DENTRO
    de la misma sesión, y ahí los dos ficheros están.
    """

    def _sesion(self, tmp_path):
        """Un `AssetServer` NUEVO sobre la misma raíz: eso es una sesión.

        Reusar el servidor era el punto ciego del banco: la poda corre en
        `start()`, así que dentro de una sesión el defecto no existe.

        Devuelve `{sufijo: mtime_ns}`. **Mirar qué ficheros quedan no vale** y
        eso costó una versión de este test: el cocinado borrado se rehace en la
        misma sesión que lo borró, así que al final del arranque los dos están
        ahí y el defecto pasa desapercibido — exactamente igual que en el banco
        original. Lo que hay que medir es si se **reescribieron**.
        """
        from engine.assets import AssetServer

        server = AssetServer(tmp_path)
        server.start()
        try:
            a = server.load("figura.glb")
            b = server.load("figura.glb", kind="skeleton")
            TestUnFuenteDosCocinados()._esperar(server, a, b)
            return {
                f.suffix: f.stat().st_mtime_ns
                for f in (tmp_path / ".motor" / "cooked").iterdir()
                if f.is_file()
            }
        finally:
            server.stop()

    def test_ningun_arranque_posterior_re_cocina(self, tmp_path) -> None:
        """Cinco sesiones sobre un `.glb` que no cambia: cero reescrituras."""
        (tmp_path / "figura.glb").write_bytes(make_glb_skinned()[0])
        primera = self._sesion(tmp_path)
        assert sorted(primera) == [".mmesh", ".mskel"], sorted(primera)
        for k in range(2, 6):
            actual = self._sesion(tmp_path)
            assert sorted(actual) == [".mmesh", ".mskel"], f"sesión {k}: {sorted(actual)}"
            rehechos = [s for s, m in actual.items() if m != primera[s]]
            assert not rehechos, f"sesión {k} re-cocinó {rehechos}: la poda los dio por huérfanos"

    def test_el_registro_recuerda_un_cocinado_por_tipo(self, tmp_path) -> None:
        """La estructura que faltaba, comprobada donde vive: en `assets.json`."""
        import json

        (tmp_path / "figura.glb").write_bytes(make_glb_skinned()[0])
        self._sesion(tmp_path)
        datos = json.loads((tmp_path / ".motor" / "assets.json").read_text(encoding="utf-8"))
        registros = datos["assets"] if isinstance(datos, dict) else datos
        fila = next(r for r in registros if r["source"].endswith("figura.glb"))
        por_tipo = fila["cooked_by_kind"]
        assert set(por_tipo) == {"mesh", "skeleton"}, por_tipo
        assert por_tipo["mesh"].endswith(".mmesh")
        assert por_tipo["skeleton"].endswith(".mskel")

    def test_una_base_de_datos_vieja_no_pierde_su_cocinado(self, tmp_path) -> None:
        """La migración: un `assets.json` sin el mapa se siembra con lo que sabe.

        Sin esto, el arreglo de H2 provocaría **él mismo** un re-cocinado en el
        primer arranque tras el cambio, que es el defecto que viene a cerrar.
        """
        from engine.assets.database import AssetRecord

        viejo = {
            "id": "abc",
            "source": "figura.glb",
            "kind": "skeleton",
            "cooked": ".motor/cooked/abc-v1-deadbeef.mskel",
            "hash": "deadbeef",
        }
        r = AssetRecord.from_json(viejo)
        assert r.cooked_by_kind == {"skeleton": viejo["cooked"]}
        # Y uno sin cocinado no inventa una entrada vacía.
        assert AssetRecord.from_json({**viejo, "cooked": ""}).cooked_by_kind == {}
