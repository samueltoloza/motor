"""El layout de vértice e instancia, y el WGSL que tiene que casar con él.

Vive aparte porque **tres pipelines dibujan la misma geometría**: la escena
(`render.instanced`), el mapa de sombras (`render.shadow`) y el pase de
identificadores (`picking.feature`). Los tres leen los mismos buffers de
vértice, y si uno declara un layout distinto que otro, la sombra se proyecta
desde una geometría que no es la dibujada — un fallo que no lanza y que se lee
como «el sesgo de sombra está mal calibrado».

Hasta la Fase 11 esto era **una constante global** que los tres importaban. Eso
funcionaba mientras el layout fuera uno solo. Desde el subsistema 21 hay
variantes —con rotación, con escala, con las dos— y una constante compartida ya
no puede expresarlo: el pase de sombra tiene que usar *la variante que use la
escena*, no *una* variante. Por eso ahora el layout es un **valor** que la
feature de malla publica y los otros dos le piden. La diferencia práctica es que
el desajuste pasa de ser un error de disciplina —acordarse de tocar tres
ficheros— a ser imposible de construir.
"""

from dataclasses import dataclass

from engine.render.transform import DEFAULT_SCALE, WGSL_TRANSFORM
from engine.rhi import VertexAttribute, VertexBufferLayout, VertexFormat

VERTEX_FLOATS = 8
VERTEX_STRIDE = VERTEX_FLOATS * 4

#: Localizaciones de los streams por instancia. Las tres primeras las fija la
#: geometría (pos, normal, uv); de la 3 en adelante son por instancia.
LOC_IPOS = 3
LOC_ISLOT = 4
LOC_IQUAT = 5
LOC_IESCALA = 6

_GEOMETRY = VertexBufferLayout(
    stride=VERTEX_STRIDE,
    attributes=(
        VertexAttribute(location=0, format=VertexFormat.FLOAT32X3, offset=0),
        VertexAttribute(location=1, format=VertexFormat.FLOAT32X3, offset=12),
        VertexAttribute(location=2, format=VertexFormat.FLOAT32X2, offset=24),
    ),
)


@dataclass(frozen=True, slots=True)
class InstanceLayout:
    """Qué lleva cada instancia. Decide el layout **y** el shader a la vez.

    Que las dos cosas salgan del mismo objeto es el punto entero: un layout con
    un stream que el shader no declara es un error de validación ruidoso, pero
    un shader que lee `@location(5)` de un layout que no lo tiene lee **ceros**
    —un cuaternión `(0,0,0,0)`, que no es una rotación— y dibuja en silencio.

    ## Por qué streams separados y no uno entrelazado

    Medido en el spike del subsistema 21, a 5.000 instancias: tres streams
    cuestan **+0,032–0,052 ms** de extracción; entrelazarlos en uno solo cuesta
    **+0,134–0,197 ms**, entre tres y cuatro veces más. Entrelazar exige
    construir la fila en CPU —un `empty` de `(n,10)` y tres asignaciones por
    columna— mientras que separados cada columna del ECS se sube tal cual, sin
    tocarla. La tercera opción, guardar la fila ya entrelazada **en el ECS**,
    baja la extracción a +0,0093 ms pero hace que la física pague **8,06×** por
    leer posiciones con stride 40 en vez de 12. Se descartó por eso.
    """

    rotation: bool = False
    scale: bool = False
    world_space: bool = False

    @property
    def bytes_per_instance(self) -> int:
        """12 (pos) + 4 (slot) + 16 (quat) + 12 (escala) según lo declarado."""
        return 16 + (16 if self.rotation else 0) + (12 if self.scale else 0)

    def layouts(self) -> tuple[VertexBufferLayout, ...]:
        """Los buffers de vértice, en el orden en que hay que enlazarlos."""
        out = [
            _GEOMETRY,
            VertexBufferLayout(
                stride=12,
                per_instance=True,
                attributes=(
                    VertexAttribute(location=LOC_IPOS, format=VertexFormat.FLOAT32X3, offset=0),
                ),
            ),
            VertexBufferLayout(
                stride=4,
                per_instance=True,
                attributes=(
                    VertexAttribute(location=LOC_ISLOT, format=VertexFormat.UINT32, offset=0),
                ),
            ),
        ]
        if self.rotation:
            out.append(
                VertexBufferLayout(
                    stride=16,
                    per_instance=True,
                    attributes=(
                        VertexAttribute(
                            location=LOC_IQUAT, format=VertexFormat.FLOAT32X4, offset=0
                        ),
                    ),
                )
            )
        if self.scale:
            out.append(
                VertexBufferLayout(
                    stride=12,
                    per_instance=True,
                    attributes=(
                        VertexAttribute(
                            location=LOC_IESCALA, format=VertexFormat.FLOAT32X3, offset=0
                        ),
                    ),
                )
            )
        return tuple(out)

    def wgsl_fields(self) -> str:
        """Las líneas de `VSIn` para los streams por instancia declarados."""
        lines = [
            f"    @location({LOC_IPOS}) ipos: vec3f,",
            f"    @location({LOC_ISLOT}) islot: u32,",
        ]
        if self.rotation:
            lines.append(f"    @location({LOC_IQUAT}) iquat: vec4f,")
        if self.scale:
            lines.append(f"    @location({LOC_IESCALA}) iscale: vec3f,")
        return "\n".join(lines)

    def expr_quat(self, entry: str = "in") -> str:
        """La rotación de esta instancia, o la identidad si no hay stream."""
        return f"{entry}.iquat" if self.rotation else "vec4f(0.0, 0.0, 0.0, 1.0)"

    def expr_scale(self, entry: str = "in") -> str:
        """La escala de esta instancia, o la heredada del WGSL de la Fase 4."""
        if self.world_space:
            return "vec3f(1.0)"
        return f"{entry}.iscale" if self.scale else f"vec3f({DEFAULT_SCALE})"

    def wgsl(self) -> str:
        """La matemática compartida más `instance_world`, con firma **fija**.

        La firma no depende de la variante a propósito. Si `instance_world`
        tuviera dos y tres parámetros según el caso, cada uno de los tres
        shaders tendría que ramificar sobre la variante en el punto de llamada,
        y son justo los tres sitios que esta fase existe para mantener juntos.
        """
        return (
            WGSL_TRANSFORM
            + """
fn instance_world(pos: vec3f, ipos: vec3f, iquat: vec4f, iscale: vec3f) -> vec3f {
    // Escalar, rotar, trasladar. En ese order: trasladar antes de rotar gira el
    // objeto alrededor del origen del MUNDO en vez de alrededor de sí mismo.
    return quat_rotate(iquat, pos * iscale) + ipos;
}
"""
        )


