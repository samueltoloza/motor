"""Subsistemas 35 y 36 de la Fase 12 — iluminación por imagen.

Dos convoluciones del mismo entorno, y ninguna de las dos es por frame.

La **difusa** (35) es una convolución con el coseno: dado un entorno como mapa
de cubo, produce otro donde cada téxel guarda la irradiancia que recibe una
superficie orientada en esa dirección,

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

La **especular** (36) es la misma idea con el lóbulo GGX en vez del coseno, una
vez por nivel de mip, y la rugosidad elige el nivel. Su propiedad útil está
medida: con α = 1, `D_GGX` vale 1/π para todo ángulo —relación máximo/mínimo
**1,000**—, así que el último nivel **es** la convolución difusa, no se le
parece. De ahí que C2 pueda pedir el 2 % en vez de un parecido.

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

#: El mayor finito representable en float16, que es el formato de la textura de
#: entorno. Cualquier radiancia por encima se convierte a `inf` en silencio.
FLOAT16_MAX = 65504.0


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


#: Téxeles por cara del mapa especular en su nivel 0, y cuántos niveles tiene.
#: Con 32 y 6, los niveles miden 32, 16, 8, 4, 2 y 1, y la rugosidad va de 0 a 1
#: en pasos de 0,2. El nivel 0 **no se filtra**: es el entorno tal cual, que es
#: lo que la mitad de C2 mide.
SPECULAR_SIZE = 32
SPECULAR_MIPS = 6


def ggx_prefilter(
    env: np.ndarray, *, roughness: float, size: int, env_size: int = 64
) -> np.ndarray:
    """Convoluciona `env` con el lóbulo GGX de esa rugosidad.

    El peso de cada dirección incidente es `D(cos θ_h) · max(0, R·ω) · dω`,
    normalizado por su propia suma — el esquema de Karis, pero integrado sobre
    la rejilla entera en vez de por muestreo de importancia. Sale determinista,
    que es lo que permite comparar contra un valor cerrado en vez de contra una
    imagen guardada.

    **Con `roughness = 1` esto es exactamente la convolución difusa**, y no por
    casualidad: `D_GGX` con α = 1 vale 1/π para todo ángulo —comprobado, la
    relación entre su máximo y su mínimo es 1,000— así que el peso se queda en
    `cos·dω`, que es el núcleo del coseno. De ahí que C2 pueda pedir el 2 % en
    vez de un parecido: la coincidencia es una identidad del modelo, no una
    aproximación afortunada.
    """
    source = _downsample(env, env_size)
    n = source.shape[1]
    dirs_in = cube_directions(n).reshape(-1, 3)
    omega = cube_solid_angles(n).reshape(-1)
    radiance = source.reshape(-1, 3)
    dirs_out = cube_directions(size).reshape(-1, 3)
    alpha = max(float(roughness) * float(roughness), 1e-3)
    out = np.empty((dirs_out.shape[0], 3), dtype=np.float64)
    # Por bloques de direcciones de salida: la matriz completa de 1.536×24.576
    # son 151 MB en float32, y a nada que suba `env_size` deja de caber. Trocear
    # no cambia el resultado —es la misma suma— y acota la memoria.
    for i in range(0, dirs_out.shape[0], 512):
        r = dirs_out[i : i + 512]
        half = r[:, None, :] + dirs_in[None, :, :]
        half /= np.maximum(np.linalg.norm(half, axis=-1, keepdims=True), 1e-12)
        cos_h = np.clip(np.einsum("ij,ikj->ik", r, half), 0.0, 1.0)
        d = alpha * alpha / (np.pi * np.square(cos_h * cos_h * (alpha * alpha - 1.0) + 1.0))
        w = d * np.maximum(r @ dirs_in.T, 0.0) * omega
        # La normalización es lo que hace que un entorno constante devuelva ese
        # mismo valor a cualquier rugosidad. Sin ella el brillo dependería del
        # nivel de mip, y el objeto cambiaría de exposición al pulir su material.
        out[i : i + 512] = (w @ radiance) / np.maximum(w.sum(axis=1, keepdims=True), 1e-12)
    return out.reshape(FACES, size, size, 3).astype(np.float32)


def prefiltered_chain(
    env: np.ndarray, *, size: int = SPECULAR_SIZE, mips: int = SPECULAR_MIPS, env_size: int = 64
) -> list[np.ndarray]:
    """La cadena entera de niveles, del entorno crudo a la rugosidad 1.

    El nivel 0 es el entorno **remuestreado y no filtrado**: con rugosidad 0 el
    lóbulo GGX es una delta que una rejilla de 64 téxeles por cara no resuelve,
    así que integrarlo daría un reflejo emborronado justo donde el criterio pide
    fidelidad. Copiarlo es además lo correcto físicamente.
    """
    if mips < 1:
        raise ValueError(f"mips={mips}: al menos un nivel")
    # **La resolución del especular no puede superar la del entorno.** Con un
    # entorno más pequeño que `size`, `_downsample` lo devolvía tal cual —solo
    # sabe reducir— y la cadena salía malformada: con 8 téxeles por cara los
    # niveles medían [8, 16, 8, 4, 2, 1], o sea el mip 1 **más grande** que el 0.
    # La textura se creaba con `size` de todos modos, así que el mip 0 recibía
    # un cuadrante de datos y el resto quedaba **negro: 0,75 de los téxeles
    # medidos**, sin excepción ni aviso. Y era alcanzable desde la API pública,
    # porque `set_environment` no expone `specular_size`.
    #
    # Recortar aquí y no ampliar: ampliar inventaría detalle que el entorno no
    # tiene, y el tamaño de la cadena es un dato que el llamante puede leer.
    size = min(int(size), int(env.shape[1]))
    # Y los NIVELES también se recortan: una textura de 16 téxeles admite 5
    # mips (16, 8, 4, 2, 1), no 6. Sin esto, recortar solo el tamaño cambiaba el
    # fallo silencioso por uno ruidoso —wgpu rechaza la textura— pero seguía sin
    # funcionar con entornos pequeños.
    mips = min(int(mips), int(size).bit_length())
    return [_downsample(env, size).astype(np.float32)] + [
        ggx_prefilter(env, roughness=i / (mips - 1), size=max(size >> i, 1), env_size=env_size)
        for i in range(1, mips)
    ]


def wgsl_ibl_specular(*, group: int = 0, binding: int = 0, always_mip0: bool = False) -> str:
    """El muestreo del mapa prefiltrado. **Solo el muestreo.**

    `ibl_prefiltered(n, v, roughness)` devuelve la radiancia entrante ya
    convolucionada en la dirección del reflejo. Deliberadamente NO multiplica
    por la BRDF: la tabla `E_ss` vive en `engine.render` y este módulo es de L2,
    así que combinar aquí sería que la capa de abajo conociera a la de arriba.
    Quien lo junta es la feature, que tiene las dos cosas.

    `always_mip0=True` es el sabotaje declarado del criterio C2 — muestrear
    siempre el nivel sin filtrar, o sea el error de no usar los mips que uno
    mismo ha generado.
    """
    lod = "0.0" if always_mip0 else f"clamp(roughness, 0.0, 1.0) * {SPECULAR_MIPS - 1}.0"
    return f"""
