"""Las texturas del glTF: las dos formas de embeber, el JPEG y las clases de tamaño.

Tres partes del subsistema 71 que no son el color base, y las tres tienen un modo
de fallo callado detrás:

- **`bufferView` y `data:`**. El estándar admite las dos y los exportadores usan
  las dos —el `.glb` de Blender embebe por `bufferView`, muchas herramientas web
  escriben `data:`—, así que soportar una y no la otra falla en la mitad de los
  ficheros sin que se pueda saber por qué.
- **El JPEG**. `decode_image` cae en `decode_tga` para todo lo que no sea PNG, y
  TGA no tiene firma que consultar: un JPEG saca «TGA de tipo 255» y manda a
  revisar el fichero equivocado. Está ejecutado abajo.
- **Las clases de tamaño**. Son cuatro y un `.glb` de artista trae más. Sin
  política, `MaterialTable` lanza `MaterialError` al registrar el quinto tamaño y
  el nivel entero no carga por una textura.

Nada de esto necesita GPU: es decodificación y aritmética.
"""

import numpy as np
import pytest

from engine.assets.errors import AssetError
from engine.assets.gltf import import_materials, parse_glb, read_image_bytes
from engine.assets.images import decode_image, decode_tga, resize_rgba, texture_from_rgba
from engine.render import MAX_SIZE_CLASSES, load_gltf_textures, plan_size_classes
from glb_escenas import (
    _png_solido,
    escena_con_jpeg,
    escena_con_texturas,
    escena_con_uri_externa,
)


class TestFormasDeEmbeber:
    def test_las_dos_formas_dan_los_mismos_bytes(self) -> None:
        """`bufferView` y `data:` tienen que ser indistinguibles al salir.

        La escena alterna las dos a propósito: las pares van por `bufferView` y
        las impares por `data:`. Si una sola de las dos rutas funcionara, la
        mitad de las imágenes saldría mal y la otra bien — que es justo el
        síntoma que se lee como «el exportador tiene un bug».
        """
        gltf, binario = parse_glb(escena_con_texturas())
        colores = []
        for i in range(len(gltf["images"])):
            rgba = decode_image(read_image_bytes(gltf, binario, i))
            colores.append(tuple(int(v) for v in rgba[0, 0]))

        rutas = ["bufferView" if "bufferView" in im else "data:" for im in gltf["images"]]
        print(f"{chr(10)}texturas · rutas {rutas} · colores {colores}")
        assert set(rutas) == {"bufferView", "data:"}, "la escena no ejerce las dos rutas"
        # Cada imagen tiene su color: si una ruta devolviera los bytes de otra,
        # saldrían repetidos.
        assert len(set(colores)) == len(colores), f"colores repetidos: {colores}"

    def test_el_contenido_es_el_del_png_y_no_ruido(self) -> None:
        """Que decodifique, no que devuelva algo.

        Un decodificador roto que devolviera ceros también daría un array de la
        forma correcta. Lo que separa es el valor.
        """
        gltf, binario = parse_glb(escena_con_texturas())
        rgba = decode_image(read_image_bytes(gltf, binario, 0))
        assert rgba.shape == (8, 8, 4)
        assert tuple(int(v) for v in rgba[3, 3]) == (255, 20, 90, 255)


class TestElJpeg:
    def test_se_rechaza_por_mimetype_con_un_mensaje_que_dice_qué_hacer(self) -> None:
        gltf, binario = parse_glb(escena_con_jpeg())
        with pytest.raises(AssetError, match="JPEG") as fallo:
            read_image_bytes(gltf, binario, 0)
        mensaje = str(fallo.value)
        print(f"{chr(10)}jpeg · mensaje: {mensaje}")
        assert "PNG" in mensaje, "el mensaje no dice a qué reexportar"

    def test_sin_el_rechazo_el_mensaje_manda_al_fichero_equivocado(self) -> None:
        """El sabotaje, **ejecutado**: qué decía el motor antes de esta fase.

        Es la razón de que el rechazo exista. Los bytes son un JPEG y el error
        habla de TGA, así que quien lo lee va a mirar un formato que no está en
        juego.
        """
        jpeg = b"\xff\xd8\xff\xe0" + b"\x00" * 60
        with pytest.raises(AssetError) as fallo:
            decode_tga(jpeg)
        antes = str(fallo.value)

        with pytest.raises(AssetError) as fallo:
            decode_image(jpeg)
        ahora = str(fallo.value)

        print(f"{chr(10)}jpeg · antes: «{antes}»{chr(10)}     · ahora: «{ahora}»")
        assert "TGA" in antes, "el ejemplo ya no ilustra el fallo que se arregló"
        assert "JPEG" in ahora and "TGA" not in ahora.split(":")[0]


