"""Gargantua — el demo, no el motor.

Aquí quedan **la escena y los parámetros físicos**, y nada más: cero líneas de
creación de pipeline, cero de creación de pase y cero de WGSL. Eso no es una
preferencia de estilo, es el criterio C9 de la Fase 10 y se mide contando.

Lo que antes vivía en este fichero —560 líneas de shader y de feature— está en
`engine.render.raymarch`: la máquina en `feature`, la ODE de Schwarzschild en
`schwarzschild`. Que el juego siga viéndose igual con este fichero reducido a un
armador de escena es la mitad del criterio; la otra mitad es que **otro**
raymarcher, con otra ODE y otro empaquetado, quepa sobre la misma feature sin
tocar el motor.

El PAR normativo (pasos, φ_max) y los modos de sabotaje viajaron con la ODE, que
es de donde nunca debieron salir: son parámetros de la ecuación, no del juego.
"""

from engine.render.raymarch import (
    DISTANCIA_CAMARA,
    DOPPLER_INVERTIDO,
    PASOS,
    PHI_MAX,
    RS,
    SANO,
    SIN_CURVATURA,
    SOMBRA_PINTADA,
    SOMBRA_TEORICA_RS,
    WGSL_FS,
    RaymarchBlit,
    RaymarchFeature,
    SchwarzschildUniform,
)

__all__ = [
    "DISTANCIA_CAMARA",
    "DOPPLER_INVERTIDO",
    "PASOS",
    "PHI_MAX",
    "RS",
    "SANO",
    "SIN_CURVATURA",
    "SOMBRA_PINTADA",
    "SOMBRA_TEORICA_RS",
    "Gargantua",
    "armar",
]


class Gargantua:
    """La escena: un agujero negro, su cámara en órbita y su reloj.

    No dibuja: **compone**. Las dos features son del motor y esta clase solo
    decide con qué números se alimentan.
    """

    __slots__ = ("blit", "raymarch", "uniforme")

    def __init__(
        self,
        gfx,
        *,
        ancho: int,
        alto: int,
        fraccion: float = 1.0,
        pasos: int = PASOS,
        phi_max: float = PHI_MAX,
        exposicion: float = 1.0,
        modo: int = SANO,
        sentido: float = 1.0,
    ) -> None:
        self.uniforme = SchwarzschildUniform(
            pasos=pasos,
            phi_max=phi_max,
            exposicion=exposicion,
            modo=modo,
            sentido=sentido,
        )
        self.raymarch = RaymarchFeature(
            gfx,
            fragment_wgsl=WGSL_FS,
            uniform=self.uniforme.datos,
            width=ancho,
            height=alto,
            fraction=fraccion,
            label="gargantua",
        )
        self.blit = RaymarchBlit(gfx, self.raymarch)

    @property
    def target(self):
        """El fotograma nativo, antes del upscale: donde miden los criterios."""
        return self.raymarch.target

    def avanzar(self, dt: float) -> None:
        """Adelanta el reloj y recoloca la cámara.

        Se llama **antes** del `step`: el uniforme se sube en `extract()`, así
        que actualizarlo después dibujaría el frame con la cámara del anterior.
        """
        self.uniforme.avanzar(dt)
        objetivo = self.raymarch.target
        self.uniforme.actualizar(objetivo.width / max(objetivo.height, 1))


def armar(engine, *, ancho: int, alto: int, **kwargs) -> Gargantua:
    """Compone la escena sobre un `Engine` y devuelve el mando.

    El orden de registro **ya no decide** dónde dibuja cada una: lo decide su
    etapa declarada (subsistema 0). El raymarch es PRE-ESCENA y el blit es de
    ESCENA.
    """
    escena = Gargantua(engine.gfx, ancho=ancho, alto=alto, **kwargs)
    engine.add_feature(escena.raymarch)
    engine.add_feature(escena.blit)
    escena.avanzar(0.0)
    return escena
