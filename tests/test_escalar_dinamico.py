"""`U3` de la Fase 22 — el escalar dinámico reproduce el contrato del vectorizado.

El subsistema 75 existe por un número: el panel midió el frame real del producto
—`DynamicWorld.step` con plataforma móvil más las tres consultas— en el **153,1 %
del presupuesto de gameplay**, con `step` llevándose el 76,9 %. Con el camino
escalar el frame baja al **33,0 %**. No es una optimización: es lo único medido
que devuelve el frame al presupuesto.

## Por qué este criterio compara `support` y no solo la trayectoria

Porque un escalar **mudo en apoyo** pasaría un criterio de trayectoria bit a bit
y dejaría a la máquina de estados sin `grounded` por el único camino que el
producto recorre. Es el modo de fallo de la Fase 20 —transporte muerto
publicando su observable idéntico— con otro disfraz.

**Y comparar los dos caminos ya encontró un defecto en el viejo.** Sobre una
plataforma en marcha, `_pick_support` elegía el contacto de **arista** de un
triángulo en vez del de **cara** del vecino, porque su desempate no miraba la
distancia: publicaba **2,6991°** de pendiente sobre suelo perfectamente plano.
Ningún criterio de posición podía verlo —la posición sale idéntica—. Está
arreglado, y el brazo `test_el_apoyo_en_plano_es_plano` lo fija.

## El control es plataforma QUIETA, no sí mismo

Lo exige el historial: en la Fase 20 el transporte estaba completamente muerto y
publicaba su observable **idéntico bit a bit**. Comparar una corrida consigo
misma no habría cazado nada.

## La tolerancia lleva horizonte, y por qué

El panel midió que el suelo de divergencia entre dos implementaciones correctas
**crece ×200 entre el frame 1 y el 600**. Una tolerancia sin horizonte declarado
no es un número: medida a 60 frames y aplicada a 600 suspende al motor sano;
medida a 600 y aplicada a 60 se traga el defecto.

## De dónde sale 5,0e-05 m, y por qué es la anchura de `float32` y no un margen

El vectorizado guarda posiciones en **`float32`** y el escalar en dobles de
Python. No es un detalle de estilo: es que uno **redondea la posición a una
rejilla** en cada subpaso y el otro no. Medido con `np.spacing`:

    ulp de float32 a  1,0 m : 1,1921e-07 m
    ulp de float32 a  8,0 m : 9,5367e-07 m
    ulp de float32 a 30,0 m : 1,9073e-06 m
    ulp de float32 a 45,0 m : 3,8147e-06 m

El doble tiene ulp ≈ 4e-15 m a esa distancia: **×5e8 más fino**, así que el
redondeo es del vectorizado y no compartido.

Sobre el nivel real este motor da **2 subpasos por frame**, así que a 45 frames
hay 90 redondeos por coordenada. Un paseo aleatorio de 90 pasos de medio ulp, en
tres coordenadas, sale **1,57e-05 m**. La peor divergencia medida sobre 2.025
cuerpos posados a ese horizonte es **5,0e-05 m** — ×3,2 sobre esa RMS, que es lo
que se espera del **peor de 2.025 muestras** y no un exceso.

La cifra lleva el horizonte pegado, y aquí no es retórica: a **120 frames** sobre
el mismo nivel la peor divergencia sube a **1,804e-04 m**. Aplicar 5,0e-05 a 120
frames suspendería al motor sano. Por eso el barrido de nivel declara su propio
horizonte de 45 y no reutiliza el de la escena del cuadrilátero.

## Lo que este criterio NO cubría, y lo destapó la revisión

La escena del cuadrilátero diverge **2,35e-06 m**: ×21 por debajo de la
tolerancia. Es el régimen correcto para cazar un defecto de contrato —que sale
×1.400 arriba— y el equivocado para saber si los dos caminos son el mismo motor
sobre un nivel de verdad. La revisión adversarial midió **0,5391 m** de descalce
sobre el nivel real con `U3` en verde, porque la causa —el escalar restaba
velocidad **dentro** del bucle de subpasos y el vectorizado sólo después— no
existe en una escena de un plano y sin rampas.

Por eso ahora hay dos brazos y no uno: la escena mínima, que aísla el contrato, y
el **barrido del nivel real**, que es el que habría visto los 0,5391 m.
"""

