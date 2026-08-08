"""Materiales: texturas array por clases de tamaño e índice por instancia (L3).

Es la **opción A** del diseño (docs/design/textures-v1.md §1): una textura array
2D con un índice de capa por instancia, de modo que N materiales cuestan **un
draw**, no N.

Tres decisiones vienen con número del panel y no son negociables aquí:

- **Clases de tamaño, no reescalado uniforme.** Reescalar dieciséis materiales
  de mezcla realista a 2048² costó **512,6 MiB** de RSS; un array por clase de
  tamaño, **129,9 MiB**. 3,94×, reproducible a 0,4 MiB. Una textura array tiene
  un solo tamaño y un solo formato, así que la clase es la tupla
  ``(ancho, alto, formato, niveles)`` y no hay forma de esquivarlo.
- **El índice es u32.** No hay ``UINT8``/``UINT16`` en ``VertexFormat`` y
  ``write_buffer`` exige múltiplo de 4: una columna u8 falla en 3 de cada 4
  recuentos de entidades.
- **La subida va troceada.** Una 2048² RGBA8 cuesta 4,6 ms dentro de un frame
  real contra un presupuesto de render de 1,5 ms. Trocear sale casi gratis
  (+4 % con K=16).

El índice que viaja por instancia es **lógico**, y la tabla que traduce
lógico → ``(clase, capa)`` vive en un storage buffer que el fragment shader lee.
La indirección no es gratuita, pero paga dos cosas que valen más: una textura
que cambia de tamaño en caliente mueve su capa sin tocar una sola columna del
ECS, y el índice que el juego escribe en sus entidades es estable para siempre.
"""

from dataclasses import dataclass

import numpy as np

from engine.assets.images import COOKED_BC1
from engine.core.log import get_logger
from engine.rhi import (
    AddressMode,
    BufferUsage,
    FilterMode,
    SamplerDesc,
    TextureFormat,
    TextureUsage,
)

_log = get_logger("render.materials")

# Cuántas clases de tamaño pueden convivir. Cada una es un binding de textura
# array y una rama del `switch` del shader, así que el número está en el WGSL:
# subirlo es tocar el shader, no solo esta constante.
MAX_SIZE_CLASSES = 4

# Capas iniciales de una clase recién creada. Crecer duplica y **re-sube todas
# las capas**, porque una textura array no se redimensiona.
INITIAL_LAYERS = 4

# Techo de capas por clase. El límite del adaptador es 2048 (medido por el
# panel); esto es el techo del motor, muy por debajo, para que quedarse sin
# capas sea un error legible y no un fallo de creación de textura.
MAX_LAYERS = 256

# Presupuesto de subida por frame. Sale de trocear una 2048² RGBA8 (16,8 MB) en
# ~16 trozos, que es la K con la que el panel midió +4 % de sobrecoste.
MAX_UPLOAD_BYTES_PER_FRAME = 1 << 20

# Valor de tabla de un material que todavía no tiene capa. La clase queda fuera
# de rango a propósito: el `default` del switch del shader la pinta de blanco,
# que es el mismo aspecto que una malla sin material. Un magenta chillón sería
# más «visible», pero este estado es el NORMAL durante los primeros frames de
# una carga asíncrona, y avisar de lo normal enseña a ignorar los avisos.
SIN_RESOLVER = np.uint32(0xFFFF0000)

_FORMATO_RHI = {COOKED_BC1: TextureFormat.BC1_RGBA_UNORM}


class MaterialError(RuntimeError):
    """No se puede dar capa a un material (clases agotadas, techo de capas)."""


@dataclass(slots=True)
class _Slot:
    """Un material del juego: su textura y dónde acabó viviendo."""

    handle: object  # Handle[TextureAsset] o None
    asset: object = None  # el TextureAsset ya publicado
    version: int = -1  # versión del handle ya colocada
    clase: int = -1
    capa: int = -1


