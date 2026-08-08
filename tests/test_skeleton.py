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
    SkeletonAsset,
    import_skeleton,
    matrices_de_piel,
    muestrear,
    normalizar_pesos,
    poses_globales,
    read_skeleton,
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
    **no usa `poses_globales`**: un oráculo que llame a lo que verifica no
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
        nodo: dict = {"name": nombre, "translation": list(LOCALES[nombre])}
        hijos = HIJOS[nombre]
        if hijos:
            nodo["children"] = [indices[h] for h in hijos]
        nodes.append(nodo)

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
        tiempos = np.array([0.0, 0.5, 1.0], dtype=np.float32)
        # El brazo gira 0 → 90° → 180° sobre +Y. Con esos valores, el slerp en
        # t=0,25 tiene que dar 45° exactos, que es un número comprobable.
        rot = np.stack(
            [T.de_eje_angulo([0.0, 1.0, 0.0], a)[0] for a in (0.0, math.pi / 2, math.pi)]
        ).astype(np.float32)
        t_acc = _accessor(blob, views, accessors, tiempos.reshape(-1, 1), "SCALAR")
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
        verdad["tiempos"] = tiempos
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
        for i, p in enumerate(skel.padres):
            assert p < i, f"nodo {i} ({skel.nombres[i]}) tiene padre {p}"

    def test_la_jerarquia_es_la_del_fichero(self) -> None:
        skel, _, _ = import_skeleton(make_glb_skinned()[0])
        por_nombre = {n: i for i, n in enumerate(skel.nombres)}
        for nombre, esperado in (
            ("raiz", None),
            ("brazo", "raiz"),
            ("antebrazo", "brazo"),
            ("mano", "antebrazo"),
            ("cola", "raiz"),
        ):
            p = int(skel.padres[por_nombre[nombre]])
            real = None if p < 0 else skel.nombres[p]
            assert real == esperado, f"{nombre}: padre {real}, se esperaba {esperado}"

    def test_las_poses_globales_componen_con_el_padre(self) -> None:
        """El criterio. Comparado contra la suma de la cadena hecha a mano."""
        skel, _, _ = import_skeleton(make_glb_skinned()[0])
        g = poses_globales(skel)
        por_nombre = {n: i for i, n in enumerate(skel.nombres)}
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
        bien = poses_globales(skel)
        por_nombre = {n: i for i, n in enumerate(skel.nombres)}
        i = por_nombre["mano"]
        # El sabotaje: la global es la local, sin mirar al padre.
        saboteada = skel.reposo_t[i]
        error = float(np.linalg.norm(bien[i, 3, :3] - saboteada))
        assert error == pytest.approx(3.0, abs=1e-5), f"separación {error}"

    def test_un_ciclo_en_la_jerarquia_se_rechaza(self) -> None:
        """Colgarse sería el otro final posible, y es el peor."""
        skel = SkeletonAsset(
            nombres=("a", "b"),
            padres=np.array([1, 0], dtype=np.int32),
            reposo_t=np.zeros((2, 3), dtype=np.float32),
            reposo_r=np.tile(T.IDENTIDAD, (2, 1)),
            reposo_s=np.ones((2, 3), dtype=np.float32),
            joints=np.array([0], dtype=np.int32),
            inverse_bind=np.tile(np.eye(4, dtype=np.float32), (1, 1, 1)),
        )
        # `poses_globales` no puede detectarlo —confía en el invariante— así que
        # la guarda vive en la importación. Aquí se comprueba el importador.
        from engine.assets.skeleton import _orden_topologico

        with pytest.raises(AssetError, match="ciclo"):
            _orden_topologico([1, 0])
        assert skel.n_nodos == 2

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
        piel = matrices_de_piel(skel, poses_globales(skel))
        assert piel == pytest.approx(np.tile(np.eye(4), (skel.n_joints, 1, 1)), abs=1e-5)

    def test_los_pesos_llegan_sin_normalizar(self) -> None:
        """El importador **no** normaliza, y eso es el contrato.

        C14 sabotea con «pesos sin normalizar». Un importador que normalizara
        por su cuenta haría ese sabotaje irreproducible: el defecto quedaría
        tapado por el importador en vez de detectado por el criterio.
        """
        glb, verdad = make_glb_skinned()
        _, _, piel = import_skeleton(glb)
        assert piel is not None
        assert piel.weights == pytest.approx(verdad["weights_v"])
        assert piel.joints.tolist() == verdad["joints_v"].tolist()
        sumas = piel.weights.sum(axis=1)
        assert not np.allclose(sumas, 1.0), "el fichero traía 0,9 y llegó normalizado"
        assert normalizar_pesos(piel.weights).sum(axis=1) == pytest.approx(1.0)

    def test_un_fichero_sin_skin_se_rechaza(self) -> None:
        from tests.test_assets import make_glb

        with pytest.raises(AssetError, match="skin"):
            import_skeleton(make_glb(1))