class TestUriExterna:
    def test_se_dice_en_vez_de_intentarlo(self) -> None:
        gltf, binario = parse_glb(escena_con_uri_externa())
        with pytest.raises(AssetError, match="externo") as fallo:
            read_image_bytes(gltf, binario, 0)
        assert "ladrillo.png" in str(fallo.value), "el mensaje no dice qué fichero falta"


class TestClasesDeTamaño:
    def test_cuando_ya_caben_no_se_toca_nada(self) -> None:
        """Reescalar sin necesidad es perder detalle a cambio de cero."""
        tamaños = ((64, 64), (32, 32), (64, 64), (16, 16))
        assert plan_size_classes(tamaños) == tamaños

    def test_cinco_tamaños_caben_en_cuatro_clases(self) -> None:
        gltf, binario = parse_glb(escena_con_texturas())
        materiales = import_materials(gltf)
        pedidos = {
            (decode_image(read_image_bytes(gltf, binario, m.base_color_image)).shape[1])
            for m in materiales
        }
        texturas = load_gltf_textures(gltf, binario, materiales)
        clases = {(t.width, t.height) for t in texturas}

        print(
            f"{chr(10)}clases · el glb pide {len(pedidos)} tamaños {sorted(pedidos)} "
            f"y salen {len(clases)} clases {sorted(clases)}"
        )
        assert len(pedidos) > MAX_SIZE_CLASSES, "el asset no agota las clases: no ejerce nada"
        assert len(clases) <= MAX_SIZE_CLASSES, f"salieron {len(clases)} clases"

    def test_las_clases_mas_usadas_se_quedan_exactas(self) -> None:
        """La mitad del trato que la política elige: lo más usado no se toca."""
        tamaños = [(1024, 1024)] * 4 + [(512, 512)] * 3 + [(2048, 2048)] * 2
        tamaños += [(256, 256), (128, 128)]
        plan = plan_size_classes(tamaños, max_classes=3)
        for pedido, dado in zip(tamaños, plan, strict=True):
            if pedido in ((1024, 1024), (512, 512), (2048, 2048)):
                assert dado == pedido, f"{pedido} era de las más usadas y acabó en {dado}"
        assert len(set(plan)) == 3

    def test_el_limite_declarado_se_cumple_tal_como_se_declara(self) -> None:
        """El caso del docstring de `plan_size_classes`, ejecutado.

        La función declara que una clase más pequeña que todas las
        supervivientes **solo puede ir hacia arriba**, con este ejemplo y estos
        números. Si el comportamiento cambiara, el docstring se quedaría
        mintiendo y nadie se enteraría.
        """
        tamaños = (
            [(2048, 2048)] * 3
            + [(1024, 1024)] * 4
            + [(512, 512)] * 2
            + [(256, 256), (128, 128), (64, 64)]
        )
        plan = plan_size_classes(tamaños, max_classes=4)
        destino = dict(zip(tamaños, plan, strict=True))
        veces_64 = (destino[(64, 64)][0] / 64) ** 2
        veces_128 = (destino[(128, 128)][0] / 128) ** 2
        print(
            f"{chr(10)}clases · 64² -> {destino[(64, 64)]} y 128² -> {destino[(128, 128)]}, "
            f"o sea ×{veces_64:.0f} y ×{veces_128:.0f} píxeles"
        )
        assert set(plan) == {(256, 256), (512, 512), (1024, 1024), (2048, 2048)}
        assert destino[(64, 64)] == (256, 256)
        assert destino[(128, 128)] == (256, 256)


class TestReescalado:
    def test_conserva_el_contenido_y_no_devuelve_basura(self) -> None:
        """Un degradado reducido sigue siendo un degradado.

        La forma correcta y los ceros tienen la misma forma: sin mirar el
        contenido, un reescalado que devolviera un array vacío pasaría.
        """
        origen = np.zeros((64, 64, 4), dtype=np.uint8)
        origen[..., 0] = np.arange(64, dtype=np.uint8)[None, :]
        origen[..., 3] = 255
        chico = resize_rgba(origen, 16, 16)

        assert chico.shape == (16, 16, 4)
        canal = chico[0, :, 0].astype(np.int32)
        assert np.all(np.diff(canal) > 0), f"el degradado dejó de serlo: {canal.tolist()}"
        assert int(canal[0]) < 10 and int(canal[-1]) > 50
        assert np.all(chico[..., 3] == 255), "el alfa se perdió al reescalar"

    def test_el_mismo_tamaño_devuelve_lo_mismo(self) -> None:
        origen = decode_image(_png_solido(8, (10, 200, 30, 255)))
        igual = resize_rgba(origen, 8, 8)
        assert np.array_equal(igual, origen)

    def test_la_cadena_de_mips_llega_hasta_uno(self) -> None:
        asset = texture_from_rgba(decode_image(_png_solido(16, (1, 2, 3, 255))))
        assert asset.mip_levels == 5, asset.mip_levels  # 16, 8, 4, 2, 1
        assert asset.width == 16 and asset.height == 16