@dataclass(slots=True)
class _Ocupante:
    """Quién vive en una capa y **con qué asset**.

    El asset se guarda aquí y no se lee del slot al re-subir. La diferencia
    parece cosmética y no lo es: un slot que se recarga cambiando de tamaño ya
    tiene su asset NUEVO cuando la clase vieja crece, así que leerlo del slot
    re-subía un asset de otro tamaño dentro del array viejo. Con el asset
    anclado a la capa, lo que se re-sube es por construcción lo que estaba.
    """

    slot: int
    asset: object


@dataclass(slots=True)
class _Clase:
    """Un array de textura y las capas que ha repartido."""

    key: tuple
    texture: object
    capacity: int
    ocupantes: list[_Ocupante | None]  # por capa; None = capa liberada


@dataclass(slots=True)
class _Subida:
    """Una subida en curso, troceada por franjas de filas de bloque."""

    texture: object
    datos: np.ndarray  # uint8 1-D, vista del memmap del .mtex
    nivel: int
    capa: int
    ancho: int  # del nivel, alineado a bloque
    alto: int
    bytes_por_fila: int  # una fila de BLOQUES
    filas: int  # filas de bloque totales
    hechas: int = 0


class MaterialTable:
    """Reparte capas de textura array y mantiene la tabla que el shader lee.

    Uso::

        materiales = MaterialTable(gfx)
        piedra = materiales.add(assets.load("texturas/piedra.tga"))
        world.spawn(Pos(...), Material(slot=piedra))

    ``sync()`` lo llama la feature de render dentro de ``extract``: es donde hay
    un frame abierto y donde el presupuesto de bytes por frame tiene sentido.
    """

    __slots__ = (
        "_budget",
        "_clases",
        "_dummy",
        "_generation",
        "_gfx",
        "_pbr_buf",
        "_pbr_cpu",
        "_pbr_sucia",
        "_pendientes",
        "_por_colocar",
        "_sampler",
        "_slots",
        "_tabla_buf",
        "_tabla_cpu",
        "_tabla_sucia",
        "uploads",
    )

    def __init__(
        self, gfx, *, sampler=None, budget_bytes: int = MAX_UPLOAD_BYTES_PER_FRAME
    ) -> None:
        self._gfx = gfx
        self._budget = budget_bytes
        self._slots: list[_Slot] = []
        self._clases: list[_Clase | None] = [None] * MAX_SIZE_CLASSES
        self._pendientes: list[_Subida] = []
        self._por_colocar: list[int] = []
        self._generation = 0
        self._tabla_sucia = True
        self.uploads = 0
        # Los slots de clase vacíos necesitan un recurso igualmente: un bind
        # group no admite huecos. Una 1×1 de una capa cuesta 4 bytes y evita
        # tener que recrear el layout cuando aparece la primera clase real.
        self._dummy = gfx.create_texture(
            width=1,
            height=1,
            format=TextureFormat.RGBA8_UNORM,
            usage=TextureUsage.SAMPLED | TextureUsage.COPY_DST,
            array_layers=1,
            label="material-vacio",
        )
        gfx.write_texture(
            self._dummy,
            np.full(4, 255, dtype=np.uint8),
            bytes_per_row=4,
            size=(1, 1, 1),
        )
        self._sampler = (
            sampler
            if sampler is not None
            else gfx.create_sampler(
                SamplerDesc(
                    filter=FilterMode.LINEAR,
                    mip_filter=FilterMode.LINEAR,
                    address_u=AddressMode.REPEAT,
                    address_v=AddressMode.REPEAT,
                )
            )
        )
        self._tabla_cpu = np.full(16, SIN_RESOLVER, dtype=np.uint32)
        self._tabla_buf = gfx.create_buffer(
            size=self._tabla_cpu.nbytes,
            usage=BufferUsage.STORAGE | BufferUsage.COPY_DST,
            label="tabla-materiales",
        )
        # Tabla PARALELA de parámetros PBR: `(metalicidad, rugosidad, declarado,
        # relleno)` por material lógico. Va aparte y no dentro del `u32` de
        # `clase|capa` por dos razones, y ninguna es de espacio:
        #
        # 1. Las dos entradas tienen **vidas distintas**. La de `clase|capa` la
        #    reescribe `sync()` cada vez que una textura termina de cargar o
        #    cambia de tamaño en caliente; la de PBR la pone el juego una vez.
        #    Compartir palabra significa que recolocar una textura pisa el
        #    material, y eso es un fallo que solo aparece con carga asíncrona.
        # 2. `clase|capa` es **derivado** (lo calcula la tabla) y el PBR es
        #    **declarado** (lo dice el juego). Mezclarlos borra esa frontera.
        #
        # Cuesta 16 B por material: 256 B para los dieciséis del criterio.
        self._pbr_cpu = np.zeros((16, 4), dtype=np.float32)
        self._pbr_buf = gfx.create_buffer(
            size=self._pbr_cpu.nbytes,
            usage=BufferUsage.STORAGE | BufferUsage.COPY_DST,
            label="tabla-materiales-pbr",
        )
        self._pbr_sucia = True

    # -- registro ----------------------------------------------------------

    def add(self, texture=None) -> int:
        """Registra un material y devuelve su índice **lógico**, estable.

        ``texture`` es un ``Handle`` de asset (lo normal, todavía cargando), un
        ``TextureAsset`` ya listo, o ``None`` para un material sin textura.
        """
        slot = len(self._slots)
        handle = texture if hasattr(texture, "snapshot") else None
        entrada = _Slot(handle=handle)
        if handle is None and texture is not None:
            if not hasattr(texture, "levels"):
                raise MaterialError(
                    f"material {slot}: se esperaba un Handle o un TextureAsset, "
                    f"y llegó {type(texture).__name__}"
                )
            entrada.asset = texture
            entrada.version = 0
        self._slots.append(entrada)
        if slot >= len(self._tabla_cpu):
            crecida = np.full(len(self._tabla_cpu) * 2, SIN_RESOLVER, dtype=np.uint32)
            crecida[: len(self._tabla_cpu)] = self._tabla_cpu
            self._tabla_cpu = crecida
            self._tabla_buf = self._gfx.create_buffer(
                size=crecida.nbytes,
                usage=BufferUsage.STORAGE | BufferUsage.COPY_DST,
                label="tabla-materiales",
            )
            # Las dos tablas crecen **juntas**: el shader las indexa con el
            # mismo `slot`, y una que se quede corta es una lectura fuera de
            # rango en el fragment, no un error que alguien vea.
            pbr_crecida = np.zeros((len(crecida), 4), dtype=np.float32)
            pbr_crecida[: len(self._pbr_cpu)] = self._pbr_cpu
            self._pbr_cpu = pbr_crecida
            self._pbr_buf = self._gfx.create_buffer(
                size=pbr_crecida.nbytes,
                usage=BufferUsage.STORAGE | BufferUsage.COPY_DST,
                label="tabla-materiales-pbr",
            )
            self._pbr_sucia = True
            # El buffer es OTRO objeto: quien tenga un bind group con el
            # anterior está apuntando a memoria que ya no se actualiza.
            self._generation += 1
        self._tabla_sucia = True
        # La colocación NO ocurre aquí, ni siquiera con el asset ya en la mano:
        # colocar de uno en uno obliga a adivinar cuántas capas tendrá la clase,
        # y adivinar mal cuesta caro (ver `_capacidad_para`). En `sync` se coloca
        # el lote entero y el tamaño se sabe en vez de estimarse.
        if entrada.asset is not None:
            self._por_colocar.append(slot)
        return slot

    def __len__(self) -> int:
        return len(self._slots)

    @property
    def generation(self) -> int:
        """Cambia cuando los recursos dejan de ser los mismos objetos.

        El consumidor compara este número para saber si su bind group sigue
        siendo válido. Sin él, crecer un array dejaba el bind group apuntando a
        la textura vieja: no hay error, solo materiales que se quedan
        congelados en su versión anterior.
        """
        return self._generation

    @property
    def arrays(self) -> tuple:
        """Los ``MAX_SIZE_CLASSES`` arrays, con relleno para los slots vacíos."""
        return tuple(c.texture if c is not None else self._dummy for c in self._clases)

    @property
    def table(self):
        return self._tabla_buf

    @property
    def pbr_table(self):
        """El buffer con los parámetros PBR **por material**."""
        return self._pbr_buf

    def set_pbr(self, slot: int, params=None) -> None:
        """Declara metalicidad y rugosidad de un material. `None` los quita.

        Un material sin declarar cae en los parámetros de escena de la feature,
        que es el comportamiento de antes de que esto existiera: los dieciséis
        materiales de una escena no tienen por qué querer los suyos, y obligar a
        declararlos todos convertiría una mejora en una migración.
        """
        if not 0 <= slot < len(self._slots):
            raise MaterialError(f"material {slot} no registrado: hay {len(self._slots)}")
        if params is None:
            self._pbr_cpu[slot] = 0.0
        else:
            self._pbr_cpu[slot, 0] = params.metallic
            self._pbr_cpu[slot, 1] = params.roughness
            self._pbr_cpu[slot, 2] = 1.0  # declarado
            self._pbr_cpu[slot, 3] = 0.0
        self._pbr_sucia = True

    def pbr_of(self, slot: int):
        """Lo declarado para un material, o `None`. Para tests y depuración."""
        from engine.render.pbr import PbrParams

        if not 0 <= slot < len(self._slots) or self._pbr_cpu[slot, 2] < 0.5:
            return None
        return PbrParams(
            metallic=float(self._pbr_cpu[slot, 0]), roughness=float(self._pbr_cpu[slot, 1])
        )

    @property
    def sampler(self):
        return self._sampler

    @property
    def pending_uploads(self) -> int:
        return len(self._pendientes)

    def layer_of(self, slot: int) -> tuple[int, int]:
        """``(clase, capa)`` de un material. ``(-1, -1)`` si aún no tiene."""
        s = self._slots[slot]
        return s.clase, s.capa

    # -- colocación --------------------------------------------------------

    @staticmethod
    def _key_de(asset) -> tuple:
        """La clase de tamaño de un asset.

        Es la tupla completa y no solo el lado: una textura array tiene **un**
        tamaño, **un** formato y **un** número de niveles, así que un albedo BC1
        y uno RGBA8 de 512² no pueden compartir array por mucho que midan igual.
        """
        return (asset.width, asset.height, asset.format, asset.mip_levels)

    def _capacidad_para(self, key: tuple) -> int:
        """Capas con las que nace una clase: **las que ya se sabe que va a
        necesitar**, no una constante.

        Aquí está el número más caro que ha dado esta fase. Naciendo con 4 capas
        y duplicando, subir 16 texturas de 512² costó **137,7 MiB** de RSS para
        21,3 MiB de téxeles (6,8×); naciendo con las 16, **21,6 MiB** — o sea,
        los téxeles y nada más. El residuo **no se recupera**: ``destroy``
        devolvió 0,0 MiB al proceso en las tres variantes medidas, así que cada
        recreación deja su huella para siempre. Contar es gratis y adivinar
        cuesta 6,4×.

        La clase que se está creando es nueva, así que **ningún** slot puede
        estar ya colocado en ella: cuentan todos los que traen esa key, incluidos
        los que ahora mismo ocupan una capa de OTRA clase porque se están
        recargando con otro tamaño. Filtrar por ``clase < 0`` los dejaba fuera y
        la patología volvía por la puerta de la recarga — medido: 16 materiales
        recargados a otro tamaño creaban la clase tres veces (4, 8 y 16 capas)
        contra una sola vez si son nuevos, y **+26,2 MiB** de RSS que ``close()``
        no devuelve.
        """
        esperados = sum(
            1 for s in self._slots if s.asset is not None and self._key_de(s.asset) == key
        )
        return max(min(esperados, MAX_LAYERS), INITIAL_LAYERS)

    def _clase_para(self, asset) -> int:
        """Índice de la clase de tamaño de un asset, creándola si hace falta."""
        key = self._key_de(asset)
        for i, clase in enumerate(self._clases):
            if clase is not None and clase.key == key:
                return i
        for i, clase in enumerate(self._clases):
            if clase is None:
                self._clases[i] = self._crear_clase(key, self._capacidad_para(key))
                self._generation += 1
                return i
        vivas = [c.key for c in self._clases if c is not None]
        raise MaterialError(
            f"no caben más clases de tamaño: {key} sería la {MAX_SIZE_CLASSES + 1}. "
            f"Vivas: {vivas}. Unifica tamaños o sube MAX_SIZE_CLASSES (y el switch del shader)."
        )

    def _crear_clase(self, key: tuple, capas: int) -> _Clase:
        ancho, alto, formato, mips = key
        textura = self._gfx.create_texture(
            width=ancho,
            height=alto,
            format=_FORMATO_RHI.get(formato, TextureFormat.RGBA8_UNORM),
            usage=TextureUsage.SAMPLED | TextureUsage.COPY_DST,
            mip_levels=mips,
            array_layers=capas,
            label=f"materiales-{ancho}x{alto}-f{formato}",
        )
        return _Clase(key=key, texture=textura, capacity=capas, ocupantes=[])

    def _crecer_clase(self, indice: int) -> None:
        """Duplica las capas. **Re-sube todo lo que había**, porque una textura
        array no se redimensiona y la nueva nace vacía.

        Es **transaccional**: la textura nueva no se publica, la vieja no se
        destruye y las subidas en vuelo no se descartan hasta que todo lo que
        había está re-encolado. La versión anterior publicaba la clase nueva
        —vacía— antes del bucle, así que un fallo a mitad dejaba en **negro
        permanente** a materiales que nadie había tocado, con `pending_uploads`
        a cero, la textura vieja filtrada y un único log ERROR que nombraba al
        material equivocado.
        """
        vieja = self._clases[indice]
        if vieja.capacity >= MAX_LAYERS:
            raise MaterialError(
                f"la clase {vieja.key} llegó al techo de {MAX_LAYERS} capas del motor"
            )
        # `min` con el techo, no `capacity * 2 > MAX_LAYERS: raise`. Con la
        # capacidad inicial contada del lote, una clase que nazca con 129 capas
        # no es potencia de dos: la comprobación anterior la dejaba **clavada**
        # ahí (258 > 256) y el mensaje culpaba a un techo de 256 que no era el
        # que se estaba aplicando. El techo efectivo dependía del primer lote.
        nueva = self._crear_clase(vieja.key, min(vieja.capacity * 2, MAX_LAYERS))
        nueva.ocupantes = list(vieja.ocupantes)
        pendientes_nuevas: list[_Subida] = []
        for capa, ocupante in enumerate(nueva.ocupantes):
            # None es una capa liberada por un material que cambió de tamaño: no
            # tiene asset que re-subir. Y el asset sale del OCUPANTE, no del
            # slot: el slot puede tener ya el asset nuevo de otro tamaño.
            if ocupante is not None:
                pendientes_nuevas.extend(self._subidas_de(nueva.texture, ocupante.asset, capa))
        # A partir de aquí ya no puede fallar nada: se publica.
        self._clases[indice] = nueva
        # Las subidas en vuelo apuntaban a la textura vieja: seguir con ellas
        # escribiría en un recurso que ya nadie muestrea, y el material se
        # quedaría en negro sin un solo error.
        self._pendientes = [p for p in self._pendientes if p.texture is not vieja.texture]
        self._pendientes.extend(pendientes_nuevas)
        vieja.texture.destroy()
        self._generation += 1
        _log.info(
            "clase %s crecida a %d capas (re-subiendo %d)",
            nueva.key,
            nueva.capacity,
            sum(1 for o in nueva.ocupantes if o is not None),
        )

    def _colocar(self, slot: int, asset) -> None:
        """Asigna clase y capa a un material y encola su subida."""
        entrada = self._slots[slot]
        clase_idx = self._clase_para(asset)
        clase = self._clases[clase_idx]
        # Si ya tenía capa en ESTA clase, se reutiliza: una recarga en caliente
        # del mismo tamaño no debe consumir una capa nueva cada vez (con 4
        # capas iniciales, cinco guardados se comían el array entero).
        if entrada.clase == clase_idx and entrada.capa >= 0:
            capa = entrada.capa
            clase.ocupantes[capa] = _Ocupante(slot=slot, asset=asset)
        else:
            # Crecer ANTES de liberar. Al revés, una clase que ya no puede
            # crecer se llevaba por delante la capa vieja del material antes de
            # descubrirlo: el material se quedaba blanco y encima perdía su
            # sitio anterior, que seguía siendo válido.
            if len(clase.ocupantes) >= clase.capacity:
                self._crecer_clase(clase_idx)
                clase = self._clases[clase_idx]
            self._liberar(slot)
            capa = len(clase.ocupantes)
            clase.ocupantes.append(_Ocupante(slot=slot, asset=asset))
        entrada.clase, entrada.capa = clase_idx, capa
        entrada.asset = asset
        self._tabla_cpu[slot] = np.uint32((clase_idx << 16) | capa)
        self._tabla_sucia = True
        self._encolar(clase.texture, asset, capa)

    def _liberar(self, slot: int) -> None:
        """Suelta la capa anterior de un material que cambió de clase.

        La capa no se reutiliza: compactar obligaría a reescribir los índices de
        todos los materiales por encima, y el número de recargas con cambio de
        tamaño en una sesión es pequeño. Queda declarado como fuga acotada por
        ``MAX_LAYERS``.
        """
        entrada = self._slots[slot]
        if entrada.clase < 0:
            return
        clase = self._clases[entrada.clase]
        if clase is not None and 0 <= entrada.capa < len(clase.ocupantes):
            clase.ocupantes[entrada.capa] = None
        entrada.clase = entrada.capa = -1

    def _subidas_de(self, textura, asset, capa: int) -> list[_Subida]:
        """Parte una textura en subidas por nivel. **No toca el estado.**

        Construir y encolar están separados porque construir puede fallar
        (`MaterialError`) y encolar no: es lo que permite que ``_crecer_clase``
        prepare todas las re-subidas antes de publicar nada.
        """
        formato = textura.format
        bh = formato.block_height
        bw = formato.block_width
        salida: list[_Subida] = []
        for nivel in range(asset.mip_levels):
            ancho = max(asset.width >> nivel, 1)
            alto = max(asset.height >> nivel, 1)
            # El tamaño FÍSICO de un nivel en un formato de bloque es múltiplo
            # de bloque aunque el lógico no lo sea: un nivel 2×2 de BC1 ocupa un
            # bloque entero, y declarar el extent lógico falla con «Copy width
            # is not a multiple of block width».
            ancho_fisico = ((ancho + bw - 1) // bw) * bw
            alto_fisico = ((alto + bh - 1) // bh) * bh
            bpr = formato.row_bytes(ancho_fisico)
            filas = max(alto_fisico // bh, 1)
            datos = asset.levels[nivel]
            esperado = bpr * filas
            if datos.nbytes != esperado:
                raise MaterialError(
                    f"nivel {nivel} de {asset.width}x{asset.height}: el cocinado trae "
                    f"{datos.nbytes} B y la GPU espera {esperado} ({bpr} B/fila × {filas})"
                )
            salida.append(
                _Subida(
                    texture=textura,
                    datos=datos,
                    nivel=nivel,
                    capa=capa,
                    ancho=ancho_fisico,
                    alto=alto_fisico,
                    bytes_por_fila=bpr,
                    filas=filas,
                )
            )
        return salida

    def _encolar(self, textura, asset, capa: int) -> None:
        self._pendientes.extend(self._subidas_de(textura, asset, capa))

    # -- por frame ---------------------------------------------------------

    def sync(self) -> int:
        """Coloca lo que haya llegado y sube lo pendiente. Devuelve bytes.

        Se llama desde ``extract``. El presupuesto es por frame y **se respeta
        aunque queden subidas a medias**: una textura a medio subir se ve
        incompleta un frame, que es infinitamente mejor que un tirón de 4,6 ms.
        """
        # PRIMERA pasada: recoger lo publicado, **sin colocar nada**. La
        # separación es la que permite dimensionar cada clase por el lote
        # entero en vez de por el primer material que llega, y eso vale 6,4× de
        # RSS (ver `_capacidad_para`). Con una sola pasada, el primero crea la
        # clase con la capacidad mínima y los quince siguientes la hacen crecer
        # cuatro veces.
        nuevos = list(self._por_colocar)
        self._por_colocar.clear()
        for slot, entrada in enumerate(self._slots):
            if entrada.handle is None:
                continue
            asset, version = entrada.handle.snapshot()
            if asset is None or version == entrada.version:
                continue
            entrada.version = version
            entrada.asset = asset
            nuevos.append(slot)

        # SEGUNDA pasada: colocar, ya con todos los tamaños del lote a la vista.
        for slot in nuevos:
            try:
                self._colocar(slot, self._slots[slot].asset)
            except MaterialError as exc:
                # Con el frame abierto: un raise aquí mata el proceso, y como
                # la versión ya está consumida el fallo no se repite cada frame.
                self._tabla_cpu[slot] = SIN_RESOLVER
                self._tabla_sucia = True
                _log.error("material %d sin capa: %s", slot, exc)

        escritos = 0
        gfx = self._gfx
        while self._pendientes and escritos < self._budget:
            subida = self._pendientes[0]
            restantes = subida.filas - subida.hechas
            cabe = max((self._budget - escritos) // subida.bytes_por_fila, 1)
            filas = min(restantes, cabe)
            inicio = subida.hechas * subida.bytes_por_fila
            trozo = subida.datos[inicio : inicio + filas * subida.bytes_por_fila]
            bh = subida.texture.format.block_height
            try:
                gfx.write_texture(
                    subida.texture,
                    trozo,
                    bytes_per_row=subida.bytes_por_fila,
                    mip_level=subida.nivel,
                    origin=(0, subida.hechas * bh, subida.capa),
                    size=(subida.ancho, filas * bh, 1),
                )
            except Exception as exc:
                # Esto corre con el FRAME ABIERTO y `Engine.step` no envuelve
                # `extract` en try/except: dejar subir la excepción mata el
                # proceso. Y como la subida solo se saca de la cola al
                # completarse, una que falle se reintentaría en **todos** los
                # frames siguientes: no es un frame perdido, es el bucle de
                # render muerto para siempre. Se descarta la culpable y se
                # sigue; la capa se queda a medio subir, que es visible pero
                # recuperable con la siguiente recarga.
                self._pendientes.pop(0)
                _log.error(
                    "subida descartada (nivel %d, capa %d): %s", subida.nivel, subida.capa, exc
                )
                continue
            escritos += trozo.nbytes
            subida.hechas += filas
            if subida.hechas >= subida.filas:
                self._pendientes.pop(0)
                self.uploads += 1

        if self._tabla_sucia:
            gfx.write_buffer(self._tabla_buf, self._tabla_cpu)
            escritos += self._tabla_cpu.nbytes
            self._tabla_sucia = False
        if self._pbr_sucia:
            gfx.write_buffer(self._pbr_buf, self._pbr_cpu)
            escritos += self._pbr_cpu.nbytes
            self._pbr_sucia = False
        return escritos

    def close(self) -> None:
        for i, clase in enumerate(self._clases):
            if clase is not None:
                clase.texture.destroy()
                self._clases[i] = None
        self._pendientes.clear()
        if self._dummy is not None:
            self._dummy.destroy()
            self._dummy = None
