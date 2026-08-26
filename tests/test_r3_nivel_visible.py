"""Criterio `R3` de la Fase 21: el nivel se ve, y se ve lo que es.

**Se lee el buffer de PROFUNDIDAD, no el de color.** Con un `clear_value` de alfa
1,0 —todos los del repositorio— «píxeles no nulos» vale 100 % dibuje lo que
dibuje, así que un criterio montado sobre el color pasa con la pantalla en negro.
Leer profundidad exigió una segunda enmienda a la RHI, medida y documentada allí.

## Lo que la medida le cambió al criterio

El diseño pedía tres brazos, y **dos de los tres no arbitran** sobre el control
que él mismo exige —un triángulo gigante donde está el nivel—. Medido:

| rama | cobertura | bins del histograma | saltos internos |
|---|---|---|---|
| el nivel | 51,54 % | 24/24 | **1,0647 %** |
| cámara al cielo | 0,00 % | — | — |
| un triángulo gigante | **69,55 %** | 22/24 | **0,0000 %** |

- La **cobertura no separa**: el triángulo cubre *más* que el nivel. El diseño ya
  lo avisaba y por eso pedía el segundo control; la medida lo confirma.
- Las **modas del histograma tampoco**: 24/24 contra 22/24. Un plano visto en
  perspectiva recede suave y llena el histograma igual de ancho que un nivel. La
  condición (b) tal como estaba escrita no distingue nada.
- Lo que separa son los **saltos internos de profundidad**: las paredes, el
  voladizo y los bordes de plataforma producen discontinuidades, y un plano no
  tiene ninguna. Sale **1,0647 % contra 0,0000 %** — separación contra un cero
  exacto, que es lo que la geometría obliga y no una diferencia de grado.

«Internos» significa **con los dos vecinos escritos**. La silueta —donde el
vecino es cielo— la tienen las dos ramas, así que contarla mete en el número
justo lo que no distingue: sin excluirla, la separación baja de ∞ a ×2,63.
"""

import numpy as np
import pytest

from engine.assets import MeshAsset, import_materials, parse_glb
from engine.render import (
    LevelFeature,
    MaterialTable,
    RenderDestination,
    look_at,
    perspective,
)
from engine.render.materials import register_gltf_materials
from engine.rhi import ColorAttachment, DepthAttachment, TextureFormat, TextureUsage

LADO = 256

#: `far` de 120 m y no de 200. No es cosmético: con 200 el nivel entero cae en
#: `z ∈ [0,9960, 0,9988]` —el 0,3 % del rango— y cualquier estadístico de la
#: profundidad mide la proyección en vez de la escena.
FAR = 120.0
NEAR = 1.0

#: Cobertura mínima de profundidad. Sana **51,54 %**, cámara al cielo **0 %**.
#: 25 % cae en medio de la banda: ×2,06 por debajo de lo sano y por encima de un
#: cero exacto.
#:
#: **Este brazo no caza el triángulo gigante** —cubre 69,55 %, más que el nivel—
#: y eso está atado abajo. Lo que caza es «no se dibujó nada».
COBERTURA_MINIMA = 0.25

#: Fracción mínima de vecinos escritos con un salto de profundidad. Sana
#: **1,0647 %**; un plano da **0,0000 %** por geometría, no por poco margen.
#: 0,25 % deja ×4,26 por debajo de lo sano.
SALTOS_MINIMOS = 0.0025

#: Qué cuenta como salto. 0,002 en `z` de recorte a esta proyección son unos
#: 20 cm a la distancia del nivel: por encima del ruido de cuantización y por
#: debajo de la altura de un escalón.
SALTO_MINIMO_Z = 0.002


def _vista(eye, target):
    return look_at(
        np.array(eye, dtype=np.float32),
        np.array(target, dtype=np.float32),
        np.array([0.0, 1.0, 0.0], dtype=np.float32),
    ) @ perspective(np.radians(60.0), 1.0, NEAR, FAR)


#: La cámara que ve el nivel, y la del control.
#:
#: La del cielo **no apunta exactamente al +Y del mundo**: ahí la base de la
#: vista degenera y `look_to` lanza, que es lo correcto —existe para no emitir el
#: NaN silencioso que dejaba la pantalla negra con el motor creyendo que dibujó—.
#: Un control tiene que ejercer el camino normal, no el degenerado.
VISTA_DEL_NIVEL = ((20.0, 26.0, -14.0), (20.0, 1.0, 18.0))
VISTA_AL_CIELO = ((20.0, 12.0, 20.0), (26.0, 60.0, 20.0))