class TestClips:
    def test_los_canales_son_los_del_fichero(self) -> None:
        glb, verdad = make_glb_skinned()
        skel, clips, _ = import_skeleton(glb)
        assert len(clips) == 1 and clips[0].nombre == "saludo"
        canal = clips[0].canales[0]
        assert canal.ruta == "rotation"
        assert skel.nombres[canal.nodo] == "brazo"
        assert canal.tiempos == pytest.approx(verdad["tiempos"])
        assert canal.valores == pytest.approx(verdad["rotaciones"])
        assert clips[0].duracion == pytest.approx(1.0)

    def test_el_slerp_da_el_angulo_intermedio_exacto(self) -> None:
        """t = 0,25 entre 0° y 90° tiene que dar 45°, no «algo entre medias».

        Un lerp de cuaterniones da 45,00° de ángulo *aparente* pero con módulo
        distinto de 1, y sobre todo acelera y frena a mitad de camino. Se fija
        el número para que sustituir slerp por lerp falle.
        """
        skel, clips, _ = import_skeleton(make_glb_skinned()[0])
        por_nombre = {n: i for i, n in enumerate(skel.nombres)}
        _, r, _ = muestrear(clips[0], skel, 0.25)
        q = r[por_nombre["brazo"]]
        assert float(np.linalg.norm(q)) == pytest.approx(1.0, abs=1e-6)
        angulo = 2.0 * math.degrees(math.acos(min(1.0, abs(float(q[3])))))
        assert angulo == pytest.approx(45.0, abs=0.01)

    def test_step_no_interpola(self) -> None:
        skel, clips, _ = import_skeleton(make_glb_skinned(interp="STEP")[0])
        por_nombre = {n: i for i, n in enumerate(skel.nombres)}
        _, r, _ = muestrear(clips[0], skel, 0.25)
        assert r[por_nombre["brazo"]] == pytest.approx(T.IDENTIDAD, abs=1e-6)

    def test_muestrear_parte_del_reposo_y_no_de_ceros(self) -> None:
        """Un clip que solo rota un brazo no puede mover el resto del cuerpo.

        Partir de ceros teletransporta al origen todo lo que el clip no anima, y
        el síntoma —el personaje se dobla sobre sí mismo— no señala al muestreo.
        """
        skel, clips, _ = import_skeleton(make_glb_skinned()[0])
        t, _, s = muestrear(clips[0], skel, 0.5)
        assert t == pytest.approx(skel.reposo_t)
        assert s == pytest.approx(skel.reposo_s)

    def test_la_animacion_mueve_de_verdad_al_hueso_hijo(self) -> None:
        """El brazo gira 180° y la mano tiene que acabar al otro lado.

        Es el test que ata clip + jerarquía: en reposo la mano está en x = +4,5
        y tras girar el brazo 180° sobre Y, la parte de la cadena que cuelga del
        brazo se refleja. Sin composición de padre, la mano no se enteraría.
        """
        skel, clips, _ = import_skeleton(make_glb_skinned()[0])
        por_nombre = {n: i for i, n in enumerate(skel.nombres)}
        t, r, s = muestrear(clips[0], skel, 1.0)
        g = poses_globales(skel, t, r, s)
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
        ruta = tmp_path / "x.mskel"
        write_skeleton(ruta, skel)
        vuelta = read_skeleton(ruta)
        assert vuelta.nombres == skel.nombres
        assert vuelta.padres.tolist() == skel.padres.tolist()
        assert vuelta.joints.tolist() == skel.joints.tolist()
        for a, b in (
            (vuelta.reposo_t, skel.reposo_t),
            (vuelta.reposo_r, skel.reposo_r),
            (vuelta.reposo_s, skel.reposo_s),
            (vuelta.inverse_bind, skel.inverse_bind),
        ):
            assert np.array_equal(a, b), "el cocinado no es bit a bit"

    def test_una_version_vieja_se_rechaza_con_instruccion(self, tmp_path) -> None:
        skel, _, _ = import_skeleton(make_glb_skinned()[0])
        ruta = tmp_path / "x.mskel"
        write_skeleton(ruta, skel)
        crudo = bytearray(ruta.read_bytes())
        crudo[8:12] = (99).to_bytes(4, "little")
        ruta.write_bytes(bytes(crudo))
        with pytest.raises(AssetError, match="re-cocinar"):
            read_skeleton(ruta)

    def test_el_orden_topologico_es_estable(self) -> None:
        """Dos importaciones del mismo fichero dan el mismo orden.

        Si no lo fuera, el `.mskel` dejaría de ser función de su fuente y la
        caché por contenido —que es por hash del fuente— devolvería un cocinado
        que no corresponde con lo que el runtime espera.
        """
        glb, _ = make_glb_skinned()
        a, _, _ = import_skeleton(glb)
        b, _, _ = import_skeleton(glb)
        assert a.nombres == b.nombres
        assert a.padres.tolist() == b.padres.tolist()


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
