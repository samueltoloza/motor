"""Subsistema 35 de la Fase 12 — iluminación por imagen, parte difusa.

Lo que hace este módulo es **una convolución con el coseno**: dado un entorno
como mapa de cubo, produce otro mapa de cubo donde cada téxel guarda la
irradiancia que recibe una superficie orientada en esa dirección,

    E(n) = ∫ L(ω) · max(0, n·ω) dω

y el shader la reparte con el albedo. Para radiancia constante `L` la integral
vale exactamente **π·L**, y de ahí sale el criterio C1: una esfera lambertiana
de albedo 1 bajo entorno constante tiene que devolver `L` y no `π·L`. El factor
π es el error clásico y aquí es **visible**, no una discrepancia del 3 %: un
fotograma 3,14 veces más brillante.

**Por qué la convolución va en CPU y no en un compute.** Es precocinado: se
hace una vez por entorno, no por frame. Meterlo en GPU exigiría o texturas de
almacenamiento —que la RHI no modela— o seis pases de render por cara, y a
cambio de eso ahorraría un coste que no está en el bucle de juego. El producto
matricial de numpy hace las 9,4 millones de evaluaciones de la rejilla por
defecto en decenas de milisegundos.

La convención de caras es la de WebGPU (heredada de D3D): +X, −X, +Y, −Y, +Z,
−Z, en ese orden de capa. Equivocarla no lanza nada: da un entorno **rotado**,
que sobre un entorno constante —el de C1— es indistinguible del correcto. Por
eso hay un banco de orientación aparte, con una cara de cada color.
"""

from __future__ import annotations

import numpy as np

#: Caras del cubo en el orden de capa de WebGPU. Cada fila dice cómo se
#: construye la dirección a partir de `(s, t)` en [−1, 1]: el signo y el eje que
#: toma cada componente. `0` significa «la constante de la cara».
#:
#: Se guarda como tabla y no como seis ramas porque la tabla se puede
#: **comprobar**: `test_las_caras_apuntan_a_su_eje` pasa una a una.
_FACE_AXES = (
    # (eje_s, signo_s, eje_t, signo_t, eje_fijo, signo_fijo)
    (2, -1, 1, -1, 0, +1),  # +X
    (2, +1, 1, -1, 0, -1),  # −X
    (0, +1, 2, +1, 1, +1),  # +Y
    (0, +1, 2, -1, 1, -1),  # −Y
    (0, +1, 1, -1, 2, +1),  # +Z
    (0, -1, 1, -1, 2, -1),  # −Z
)

FACES = 6


def cube_directions(size: int) -> np.ndarray:
    """Direcciones unitarias del centro de cada téxel. Forma `(6, size, size, 3)`.

    El `+0,5` no es cosmético: sin él las direcciones salen del **borde** del
    téxel, la cara queda descentrada medio téxel y la suma de ángulos sólidos
    deja de dar 4π. Es el fallo que `test_los_angulos_solidos_suman_la_esfera`
    coge.
    """
    if size < 1:
        raise ValueError(f"size={size}: al menos un téxel por cara")
    axis = (np.arange(size, dtype=np.float64) + 0.5) * (2.0 / size) - 1.0
    s, t = np.meshgrid(axis, axis, indexing="xy")
    out = np.empty((FACES, size, size, 3), dtype=np.float64)
    for face, (es, ss, et, st, ef, sf) in enumerate(_FACE_AXES):
        v = np.zeros((size, size, 3), dtype=np.float64)
        v[..., es] += ss * s
        v[..., et] += st * t
        v[..., ef] += float(sf)
        out[face] = v / np.linalg.norm(v, axis=-1, keepdims=True)
    return out


def cube_solid_angles(size: int) -> np.ndarray:
    """Ángulo sólido de cada téxel. Forma `(6, size, size)`, suma 4π.

    Un téxel del cubo NO subtiende siempre lo mismo: el del centro de una cara
    abarca más que el de la esquina, porque está más cerca. Pesar todos igual
    —el atajo evidente— sobrestima las esquinas y la energía se va un 20 %.
    """
    if size < 1:
        raise ValueError(f"size={size}: al menos un téxel por cara")
    axis = (np.arange(size, dtype=np.float64) + 0.5) * (2.0 / size) - 1.0
    s, t = np.meshgrid(axis, axis, indexing="xy")
    step = 2.0 / size
    face_omega = step * step / np.power(1.0 + s * s + t * t, 1.5)
    return np.broadcast_to(face_omega, (FACES, size, size)).copy()


def constant_env(size: int, radiance: float | tuple[float, float, float]) -> np.ndarray:
    """Entorno de radiancia constante. El de C1, y el único con respuesta exacta."""
    rgb = (radiance,) * 3 if isinstance(radiance, int | float) else radiance
    env = np.empty((FACES, size, size, 3), dtype=np.float32)
    env[...] = np.asarray(rgb, dtype=np.float32)
    return env


def _downsample(env: np.ndarray, size: int) -> np.ndarray:
    """Promedia el entorno a `size` téxeles por cara, si viene más grande.

    Es un paso bajo antes de otro paso bajo: la convolución con el coseno se
    come todo lo que quede por encima del segundo armónico, así que reducir de
    256 a 32 no cambia el resultado y baja la matriz de 2,4 GB a 37 MB. Lo que
    NO se hace es submuestrear tomando un téxel de cada n, que sí perdería
    energía de las zonas brillantes pequeñas.
    """
    source_size = env.shape[1]
    if source_size <= size:
        return env.astype(np.float64)
    if source_size % size:
        raise ValueError(f"{source_size} no es múltiplo de {size}: el promediado dejaría restos")
    n = source_size // size
    return env.astype(np.float64).reshape(FACES, size, n, size, n, 3).mean(axis=(2, 4))