import math

import numpy as np
import pytest
from games.plataformas.nivel import build_level

from engine.collision import (
    CollisionMesh,
    DynamicMesh,
    DynamicWorld,
    ScalarDynamicWorld,
    TriangleGrid,
    rigid,
    suggest_cell_size,
)

#: El horizonte del criterio, en frames. La tolerancia de abajo vale **para
#: estos frames** y no se extrapola.
HORIZONTE = 120

#: Velocidad de la plataforma. A 2 m/s un frame vale 0,0333 m, así que la
#: divergencia estructural que el panel midió —**un frame de delta exacto**— sale
#: por encima de la tolerancia por ×1.400 y no puede confundirse con ruido.
VELOCIDAD = 2.0

#: Tolerancia de trayectoria. **Medida, no elegida**, y es la anchura de
#: `float32` acumulada por el redondeo del camino vectorizado: ver el encabezado
#: para la derivación completa. Sobre la escena del cuadrilátero hay ×21 de
#: holgura; sobre el barrido del nivel real a `HORIZONTE_NIVEL` frames la peor
#: divergencia medida es 5,0e-05 exacto, y ahí no sobra nada.
#:
#: Fue 2,5e-05 mientras el único brazo era la escena del cuadrilátero. Subirla
#: **no afloja el criterio**: el brazo que se añade abajo no existía, y es el que
#: habría cazado los 0,5391 m que la revisión encontró con esto en verde.
TOLERANCIA_M = 5.0e-05

#: El horizonte del barrido de nivel, **en frames y aparte**. A 120 la peor
#: divergencia sana sube a 1,804e-04 m y `TOLERANCIA_M` suspendería al motor
#: correcto. Un horizonte por escena, porque el ruido depende del recorrido.
HORIZONTE_NIVEL = 45

#: Lado de la malla de posiciones del barrido. 15×15 = **225 cuerpos**, y es un
#: submuestreo declarado: la medida que fijó los 5,0e-05 barrió 45×45 = 2.025
#: cuerpos y tardó ~3 min, que no cabe en la batería. Con 225 el peor sale
#: 4,447e-05 — el mismo régimen, con menos cola.
LADO_DEL_BARRIDO = 15

MEDIO = 3.0


def _quad() -> CollisionMesh:
    v = np.array(
        [(-MEDIO, 0, -MEDIO), (MEDIO, 0, -MEDIO), (MEDIO, 0, MEDIO), (-MEDIO, 0, MEDIO)],
        dtype=np.float32,
    )
    return CollisionMesh(v, np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int32))


def _rejilla() -> TriangleGrid:
    malla = _quad()
    return TriangleGrid(malla, cell_size=suggest_cell_size(malla))


def _correr(velocidad: float, frames: int = HORIZONTE, **kwargs):
    """Los dos caminos sobre la MISMA escena y las mismas entradas."""
    rejilla = _rejilla()
    mundo = DynamicWorld(None)
    plataforma = DynamicMesh(rejilla, source_id=1)
    mundo.add(plataforma)
    escalar = ScalarDynamicWorld(None)
    escalar.add(rejilla, source_id=1)

    p = np.array([[0.0, 0.5, 0.0]], dtype=np.float32)
    v = np.zeros((1, 3), dtype=np.float32)
    sp = [(0.0, 0.5, 0.0)]
    sv = [(0.0, 0.0, 0.0)]
    for f in range(frames):
        matriz = rigid(None, (velocidad * (f + 1) / 60.0, 0.0, 0.0))
        plataforma.set_transform(matriz)
        escalar.set_transform(1, matriz)
        p, v = mundo.step(p, v, dt=1 / 60.0, gravity=-9.81, **kwargs)
        sp, sv = escalar.step(sp, sv, dt=1 / 60.0, gravity=-9.81, **kwargs)
    return mundo, escalar, p, sp