def _perfil(z: np.ndarray) -> dict:
    """Cobertura, rango y saltos internos del buffer de profundidad."""
    escrito = z < 1.0
    cobertura = float(escrito.mean())
    if not escrito.any():
        return {"cobertura": 0.0, "saltos": 0.0, "bins": 0, "z_min": 1.0, "z_max": 1.0}

    dentro_h = escrito[:, :-1] & escrito[:, 1:]
    dentro_v = escrito[:-1, :] & escrito[1:, :]
    gh = np.abs(np.diff(z, axis=1))[dentro_h]
    gv = np.abs(np.diff(z, axis=0))[dentro_v]
    internos = np.concatenate([gh, gv])
    saltos = float((internos > SALTO_MINIMO_Z).mean()) if internos.size else 0.0

    valores = z[escrito]
    histograma, _ = np.histogram(valores, bins=24)
    return {
        "cobertura": cobertura,
        "saltos": saltos,
        "bins": int((histograma >= 0.01 * valores.size).sum()),
        "z_min": float(valores.min()),
        "z_max": float(valores.max()),
    }


@pytest.fixture(scope="module")
def gfx():
    from engine.platform import Window, WindowConfig
    from engine.rhi import create_graphics_context

    with (
        Window(WindowConfig(title="test-r3", width=320, height=240)) as window,
        create_graphics_context(window) as ctx,
    ):
        yield ctx


@pytest.fixture(scope="module")
def escena(gfx):
    """El nivel del slice, el de verdad. Cargado una vez para todo el módulo."""
    from games.plataformas.cocinar_nivel import DESTINO

    if not DESTINO.exists():
        pytest.skip(f"falta {DESTINO}: cocina el nivel primero")
    datos = DESTINO.read_bytes()
    # **El nivel ESTÁTICO, sin los nodos marcados**, igual que lo carga el
    # producto. Desde el subsistema 79 el `.glb` trae también la plataforma
    # móvil como nodo propio, y fundirla aquí con `import_glb` metía sus 32
    # triángulos en el nivel que `R3` dibuja: geometría fantasma en el camino de
    # render, con el framebuffer cambiado y los recuentos de color desplazados.
    #
    # Es el mismo defecto que se comió el slice, en el otro consumidor del
    # asset. Se arregló uno y se dejó éste.
    from games.plataformas.cocinar_nivel import MARCA_MOTOR

    from engine.assets import import_instances, import_scene

    malla = import_instances(datos, [n for n in import_scene(datos) if not n.marked(MARCA_MOTOR)])
    gltf, _ = parse_glb(datos)
    materiales = import_materials(gltf)

    tabla = MaterialTable(gfx)
    slots = register_gltf_materials(tabla, materiales, used=malla.materials_used)
    feature = LevelFeature(gfx, malla, tabla, slots)
    feature.build(None, RenderDestination.of_color(TextureFormat.RGBA8_UNORM))

    color = gfx.create_texture(
        width=LADO,
        height=LADO,
        format=TextureFormat.RGBA8_UNORM,
        usage=TextureUsage.RENDER_TARGET | TextureUsage.COPY_SRC,
        label="r3-color",
    )
    depth = gfx.create_texture(
        width=LADO,
        height=LADO,
        format=TextureFormat.DEPTH32_FLOAT,
        usage=TextureUsage.RENDER_TARGET | TextureUsage.COPY_SRC,
        label="r3-depth",
    )

    def pinta(feature_a_pintar, vista):
        feature_a_pintar.set_camera(_vista(*vista))
        frame = gfx.begin_frame()
        assert frame is not None
        feature_a_pintar.extract(frame)
        rp = frame.render_pass(
            colors=(ColorAttachment(target=color, clear_value=(0.0, 0.0, 0.0, 1.0)),),
            depth=DepthAttachment(texture=depth, clear_value=1.0),
            label="r3",
        )
        feature_a_pintar.render(rp)
        rp.end()
        frame.finish()
        z = np.frombuffer(gfx.read_texture(depth), dtype=np.float32).reshape(LADO, LADO).copy()
        c = np.frombuffer(gfx.read_texture(color), dtype=np.uint8).reshape(LADO, LADO, 4).copy()
        return z, c

    yield {
        "feature": feature,
        "tabla": tabla,
        "slots": slots,
        "materiales": materiales,
        "malla": malla,
        "pinta": pinta,
    }
    feature.close()
    tabla.close()


