"""Criterio `R2` de la Fase 21: cada submalla se dibuja con su material.

El criterio tiene **dos direcciones**, y la segunda es la que casi nunca se
escribe:

1. dos submallas con materiales distintos **no comparten** slot;
2. dos submallas con el **mismo** material **sí lo comparten**.

Sin la segunda, el **mapeo identidad** —un slot por submalla, sin leer el
asset— pasa el criterio entero. Está medido abajo: con la comprobación (a) sola,
la identidad no separa; con la (b), separa por dos submallas.

La tercera pata es que el `baseColorFactor` **llegue al buffer que el shader
lee**, no a una copia. Por eso hay dos bancos: uno sin hardware sobre el reparto
—que es lógica pura y el CI tiene que ejercer siempre— y otro con `--hardware`
que **lee el buffer de vuelta de la GPU**. Un observable que sale del mismo array
que el banco escribe no mide que el dato haya llegado a ninguna parte.
"""

import numpy as np
import pytest

from engine.assets.gltf import import_glb, import_materials, parse_glb
from engine.render.materials import register_gltf_materials
from glb_escenas import (
    COLORES_R2,
    escena_con_materiales,
    escena_con_materiales_compartidos,
)
from gltf_oraculo import colores_de_materiales, leer_glb, materiales_por_primitiva

#: La tolerancia que el diseño fija: **1/255**. Es el escalón de un canal de 8
#: bits, o sea el error por debajo del cual dos colores no se pueden distinguir
#: en un framebuffer RGBA8 aunque el buffer los guarde en float32.
TOLERANCIA_COLOR = 1.0 / 255.0

#: Los dos regímenes del asset. **El segundo no existía**, y es el del nivel
#: real: `escena_con_materiales` le da a cada primitiva sus propios accessors,
#: así que la caché de bloque del importador **no acierta ni una vez**. La
#: revisión adversarial sembró el bug clásico de esa caché —que la rama de
#: acierto se lleve el material de la primitiva cacheada— y salió el nivel entero
#: pintado del material del suelo, el **16,02 % de los píxeles**, con los 1.868
#: tests del repositorio en verde. El defecto vivía exactamente en el camino que
#: carga el juego y en ninguno que el criterio ejerciera.
ASSETS = ("accessors propios", "accessors compartidos")


class _TablaFalsa:
    """Una `MaterialTable` de mentira: registra y nada más.

    Es la mitad del entregable que el CI ejerce **sin GPU**. El reparto de slots
    no toca hardware —es aritmética sobre índices—, así que medirlo con un doble
    lo deja cubierto en cada `pytest` en vez de solo con `--hardware`.
    """

    def __init__(self) -> None:
        self.colores: list[tuple] = []
        self.pbr: list[tuple] = []

    def add(self, texture=None) -> int:
        self.colores.append((1.0, 1.0, 1.0, 1.0))
        self.pbr.append((0.0, 0.0))
        return len(self.colores) - 1

    def set_base_color(self, slot: int, rgba=None) -> None:
        self.colores[slot] = (1.0, 1.0, 1.0, 1.0) if rgba is None else tuple(rgba)

    def set_pbr(self, slot: int, params=None) -> None:
        self.pbr[slot] = (0.0, 0.0) if params is None else (params.metallic, params.roughness)

    def base_color_of(self, slot: int) -> tuple:
        return self.colores[slot]


