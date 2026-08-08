"""El layout de vértice e instancia que comparten los pases de geometría (L3).

Vivía dentro de `instanced.py`, y ahí se quedó corto en cuanto apareció el pase
de sombras: proyectar la sombra de la escena es dibujar **la misma geometría con
otra matriz**, así que los dos pases tienen que estar de acuerdo hasta el byte.
Con la descripción duplicada, un cambio de layout en uno de los dos no da error:
el otro interpreta los mismos bytes con otro stride y dibuja una silueta que no
es la del objeto — o sea, una sombra de algo que no está ahí.

Es el mismo fallo que el panel de la 5b provocó con `stride=24`: 4.096 de 4.096
píxeles cubiertos, sin excepción y sin aviso, solo con un color distinto.
"""

from engine.rhi import VertexAttribute, VertexBufferLayout, VertexFormat

#: posición(3) + normal(3) + uv(2). Coincide con `engine.assets.formats`, que es
#: quien cocina las mallas.
VERTEX_FLOATS = 8
VERTEX_STRIDE = VERTEX_FLOATS * 4

#: Los tres buffers: vértices, posición por instancia y ranura de material.
GEOMETRY_LAYOUTS = (
    VertexBufferLayout(
        stride=VERTEX_STRIDE,
        attributes=(
            VertexAttribute(location=0, format=VertexFormat.FLOAT32X3, offset=0),
            VertexAttribute(location=1, format=VertexFormat.FLOAT32X3, offset=12),
            VertexAttribute(location=2, format=VertexFormat.FLOAT32X2, offset=24),
        ),
    ),
    VertexBufferLayout(
        stride=12,
        per_instance=True,
        attributes=(VertexAttribute(location=3, format=VertexFormat.FLOAT32X3, offset=0),),
    ),
    VertexBufferLayout(
        stride=4,
        per_instance=True,
        attributes=(VertexAttribute(location=4, format=VertexFormat.UINT32, offset=0),),
    ),
)

#: La transformación de instancia, escrita **una vez** y compartida por el
#: shader de escena y el de sombra. Si se separasen, la sombra saldría de una
#: geometría que no es la dibujada, y eso no se ve como un fallo: se ve como un
#: sesgo mal puesto, que es lo que uno se pone a tocar.
WGSL_INSTANCE_WORLD = "fn instance_world(pos: vec3f, ipos: vec3f) -> vec3f "
WGSL_INSTANCE_WORLD += "{ return pos * 0.5 + ipos; }"

__all__ = [
    "GEOMETRY_LAYOUTS",
    "VERTEX_FLOATS",
    "VERTEX_STRIDE",
    "WGSL_INSTANCE_WORLD",
]