@pytest.mark.gpu
@pytest.mark.window
class TestR3:
    def test_el_nivel_se_ve(self, escena) -> None:
        z, _ = escena["pinta"](escena["feature"], VISTA_DEL_NIVEL)
        p = _perfil(z)
        print(
            f"{chr(10)}R3 (a) · cobertura de profundidad {p['cobertura']:.2%} "
            f"(puerta {COBERTURA_MINIMA:.0%}) · z [{p['z_min']:.4f}..{p['z_max']:.4f}]"
        )
        assert p["cobertura"] >= COBERTURA_MINIMA
        # Rango dinámico: con el nivel llenando la pantalla entera, la cobertura
        # dejaría de poder distinguir «se ve el nivel» de «se ve algo».
        assert p["cobertura"] < 0.95, "el nivel tapa toda la pantalla: la cobertura no ejerce"

    def test_el_nivel_tiene_relieve_y_no_es_un_plano(self, escena) -> None:
        z, _ = escena["pinta"](escena["feature"], VISTA_DEL_NIVEL)
        p = _perfil(z)
        print(
            f"{chr(10)}R3 (b) · saltos internos de profundidad {p['saltos']:.4%} "
            f"(puerta {SALTOS_MINIMOS:.2%}) · bins ocupados {p['bins']}/24"
        )
        assert p["saltos"] >= SALTOS_MINIMOS

    def test_control_camara_al_cielo(self, escena) -> None:
        z, _ = escena["pinta"](escena["feature"], VISTA_AL_CIELO)
        p = _perfil(z)
        print(f"{chr(10)}R3 control · al cielo: cobertura {p['cobertura']:.4%}")
        assert p["cobertura"] == 0.0, "mirando al cielo se escribió profundidad"

    def test_control_un_triangulo_gigante_SUSPENDE(self, gfx, escena) -> None:
        """El segundo control, y el que el diseño exigía por una razón medida.

        Un solo triángulo gigante donde está el nivel pasa la cobertura —con
        **más** margen que el nivel— y pasa el recuento de modas. Lo único que
        lo suspende es el brazo de los saltos internos, que en un plano vale
        **cero exacto** porque un plano no tiene discontinuidades de profundidad.
        """
        tri = np.zeros((3, 8), dtype=np.float32)
        tri[:, :3] = [[-60.0, 0.5, -60.0], [-60.0, 0.5, 120.0], [120.0, 0.5, -60.0]]
        tri[:, 4] = 1.0  # normal +Y
        gigante = LevelFeature(
            gfx,
            MeshAsset(vertices=tri, indices=np.arange(3, dtype=np.uint32), submeshes=((0, 3, 0),)),
            escena["tabla"],
            escena["slots"],
        )
        gigante.build(None, RenderDestination.of_color(TextureFormat.RGBA8_UNORM))
        z_tri, _ = escena["pinta"](gigante, VISTA_DEL_NIVEL)
        z_niv, _ = escena["pinta"](escena["feature"], VISTA_DEL_NIVEL)
        pt, pn = _perfil(z_tri), _perfil(z_niv)

        print(
            f"{chr(10)}R3 control · triángulo gigante contra el nivel:"
            f"{chr(10)}    cobertura  {pt['cobertura']:.2%} vs {pn['cobertura']:.2%}  "
            f"-> NO separa (el triángulo cubre MÁS)"
            f"{chr(10)}    bins       {pt['bins']}/24 vs {pn['bins']}/24  -> NO separa"
            f"{chr(10)}    saltos     {pt['saltos']:.4%} vs {pn['saltos']:.4%}  -> SEPARA"
        )
        assert pt["cobertura"] >= COBERTURA_MINIMA, (
            "el triángulo dejó de pasar la cobertura: el ejemplo ya no ilustra por qué "
            "hace falta el segundo brazo"
        )
        assert pt["saltos"] < SALTOS_MINIMOS, "el control no suspende: R3 no arbitra"
        gigante.close()

    def test_los_materiales_reales_cambian_el_framebuffer(self, escena) -> None:
        """(c) Con los materiales forzados a albedo idéntico, restaurarlos cambia.

        Es lo que separa «se ve el nivel» de «se ve el nivel con SUS materiales».
        Sin este brazo, un shader que se dejara el color base pasaría los otros
        dos: la geometría es la misma y la profundidad no depende del material.
        """
        tabla, slots = escena["tabla"], escena["slots"]
        materiales = escena["materiales"]

        _, real = escena["pinta"](escena["feature"], VISTA_DEL_NIVEL)
        for slot in slots:
            if slot >= 0:
                tabla.set_base_color(slot, (0.5, 0.5, 0.5, 1.0))
        _, plano = escena["pinta"](escena["feature"], VISTA_DEL_NIVEL)
        for material, slot in enumerate(slots):
            if slot >= 0:
                tabla.set_base_color(slot, materiales[material].base_color)
        _, restaurado = escena["pinta"](escena["feature"], VISTA_DEL_NIVEL)

        distintos_real = len(np.unique(real.reshape(-1, 4), axis=0))
        distintos_plano = len(np.unique(plano.reshape(-1, 4), axis=0))
        cambio = float((real != plano).any(axis=2).mean())
        print(
            f"{chr(10)}R3 (c) · colores distintos: reales {distintos_real}, "
            f"aplanados {distintos_plano} · píxeles que cambian {cambio:.2%}"
        )
        assert cambio > 0.10, f"aplanar los materiales cambió solo el {cambio:.2%} del framebuffer"
        assert distintos_real > distintos_plano
        assert np.array_equal(real, restaurado), (
            "restaurar los materiales no devolvió el framebuffer original: el estado "
            "de la tabla no es reversible"
        )