def _reparto(mesh, materiales, cual: str = "sano"):
    """`(slot por submalla, color por slot)` — sano o con un defecto concreto."""
    tabla = _TablaFalsa()

    if cual == "todo_al_slot_0":
        # Un solo material para el nivel entero. Es lo que sale de no mirar
        # `primitive["material"]` en absoluto.
        register_gltf_materials(tabla, materiales)
        return [0] * len(mesh.submeshes), tabla.colores

    if cual == "mapeo_identidad":
        # Un slot por submalla, repartido por orden. **Pasa la comprobación de
        # que dos materiales distintos no compartan slot**, sin haber leído el
        # asset: es el sabotaje que obliga a que el criterio mire las dos
        # direcciones.
        for i in range(len(mesh.submeshes)):
            slot = tabla.add()
            if i < len(materiales):
                tabla.set_base_color(slot, materiales[i].base_color)
        return list(range(len(mesh.submeshes))), tabla.colores

    if cual == "color_ignorado":
        # Reparto correcto, `baseColorFactor` sin leer: los slots están bien y
        # los materiales salen blancos. Es el estado de antes de esta fase.
        slots = {m: tabla.add() for m in mesh.materials_used}
        return [slots[m] for _f, _c, m in mesh.submeshes], tabla.colores

    slots = register_gltf_materials(tabla, materiales, used=mesh.materials_used)
    return [slots[m] for _f, _c, m in mesh.submeshes], tabla.colores


def _evaluar(por_submalla, materiales, colores, esperados) -> dict:
    """Las tres condiciones de `R2`, como números.

    `materiales` y `esperados` vienen **del oráculo**, no de `mesh.submeshes` ni
    de `import_materials`. La primera versión los sacaba del importador, y con
    eso los tres brazos eran una identidad: el reparto y la referencia salían del
    mismo array, así que (a) y (b) se reducían a «`slots` es inyectiva» —una
    propiedad de `register_gltf_materials` a solas— y (c) comparaba
    `colores[slots[m]]` contra `esperados[m]` **con el mismo `m`**.

    La revisión adversarial lo demostró intercambiando dos materiales dentro de
    `import_glb`: el banco salió **verde, 37 de 37**, con la pared pintada de
    techo y el techo de pared. Ninguna línea leía `primitive["material"]` del
    JSON, que es lo único que este criterio dice comprobar.
    """
    comparten_sin_deber = 0  # (a) materiales distintos, mismo slot
    separados_sin_deber = 0  # (b) mismo material, slots distintos
    for i in range(len(materiales)):
        for j in range(i + 1, len(materiales)):
            mismo_material = materiales[i] == materiales[j]
            mismo_slot = por_submalla[i] == por_submalla[j]
            if not mismo_material and mismo_slot:
                comparten_sin_deber += 1
            if mismo_material and not mismo_slot:
                separados_sin_deber += 1

    # (c) el color de cada submalla, leído por su slot, contra el JSON.
    peor = 0.0
    for submalla, material in enumerate(materiales):
        leido = np.asarray(colores[por_submalla[submalla]], dtype=np.float64)
        peor = max(peor, float(np.abs(leido - np.asarray(esperados[material])).max()))

    return {
        "comparten_sin_deber": comparten_sin_deber,
        "separados_sin_deber": separados_sin_deber,
        "peor_color": peor,
        "slots_distintos": len(set(por_submalla)),
    }


def _suspende(v: dict) -> bool:
    return (
        v["comparten_sin_deber"] > 0
        or v["separados_sin_deber"] > 0
        or v["peor_color"] > TOLERANCIA_COLOR
    )


