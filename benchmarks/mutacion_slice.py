"""Campaña de mutación sobre `tests/test_slice_completo.py`.

Las dos campañas anteriores mutaban un **subsistema**. Esta muta la
**composición**: `games/gargantua/completo.py` no tiene una línea de WGSL ni de
pipeline, solo el cableado de los once subsistemas entre sí. Los defectos
plausibles aquí son de otro tipo —un orden invertido, un uniforme que no se
sube, una fuente equivocada— y son justo los que ningún criterio aislado puede
ver, porque cada subsistema sigue pasando el suyo.

Uso: `.venv\\Scripts\\python.exe -m benchmarks.mutacion_slice docs/salida.json`
"""

from pathlib import Path

from benchmarks.mutacion import Mutacion, campana

RAIZ = Path(__file__).resolve().parent.parent
SLICE = RAIZ / "games" / "gargantua" / "completo.py"

# (id, qué defecto modela, texto viejo, texto nuevo)
_CRUDAS = [
    (
        "C01-picking-antes-que-ui",
        "el clic resuelto contra el mundo antes que contra la interfaz",
        "        comando = self.ui.click(x, y, self.despacho(engine))\n"
        "        if comando:\n"
        "            return comando\n"
        "        self.seleccion = self.picking.pick(int(x), int(y))\n"
        '        return "seleccion"',
        "        self.seleccion = self.picking.pick(int(x), int(y))\n"
        "        comando = self.ui.click(x, y, self.despacho(engine))\n"
        "        if comando:\n"
        "            return comando\n"
        '        return "seleccion"',
    ),
    (
        "C02-clic-sin-picking",
        "el clic fuera de la interfaz que no llega a preguntar al mundo",
        "        self.seleccion = self.picking.pick(int(x), int(y))\n",
        "",
    ),
    (
        "C03-hud-en-escena",
        "el HUD dibujado en la etapa de escena, o sea a través de la curva",
        "        self.hud.stage = RenderStage.POST",
        "        self.hud.stage = RenderStage.SCENE",
    ),
    (
        "C04-audio-sin-cebar",
        "el anillo sin cebar antes de abrir el flujo",
        "        while self.anillo.push(self.mezclador.mezclar()):\n"
        "            pass\n        self.audio.start()",
        "        self.audio.start()",
    ),
    (
        "C05-audio-sin-arrancar",
        "el dispositivo de audio que nunca se abre",
        "        self.audio.start()",
        "        pass",
    ),
    (
        "C06-blit-encima-de-las-mallas",
        "el fondo del raymarcher pintado DESPUÉS de las mallas",
        "            self.raymarch,\n            self.blit,\n            self.malla,",
        "            self.raymarch,\n            self.malla,\n            self.blit,",
    ),
    (
        "C07-sin-paso-de-audio",
        "el frame que no alimenta el audio ni mueve el azimut",
        "        self.paso_audio(engine, ojo)\n",
        "",
    ),
    (
        "C08-hud-sin-limpiar",
        "el HUD que no se limpia entre frames (crece sin parar)",
        "        self.hud.limpiar()\n",
        "",
    ),
    (
        "C09-orbita-ejes-cambiados",
        "la órbita con los ejes X y Z intercambiados",
        "        pos.xyz[:, 0] = d[:, 0] * np.cos(d[:, 2])\n"
        "        pos.xyz[:, 1] = d[:, 3]\n"
        "        pos.xyz[:, 2] = d[:, 0] * np.sin(d[:, 2])",
        "        pos.xyz[:, 0] = d[:, 0] * np.sin(d[:, 2])\n"
        "        pos.xyz[:, 1] = d[:, 3]\n"
        "        pos.xyz[:, 2] = d[:, 0] * np.cos(d[:, 2])",
    ),
    (
        "C10-fase-que-no-acumula",
        "la fase de la órbita asignada en vez de acumulada (los cuerpos no giran)",
        "        d[:, 2] += d[:, 1] * np.float32(dt)",
        "        d[:, 2] = d[:, 1] * np.float32(dt)",
    ),
    (
        "C11-cargar-sin-cargar",
        "`cargar()` que devuelve la huella sin montar el fichero",
        "        load(world, ruta)\n        return checksum(world)",
        "        return checksum(world)",
    ),
    (
        "C12-sombra-no-llega-a-la-escena",
        "el mapa de sombra que se dibuja pero la escena no consume",
        "        self.malla.shadow = mapa\n",
        "",
    ),
    (
        "C13-picking-a-media-resolucion",
        "el buffer de identificadores dimensionado a la mitad",
        "        self.picking = PickingFeature(gfx, self.malla, width=ancho, height=alto)",
        "        self.picking = PickingFeature("
        "gfx, self.malla, width=ancho // 2, height=alto // 2)",
    ),
    (
        "C14-sin-identidades-en-el-picking",
        "el pase de identificadores escribiendo materiales en vez de entidades",
        "            pick_entities=True,",
        "            pick_entities=False,",
    ),
    (
        "C15-una-sola-luz",
        "la luz de punto del agujero que nunca se añade",
        "        self.malla.lights.add(\n            Light(\n                kind=LightKind.POINT,",
        "        _sin_usar = (\n            Light(\n                kind=LightKind.POINT,",
    ),
    (
        "C16-tonemap-a-oscuras",
        "el tone mapping con exposición cero (imagen negra al final)",
        "exposure=0.9, white=6.0",
        "exposure=0.0, white=6.0",
    ),
    (
        "C17-tonemap-de-la-fuente-equivocada",
        "el tone mapping leyendo el target del raymarcher en vez de la escena",
        "        self.tonemap = TonemapFeature(gfx, engine.scene_target,",
        "        self.tonemap = TonemapFeature(gfx, self.raymarch.target,",
    ),
    (
        "C18-raymarcher-congelado",
        "el uniforme del raymarcher que no avanza en el tiempo",
        "        self.uniforme.avanzar(dt)\n",
        "",
    ),
    (
        "C19-camara-sin-ojo",
        "la cámara de la escena sin la posición del ojo (especular y PBR ciegos)",
        "        self.malla.set_camera(vista @ perspective(0.9, aspecto, 0.1, 400.0), eye=ojo)",
        "        self.malla.set_camera(vista @ perspective(0.9, aspecto, 0.1, 400.0))",
    ),
    (
        "C20-audio-un-bloque-por-frame",
        "el productor que empuja un solo bloque por frame en vez de llenar",
        "        while self.anillo.push(self.mezclador.mezclar()):\n"
        "            pass\n\n    @staticmethod",
        "        self.anillo.push(self.mezclador.mezclar())\n\n    @staticmethod",
    ),
]

MUTACIONES = [Mutacion(*t) for t in _CRUDAS]


if __name__ == "__main__":
    raise SystemExit(campana(SLICE, "tests/test_slice_completo.py", MUTACIONES))