def irradiance_cube(env: np.ndarray, *, size: int = 16, env_size: int = 32) -> np.ndarray:
    """Convoluciona `env` con el coseno. Devuelve `(6, size, size, 3)` float32.

    Es la integral entera, téxel contra téxel, sin muestreo aleatorio: para
    estas resoluciones el producto matricial es más barato que un Monte Carlo y
    encima es **determinista**, que es lo que permite comparar contra π·L.
    """
    if env.ndim != 4 or env.shape[0] != FACES or env.shape[1] != env.shape[2]:
        raise ValueError(f"entorno {env.shape}: se esperaba (6, n, n, 3) con caras cuadradas")
    source = _downsample(env, env_size)
    n = source.shape[1]
    dirs_in = cube_directions(n).reshape(-1, 3)
    weight = cube_solid_angles(n).reshape(-1)
    radiance = source.reshape(-1, 3)
    dirs_out = cube_directions(size).reshape(-1, 3)
    # `max(0, n·ω)` ya lleva el peso dentro, así que la integral es un solo
    # producto matricial: (salidas × entradas) @ (entradas × 3).
    cosine = np.maximum(dirs_out @ dirs_in.T, 0.0) * weight
    return (cosine @ radiance).reshape(FACES, size, size, 3).astype(np.float32)


def wgsl_ibl(*, group: int = 0, binding: int = 0, divide_by_pi: bool = True) -> str:
    """El muestreo de la irradiancia, y el reparto lambertiano.

    `ibl_diffuse(n)` devuelve la radiancia saliente **por unidad de albedo**:
    `E(n) / π`. Bajo entorno constante `L` eso vale exactamente `L`, que es lo
    que C1 mide.

    `divide_by_pi=False` existe **solo para el banco de sabotaje**: es el error
    de olvidar el factor, y sin una forma de encenderlo a propósito el criterio
    no tendría contra qué separarse.
    """
    divisor = "/ 3.141592653589793" if divide_by_pi else ""
    return f"""
@group({group}) @binding({binding}) var ibl_irradiance: texture_cube<f32>;
@group({group}) @binding({binding + 1}) var ibl_sampler: sampler;

fn ibl_diffuse(n: vec3f) -> vec3f {{
    // `textureSampleLevel` y no `textureSample`: esto se llama dentro del
    // bloque PBR, donde puede haber control de flujo no uniforme, y el muestreo
    // con derivadas implícitas ahí es indefinido.
    return textureSampleLevel(ibl_irradiance, ibl_sampler, n, 0.0).rgb {divisor};
}}
"""


class IrradianceMap:
    """La irradiancia ya convolucionada, viviendo en GPU como mapa de cubo.

    Se construye desde un entorno en numpy —no desde ficheros— porque el
    cargador de entornos es del subsistema 43c y este no lo espera para existir.
    """

    __slots__ = ("_gfx", "sampler", "size", "texture")

    def __init__(self, gfx, env: np.ndarray, *, size: int = 16, env_size: int = 32) -> None:
        from engine.rhi import AddressMode, SamplerDesc, TextureFormat, TextureUsage

        data = irradiance_cube(env, size=size, env_size=env_size)
        self._gfx = gfx
        self.size = size
        # RGBA16_FLOAT y no RGBA8: la irradiancia de un entorno HDR se sale de
        # [0, 1] con facilidad, y recortarla aquí sería recortar la energía
        # justo antes de medirla.
        self.texture = gfx.create_texture(
            width=size,
            height=size,
            format=TextureFormat.RGBA16_FLOAT,
            # COPY_SRC para poder leerla de vuelta. La lección la dejó escrita
            # el subsistema 37: un mapa que se sube mal se ve como una escena
            # más oscura, y sin forma de mirar el contenido eso se depura a
            # ciegas. Cuesta cero en tiempo de ejecución.
            usage=TextureUsage.SAMPLED | TextureUsage.COPY_DST | TextureUsage.COPY_SRC,
            array_layers=FACES,
            label="ibl-irradiance",
        )
        rgba = np.ones((FACES, size, size, 4), dtype=np.float16)
        rgba[..., :3] = data.astype(np.float16)
        # `size` explícito con las SEIS capas: sin él la copia se declara de una
        # sola y la RHI acusa que sobran datos —bien acusado— en vez de escribir
        # la primera cara y dejar cinco negras en silencio.
        gfx.write_texture(self.texture, rgba, size=(size, size, FACES))
        # CLAMP en los tres ejes: con REPEAT, el filtrado del borde de una cara
        # trae téxeles del lado opuesto de esa misma cara en vez de los de la
        # cara vecina, y aparece una costura en las doce aristas.
        self.sampler = gfx.create_sampler(
            SamplerDesc(
                address_u=AddressMode.CLAMP_TO_EDGE,
                address_v=AddressMode.CLAMP_TO_EDGE,
                address_w=AddressMode.CLAMP_TO_EDGE,
            )
        )

    @staticmethod
    def black(gfx) -> IrradianceMap:
        """El entorno apagado, 1×1 por cara. El respaldo del feature sin IBL.

        No es un caso especial en el shader: es el mismo camino con ceros, igual
        que el clustering sin rejilla usa una de 1×1×1. Un `if` por fragmento
        para saltarse una lectura de textura de 1 téxel costaría más que la
        lectura.
        """
        return IrradianceMap(gfx, np.zeros((FACES, 1, 1, 3), dtype=np.float32), size=1, env_size=1)