def _barrer_el_nivel(**kwargs_del_escalar):
    """Los dos caminos, cuerpo a cuerpo, sobre el nivel del juego.

    Un mundo nuevo por cuerpo y no `M` cuerpos en uno: el vectorizado a `M`
    grande recorre otras ramas, y lo que este brazo compara es el **régimen del
    producto**, que es un cuerpo. Devuelve `(peor, donde, cuantos_por_encima)`.
    """
    malla = CollisionMesh(*build_level())
    rejilla = TriangleGrid(malla, cell_size=suggest_cell_size(malla))
    paso = 43.0 / (LADO_DEL_BARRIDO - 1)

    peor, donde, por_encima = 0.0, None, 0
    for i in range(LADO_DEL_BARRIDO):
        for j in range(LADO_DEL_BARRIDO):
            x, z = 1.0 + i * paso, 1.0 + j * paso
            mundo = DynamicWorld(rejilla)
            escalar = ScalarDynamicWorld(rejilla)
            p = np.array([[x, 3.0, z]], dtype=np.float32)
            v = np.zeros((1, 3), dtype=np.float32)
            sp, sv = [(x, 3.0, z)], [(0.0, 0.0, 0.0)]
            for _ in range(HORIZONTE_NIVEL):
                p, v = mundo.step(p, v, dt=1 / 60.0, gravity=-18.0)
                sp, sv = escalar.step(sp, sv, dt=1 / 60.0, gravity=-18.0, **kwargs_del_escalar)
            divergencia = math.dist(tuple(float(c) for c in p[0]), sp[0])
            if divergencia > TOLERANCIA_M:
                por_encima += 1
            if divergencia > peor:
                peor, donde = divergencia, (round(x, 1), round(z, 1))
    return peor, donde, por_encima


