"""`U5` de la Fase 22 — hay **una** definición de apoyo, y es alcanzable.

El panel midió que el motor tenía **cuatro** nociones de apoyo y que el juego
usaba la peor:

- `find_floor` — punto, contención XZ, y devuelve FLOOR **hasta 89,43°**.
- `DynamicWorld.support` — correcta, pero publicaba el identificador de la
  fuente y **nunca el ángulo**.
- `_deepest_contact` — geométrica pura, sin clase ni ángulo.
- `abs(v[1]) < 0.6` en el slice — la que de verdad decidía si se podía saltar, y
  que dice «apoyado» **en el vértice del salto**.

Y midió que `SUPPORT_NY`, exportado en `__all__`, **no se podía cambiar**: el
nombre público es una copia del enlace, así que reasignarlo no hacía nada. Un
mando que promete y no está conectado.

Eso se arregló a medias y la revisión de la Fase 22 levantó la otra mitad: había
un parámetro que funcionaba, una constante pública que no, y **un test que
consagraba la constante rota** llamándola «comportamiento conocido». Un defecto
con test propio es un defecto permanente: mientras ese test existiera, arreglar
la constante ponía la batería en rojo. Hoy la constante es un mando de verdad y
el paquete ya no la re-exporta — ver los dos brazos del final.

## La referencia no sale del motor

El ángulo esperado se calcula de la **construcción de la rampa** —`atan` de la
subida entre el avance—, no de `mesh.normal` ni de nada que el motor derive. Si
saliera del motor, el criterio compararía el motor consigo mismo por otra ruta.

## La precondición de escena, y por qué está escrita como un test

Las tres primeras versiones de esta comprobación midieron otra cosa: el cuerpo
se deslizaba fuera de la rampa y caía al vacío, o arrancaba **por debajo** de la
superficie. Las tres daban «sin apoyo» y las tres parecían un fallo del motor.
Por eso `test_la_escena_deja_el_cuerpo_sobre_la_rampa` corre **antes** y falla
por su cuenta: un criterio cuya escena no visita el régimen no mide nada, y este
proyecto lleva ese defecto catalogado.
"""

import math

import numpy as np
import pytest

import engine.collision as ec
import engine.collision.dynamic as dinamico
from engine.collision import (
    STATIC_SOURCE,
    CollisionMesh,
    DynamicWorld,
    TriangleGrid,
    suggest_cell_size,
)

#: Semilado de la rampa. La rampa sube de `(-L, 0)` a `(+L, 2·L·tan θ)`, así que
#: a x=0 su superficie está exactamente a `L·tan θ`.
LADO = 40.0

#: Las cinco pendientes del criterio, todas **por debajo** del umbral por defecto
#: de 60°, para que el brazo del ángulo no se mezcle con el del umbral.
PENDIENTES = (0.0, 15.0, 30.0, 45.0, 58.0)

#: Tolerancia del ángulo publicado. **No es una tolerancia elegida**: medida, el
#: peor error sobre las cinco pendientes es 2,3e-04 grados, que es el ruido de
#: guardar los vértices en float32 y recuperar el ángulo con `acos`. A 1e-2 hay
#: ×43 sobre ese ruido y el sabotaje más pequeño del banco separa 12 grados.
TOLERANCIA_GRADOS = 1e-2


def _rampa(grados: float) -> CollisionMesh:
    subida = 2.0 * LADO * math.tan(math.radians(grados))
    vertices = np.array(
        [(-LADO, 0.0, -LADO), (LADO, subida, -LADO), (LADO, subida, LADO), (-LADO, 0.0, LADO)],
        dtype=np.float32,
    )
    return CollisionMesh(vertices, np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int32))


def _superficie_en_origen(grados: float) -> float:
    """La altura de la rampa en x=0, **de la construcción y no del motor**."""
    return LADO * math.tan(math.radians(grados))


