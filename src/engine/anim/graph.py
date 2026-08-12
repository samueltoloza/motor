"""Subsistema 41 de la Fase 12 — grafo de estados con transiciones.

Un grafo de animación es poco código y una decisión: **qué avanza durante una
transición**. Lo demás —estados, aristas, un peso que va de 0 a 1— es
contabilidad.

## El *stride warping*, que es de lo que trata el criterio C8

Andar dura 1,0 s por ciclo y correr 0,6 s. Si durante la transición cada clip
avanza **su propia** fase con **su propio** periodo, a los 0,3 s uno va por el
30 % de su zancada y el otro por el 50 %: se mezcla el pie que apoya con el que
está en el aire, y el personaje patina. Eso es el sabotaje declarado de C8.

Lo que hace este módulo es lo contrario: hay **una sola fase**, común a los dos
clips, y lo que se interpola es el **periodo** con el que esa fase avanza. A
mitad de una transición andar→correr la fase corre a `1/0,8 s`, los dos clips se
muestrean en el mismo punto de su ciclo, y los pies pisan a la vez.

El panel de diseño lo encontró faltando (hallazgo B4): sin esto, C8 medía 1,099
contra un umbral de 0,10, y la implementación «correcta» de entonces daba 0,235
— o sea que **el criterio lo suspendía el código bueno**, porque el código bueno
no tenía con qué sincronizar.

## Reemplazar una transición a medias: la mezcla se congela, no se tira

Pedir un estado nuevo mientras otra transición está en curso **reemplaza** el
destino, y lo que queda como origen de la nueva transición no es el estado de
partida de la vieja sino **la mezcla que sonaba en ese instante**.

Escrito así porque la versión anterior decía «arranca desde la pose actual» y
hacía lo contrario: al pedir C a mitad de A→B, el peso volvía a 0 y la pose
saltaba a A de golpe. Medido con el defecto dentro, en un solo frame: **0,2028 m
de traslación y 17,32° de giro**. Es el defecto que más se ve de todos —un
personaje que da un tirón cada vez que el jugador cambia de idea a mitad de
giro— y el único aviso era una frase de la documentación que decía justo lo que
no pasaba.

Por eso el origen es un `dict` de nombre → peso y no un nombre: congelar la
mezcla de A y B como origen de la transición a C mantiene la pose continua, y
el diccionario está **acotado por el número de estados del grafo** aunque el
jugador cambie de idea cien veces — no crece un nivel por cambio.

Sigue sin haber **colas**: la transición abandonada no se retoma. Encolar
exigiría decidir qué pasa con su fase, y esa decisión no la pide ningún criterio
de esta fase.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from engine.anim.blend import blend_poses, sample_blended
from engine.anim.contacts import ClipContacts

#: Duración por defecto de una transición, en segundos. **0,5 s es el valor que
#: C8 declara**, y declararlo importa: el panel midió que la duración *decide el
#: resultado* del criterio —con 2 s cualquier implementación pasa y con 0,1 s no
#: pasa ninguna—, así que un criterio sin duración declarada no mide el sistema,
#: mide la duración que eligiera quien corriera el banco.
DEFAULT_TRANSITION = 0.5


@dataclass(frozen=True, slots=True)
class AnimState:
    """Un estado: un clip y su anotación de contacto.

    Los contactos van **con el estado y no aparte** porque son del clip: un
    estado con los contactos de otro clip no da ningún error, solo sincroniza
    por el pie equivocado.
    """

    name: str
    clip: object
    contacts: ClipContacts = field(default_factory=ClipContacts)

    @property
    def period(self) -> float:
        return float(self.clip.duration)


class AnimGraph:
    """Estados, transiciones y una fase común.

    La fase es **una sola** para todo el grafo, y ese es el mecanismo del
    *stride warping*: lo que cambia durante una transición no es la fase de cada
    clip por su cuenta, sino la velocidad a la que corre la fase compartida.
    """

    __slots__ = (
        "_current",
        "_cycled",
        "_elapsed",
        "_mix",
        "_phase",
        "_phase_b",
        "_skel",
        "_states",
        "_sync_node",
        "_sync_phase",
        "_target",
        "_transition",
    )

    def __init__(self, skel, states, *, sync_phase: bool = True, sync_node: int | None = None):
        """`sync_phase=False` es el **sabotaje declarado de C8**: cada clip
        avanza su propia fase con su propio periodo, que es lo que hace patinar.

        `sync_node` es el pie con el que alinear los contactos de dos clips que
        no compartan parametrización. Con `None` no se alinea nada, que es lo
        correcto cuando los clips ya vienen en fase — alinear a ciegas metería
        un desfase donde no lo había.
        """
        self._skel = skel
        self._states = {s.name: s for s in states}
        if not self._states:
            raise ValueError("un grafo sin estados no puede reproducir nada")
        self._current = next(iter(self._states))
        #: El ORIGEN de la transición en curso, como mezcla nombre → peso que
        #: suma 1. Con una transición normal tiene un solo estado y todo se
        #: comporta como antes; solo se puebla al reemplazar una transición a
        #: medias, y ahí es lo que evita el tirón.
        self._mix: dict[str, float] = {self._current: 1.0}
        self._target: str | None = None
        self._phase = 0.0
        self._phase_b = 0.0
        self._elapsed = 0.0
        self._transition = DEFAULT_TRANSITION
        self._sync_phase = bool(sync_phase)
        self._sync_node = sync_node
        self._cycled = False

    # -- consulta --

    @property
    def current(self) -> str:
        return self._current

    @property
    def target(self) -> str | None:
        """El estado al que se está transicionando, o `None` si no hay ninguna."""
        return self._target

    @property
    def phase(self) -> float:
        return self._phase

    @property
    def weight(self) -> float:
        """Cuánto pesa el destino, en [0, 1]. Sin transición en curso, 0."""
        if self._target is None:
            return 0.0
        if self._transition <= 0.0:
            return 1.0
        return min(1.0, self._elapsed / self._transition)

    def weights(self) -> dict[str, float]:
        """Los pesos **efectivos** de este instante, nombre → peso, suman 1.

        Es la mezcla de origen escalada por lo que le queda, más el destino con
        lo que ya ha ganado. Sin transición devuelve la mezcla tal cual, que
        casi siempre es un solo estado con peso 1.
        """
        if self._target is None:
            return dict(self._mix)
        w = self.weight
        out = {name: share * (1.0 - w) for name, share in self._mix.items()}
        out[self._target] = out.get(self._target, 0.0) + w
        return out

    @property
    def period(self) -> float:
        """El periodo del ciclo **ahora**, interpolado entre los estados vivos.

        Es el corazón del *stride warping*. Sin interpolarlo, la fase correría
        al ritmo de uno de los clips y el otro iría a destiempo justo mientras
        más se le ve — a mitad de la mezcla, cuando pesa la mitad.
        """
        active = self.weights()
        if len(active) == 1:
            return self._states[next(iter(active))].period
        # **Se interpola la FRECUENCIA, no el periodo.** Lo que avanza la fase
        # es `1/T`, así que promediar `T` da una velocidad de zancada que no es
        # la media de las dos: entre 1,0 s y 0,6 s, el punto medio en periodo
        # (0,80 s) corre a 1,25 pasos/s mientras el punto medio en frecuencia
        # (0,75 s) corre a 1,33 — que es la media de 1,00 y 1,67. La segunda es
        # la que mantiene el pie pisando donde toca.
        periodos = [(self._states[n].period, w) for n, w in active.items()]
        if any(t <= 0.0 for t, _ in periodos):
            return sum(t * w for t, w in periodos)
        return 1.0 / sum((1.0 / t) * w for t, w in periodos)

    @property
    def cycled(self) -> bool:
        """Si la fase dio la vuelta en el último `update`.

        Lo necesita el root motion: en ese frame la raíz del clip salta de su
        final a su principio, y restar posiciones sin saberlo devuelve el ciclo
        entero con el signo cambiado — el personaje vuelve de un salto a donde
        empezó, una vez por zancada.
        """
        return self._cycled

    @property
    def cycle_advance(self) -> np.ndarray:
        """Desplazamiento de la raíz en un ciclo entero, interpolado. `(3,)`.

        Se toma del **canal de la raíz** de cada clip y no de la diferencia
        entre su primera y su última pose muestreada: la última llave y la
        primera son el mismo instante del ciclo, y muestrear las dos daría cero.
        """
        total = np.zeros(3, dtype=np.float64)
        for name, w in self.weights().items():
            total += self._advance_of(self._states[name]) * w
        return total

    @staticmethod
    def _advance_of(state: AnimState) -> np.ndarray:
        clip = state.clip
        for channel in clip.channels:
            if channel.path == "translation" and channel.node == 0:
                values = np.asarray(channel.values, dtype=np.float64)
                return values[-1] - values[0]
        return np.zeros(3, dtype=np.float64)

    @property
    def support_node(self) -> int | None:
        """El nodo que apoya ahora, según la anotación del estado dominante.

        **El dominante y no siempre el de origen**: pasada la mitad de la
        transición manda el destino, y seguir consultando al de origen daría el
        pie contrario justo en la segunda mitad.
        """
        active = self.weights()
        dominante = max(active, key=lambda n: active[n])
        return self._states[dominante].contacts.support_at(self._phase)

    # -- mando --

    def play(self, name: str) -> None:
        """Salta a un estado **sin transición**. Reinicia la fase."""
        self._require(name)
        self._current = name
        self._mix = {name: 1.0}
        self._target = None
        self._phase = 0.0
        self._phase_b = 0.0
        self._elapsed = 0.0
        self._cycled = False

    def request(self, name: str, *, duration: float = DEFAULT_TRANSITION) -> None:
        """Pide una transición al estado `name`, con su duración declarada.

        Pedir el estado en el que ya se está **no hace nada**: reiniciar la
        transición cada frame porque el juego repite la orden dejaría al
        personaje congelado a mitad de mezcla para siempre.
        """
        self._require(name)
        if name == self._current and self._target is None:
            return
        if name == self._target:
            return
        if duration < 0.0:
            raise ValueError(f"duration={duration}: una transición no dura menos que nada")
        if self._target is not None:
            # **Se congela la mezcla que suena AHORA como origen de la nueva.**
            # Poner el origen viejo devolvería el peso a 0 con la pose ya a
            # medio camino, y eso es un tirón proporcional a lo que llevara
            # avanzado: a mitad de A→B pedir C tiraba media mezcla de golpe.
            self._mix = self.weights()
            # El nombre de referencia —el que informa `current` y el que ancla
            # los desfases de contacto— es el dominante de esa mezcla. Se fija
            # aquí y no se recalcula por frame: un ancla que cambia sola movería
            # la fase de todos los demás con ella.
            self._current = max(self._mix, key=lambda n: self._mix[n])
        self._target = name
        self._transition = float(duration)
        self._elapsed = 0.0
        # El reloj propio del destino, que solo usa el camino saboteado.
        self._phase_b = 0.0

    def update(self, dt: float) -> None:
        """Avanza la fase y el peso de la transición."""
        if dt < 0.0:
            raise ValueError(f"dt={dt}: el tiempo no va hacia atrás")
        if self._target is not None:
            self._elapsed += dt
        # La fase avanza con el periodo **de ahora**, que es el interpolado. Se
        # lee después de sumar `_elapsed` para que el peso de este frame sea el
        # que manda, y antes de cerrar la transición para que el último frame no
        # dé un salto de ritmo.
        periodo = self.period
        self._cycled = False
        if periodo > 0.0:
            avanzada = self._phase + dt / periodo
            self._cycled = avanzada >= 1.0
            self._phase = avanzada % 1.0
        if self._target is not None:
            destino = self._states[self._target].period
            if destino > 0.0:
                self._phase_b = (self._phase_b + dt / destino) % 1.0
        if self._target is not None and self._elapsed >= self._transition:
            self._current = self._target
            self._mix = {self._current: 1.0}
            self._target = None
            self._elapsed = 0.0

    # -- resultado --

    def pose(self):
        """La pose local `(t, r, s)` de este instante."""
        estado_a = self._states[self._current]
        if self._target is None and len(self._mix) == 1:
            from engine.assets.skeleton import sample_clip

            return sample_clip(estado_a.clip, self._skel, self._phase * estado_a.period)
        if len(self._mix) > 1:
            # Origen con varios estados: solo pasa tras reemplazar una
            # transición a medias. Se mezcla incrementalmente en el orden del
            # diccionario, que con dos estados da exactamente lo mismo que la
            # ruta de siempre — de ahí que C7 y C8 midan lo que medían.
            return self._blend_mix(self.weights())
        estado_b = self._states[self._target]
        if not self._sync_phase:
            # **El sabotaje declarado de C8: cada clip con su propio reloj.** El
            # destino arranca su ciclo desde cero al pedir la transición, que es
            # lo que hace un grafo que no sincroniza nada. Mientras el origen va
            # por donde iba, el destino empieza a pisar desde el principio: se
            # mezcla el pie que apoya con el que vuela.
            from engine.assets.skeleton import sample_clip

            pose_a = sample_clip(estado_a.clip, self._skel, self._phase * estado_a.period)
            pose_b = sample_clip(estado_b.clip, self._skel, self._phase_b * estado_b.period)
            return blend_poses(pose_a, pose_b, self.weight)
        return sample_blended(
            estado_a.clip,
            estado_b.clip,
            self._skel,
            phase=self._phase,
            w=self.weight,
            phase_offset=self._offset(estado_a, estado_b),
        )

    def _blend_mix(self, active: dict[str, float]):
        """Mezcla N estados muestreados a la MISMA fase, por acumulación.

        `blend_poses(acc, nuevo, w_i / (w_acumulado + w_i))` da el mismo
        resultado que una media ponderada para traslaciones y escalas, y para
        las rotaciones es el slerp encadenado que usa todo el mundo. Los pesos
        nulos se saltan: mezclar con peso 0 no cambia el resultado pero
        renormaliza el cuaternión, y eso mueve el último bit sin razón.
        """
        from engine.assets.skeleton import sample_clip

        acumulado = 0.0
        pose = None
        for name, w in active.items():
            if w <= 0.0:
                continue
            estado = self._states[name]
            fase = (self._phase + self._offset_to(name)) % 1.0
            sample = sample_clip(estado.clip, self._skel, fase * estado.period)
            if pose is None:
                pose, acumulado = sample, w
            else:
                pose = blend_poses(pose, sample, w / (acumulado + w))
                acumulado += w
        if pose is None:
            estado = self._states[self._current]
            return sample_clip(estado.clip, self._skel, self._phase * estado.period)
        return pose

    def _offset_to(self, name: str) -> float:
        if self._sync_node is None or name == self._current:
            return 0.0
        return self._states[self._current].contacts.phase_offset_to(
            self._states[name].contacts, self._sync_node
        )

    def _offset(self, a: AnimState, b: AnimState) -> float:
        if self._sync_node is None:
            return 0.0
        return a.contacts.phase_offset_to(b.contacts, self._sync_node)

    def _require(self, name: str) -> None:
        if name not in self._states:
            raise KeyError(f"estado {name!r} desconocido: hay {sorted(self._states)}")


def support_world_position(skel, pose, node: int) -> np.ndarray:
    """Posición en el mundo de un nodo, dada una pose local. `(3,)`.

    La usa el banco de C8 para seguir el pie de apoyo. Vive aquí y no en el
    banco porque la necesita cualquiera que quiera clavar un pie —el *IK* de
    apoyo del futuro, sin ir más lejos— y duplicarla sería tener dos
    convenciones de «dónde está el pie».
    """
    from engine.assets.skeleton import global_poses

    t, r, s = pose
    return np.asarray(global_poses(skel, t=t, r=r, s=s)[node][3, :3], dtype=np.float64)