class TestU3EscalarDinamico:
    def test_la_trayectoria_coincide_con_la_del_vectorizado(self, capsys) -> None:
        _m, _e, p, sp = _correr(VELOCIDAD)
        divergencia = math.dist(tuple(float(x) for x in p[0]), sp[0])
        recorrido = VELOCIDAD * HORIZONTE / 60.0
        with capsys.disabled():
            print(
                f"\nU3/trayectoria - plataforma a {VELOCIDAD} m/s, {HORIZONTE} frames\n"
                f"  vectorizado x={p[0, 0]:.6f}  escalar x={sp[0][0]:.6f}\n"
                f"  divergencia {divergencia:.3e} m (umbral {TOLERANCIA_M:.1e}, "
                f"horizonte {HORIZONTE} frames)\n"
                f"  la plataforma recorrio {recorrido:.4f} m; un frame vale "
                f"{VELOCIDAD / 60.0:.4f} m"
            )
        assert divergencia <= TOLERANCIA_M, (
            f"divergen {divergencia:.3e} m a {HORIZONTE} frames. Si vale ~un frame "
            f"de plataforma ({VELOCIDAD / 60.0:.4f} m) NO es tolerancia: es que el "
            f"transporte usa el soporte del frame actual en vez del anterior"
        )

    def test_el_barrido_del_nivel_real_no_se_descalza(self, capsys) -> None:
        """**El brazo que faltaba**, y el que habría visto los 0,5391 m.

        Cuerpos soltados sobre el nivel entero: rampas, voladizo, escalones y
        paredes. La escena del cuadrilátero no visita ninguno de esos regímenes,
        y el defecto del bucle de subpasos sólo se manifiesta cuando hay una
        superficie inclinada de la que deslizar.
        """
        peor, donde, por_encima = _barrer_el_nivel()
        with capsys.disabled():
            print(
                f"\nU3/nivel - {LADO_DEL_BARRIDO**2} cuerpos soltados sobre el nivel "
                f"real, {HORIZONTE_NIVEL} frames\n"
                f"  peor divergencia {peor:.3e} m en {donde} (umbral "
                f"{TOLERANCIA_M:.1e})\n"
                f"  cuerpos por encima del umbral: {por_encima}\n"
                f"  submuestreo declarado: la medida de referencia barrio 2.025 "
                f"cuerpos y dio 5,0e-05"
            )
        assert peor <= TOLERANCIA_M, (
            f"los dos caminos se descalzan {peor:.3e} m en {donde} a "
            f"{HORIZONTE_NIVEL} frames. Por encima de la anchura de float32 esto "
            f"no es ruido de formato: es que los dos motores han dejado de hacer "
            f"lo mismo, y la ultima vez la causa fue restar velocidad DENTRO del "
            f"bucle de subpasos"
        )

    def test_el_sabotaje_del_barrido_es_desalinear_los_subpasos(self, capsys) -> None:
        """**Desalinear la integración**, que es la familia entera del defecto.

        No es un saboteador de laboratorio: el descalce de 0,5391 m que la
        revisión midió era exactamente esto —los dos caminos integrando distinto
        dentro del frame—, sólo que por el lado del deslizamiento en vez del
        número de subpasos.

        Se declara lo que NO separa: `passes=1` da **la misma** divergencia que
        el motor sano (4,447e-05), porque en este nivel la resolución converge en
        una pasada. Un saboteador que no separa no es un saboteador, y callarlo
        dejaría creer que este brazo cubre también esa familia.
        """
        peor, donde, _por_encima = _barrer_el_nivel(substeps=1)
        with capsys.disabled():
            print(
                f"U3/sabotaje - el escalar con `substeps=1` contra el vectorizado: "
                f"peor {peor:.3e} m en {donde} = x{peor / TOLERANCIA_M:.0f} el umbral"
            )
        assert peor > TOLERANCIA_M * 10, (
            f"desalinear los subpasos solo produce {peor:.3e} m de descalce: el "
            f"barrido de arriba no separa un motor alineado de uno que no lo esta"
        )

    def test_el_control_es_plataforma_quieta(self, capsys) -> None:
        """**El control, y no es la corrida consigo misma.** Ver el encabezado."""
        _m, _e, p, sp = _correr(0.0)
        with capsys.disabled():
            print(
                f"\nU3/control - plataforma QUIETA: vectorizado x={p[0, 0]:.6f} "
                f"escalar x={sp[0][0]:.6f}"
            )
        assert abs(float(p[0, 0])) < 1e-6
        assert abs(sp[0][0]) < 1e-6

    def test_el_transporte_existe_y_separa(self, capsys) -> None:
        """Sin transporte el cuerpo se queda donde estaba y **se cae**."""
        _m, _e, _p, sp = _correr(VELOCIDAD)
        _m2, _e2, _p2, sin_transporte = _correr(VELOCIDAD, transport=False)
        separacion = abs(sp[0][0] - sin_transporte[0][0])
        with capsys.disabled():
            print(
                f"\nU3/sabotaje - transporte desactivado: x={sin_transporte[0][0]:.6f} "
                f"y={sin_transporte[0][1]:.6f} contra x={sp[0][0]:.6f} "
                f"-> separa {separacion:.4f} m"
            )
        assert separacion > 1.0, (
            f"desactivar el transporte solo separa {separacion:.4f} m: el sabotaje "
            f"no arbitra y el transporte podria estar muerto sin que nadie lo viera"
        )

    def test_el_apoyo_coincide_por_los_dos_caminos(self, capsys) -> None:
        """**`support` también**, no solo la posición. Ver el encabezado."""
        mundo, escalar, _p, _sp = _correr(VELOCIDAD)
        vectorizado = mundo.support_contacts[0]
        del_escalar = escalar.support_contacts[0]
        assert vectorizado is not None and del_escalar is not None
        with capsys.disabled():
            print(
                f"\nU3/apoyo - fuente {vectorizado.source} / {del_escalar.source} · "
                f"pendiente {vectorizado.slope_deg:.6f} / {del_escalar.slope_deg:.6f} "
                f"grados · distancia {vectorizado.distance:.6f} / "
                f"{del_escalar.distance:.6f}"
            )
        assert int(mundo.support[0]) == escalar.support[0] == 1
        assert abs(vectorizado.slope_deg - del_escalar.slope_deg) < 1e-3
        assert abs(vectorizado.distance - del_escalar.distance) < TOLERANCIA_M

    @pytest.mark.parametrize("velocidad", [0.0, VELOCIDAD])
    def test_el_apoyo_en_plano_es_plano(self, velocidad, capsys) -> None:
        """**El defecto que este criterio encontró en el camino viejo.**

        Sobre un quad horizontal el ángulo de apoyo es 0 por geometría, se mueva
        la plataforma o no. El vectorizado publicaba **2,6991°** con la
        plataforma en marcha porque su desempate no miraba la distancia y elegía
        el contacto de arista del triángulo vecino.

        La referencia aquí **no sale de ningún motor**: un plano horizontal tiene
        pendiente cero, y el cuerpo está dentro de la huella del quad.
        """
        mundo, escalar, _p, _sp = _correr(velocidad)
        for etiqueta, contacto in (
            ("vectorizado", mundo.support_contacts[0]),
            ("escalar", escalar.support_contacts[0]),
        ):
            assert contacto is not None, f"{etiqueta} no encuentra apoyo en el plano"
            with capsys.disabled():
                print(
                    f"\nU3/plano v={velocidad} - {etiqueta}: {contacto.slope_deg:.6f} "
                    f"grados · distancia {contacto.distance:.6f}"
                )
            assert contacto.slope_deg < 1e-3, (
                f"{etiqueta} publica {contacto.slope_deg:.4f}° de pendiente sobre un "
                f"quad HORIZONTAL: el desempate del apoyo volvió a elegir un contacto "
                f"de arista sobre uno de cara"
            )

    def test_no_hay_numpy_en_el_camino_caliente(self) -> None:
        """**Brazo de mecanismo, no de reloj.**

        El panel midió que el cronómetro no llega: la fuga de numpy más barata da
        un cociente de **[0,890 · 2,011]**, que cruza 1,0. A M=1 no se distingue
        del ruido. Esto sí: se sustituye `np` en los globales del módulo por una
        trampa que lanza en cualquier acceso, y se corre un paso.
        """
        import engine.collision.dynamic as modulo

        class _Trampa:
            def __getattr__(self, nombre):
                raise AssertionError(
                    f"el camino escalar tocó `np.{nombre}`: si numpy entra aquí, "
                    f"este objeto pierde su única razón de existir"
                )

        rejilla = _rejilla()
        escalar = ScalarDynamicWorld(None)
        escalar.add(rejilla, source_id=1)
        # La transformada se fija ANTES de la trampa: `set_transform` convierte
        # desde numpy a propósito, y está declarado fuera del camino caliente.
        escalar.set_transform(1, rigid(None, (0.1, 0.0, 0.0)))

        original = modulo.np
        modulo.np = _Trampa()
        try:
            escalar.step([(0.0, 0.5, 0.0)], [(0.0, 0.0, 0.0)], dt=1 / 60.0, gravity=-9.81)
        finally:
            modulo.np = original


