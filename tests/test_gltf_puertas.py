"""Las puertas del importador de glTF — las cinco que la revisión de la Fase 22
encontró abiertas.

Ninguna de las cinco es una hipótesis: las cinco tienen reproductor y las cinco
salían **sin queja** o con una traza que no dice nada. Van juntas porque son la
misma familia — **una guarda que existe y no corre**, que es peor que una guarda
ausente: la ausente se ve leyendo, la que no corre se lee como cobertura.

## Las cinco, con lo que hacían antes

1. `_check_extensions` sólo lo llamaba `import_glb`. Un `.glb` con
   `KHR_draco_mesh_compression` —lo que produce `gltf-pipeline` por defecto—
   entraba por `import_scene` y por `import_instances` **sin una queja** y salía
   con la geometría a 0,0, porque los accessors sin `bufferView` caen en la rama
   de «ceros por spec».

2. Los índices de nodo y de malla salían del fichero sin comprobar: tres
   `IndexError: list index out of range` distintos, que no dicen ni qué fichero
   ni qué índice.

3. `import_scene` devolvía la tupla **vacía** para un `.glb` sin `scenes`.
   `import_glb` tiene su respaldo desde siempre. Y no es un caso de laboratorio:
   `cubo.glb` y `piramide.glb` **no traen `scenes`**.

4. `EXTRAS_MAX_DEPTH` decía proteger de «un fichero de 3 KB en una recursión que
   revienta el intérprete» y corría **después** de `json.loads`. Medido: 117 KB
   con 20.000 niveles dan `RecursionError` dentro de `parse_glb`.

5. Dos de las cuatro guardas de `_check_extras` son **inalcanzables desde un
   `.glb`**: `json.loads` no puede producir una clave que no sea `str` ni un
   valor que no sea JSON. Eran cobertura decorativa hasta que se pusieron donde
   el dato entra de verdad, que es el **exportador**.
"""

import json
import struct

import numpy as np
import pytest

from engine.assets import (
    AssetError,
    MeshAsset,
    import_glb,
    import_instances,
    import_scene,
)
from engine.assets.gltf import (
    JSON_MAX_DEPTH,
    SceneEntry,
    export_scene_glb,
    parse_glb,
    scene_instances,
)

#: Un triángulo, para las entradas del exportador.
_TRIANGULO = MeshAsset(
    np.zeros((3, 8), dtype=np.float32),
    np.array([0, 1, 2], dtype=np.uint32),
    ((0, 3, -1),),
)


def _glb(gltf: dict, binario: bytes = b"") -> bytes:
    js = json.dumps(gltf).encode("utf-8")
    return _glb_crudo(js, binario)


def _glb_crudo(js: bytes, binario: bytes = b"") -> bytes:
    """El `.glb` desde el JSON **en bytes**, sin pasar por `json.dumps`.

    Hace falta crudo: `json.dumps` de una estructura de 20.000 niveles revienta
    en el escritor, así que un banco que construyera el caso con `dumps` no
    podría escribirlo y se creería que el caso no existe.
    """
    js = js + b" " * (-len(js) % 4)
    binario = binario + b"\x00" * (-len(binario) % 4)
    total = 12 + 8 + len(js) + (8 + len(binario) if binario else 0)
    fuera = struct.pack("<III", 0x46546C67, 2, total)
    fuera += struct.pack("<II", len(js), 0x4E4F534A) + js
    if binario:
        fuera += struct.pack("<II", len(binario), 0x004E4942) + binario
    return fuera


#: Una escena mínima válida: un nodo, una malla, una primitiva.
_BASE = {
    "asset": {"version": "2.0"},
    "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
    "accessors": [{"componentType": 5126, "count": 3, "type": "VEC3"}],
    "nodes": [{"mesh": 0}],
    "scene": 0,
    "scenes": [{"nodes": [0]}],
}


#: La misma escena, exigiendo Draco.
_DRACO = {**_BASE, "extensionsRequired": ["KHR_draco_mesh_compression"]}

#: La misma escena sin grafo, que es como vienen `cubo.glb` y `piramide.glb`.
_SIN_ESCENA = {k: v for k, v in _BASE.items() if k not in ("scene", "scenes")}