class TestR2Materiales:
    """Sin hardware: el reparto de slots y el color leído por slot."""

    def _monta(self, asset: str = "accessors propios"):
        data = (
            escena_con_materiales()
            if asset == "accessors propios"
            else escena_con_materiales_compartidos()
        )
        gltf, _ = parse_glb(data)
        # La REFERENCIA sale del oraculo, que lee el JSON con `struct` y
        # `json.loads` y no importa nada de `engine.assets`.
        crudo, _bin = leer_glb(data)
        return {
            "mesh": import_glb(data),
            "materiales": import_materials(gltf),
            "ref": materiales_por_primitiva(crudo),
            "esperados": colores_de_materiales(crudo),
            "datos": data,
        }

    @pytest.mark.parametrize("asset", ASSETS)
    def test_cada_submalla_lleva_el_material_que_dice_el_asset(self, asset) -> None:
        m = self._monta(asset)
        mesh, materiales = m["mesh"], m["materiales"]
        por_submalla, colores = _reparto(mesh, materiales)
        v = _evaluar(por_submalla, m["ref"], colores, m["esperados"])

        print(
            f"{chr(10)}R2 · submallas {len(mesh.submeshes)} · materiales del JSON "
            f"{len(materiales)} · usados {mesh.materials_used} · "
            f"slots {por_submalla} · peor color {v['peor_color']:.3e}"
        )
        assert not _suspende(v), v
        # Rango dinámico: el asset tiene que ejercer las dos direcciones o el
        # criterio no puede distinguirlas.
        assert len(mesh.submeshes) > v["slots_distintos"], (
            "ninguna submalla comparte material: el asset no ejerce la dirección (b)"
        )
        assert v["slots_distintos"] > 1, "un solo slot: el asset no ejerce la dirección (a)"

    @pytest.mark.parametrize("asset", ASSETS)
    @pytest.mark.parametrize("cual", ["todo_al_slot_0", "mapeo_identidad", "color_ignorado"])
    def test_cada_sabotaje_separa(self, cual, asset) -> None:
        m = self._monta(asset)
        mesh, materiales = m["mesh"], m["materiales"]
        por_submalla, colores = _reparto(mesh, materiales, cual)
        v = _evaluar(por_submalla, m["ref"], colores, m["esperados"])

        print(
            f"{chr(10)}R2 sabotaje «{cual}»: comparten sin deber "
            f"{v['comparten_sin_deber']} · separados sin deber "
            f"{v['separados_sin_deber']} · peor color {v['peor_color']:.4g}"
        )
        assert _suspende(v), f"el sabotaje «{cual}» no suspendió el criterio: {v}"

    def test_sin_la_direccion_b_el_mapeo_identidad_pasa(self) -> None:
        """El número que justifica que el criterio mire las dos direcciones.

        Con la comprobación (a) sola —«dos materiales distintos no comparten
        slot»—, el mapeo identidad **no separa**: reparte un slot por submalla y
        por construcción ningún par comparte nada.
        """
        m = self._monta()
        mesh, materiales = m["mesh"], m["materiales"]
        por_submalla, colores = _reparto(mesh, materiales, "mapeo_identidad")
        v = _evaluar(por_submalla, m["ref"], colores, m["esperados"])
        print(
            f"{chr(10)}R2 · identidad con (a) sola: comparten sin deber "
            f"{v['comparten_sin_deber']} (no separa) · con (b): separados sin deber "
            f"{v['separados_sin_deber']} (separa)"
        )
        assert v["comparten_sin_deber"] == 0, "la (a) sí separaba: el ejemplo ya no ilustra nada"
        assert v["separados_sin_deber"] > 0

    def test_el_material_que_nadie_usa_no_gasta_slot(self) -> None:
        """`materials_used` cuenta los que las primitivas piden, no los del JSON.

        Una tabla dimensionada por `len(gltf["materials"])` reserva un slot para
        el material que ninguna primitiva referencia — y en un `.glb` de artista
        esos son la mayoría.
        """
        m = self._monta()
        mesh, materiales = m["mesh"], m["materiales"]
        assert len(materiales) == 4
        assert mesh.materials_used == (0, 1, 2)


@pytest.fixture(scope="module")
def gfx():
    from engine.platform import Window, WindowConfig
    from engine.rhi import create_graphics_context

    with (
        Window(WindowConfig(title="test-r2-materiales", width=320, height=240)) as window,
        create_graphics_context(window) as ctx,
    ):
        yield ctx