#: La variante sin rotación ni escala: exactamente lo que el motor dibujaba
#: antes de la Fase 11, hasta el `0.5` incluido. Es el valor por omisión para
#: que ninguna escena existente cambie un solo píxel al abrir esta fase.
BASE_LAYOUT = InstanceLayout()
LEVEL_LAYOUT = InstanceLayout(world_space=True)

#: Compatibilidad: el layout plano que importaban los tres pipelines. Se
#: mantiene porque el motor tiene bancos que lo comparan y porque la variante
#: base sigue siendo la mayoritaria.
GEOMETRY_LAYOUTS = BASE_LAYOUT.layouts()

#: Ídem para el WGSL. Ya no es una constante escrita a mano sino la emisión de
#: la variante base: una sola fuente para las dos formas de pedirlo.
WGSL_INSTANCE_WORLD = BASE_LAYOUT.wgsl()


def caster_layout(caster) -> InstanceLayout:
    """El layout del caster, o un error que dice qué falta.

    **T3.** Los pases de sombra e identificadores hacían
    `getattr(caster, "instance_layout", BASE_LAYOUT)`. Ese default es un
    fallback **mudo**: si un caster no declara su variante, el pipeline se
    construye con la base, enlaza tres streams donde la geometría tiene cinco y
    la sombra sale de otra escena. Medido con un oclusor girado 90° y escala
    (1, 0.5, 0.25): el borde caía en x=2,9951 contra el analítico 2,7500,
    **39,6 px** de error frente a la puerta de 1 px de C6 — y el banco no lo
    veía, porque forzando `BASE_LAYOUT` en los dos ficheros pasaban los 953.

    Hoy los 4 sitios de construcción pasan un `InstancedMeshFeature`, que sí
    tiene la property, así que el fallback está **muerto**. Se borra en vez de
    cubrirse: `vertex.py` afirma que el desajuste de streams «pasa a ser
    imposible de construir», y un default silencioso lo vuelve posible otra vez.
    """
    layout = getattr(caster, "instance_layout", None)
    if layout is None:
        raise TypeError(
            f"{type(caster).__name__} no declara `instance_layout`: el pase no puede "
            "saber qué streams enlaza su geometría. Suponer la variante base "
            "construiría un pipeline que enlaza tres buffers donde hay cinco"
        )
    return layout


def bind_geometry(render_pass, group) -> None:
    """Enlaza los buffers de UN grupo dibujable. **La única definición.**

    **R-a.** El pase de identificadores repetía este bucle a mano y enlazaba
    solo los tres primeros, así que con un caster que declarase rotación o
    escala reventaba en el primer frame:
    `GPUValidationError: Currently set RenderPipeline with 'picking' label
    requires vertex buffer 3 to be set`. El pase de sombra no reventaba porque
    llama a `draw_geometry`, que sí los enlaza los cinco.

    Vive aquí y no en `InstancedMeshFeature` porque los tres consumidores están
    en dos paquetes distintos y el orden de los streams es del **layout**, no
    del caster: tenerlo escrito dos veces es tenerlo escrito en ninguna.
    """
    from engine.rhi import IndexFormat

    render_pass.set_vertex_buffer(0, group.vb)
    render_pass.set_vertex_buffer(1, group.instance_vb)
    render_pass.set_vertex_buffer(2, group.material_vb)
    # El MISMO orden que `InstanceLayout.layouts()`: rotación y luego escala.
    slot = 3
    if group.rot_vb is not None:
        render_pass.set_vertex_buffer(slot, group.rot_vb)
        slot += 1
    if group.scale_vb is not None:
        render_pass.set_vertex_buffer(slot, group.scale_vb)
    render_pass.set_index_buffer(group.ib, IndexFormat.UINT32)


__all__ = [
    "BASE_LAYOUT",
    "GEOMETRY_LAYOUTS",
    "LOC_IESCALA",
    "LOC_IPOS",
    "LOC_IQUAT",
    "LOC_ISLOT",
    "VERTEX_FLOATS",
    "VERTEX_STRIDE",
    "WGSL_INSTANCE_WORLD",
    "InstanceLayout",
    "bind_geometry",
    "caster_layout",
]