class TestExtensionesEnTodasLasPuertas:
    """**1.** Ver el encabezado."""

    def test_las_tres_puertas_rechazan_una_extension_requerida(self) -> None:
        datos = _glb(_DRACO)
        sanos = import_scene(_glb(_BASE))
        for nombre, llamar in (
            ("import_glb", lambda: import_glb(datos)),
            ("import_scene", lambda: import_scene(datos)),
            ("import_instances", lambda: import_instances(datos, sanos)),
        ):
            with pytest.raises(AssetError, match="extensiones") as caido:
                llamar()
            assert "KHR_draco_mesh_compression" in str(caido.value), (
                f"`{nombre}` rechaza pero no dice cuál: el mensaje es la mitad de "
                f"la guarda, porque quien reexporta necesita saber qué quitar"
            )

    def test_el_sabotaje_es_lo_que_salia_sin_la_guarda(self, capsys) -> None:
        """**Lo que pasaba, ejecutado**, y no la descripción de lo que pasaba.

        Se salta la comprobación —igual que se la saltaban las dos puertas— y se
        mira qué sale. Si saliera un error, la guarda sería redundante y este
        fichero estaría de más.
        """
        gltf, binario = parse_glb(_glb(_DRACO))
        from engine.assets.gltf import _merge_work

        malla = _merge_work(gltf, binario, [(0, None)])
        # **Las POSICIONES, no el vértice entero.** La primera versión miraba
        # `max|v|` sobre las ocho columnas y salía 1,0: el importador sintetiza
        # una normal (0, 1, 0) cuando el `.glb` no la trae, así que el vértice
        # nunca es todo ceros aunque la geometría sí lo sea.
        peor = float(np.abs(malla.vertices[:, :3]).max())
        with capsys.disabled():
            print(
                f"\npuertas/sabotaje - un .glb con Draco, sin comprobar extensiones:\n"
                f"  sale un MeshAsset de {malla.triangle_count} triangulo(s) y "
                f"{len(malla.vertices)} vertices, sin una linea de log\n"
                f"  con la geometria a cero: max|posicion| = {peor:.1f}"
            )
        assert malla.triangle_count > 0, (
            "sin la guarda no sale una malla: entonces la guarda no está "
            "impidiendo lo que dice y este criterio no arbitra"
        )
        assert peor == 0.0, (
            "la geometría sin Draco no sale a ceros: el modo de fallo que "
            "`_check_extensions` describe no es el que ocurre"
        )


class TestIndicesFueraDeRango:
    """**2.** `AssetError` con el índice dentro, y no `IndexError` pelado."""

    @pytest.mark.parametrize(
        ("nombre", "gltf", "trozo"),
        [
            ("raíz de la escena", {**_BASE, "scenes": [{"nodes": [7]}]}, "nodo 7"),
            ("`children`", {**_BASE, "nodes": [{"mesh": 0, "children": [5]}]}, "nodo 5"),
            ("`mesh` del nodo", {**_BASE, "nodes": [{"mesh": 9}]}, "malla 9"),
            ("`scene`", {**_BASE, "scene": 3}, "scene"),
        ],
    )
    def test_el_indice_malo_sale_como_AssetError_y_se_nombra(self, nombre, gltf, trozo) -> None:
        with pytest.raises(AssetError) as caido:
            import_scene(_glb(gltf))
        mensaje = str(caido.value)
        assert trozo in mensaje, (
            f"{nombre}: el mensaje «{mensaje}» no dice cuál es el índice malo. Un "
            f"`IndexError: list index out of range` tampoco lo decía, y sustituir "
            f"una traza muda por otra no arregla nada"
        )

    def test_import_instances_tambien_comprueba(self) -> None:
        """La otra puerta: aquí el índice lo trae el **llamante**, no el grafo."""
        import dataclasses

        datos = _glb(_BASE)
        (nodo,) = import_scene(datos)
        with pytest.raises(AssetError, match="malla 4"):
            import_instances(datos, [dataclasses.replace(nodo, mesh=4)])

    def test_el_control_es_que_el_caso_valido_pasa(self) -> None:
        """Sin esto, «rechaza todo» pasaría los cuatro brazos de arriba."""
        assert len(import_scene(_glb(_BASE))) == 1