class TestU3ElDeltaNoEsPEGAJOSO:
    """**Un `step` sin `set_transform` delante no vuelve a transportar.**

    Lo destapó un mutante de `u10_mutantes.py`: quitar `_consume()` del mundo
    escalar **sobrevivía a la batería completa** —2.000 tests, cero fallos—. Y no
    era un mutante equivalente: el cuerpo acaba en **x=2,000 en vez de 1,000**
    con la plataforma en x=1,000, o sea que el transporte se aplica dos veces.

    ## Por qué ningún banco lo veía, y es el defecto de criterio y no del motor

    Porque `set_transform` hace `previous = transform` **cada vez que se le
    llama**. Todos los bancos de esta fase llaman a `set_transform` una vez por
    frame —que es lo que hace el producto—, y en ese régimen `_consume` es
    redundante: `previous` ya se está actualizando por la otra puerta.

    El único régimen donde importa es **`set_transform` una vez y `step` dos**, y
    ningún banco lo visitaba. Es el defecto catalogado del banco que no visita el
    régimen del defecto, y el que este proyecto lleva persiguiendo toda la fase.

    Y no es un régimen de laboratorio: un juego con paso fijo que acumule dos
    subpasos de simulación por frame de plataforma cae aquí, y también uno que
    haga un `step` de recuperación tras una pausa.
    """

    @staticmethod
    def _dos_steps_con_un_solo_transform(mundo):
        p, v = [(0.0, 0.5, 0.0)], [(0.0, 0.0, 0.0)]
        for _ in range(30):  # posar el cuerpo sobre el cuadrilátero
            p, v = mundo.step(p, v, dt=1 / 60.0, gravity=-9.81)
        mundo.set_transform(1, rigid(None, (1.0, 0.0, 0.0)))
        stats: dict = {}
        p, v = mundo.step(p, v, dt=1 / 60.0, gravity=-9.81, stats=stats)
        primero = (p[0][0], stats["transported"])
        p, v = mundo.step(p, v, dt=1 / 60.0, gravity=-9.81, stats=stats)
        return primero, (p[0][0], stats["transported"])

    def test_el_segundo_step_no_reaplica_el_delta(self, capsys) -> None:
        rejilla = _rejilla()
        mundo = ScalarDynamicWorld(None)
        mundo.add(rejilla, source_id=1)
        (x1, t1), (x2, t2) = self._dos_steps_con_un_solo_transform(mundo)
        with capsys.disabled():
            print(
                f"\nU3/pegajoso - `set_transform` UNA vez a x=1,0 y `step` DOS veces\n"
                f"  tras el 1er step: x={x1:.6f} · transportado {t1:.6f}\n"
                f"  tras el 2o, SIN mover: x={x2:.6f} · transportado {t2:.6f}"
            )
        assert abs(t1 - 1.0) < 1e-6, (
            f"el primer step transporta {t1:.6f} m y la plataforma se movió 1,0: la "
            f"escena no ejerce el transporte y el brazo de abajo no diría nada"
        )
        assert t2 == 0.0, (
            f"el segundo step transporta {t2:.6f} m sin que la plataforma se haya "
            f"movido: el delta es PEGAJOSO y se reaplica mientras nadie llame a "
            f"`set_transform`. Falta `_consume()` al cerrar el frame"
        )
        assert abs(x2 - x1) < 1e-6, (
            f"el cuerpo se desplaza de {x1:.6f} a {x2:.6f} en un frame en el que la "
            f"plataforma no se movió"
        )

    def test_el_sabotaje_es_no_consumir_el_delta(self, capsys) -> None:
        """**El mutante, sembrado aquí.** Si no separa, el brazo de arriba pasa
        por la razón equivocada — que es exactamente lo que pasaba."""
        rejilla = _rejilla()
        mundo = ScalarDynamicWorld(None)
        mundo.add(rejilla, source_id=1)
        original = ScalarDynamicWorld._consume
        ScalarDynamicWorld._consume = lambda self: None
        try:
            (x1, _t1), (x2, t2) = self._dos_steps_con_un_solo_transform(mundo)
        finally:
            ScalarDynamicWorld._consume = original
        with capsys.disabled():
            print(
                f"U3/sabotaje - sin `_consume`: x={x1:.6f} -> {x2:.6f} en un frame "
                f"quieto, transportando {t2:.6f} m de mas"
            )
        assert t2 > 0.5, (
            f"quitar `_consume` solo reaplica {t2:.6f} m: el brazo de arriba no "
            f"separa un motor que consume el delta de uno que no"
        )

    def test_un_solo_step_por_transform_NO_lo_habria_visto(self, capsys) -> None:
        """**Por qué ningún banco lo veía, comprobado y no argumentado.**

        Con `set_transform` una vez por frame —que es lo que hace el producto y
        lo que hacen todos los demás bancos— el mutante y el motor sano dan
        **exactamente lo mismo**. Este brazo lo fija: si algún día dejaran de
        coincidir en ese régimen, el encabezado de arriba está mal.
        """

        def correr():
            rejilla = _rejilla()
            mundo = ScalarDynamicWorld(None)
            mundo.add(rejilla, source_id=1)
            p, v = [(0.0, 0.5, 0.0)], [(0.0, 0.0, 0.0)]
            for f in range(60):
                mundo.set_transform(1, rigid(None, (f / 60.0, 0.0, 0.0)))
                p, v = mundo.step(p, v, dt=1 / 60.0, gravity=-9.81)
            return p[0]

        sano = correr()
        original = ScalarDynamicWorld._consume
        ScalarDynamicWorld._consume = lambda self: None
        try:
            mutante = correr()
        finally:
            ScalarDynamicWorld._consume = original
        with capsys.disabled():
            print(
                f"U3/regimen - con `set_transform` en CADA frame: sano "
                f"x={sano[0]:.6f} · mutante x={mutante[0]:.6f} -> "
                f"{'iguales' if sano == mutante else 'DISTINTOS'}"
            )
        assert sano == mutante, (
            "con `set_transform` una vez por frame el mutante YA se separa: "
            "entonces la explicación de por qué ningún banco lo veía es falsa y "
            "hay que reescribirla"
        )