@group({group}) @binding({binding}) var ibl_specular_map: texture_cube<f32>;

fn ibl_prefiltered(n: vec3f, v: vec3f, roughness: f32) -> vec3f {{
    // `reflect` espera el vector que INCIDE, y `v` apunta del punto al ojo: sin
    // el signo, el reflejo sale hacia dentro de la superficie y el objeto
    // refleja lo que tiene detrás.
    let r = reflect(-v, n);
    return textureSampleLevel(ibl_specular_map, ibl_sampler, r, {lod}).rgb;
}}
"""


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


class EnvironmentMap:
    """El entorno ya cocinado en GPU: irradiancia difusa **y** cadena especular.

    Los dos mapas viven en un solo objeto a propósito. Son dos convoluciones del
    mismo entorno y se consumen en el mismo fragmento; separarlos en dos clases
    dejaría instalar uno y olvidar el otro, y un objeto con el difuso de un
    entorno y el especular de otro no daría ningún error — solo iluminaría mal.

    Se construye desde un entorno en numpy —no desde ficheros— porque el
    cargador de entornos es del subsistema 43c y este no lo espera para existir.
    """

    __slots__ = ("_gfx", "irradiance", "mips", "sampler", "size", "specular", "specular_size")

    def __init__(
        self,
        gfx,
        env: np.ndarray,
        *,
        size: int = 16,
        env_size: int = 32,
        specular_size: int = SPECULAR_SIZE,
        mips: int = SPECULAR_MIPS,
    ) -> None:
        from engine.rhi import AddressMode, SamplerDesc, TextureFormat, TextureUsage

        self._gfx = gfx
        self.size = size
        self.specular_size = specular_size
        self.mips = mips
        # RGBA16_FLOAT y no RGBA8: la irradiancia de un entorno HDR se sale de
        # [0, 1] con facilidad, y recortarla aquí sería recortar la energía
        # justo antes de medirla.
        #
        # COPY_SRC para poder leerlas de vuelta. La lección la dejó escrita el
        # subsistema 37: un mapa que se sube mal se ve como una escena más
        # oscura, y sin forma de mirar el contenido eso se depura a ciegas.
        uso = TextureUsage.SAMPLED | TextureUsage.COPY_DST | TextureUsage.COPY_SRC
        self.irradiance = gfx.create_texture(
            width=size,
            height=size,
            format=TextureFormat.RGBA16_FLOAT,
            usage=uso,
            array_layers=FACES,
            label="ibl-irradiance",
        )
        self._subir(self.irradiance, irradiance_cube(env, size=size, env_size=env_size), 0)

        niveles = prefiltered_chain(env, size=specular_size, mips=mips, env_size=max(env_size, 32))
        # El tamaño real lo dice la cadena, no el que se pidió: con un entorno
        # más pequeño que `specular_size` la cadena se recorta, y crear la
        # textura con el valor pedido dejaría el primer nivel a medio escribir.
        specular_size = int(niveles[0].shape[1])
        mips = len(niveles)
        self.specular_size = specular_size
        self.mips = mips
        self.specular = gfx.create_texture(
            width=specular_size,
            height=specular_size,
            format=TextureFormat.RGBA16_FLOAT,
            usage=uso,
            array_layers=FACES,
            mip_levels=mips,
            label="ibl-specular",
        )
        for nivel, data in enumerate(niveles):
            self._subir(self.specular, data, nivel)

        # CLAMP en los tres ejes: con REPEAT, el filtrado del borde de una cara
        # trae téxeles del lado opuesto de esa misma cara en vez de los de la
        # cara vecina, y aparece una costura en las doce aristas.
        self.sampler = gfx.create_sampler(
            SamplerDesc(
                address_u=AddressMode.CLAMP_TO_EDGE,
                address_v=AddressMode.CLAMP_TO_EDGE,
                address_w=AddressMode.CLAMP_TO_EDGE,
                # El especular interpola ENTRE niveles: sin `mip_filter` lineal,
                # una rugosidad que cae a medio camino salta de golpe al mip
                # siguiente y se ve una banda dura sobre las superficies curvas.
                lod_max_clamp=float(max(mips - 1, 0)),
            )
        )

    def _subir(self, texture, data: np.ndarray, nivel: int) -> None:
        """Sube un nivel, con las SEIS capas declaradas.

        Sin `size` explícito la copia se declara de una sola capa y la RHI acusa
        que sobran datos —bien acusado— en vez de escribir la primera cara y
        dejar cinco negras en silencio.
        """
        lado = data.shape[1]
        # **La guarda que faltaba.** `write_texture` solo comprueba que la copia
        # quepa en el nivel, no que lo LLENE, así que una cadena malformada
        # escribía un cuadrante y dejaba el resto negro sin que nada fallara.
        esperado = max(texture.width >> nivel, 1)
        if lado != esperado:
            raise ValueError(
                f"el nivel {nivel} mide {lado} y la textura espera {esperado}: "
                f"la cadena de mips no encaja y el resto del nivel quedaría negro"
            )
        rgba = np.ones((FACES, lado, lado, 4), dtype=np.float16)
        # **Se recorta ANTES de convertir.** La textura es RGBA16F y el mayor
        # finito que cabe en float16 es 65.504; un sol HDR de 1e5 W/sr/m² —que
        # es un valor corriente en un `.hdr` de exterior— se convierte a `inf`
        # sin aviso. Y `inf` no se queda en su téxel: la convolución del difuso
        # promedia el hemisferio entero, así que un solo téxel infinito deja la
        # cara completa en `inf`, el shader multiplica por el albedo y sale
        # `nan`, que en la mayoría de GPUs se dibuja NEGRO. O sea: el síntoma de
        # un entorno demasiado brillante era un objeto completamente oscuro.
        rgba[..., :3] = np.clip(data, -FLOAT16_MAX, FLOAT16_MAX).astype(np.float16)
        self._gfx.write_texture(texture, rgba, mip_level=nivel, size=(lado, lado, FACES))

    @staticmethod
    def black(gfx) -> EnvironmentMap:
        """El entorno apagado, 1×1 por cara. El respaldo del feature sin IBL.

        No es un caso especial en el shader: es el mismo camino con ceros, igual
        que el clustering sin rejilla usa una de 1×1×1. Un `if` por fragmento
        para saltarse una lectura de textura de 1 téxel costaría más que la
        lectura.
        """
        return EnvironmentMap(
            gfx,
            np.zeros((FACES, 1, 1, 3), dtype=np.float32),
            size=1,
            env_size=1,
            specular_size=1,
            mips=1,
        )