class TestGlbSinEscena:
    """**3.** El caso por omisión del repositorio, no un caso de laboratorio."""

    def test_import_scene_no_pierde_las_mallas(self, capsys) -> None:
        datos = _glb(_SIN_ESCENA)
        nodos = import_scene(datos)
        with capsys.disabled():
            print(
                f"puertas/sin-escena - `scene_instances` da "
                f"{len(scene_instances(parse_glb(datos)[0]))} instancia(s) e "
                f"`import_scene` da {len(nodos)} nodo(s)"
            )
        assert len(nodos) == 1, (
            "un `.glb` sin `scenes` sale sin nodos: es lo que hacía antes, y es "
            "lo que dejaba sin geometría a quien migrara de `import_glb`"
        )
        assert nodos[0].mesh == 0
        assert nodos[0].node == -1, "un nodo del respaldo no viene de ningún nodo real"

    def test_el_respaldo_da_la_MISMA_geometria_que_import_glb(self) -> None:
        """**La referencia es `import_glb`**, que lleva su respaldo desde siempre.

        Comparar `import_scene` consigo misma no diría nada; compararla con la
        función que ya resolvía este caso dice si el respaldo es el mismo.
        """
        datos = _glb(_SIN_ESCENA)
        por_glb = import_glb(datos)
        por_escena = import_instances(datos, import_scene(datos))
        assert por_escena.triangle_count == por_glb.triangle_count
        np.testing.assert_array_equal(por_escena.vertices, por_glb.vertices)
        np.testing.assert_array_equal(por_escena.indices, por_glb.indices)

    def test_los_dos_glb_del_repositorio_son_de_este_caso(self) -> None:
        """**La precondición que hace real al criterio.**

        Si mañana los assets del repositorio traen `scenes`, este brazo se pone
        rojo y hay que decidir si el respaldo sigue haciendo falta — en vez de
        mantenerlo para un caso que ya no existe.
        """
        import pathlib

        for nombre in ("cubo.glb", "piramide.glb"):
            datos = (pathlib.Path("examples/_visor/assets") / nombre).read_bytes()
            gltf, _binario = parse_glb(datos)
            assert not gltf.get("scenes"), f"{nombre} ya trae `scenes`"
            assert len(import_scene(datos)) > 0, f"{nombre} sale sin nodos"


class TestChunkJsonHondo:
    """**4.** La cota que sí corre antes de `json.loads`."""

    @staticmethod
    def _hondo(niveles: int) -> bytes:
        cuerpo = b'{"x":' * niveles + b"1" + b"}" * niveles
        return b'{"asset":{"version":"2.0"},"nodes":[{"extras":' + cuerpo + b"}]}"

    def test_la_cota_salta_antes_de_parsear(self) -> None:
        datos = _glb_crudo(self._hondo(20_000))
        with pytest.raises(AssetError, match="anida"):
            parse_glb(datos)

    def test_el_sabotaje_es_parsearlo(self, capsys) -> None:
        """**Sin la cota revienta el intérprete**, y aquí se ejecuta.

        Es lo que `EXTRAS_MAX_DEPTH` decía impedir y no impedía: su guarda corre
        después de esta línea.
        """
        crudo = self._hondo(20_000)
        with capsys.disabled():
            print(
                f"puertas/sabotaje - chunk JSON de {len(crudo) / 1024:.0f} KB con "
                f"20.000 niveles, parseado sin cota:"
            )
        with pytest.raises(RecursionError):
            json.loads(crudo)
        with capsys.disabled():
            print("  RecursionError, no AssetError. Ninguna guarda de `extras` llega a mirar")

    def test_la_frontera_esta_donde_dice(self) -> None:
        """`JSON_MAX_DEPTH` niveles pasan; uno más, no. Sin esto la constante
        podría decir 32 y la guarda hacer 31, que es el defecto que `U8` ya
        encontró una vez en `EXTRAS_MAX_DEPTH`."""
        # **El documento pelado, sin envoltorio.** La primera versión metía los
        # corchetes dentro de un objeto glTF, así que `JSON_MAX_DEPTH` niveles
        # sumaban uno más y el brazo «cabe» salía rojo: el banco medía la cota
        # del envoltorio y no la de la guarda. `parse_glb` no exige que el chunk
        # sea un objeto, así que aquí se cuenta exactamente lo que se quiere.
        for niveles, cabe in ((JSON_MAX_DEPTH, True), (JSON_MAX_DEPTH + 1, False)):
            datos = _glb_crudo(b"[" * niveles + b"1" + b"]" * niveles)
            if cabe:
                parse_glb(datos)
            else:
                with pytest.raises(AssetError, match="anida"):
                    parse_glb(datos)

    def test_las_llaves_dentro_de_una_cadena_no_cuentan(self) -> None:
        """Un nombre de material con llaves no es anidamiento.

        Sin esto la cota sería un contador de caracteres y rechazaría ficheros
        legítimos — una guarda que muerde al usuario honesto se acaba quitando.
        """
        nombre = "{" * 100 + '\\"' + "[" * 100
        crudo = f'{{"asset":{{"version":"2.0"}},"materials":[{{"name":"{nombre}"}}]}}'
        gltf, _binario = parse_glb(_glb_crudo(crudo.encode("utf-8")))
        assert gltf["materials"][0]["name"].startswith("{")

    def test_los_tres_glb_del_repositorio_pasan(self) -> None:
        """**El control.** Una cota que rechace el asset del juego es un bug."""
        import pathlib

        for ruta in (
            "examples/_visor/assets/cubo.glb",
            "examples/_visor/assets/piramide.glb",
            "games/plataformas/assets/nivel.glb",
        ):
            parse_glb(pathlib.Path(ruta).read_bytes())


