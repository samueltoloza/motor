"""`U8` de la Fase 22 — la semántica del nodo llega del fichero al consumidor.

Sin esto se puede autorar geometría fuera del repositorio pero no se puede
marcar **qué es**: dónde aparece el jugador, cuál es una moneda, cuál un warp.
Todo eso seguía teniendo que escribirse en Python, que es justo lo que la Fase 21
sacó del código para la geometría y no para el resto.

## El motor transporta la semántica; no la interpreta

Qué significa «moneda» es del juego. Un motor que lo sepa es un motor con un
juego dentro, y esa frontera decide el alcance de la fase entera.

## Por qué el asset tuvo que crecer

El panel midió que de las once escenas de `glb_escenas` **una sola** llevaba
`extras`, con **un** nodo, **un** tipo y **ningún hijo** marcado. Con eso dos de
los tres sabotajes no pueden separar:

- «devolver siempre el mismo tipo» acierta por casualidad, porque solo hay uno.
- «perder los `extras` de los hijos» no tiene ningún hijo marcado que perder.

Hoy `escena_con_grafo` marca **dos nodos con tipos distintos**, uno de ellos
**hijo** de otro, y deja cuatro sin marcar.

## El control de las guardas va en la frontera, y por qué

El panel midió que un caso válido **plano** deja **una de las cuatro guardas sin
cubrir** —caza 3 de 4—: cuatro mutantes «rechaza-todo-X» pasarían el control.
Anidado en la frontera aceptante las caza las cuatro. Por eso el control no es
«un caso válido» en singular: es **uno por guarda**.
"""

import json
import struct

import pytest

from engine.assets import SceneNode, import_scene, read_node_extras
from engine.assets.errors import AssetError
from engine.assets.gltf import EXTRAS_MAX_DEPTH
from glb_escenas import escena_con_grafo

#: El espacio de nombres del motor dentro de `extras`. Lo declara el motor; lo
#: que hay **dentro** es del juego.
MARCA = "motor"


def _extras_del_json(data: bytes) -> dict[int, dict]:
    """**La referencia, y no importa nada de `engine.assets`.**

    Desempaqueta el contenedor con `struct` y lee el JSON con `json.loads`. Si
    saliera del importador, el criterio compararía el importador consigo mismo.
    """
    _magic, _version, _total = struct.unpack_from("<III", data, 0)
    longitud, _kind = struct.unpack_from("<II", data, 12)
    crudo = data[20 : 20 + longitud].decode("utf-8")
    gltf = json.loads(crudo)
    return {i: n["extras"] for i, n in enumerate(gltf.get("nodes", [])) if "extras" in n}


def _anidado(niveles: int):
    """Un `extras` anidado `niveles` veces. **Construido y no escrito a mano**:
    contar llaves en un literal es como se cuela un caso que no prueba nada."""
    valor = 1
    for i in range(niveles):
        valor = {f"n{i}": valor}
    return valor


def _glb(nodes: list[dict]) -> bytes:
    """Un `.glb` mínimo con los nodos dados. Para los casos de guarda."""
    gltf = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": list(range(len(nodes)))}],
        "nodes": nodes,
    }
    js = json.dumps(gltf).encode("utf-8")
    js += b" " * (-len(js) % 4)
    binario = b"\x00" * 4
    cabecera = struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(binario))
    return (
        cabecera
        + struct.pack("<II", len(js), 0x4E4F534A)
        + js
        + struct.pack("<II", len(binario), 0x004E4942)
        + binario
    )