def _posar(mundo: DynamicWorld, grados: float, frames: int = 40):
    """Deja caer el cuerpo y **le sujeta la horizontal** cada frame.

    Sin sujetarla el cuerpo desliza —el motor no tiene fricción, y eso es una
    decisión documentada, no un defecto— y a 40 frames ya se ha salido de la
    rampa. Entonces «sin apoyo» sería cierto y no diría nada del apoyo.
    """
    p = np.array([[0.0, _superficie_en_origen(grados) + 2.0, 0.0]], dtype=np.float32)
    v = np.zeros((1, 3), dtype=np.float32)
    for _ in range(frames):
        p, v = mundo.step(p, v, dt=1.0 / 60.0, gravity=-20.0)
        v[:, 0] = 0.0
        v[:, 2] = 0.0
    return p, v


def _mundo(grados: float, **kwargs) -> DynamicWorld:
    malla = _rampa(grados)
    return DynamicWorld(TriangleGrid(malla, cell_size=suggest_cell_size(malla)), **kwargs)


class TestU5Apoyo:
    @pytest.mark.parametrize("grados", PENDIENTES)
    def test_la_escena_deja_el_cuerpo_sobre_la_rampa(self, grados) -> None:
        """**Precondición, y corre antes que la medida.** Ver el encabezado."""
        mundo = _mundo(grados)
        p, _v = _posar(mundo, grados)
        superficie = _superficie_en_origen(grados)
        assert p[0, 1] > superficie, (
            f"a {grados}° el cuerpo acabó en y={p[0, 1]:.4f} y la superficie está "
            f"en {superficie:.4f}: la escena no visita el régimen del apoyo"
        )

    @pytest.mark.parametrize("grados", PENDIENTES)
    def test_el_angulo_publicado_es_el_de_la_superficie(self, grados, capsys) -> None:
        mundo = _mundo(grados)
        _posar(mundo, grados)
        contacto = mundo.support_contacts[0]
        assert contacto is not None, f"a {grados}° no hay contacto de apoyo"
        with capsys.disabled():
            print(
                f"\nU5/{grados:4.1f} grados - slope_deg {contacto.slope_deg:8.4f} "
                f"(error {abs(contacto.slope_deg - grados):.5f}, umbral {TOLERANCIA_GRADOS}) "
                f"· fuente {contacto.source} · distancia {contacto.distance:.4f}"
            )
        assert abs(contacto.slope_deg - grados) <= TOLERANCIA_GRADOS
        assert contacto.source == STATIC_SOURCE
        assert contacto.is_static

    def test_el_sabotaje_de_la_normal_del_triangulo_separaria(self, capsys) -> None:
        """**El sabotaje, ejecutado, y lo que separa.**

        La tentación al escribir esto es sacar el ángulo de `mesh.normal[tri]` en
        vez de la dirección de salida. Sobre una rampa las dos coinciden, así que
        ese sabotaje **no separaría ahí**. Donde sí separa es en una **arista**:
        el cuerpo apoyado en el filo sale en una dirección que no es la normal de
        ningún triángulo.

        Medido abajo. Si algún día el ángulo pasara a salir del triángulo, este
        test se pone rojo.
        """
        malla = _rampa(0.0)
        mundo = DynamicWorld(TriangleGrid(malla, cell_size=suggest_cell_size(malla)))
        # **El centro tiene que salir de la huella XZ**, y ese es el número que
        # costó la primera versión: a 0,05 m DENTRO del borde el punto más
        # cercano sigue estando bajo el cuerpo, la salida es vertical y el
        # sabotaje separaba **0,0000°**. Barrido:
        #
        #   dx  -0,05 -> 0,0000     dx +0,10 -> 17,5068
        #   dx  +0,00 -> 0,0000     dx +0,20 -> 38,3292
        #   dx  +0,05 -> 8,6142     dx +0,30 -> se cae
        #
        # Se elige +0,10: separa ×3,5 sobre la puerta y el precipicio está en
        # +0,25, así que hay margen por los dos lados.
        p = np.array([[LADO + 0.10, 1.5, 0.0]], dtype=np.float32)
        v = np.zeros((1, 3), dtype=np.float32)
        for _ in range(60):
            p, v = mundo.step(p, v, dt=1.0 / 60.0, gravity=-20.0)
            v[:, 0] = 0.0
            v[:, 2] = 0.0
        contacto = mundo.support_contacts[0]
        assert contacto is not None, "el cuerpo del borde no está apoyado: la escena no vale"
        normal_del_triangulo = 0.0  # la rampa plana es horizontal: 0°
        separacion = abs(contacto.slope_deg - normal_del_triangulo)
        with capsys.disabled():
            print(
                f"\nU5/sabotaje - en la arista: salida {contacto.slope_deg:.4f} grados "
                f"contra la normal del triangulo {normal_del_triangulo:.4f} "
                f"-> separa {separacion:.4f} grados"
            )
        assert separacion > 5.0, (
            f"en la arista la dirección de salida solo separa {separacion:.4f}° de la "
            f"normal del triángulo: el sabotaje no separaría y el criterio no arbitraría"
        )

    def test_el_umbral_de_apoyo_se_puede_cambiar_desde_fuera(self, capsys) -> None:
        """**El mando, que hasta la Fase 22 no estaba conectado.**

        Y el brazo que lo hace arbitrar es el de abajo: reasignar el módulo
        **no** funciona, así que sin la comparación de los dos un criterio que
        solo probara el parámetro pasaría también con el defecto puesto.
        """
        empinada = 70.0
        por_defecto = _mundo(empinada)
        _posar(por_defecto, empinada)
        aflojado = _mundo(empinada, support_ny=0.20)
        _posar(aflojado, empinada)

        with capsys.disabled():
            print(
                f"\nU5/mando - rampa de {empinada} grados\n"
                f"  por defecto (0,5 = 60 grados): support "
                f"{int(por_defecto.support[0])} · contacto "
                f"{'si' if por_defecto.support_contacts[0] else 'no'}\n"
                f"  support_ny=0,20 (78 grados):   support "
                f"{int(aflojado.support[0])} · contacto "
                f"{'si' if aflojado.support_contacts[0] else 'no'}"
            )
        assert por_defecto.support_contacts[0] is None
        contacto = aflojado.support_contacts[0]
        assert contacto is not None, "el mando no cambia nada: sigue sin estar conectado"
        assert abs(contacto.slope_deg - empinada) <= TOLERANCIA_GRADOS

    def test_la_constante_del_modulo_ES_un_mando(self, capsys) -> None:
        """**La trampa, retirada en vez de consagrada.**

        Aquí había un test que afirmaba que reasignar `SUPPORT_NY` **seguía sin
        funcionar**, y lo llamaba «comportamiento conocido». La revisión de la
        Fase 22 lo levantó por lo que era: un defecto con test propio es un
        defecto permanente. Mientras ese test existiera, arreglar la constante
        ponía la batería en rojo, así que el arreglo estaba prohibido por
        escrito.

        El arreglo son dos cosas y hacían falta las dos:

        1. El valor por omisión se resuelve **en la llamada** y no en la firma.
           `support_ny: float = SUPPORT_NY` ata el enlace al importar el módulo.
        2. `engine.collision` deja de re-exportarlo. Un nombre re-exportado es
           una copia del enlace **por construcción** — esa copia no se puede
           arreglar, sólo quitar. El brazo de abajo lo fija.
        """
        empinada = 70.0
        original = dinamico.SUPPORT_NY
        try:
            dinamico.SUPPORT_NY = 0.20  # ~78°: la rampa de 70° pasa a sostener
            aflojado = _mundo(empinada)
            _posar(aflojado, empinada)
            contacto = aflojado.support_contacts[0]
        finally:
            dinamico.SUPPORT_NY = original
        por_defecto = _mundo(empinada)
        _posar(por_defecto, empinada)

        with capsys.disabled():
            print(
                f"\nU5/mando - rampa de {empinada}°, sin pasar `support_ny`\n"
                f"  con SUPPORT_NY={original} (por defecto): contacto "
                f"{'si' if por_defecto.support_contacts[0] else 'no'}\n"
                f"  con SUPPORT_NY=0,20 reasignado:          contacto "
                f"{'si' if contacto else 'no'}"
            )
        assert por_defecto.support_contacts[0] is None, (
            "la rampa empinada sostiene con el valor por defecto: la escena no "
            "separa y este brazo no puede arbitrar nada"
        )
        assert contacto is not None, (
            "reasignar `engine.collision.dynamic.SUPPORT_NY` no cambia nada: la "
            "constante sigue siendo un mando pintado, y el valor por omisión se "
            "sigue atando en la firma"
        )
        assert abs(contacto.slope_deg - empinada) <= TOLERANCIA_GRADOS

    def test_el_paquete_ya_NO_lo_re_exporta(self) -> None:
        """La segunda mitad: la copia del enlace que no se puede arreglar.

        Aunque la constante del módulo funcione, `engine.collision.SUPPORT_NY`
        sería **otro** enlace y reasignarlo no haría nada — exactamente la
        trampa de antes, con otro nombre. Por eso no está.
        """
        assert not hasattr(ec, "SUPPORT_NY"), (
            "`engine.collision` vuelve a re-exportar `SUPPORT_NY`: reasignar esa "
            "copia no cambia el comportamiento, así que es un mando pintado. El "
            "mando vive en `engine.collision.dynamic`"
        )
        assert "SUPPORT_NY" not in getattr(ec, "__all__", ())
        # Y el parámetro, que es la vía documentada, sigue funcionando.
        mundo = _mundo(70.0, support_ny=0.20)
        _posar(mundo, 70.0)
        assert mundo.support_contacts[0] is not None