class TestExtrasAlEscribir:
    """**5.** Las dos guardas que un `.glb` no podía alcanzar."""

    @pytest.mark.parametrize(
        ("nombre", "extras", "trozo"),
        [
            ("clave de tupla", {(1, 2): "x"}, "clave no textual"),
            ("valor `set`", {"a": {1, 2}}, "tipo set"),
            ("no es un mapa", ["a"], "no un mapa"),
            ("demasiado hondo", None, "anida"),
        ],
    )
    def test_el_exportador_rechaza_lo_que_no_es_JSON(self, nombre, extras, trozo) -> None:
        if extras is None:
            extras = 1
            for i in range(12):
                extras = {f"n{i}": extras}
        with pytest.raises(AssetError, match=trozo):
            export_scene_glb([SceneEntry(mesh=_TRIANGULO, name="plataforma", extras=extras)])

    def test_el_mensaje_nombra_la_entrada(self) -> None:
        """Un exportador que rechace sin decir **cuál** de las entradas obliga a
        bisecar a mano una escena de cien nodos."""
        with pytest.raises(AssetError, match="plataforma"):
            export_scene_glb(
                [
                    SceneEntry(mesh=_TRIANGULO, name="suelo", extras={"ok": 1}),
                    SceneEntry(mesh=_TRIANGULO, name="plataforma", extras={"a": {1, 2}}),
                ]
            )

    def test_el_sabotaje_es_escribirlo_sin_validar(self, capsys) -> None:
        """Sin la guarda no sale un `.glb` malo: sale un `TypeError` del fondo de
        `json.dumps`, que no dice ni qué nodo ni qué clave."""
        with pytest.raises(TypeError) as caido:
            json.dumps({"nodes": [{"extras": {"a": {1, 2}}}]})
        with capsys.disabled():
            print(
                f"puertas/sabotaje - `extras` con un `set`, sin validar: "
                f"TypeError: {str(caido.value)[:50]}"
            )

    def test_el_control_es_que_la_marca_del_juego_pasa(self) -> None:
        """**La marca real del subsistema 79**, no un `extras` inventado.

        Si el control usara un caso más simple que el del producto, un mutante
        «rechaza los mapas anidados» pasaría el control y rompería el cocinado.
        """
        datos = export_scene_glb(
            [
                SceneEntry(
                    mesh=_TRIANGULO,
                    name="plataforma",
                    extras={"motor": {"source_id": 1, "tipo": "plataforma"}},
                )
            ]
        )
        (nodo,) = import_scene(datos)
        assert nodo.marked("motor")
        assert nodo.extras["motor"]["source_id"] == 1