class TestGuardasDeImagen:
    """Las tres guardas que `read_accessor` tenía y `read_image_bytes` no.

    Están en el mismo fichero, en la función de al lado, y la primera es
    literalmente el defecto que aquel docstring llama «el peor fallo posible».
    Medido por la revisión adversarial antes del arreglo:

        bufferView del buffer 1  -> 75 B que NO son el PNG, sin error
        byteLength 10x el real   -> 196 B de 10^6 pedidos, sin error
        bufferView negativo      -> otra imagen, sin error
        data: base64 corrupto    -> binascii.Error, no AssetError
    """

    def _glb(self, imagen: dict, binario: bytes = b"") -> bytes:
        import json
        import struct

        gltf = {
            "asset": {"version": "2.0"},
            "images": [imagen],
            "buffers": [{"byteLength": len(binario)}],
            "bufferViews": [
                {"buffer": 0, "byteOffset": 0, "byteLength": len(binario)},
                {"buffer": 1, "byteOffset": 0, "byteLength": len(binario)},
                {"buffer": 0, "byteOffset": 0, "byteLength": len(binario) + 1_000_000},
            ],
        }
        js = json.dumps(gltf).encode("utf-8")
        js += b" " * (-len(js) % 4)
        blob = binario + b"\x00" * (-len(binario) % 4)
        total = 12 + 8 + len(js) + 8 + len(blob)
        return (
            struct.pack("<4sII", b"glTF", 2, total)
            + struct.pack("<I4s", len(js), b"JSON")
            + js
            + struct.pack("<I4s", len(blob), b"BIN\x00")
            + blob
        )

    def test_el_multibuffer_no_devuelve_bytes_de_otro_sitio(self) -> None:
        """El fallo mudo: leía del chunk BIN igualmente y devolvía otra cosa."""
        png = _png_solido(4, (1, 2, 3, 255))
        gltf, binario = parse_glb(self._glb({"bufferView": 1}, png))
        with pytest.raises(AssetError, match="buffer 1"):
            read_image_bytes(gltf, binario, 0)

    def test_un_bufferview_mas_largo_que_el_binario_no_se_recorta_en_silencio(self) -> None:
        """El rebanado de Python recortaba y nadie se enteraba del truncamiento."""
        png = _png_solido(4, (1, 2, 3, 255))
        gltf, binario = parse_glb(self._glb({"bufferView": 2}, png))
        with pytest.raises(AssetError, match="binario tiene"):
            read_image_bytes(gltf, binario, 0)

    @pytest.mark.parametrize("indice", [-1, 99])
    def test_un_bufferview_fuera_de_rango_lo_dice_el_motor(self, indice) -> None:
        """Negativo indexaba desde el final; fuera de rango daba `IndexError`."""
        png = _png_solido(4, (1, 2, 3, 255))
        gltf, binario = parse_glb(self._glb({"bufferView": indice}, png))
        with pytest.raises(AssetError, match="fuera de rango"):
            read_image_bytes(gltf, binario, 0)

    def test_un_data_base64_corrupto_es_un_AssetError(self) -> None:
        """Salía `binascii.Error`, que atraviesa la frontera de `AssetError`."""
        gltf, binario = parse_glb(self._glb({"uri": "data:image/png;base64,@@no-es-base64@@"}))
        with pytest.raises(AssetError, match="base64"):
            read_image_bytes(gltf, binario, 0)

    def test_el_camino_bueno_sigue_funcionando(self) -> None:
        """El control: sin él, las cuatro guardas pasarían rechazándolo todo."""
        png = _png_solido(4, (10, 20, 30, 255))
        gltf, binario = parse_glb(self._glb({"bufferView": 0}, png))
        assert read_image_bytes(gltf, binario, 0)[: len(png)] == png