class TestU8SemanticaDelNodo:
    def test_el_asset_visita_el_regimen_del_criterio(self) -> None:
        """**Precondición.** Sin esto dos sabotajes no podrían separar."""
        referencia = _extras_del_json(escena_con_grafo())
        tipos = {tuple(sorted(v.get(MARCA, {}).keys())) for v in referencia.values() if MARCA in v}
        assert len(referencia) >= 2, f"solo {len(referencia)} nodos marcados: hacen falta 2"
        assert len(tipos) >= 2, f"los nodos marcados comparten tipo {tipos}: no separan"

    def test_las_marcas_son_las_que_dice_el_json(self) -> None:
        datos = escena_con_grafo()
        referencia = _extras_del_json(datos)
        for instancia in import_scene(datos):
            esperado = referencia.get(instancia.node)
            assert instancia.extras == esperado, (
                f"el nodo {instancia.node} produce {instancia.extras} y el JSON dice {esperado}"
            )

    def test_un_nodo_sin_extras_no_produce_marca(self) -> None:
        """El brazo que caza «devolver siempre algo»."""
        datos = escena_con_grafo()
        referencia = _extras_del_json(datos)
        sin_marca = [i for i in import_scene(datos) if i.node not in referencia]
        assert sin_marca, "el asset no tiene ningún nodo sin marcar: el brazo no mide nada"
        for instancia in sin_marca:
            assert instancia.extras is None
            assert not instancia.marked(MARCA)

    def test_el_hijo_marcado_conserva_su_marca(self, capsys) -> None:
        """**El sabotaje «perder los `extras` de los hijos», y lo que separa.**

        El nodo marcado que cuelga de otro es el que este brazo mira. Con el
        asset viejo —un solo nodo marcado, y de raíz— este sabotaje no podía
        separar de ninguna forma.
        """
        datos = escena_con_grafo()
        referencia = _extras_del_json(datos)
        gltf = json.loads(datos[20 : 20 + struct.unpack_from("<II", datos, 12)[0]].decode("utf-8"))
        hijos = {h for n in gltf["nodes"] for h in n.get("children", [])}
        marcados_hijos = [i for i in referencia if i in hijos]
        with capsys.disabled():
            print(
                f"\nU8 - nodos marcados {sorted(referencia)}, de ellos hijos "
                f"{sorted(marcados_hijos)}"
            )
        assert marcados_hijos, "ningún nodo marcado es hijo: el sabotaje no separaría"
        producidas = {i.node: i.extras for i in import_scene(datos)}
        for nodo in marcados_hijos:
            assert producidas[nodo] == referencia[nodo]

    def test_los_tipos_distintos_no_se_confunden(self, capsys) -> None:
        """**El sabotaje «devolver siempre el mismo tipo».**"""
        datos = escena_con_grafo()
        producidas = {i.node: i.extras[MARCA] for i in import_scene(datos) if i.marked(MARCA)}
        distintos = {json.dumps(v, sort_keys=True) for v in producidas.values()}
        with capsys.disabled():
            print(f"U8/tipos - {len(producidas)} nodos marcados, {len(distintos)} tipos")
        assert len(distintos) == len(producidas) >= 2, (
            f"los {len(producidas)} nodos marcados solo producen {len(distintos)} tipos "
            f"distintos: devolver una constante pasaría este criterio"
        )

    @pytest.mark.parametrize(
        ("extras", "guarda"),
        [
            ([1, 2, 3], "no es un objeto"),
            ("una cadena", "no es un objeto"),
            (_anidado(EXTRAS_MAX_DEPTH + 1), "profundidad"),
            ({"malo": {1, 2}}, "valor no representable"),
        ],
    )
    def test_las_guardas_rechazan_lo_que_no_es_json(self, extras, guarda) -> None:
        """Las cuatro guardas, cada una con su caso."""
        with pytest.raises(AssetError):
            read_node_extras({"extras": extras}, 0)

    @pytest.mark.parametrize(
        ("extras", "cubre"),
        [
            ({"plano": 1}, "objeto en la raíz"),
            ({"clave": "texto"}, "clave textual"),
            ({"lista": [1, "dos", None, True]}, "lista con escalares"),
            (
                _anidado(EXTRAS_MAX_DEPTH),
                "profundidad EXACTAMENTE en la frontera aceptante",
            ),
        ],
    )
    def test_el_control_es_uno_por_guarda(self, extras, cubre) -> None:
        """**El control, y en la frontera.**

        Cuatro guardas que rechazaran todo pasarían un control de rechazo. Y un
        único control válido **plano** deja la guarda de profundidad sin cubrir:
        medido por el panel, caza 3 de 4. Por eso hay uno por guarda, y el de
        profundidad va **pegado al límite**, no en el medio.
        """
        assert read_node_extras({"extras": extras}, 0) == extras

    def test_la_frontera_de_profundidad_esta_donde_dice(self) -> None:
        """Un nivel más que la frontera **tiene** que fallar.

        Sin este brazo, `EXTRAS_MAX_DEPTH` podría valer cualquier cosa y el
        control de arriba seguiría pasando.
        """
        with pytest.raises(AssetError, match="anida"):
            read_node_extras({"extras": _anidado(EXTRAS_MAX_DEPTH + 1)}, 0)
        # Y el nivel de justo debajo tiene que PASAR, o la frontera no esta donde
        # dice y el control de arriba se estaria felicitando solo.
        assert read_node_extras({"extras": _anidado(EXTRAS_MAX_DEPTH)}, 0) is not None

    def test_import_scene_no_cambia_la_forma_de_la_instancia(self) -> None:
        """`scene_instances` sigue devolviendo tres elementos.

        El panel midió que meterle un cuarto rompería **seis sitios de
        desempaquetado**. Este brazo fija que no se ha hecho.
        """
        from engine.assets.gltf import parse_glb, scene_instances

        gltf, _binario = parse_glb(escena_con_grafo())
        for entrada in scene_instances(gltf):
            assert len(entrada) == 3
        assert {f.name for f in SceneNode.__dataclass_fields__.values()} == {
            "node",
            "mesh",
            "world",
            "extras",
        }