class TestU5ElProductoUsaESTADefinicion:
    """**El criterio decía «hay una definición y es alcanzable». Faltaba usarla.**

    El encabezado de este fichero nombra las cuatro nociones de apoyo que el
    motor tenía y dice cuál era la peor: `abs(v[1]) < 0.6` en el slice, «la que
    de verdad decidía si se podía saltar, y que dice *apoyado* en el vértice del
    salto». El subsistema 77 escribió la buena — `SupportContact`, con su fuente
    y su pendiente — y el producto **siguió usando la mala**.

    Es el mismo hallazgo que la revisión levantó contra `U1`: un criterio verde
    sobre una pieza que el producto no toca. Un motor con la definición correcta
    entregada y sin llamante no la ha entregado.

    ## Lo que separa a las dos, medido y no argumentado

    1.200 frames del nivel real, guion mínimo de caminar y saltar:

        las dos coinciden                    996 frames (83,0 %)
        `abs(vy)<0,6` dice SI y el motor NO   49 frames ( 4,1 %)
        el motor dice SI y `abs(vy)<0,6` NO  155 frames (12,9 %)

        altura del cuerpo en los falsos «apoyado»: 1,000 .. **4,209 m**

    Los 49 son el vértice del salto: el cuerpo a más de cuatro metros del suelo,
    con la vertical pasando por cero, y la regla vieja diciendo que se puede
    volver a saltar. Los 155 son lo contrario — apoyado de verdad y con vertical
    distinta de cero, que es lo que pasa en una rampa o el frame de aterrizar —,
    y ahí la regla vieja **niega** un salto legítimo.
    """

    FRAMES = 1200

    @staticmethod
    def _discrepancias():
        from games.plataformas.nivel import PLATAFORMA_CENTRO, build_level, build_platform

        from engine.collision import (
            DT,
            ScalarDynamicWorld,
            rigid,
        )

        malla = CollisionMesh(*build_level())
        rejilla = TriangleGrid(malla, cell_size=suggest_cell_size(malla))
        plataforma = TriangleGrid(CollisionMesh(*build_platform()), cell_size=1.25)
        mundo = ScalarDynamicWorld(rejilla)
        mundo.add(plataforma, source_id=1, transform=rigid(None, PLATAFORMA_CENTRO))

        p, v = [(6.0, 1.0, 10.0)], [(0.0, 0.0, 0.0)]
        falsos, negados, alturas = 0, 0, []
        for frame in range(TestU5ElProductoUsaESTADefinicion.FRAMES):
            _vx, vy, _vz = v[0]
            contactos = mundo.support_contacts
            del_motor = bool(contactos) and contactos[0] is not None
            de_la_vertical = abs(vy) < 0.6
            if de_la_vertical and not del_motor:
                falsos += 1
                alturas.append(p[0][1])
            elif del_motor and not de_la_vertical:
                negados += 1
            if de_la_vertical and frame % 45 == 0:
                vy = 8.0
            v = [(3.0, vy, 0.0)]
            p, v = mundo.step(p, v, dt=DT, gravity=-18.0)
        return falsos, negados, alturas

    def test_la_vertical_dice_apoyado_EN_EL_AIRE(self, capsys) -> None:
        """El saboteador es la regla vieja, y no hay que inventarlo: estaba
        escrita en el producto hasta esta fase."""
        falsos, negados, alturas = self._discrepancias()
        with capsys.disabled():
            print(
                f"\nU5/producto - {self.FRAMES} frames, `abs(vy)<0,6` contra "
                f"`support_contacts`\n"
                f"  falso «apoyado» (en el aire): {falsos} frames, a "
                f"{min(alturas, default=0.0):.3f} .. {max(alturas, default=0.0):.3f} m\n"
                f"  apoyo NEGADO estando apoyado: {negados} frames"
            )
        assert falsos > 0, (
            "la regla de la vertical no dice «apoyado» ni una vez en el aire: "
            "entonces las dos definiciones coinciden y sustituirla no arreglaba "
            "nada. Revisa el guion antes de creerte este verde"
        )
        assert max(alturas) > 2.0, (
            f"el falso «apoyado» más alto está a {max(alturas):.3f} m: por debajo "
            f"de un salto no distingue el vértice de estar rozando el suelo"
        )
        assert negados > 0, (
            "la regla de la vertical nunca niega un apoyo real: le falta la mitad "
            "del defecto y el número publicado arriba estaría mal"
        )

    def test_el_slice_decide_el_salto_con_el_contacto_del_motor(self) -> None:
        """**La frontera, y por qué es de forma y no de tiempo.**

        Un producto que volviera a `abs(vy) < 0.6` publicaría los mismos ocho
        observables de `S10` —los ocho pasaron con las dos reglas— así que
        ningún umbral lo cazaría. Lo que lo caza es leer el código.
        """
        import inspect
        import io
        import tokenize

        import games.plataformas.__main__ as slice_

        # **Sólo los tokens de CÓDIGO.** La primera versión buscaba sobre el
        # texto crudo y se cazó a sí misma: el comentario que explica el arreglo
        # cita la regla vieja, así que el brazo salía rojo con el producto ya
        # arreglado. Un banco que lea comentarios no está leyendo el programa.
        crudo = inspect.getsource(slice_.correr)
        fuente = " ".join(
            token.string
            for token in tokenize.generate_tokens(io.StringIO(crudo).readline)
            if token.type not in (tokenize.COMMENT, tokenize.STRING)
        )
        assert "support_contacts" in fuente, (
            "el slice ya no decide el salto con `support_contacts`: la definición "
            "de apoyo del subsistema 77 vuelve a estar entregada y sin llamante"
        )
        assert "abs ( vy ) < 0.6" not in fuente, (
            "la regla de la vertical ha vuelto al producto: dice «apoyado» con el "
            "cuerpo a 4,2 m del suelo"
        )