@pytest.mark.gpu
@pytest.mark.window
class TestR2EnLaGpu:
    """Con `--hardware`: el color base **leído de vuelta del buffer de la GPU**."""

    def test_el_color_base_llega_al_buffer_que_el_shader_lee(self, gfx) -> None:
        from engine.render import MaterialTable

        data = escena_con_materiales()
        gltf, _ = parse_glb(data)
        materiales = import_materials(gltf)

        mesh = import_glb(data)
        tabla = MaterialTable(gfx)
        slots = register_gltf_materials(tabla, materiales, used=mesh.materials_used)
        tabla.sync()

        # **De la GPU**, no de `_pbr_cpu`. La tabla lleva dos `vec4f` por
        # material: [0] es (metálico, rugoso, declarado, relleno) y [1] el color.
        crudo = np.frombuffer(gfx.read_buffer(tabla.pbr_table), dtype=np.float32)
        filas = crudo.reshape(-1, 8)

        peor = 0.0
        for material, slot in enumerate(slots):
            if slot < 0:  # el material que ninguna primitiva pide: sin slot
                continue
            leido = filas[slot, 4:]
            esperado = np.asarray(materiales[material].base_color, dtype=np.float32)
            peor = max(peor, float(np.abs(leido - esperado).max()))

        distintos = {tuple(np.round(filas[s, 4:], 6)) for s in slots if s >= 0}
        print(
            f"{chr(10)}R2 · leído de la GPU: peor desviación {peor:.3e} contra "
            f"{TOLERANCIA_COLOR:.3e} · colores base distintos en la tabla {len(distintos)}"
        )
        assert peor <= TOLERANCIA_COLOR, f"el color no llegó al buffer: {peor}"
        # El observable del 71: **colores base distintos en la tabla**, leídos
        # del buffer. Vale 0 si el subsistema está muerto, y aquí valen 3.
        assert len(distintos) == 3, f"salieron {len(distintos)} colores distintos y hay 3 usados"
        # Y el material que nadie usa no puede haberse colado con su gris.
        assert (0.5, 0.5, 0.5, 1.0) not in distintos, "el material huérfano gastó slot"
        assert slots[3] == -1, f"el material que nadie usa salió con slot {slots[3]}"
        tabla.close()

    def test_los_valores_son_los_del_json_y_no_los_de_por_defecto(self, gfx) -> None:
        """Que el blanco por defecto no esté pasando por color leído.

        La tabla nace blanca a propósito —para no cambiar el aspecto de nada al
        añadir esto—, así que un criterio que solo compruebe «hay un color» pasa
        con el subsistema entero muerto. Lo que separa es que los valores sean
        **los del JSON**.
        """
        from engine.render import MaterialTable

        tabla = MaterialTable(gfx)
        blanco = tabla.add()
        tabla.sync()
        crudo = np.frombuffer(gfx.read_buffer(tabla.pbr_table), dtype=np.float32).reshape(-1, 8)
        assert tuple(crudo[blanco, 4:]) == (1.0, 1.0, 1.0, 1.0), "el defecto ya no es blanco"

        for i, color in enumerate(COLORES_R2):
            tabla.set_base_color(blanco if i == 0 else tabla.add(), color)
        tabla.sync()
        crudo = np.frombuffer(gfx.read_buffer(tabla.pbr_table), dtype=np.float32).reshape(-1, 8)
        assert tuple(crudo[0, 4:]) == COLORES_R2[0], tuple(crudo[0, 4:])
        tabla.close()

    def test_una_tabla_que_crece_conserva_la_lectura_de_vuelta(self, gfx) -> None:
        """La costura entre el constructor y la crecida, atada.

        El buffer de PBR nace con `COPY_SRC` para que el observable se lea de la
        GPU; el camino de crecida creaba **otro buffer** y hay que pasarle el
        mismo `usage`. Sin esto, el observable deja de poderse medir justo al
        pasar de 16 materiales — o sea en los niveles grandes, que son los que lo
        necesitan.
        """
        from engine.render import MaterialTable

        tabla = MaterialTable(gfx)
        for i in range(20):  # 16 es la capacidad inicial: esto fuerza la crecida
            slot = tabla.add()
            tabla.set_base_color(slot, (i / 32.0, 0.25, 0.5, 1.0))
        tabla.sync()

        crudo = np.frombuffer(gfx.read_buffer(tabla.pbr_table), dtype=np.float32).reshape(-1, 8)
        assert len(crudo) >= 20
        assert abs(float(crudo[19, 4]) - 19 / 32.0) < 1e-6, tuple(crudo[19, 4:])
        tabla.close()
