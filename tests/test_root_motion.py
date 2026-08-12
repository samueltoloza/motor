"""Banco del subsistema 42 de la Fase 12 — root motion y *foot locking*.

Dos criterios viven aquí:

- **C9**, que es propio del subsistema: el personaje se mueve lo que dice el
  clip, dentro del 0,5 %.
- **C8**, que venía del 41 sin superar. El subsistema 41 dejó su causa aislada
  —no es la sincronización de fase, es la diferencia de longitud de zancada— y
  el *foot locking* es la respuesta, porque clavar el pie es root motion visto
  del otro lado: en vez de creerle a la raíz del clip, se le cree a los pies.
"""

import numpy as np

from anim_fixtures import PIE_IZQ, contactos_declarados, dos_clips, velocidad
from engine.anim.graph import AnimGraph, AnimState, support_world_position
from engine.anim.root_motion import FootLock, RootMotion, root_translation, strip_root

DT = 1.0 / 120.0
FASES = tuple(range(0, 120, 10))


def _grafo(a, b, *, sync_phase: bool = True) -> AnimGraph:
    c = contactos_declarados()
    skel, _, _ = dos_clips()
    return AnimGraph(skel, [AnimState("a", a, c), AnimState("b", b, c)], sync_phase=sync_phase)


def _recorrer(clip, segundos: float, *, strip: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """Reproduce un clip y devuelve `(posición del personaje, pose final)`."""
    _skel, _, _ = dos_clips()
    g = _grafo(clip, clip)
    g.play("a")
    rm = RootMotion()
    rm.reset(g.pose())
    for _ in range(int(segundos / DT)):
        g.update(DT)
        pose = g.pose()
        rm.advance(pose, cycled=g.cycled, cycle_advance=g.cycle_advance)
    pose = g.pose()
    return rm.position, (strip_root(pose) if strip else pose)


class TestC9:
    """**Criterio C9.** Root motion mueve al personaje lo que dice el clip."""

    UMBRAL = 0.5  # por ciento
    SEGUNDOS = 3.0

    def test_el_personaje_avanza_lo_que_dice_el_clip(self, capsys) -> None:
        _, andar, _ = dos_clips()
        recorrido = float(np.linalg.norm(_recorrer(andar, self.SEGUNDOS)[0]))
        esperado = velocidad(andar) * self.SEGUNDOS
        # **El test falla si el clip no desplaza**, que es lo que el panel exigió
        # tras medir que con el clip viejo del banco el camino correcto y el
        # saboteado daban los dos `[0, 0, 0]`: el criterio pasaba por accidente.
        assert esperado >= 1.0, f"el clip solo desplaza {esperado:.3f} m: C9 no mediría nada"
        error = abs(recorrido - esperado) / esperado * 100.0
        with capsys.disabled():
            print(
                f"\nC9 - root motion sobre {self.SEGUNDOS} s de 'andar'\n"
                f"  recorrido {recorrido:.4f} m · esperado {esperado:.4f} m\n"
                f"  error {error:.4f} % (umbral {self.UMBRAL} %)"
            )
        assert error <= self.UMBRAL, f"error {error:.4f} %"

    def test_el_sabotaje_mueve_al_personaje_el_doble(self, capsys) -> None:
        """**Dejar el desplazamiento también en la pose.** El personaje avanza
        dos veces: una porque su transformación se mueve y otra porque su
        esqueleto se aleja dentro de él."""
        skel, andar, _ = dos_clips()
        posicion, pose_limpia = _recorrer(andar, self.SEGUNDOS)
        _, pose_sucia = _recorrer(andar, self.SEGUNDOS, strip=False)
        bien = float(np.linalg.norm(posicion + support_world_position(skel, pose_limpia, 1)))
        mal = float(np.linalg.norm(posicion + support_world_position(skel, pose_sucia, 1)))
        esperado = velocidad(andar) * self.SEGUNDOS
        with capsys.disabled():
            print(
                f"\nC9/sabotaje - sin quitar la raíz de la pose\n"
                f"  con `strip_root`: {bien:.4f} m · sin él: {mal:.4f} m "
                f"(esperado ~{esperado:.4f})"
            )
        assert mal > bien * 1.3, f"el sabotaje no separa: {mal:.4f} contra {bien:.4f}"

    def test_el_cierre_de_ciclo_no_da_un_salto_atras(self) -> None:
        """Sin `cycled`, el frame en que la fase da la vuelta devuelve el ciclo
        entero con el signo cambiado: el personaje vuelve de un salto a donde
        empezó, una vez por zancada."""
        _, andar, _ = dos_clips()
        g = _grafo(andar, andar)
        g.play("a")
        rm = RootMotion()
        rm.reset(g.pose())
        peor = 0.0
        for _ in range(int(2.5 / DT)):
            g.update(DT)
            delta = rm.advance(g.pose(), cycled=g.cycled, cycle_advance=g.cycle_advance)
            peor = max(peor, float(np.linalg.norm(delta)))
        # A 1,52 m/s y 120 Hz, un frame son 0,0127 m. Un salto de ciclo sería 1,52.
        assert peor < 0.05, f"un frame movió {peor:.4f} m: hay un salto de ciclo"

    def test_sin_reset_el_primer_frame_no_mueve(self) -> None:
        _, andar, _ = dos_clips()
        g = _grafo(andar, andar)
        g.play("a")
        rm = RootMotion()
        assert float(np.linalg.norm(rm.advance(g.pose()))) == 0.0

    def test_strip_root_no_toca_la_pose_original(self) -> None:
        """La copia no es opcional: un llamante que reutilice la pose vería su
        raíz borrada por debajo y el personaje se quedaría plantado."""
        _, andar, _ = dos_clips()
        g = _grafo(andar, andar)
        g.play("a")
        g.update(0.3)
        pose = g.pose()
        antes = root_translation(pose).copy()
        strip_root(pose)
        assert np.allclose(root_translation(pose), antes)


def deslizamiento(a, b, *, foot_lock: bool, sync_phase: bool = True) -> tuple[float, float]:
    """Deslizamiento del pie de apoyo, en % de la velocidad del personaje.

    Devuelve `(residual, tapado)`, los dos como mediana del barrido de fases:

    - **residual**: cuánto se mueve el pie de apoyo respecto al suelo. Es lo que
      ve el jugador y lo que C8 acota.
    - **tapado**: cuánto tiene que corregir el `FootLock` **en el plano** para
      dejarlo clavado. Es la salud del sistema, y sin él el criterio no puede
      distinguir «no patina» de «patina y alguien lo está escondiendo».

    Hacen falta los dos. Medido: con el root motion duplicado en el plano —100 %
    de patinaje inyectado— el residual solo sube de 2,07 % a 8,05 %, porque el
    lock corrige cada frame y el residual únicamente refleja la deriva de uno.
    El tapado, en cambio, es proporcional al patinaje real.
    """
    skel, _, _ = dos_clips()
    va, vb = velocidad(a), velocidad(b)
    por_fase, tapado_por_fase = [], []
    for rodaje in FASES:
        g = _grafo(a, b, sync_phase=sync_phase)
        g.play("a")
        rm, fl = RootMotion(), FootLock()
        rm.reset(g.pose())
        for _ in range(rodaje):
            g.update(DT)
            rm.advance(g.pose(), cycled=g.cycled, cycle_advance=g.cycle_advance)
        g.request("b", duration=0.5)
        ratios, correcciones, previo = [], [], None
        for _ in range(int(0.5 / DT)):
            g.update(DT)
            pose = g.pose()
            rm.advance(pose, cycled=g.cycled, cycle_advance=g.cycle_advance)
            nodo = g.support_node
            if nodo is None:
                previo = None
                continue
            # **El pie SIN corregir es el que se mide.** Guardar el corregido
            # como referencia del frame siguiente compara el ancla consigo misma:
            # en el plano la diferencia sale **idénticamente 0,000e+00**, y no
            # por estar bien. Medido con la versión anterior: inyectando una
            # deriva lateral de hasta 60 m/s —40× la velocidad del personaje— el
            # número seguía dando 1,892 %, y un mutante que duplicaba el root
            # motion solo en el plano —100 % de patinaje— pasaba C8 con los
            # mismos dígitos. La sensibilidad era 100 % vertical, justo el eje
            # que `FootLock` declara no corregir.
            crudo = support_world_position(skel, strip_root(pose), nodo) + rm.position
            if previo is not None and previo[0] == nodo:
                v_ahora = va * (1.0 - g.weight) + vb * g.weight
                ratios.append(float(np.linalg.norm(crudo - previo[1]) / DT / v_ahora))
            previo = (nodo, crudo.copy())
            if foot_lock:
                # La corrección se aplica DESPUÉS de medir, para que el frame
                # siguiente parta de una posición ya clavada — que es lo que el
                # lock hace en producción.
                correccion = fl.correction(crudo, nodo)
                rm.position = rm.position + correccion
                v_ahora = va * (1.0 - g.weight) + vb * g.weight
                correcciones.append(float(np.hypot(correccion[0], correccion[2]) / DT / v_ahora))
        por_fase.append(float(np.median(ratios)) * 100.0)
        tapado_por_fase.append(float(np.median(correcciones)) * 100.0 if correcciones else 0.0)
    return float(np.median(por_fase)), float(np.median(tapado_por_fase))


class TestC8:
    """**Criterio C8**, cerrado aquí. La transición no produce paso deslizante.

    El subsistema 41 lo dejó sin superar con **33,75 %** contra un umbral del
    30 %, y con la causa aislada: no era la sincronización de fase —cambiar solo
    el periodo daba 0,47 %— sino la diferencia de **longitud** de zancada, que
    ninguna sincronización arregla. El *foot locking* sí, porque no ajusta el
    ritmo: clava el pie y mueve al personaje.
    """

    UMBRAL = 30.0
    #: El umbral que el diseño pedía **antes** de la enmienda del panel. Se
    #: subió a 30 % porque «lo suspendía la implementación correcta» — y era
    #: verdad, porque faltaba esta pieza. Con ella puesta, el original vuelve a
    #: ser alcanzable **y además es el único que distingue el sabotaje**.
    UMBRAL_ORIGINAL = 10.0

    #: Cuánto puede tapar el `FootLock` sin que se considere que está
    #: escondiendo un problema, en % de la velocidad del personaje. **Es la
    #: guarda que faltaba**: sin ella, C8 no distingue «no patina» de «patina y
    #: alguien lo corrige cada frame», y un mutante que duplica el root motion
    #: en el plano —100 % de patinaje— pasaba el criterio.
    UMBRAL_TAPADO = 60.0

    def test_c8_con_foot_locking(self, capsys) -> None:
        _, andar, correr = dos_clips()
        sano, tapado = deslizamiento(andar, correr, foot_lock=True)
        roto, tapado_roto = deslizamiento(andar, correr, foot_lock=True, sync_phase=False)
        sin_lock, _ = deslizamiento(andar, correr, foot_lock=False)
        with capsys.disabled():
            print(
                f"\nC8 - deslizamiento del pie de apoyo, transicion 0,5 s, "
                f"barrido de {len(FASES)} fases\n"
                f"  con foot locking:  sano {sano:.3f} %  sabotaje {roto:.3f} %  "
                f"-> separacion {roto / sano:.2f}x\n"
                f"  lo que el lock TAPA: sano {tapado:.3f} %  sabotaje "
                f"{tapado_roto:.3f} %  (umbral {self.UMBRAL_TAPADO} %)\n"
                f"  sin foot locking:  sano {sin_lock:.3f} %  (era lo que dejo el 41)\n"
                f"  umbral vigente {self.UMBRAL} % · umbral original del diseno "
                f"{self.UMBRAL_ORIGINAL} %"
            )
        assert sano <= self.UMBRAL, f"{sano:.3f} % sobre el umbral"
        # Y lo que de verdad importa: con el umbral original el criterio vuelve a
        # arbitrar. Con el 30 % vigente el sabotaje (21,7 %) también pasaría.
        assert sano <= self.UMBRAL_ORIGINAL, f"{sano:.3f} % no alcanza el umbral original"
        assert roto > self.UMBRAL_ORIGINAL, (
            f"el sabotaje ({roto:.3f} %) pasa el umbral original: C8 no arbitraría"
        )
        assert sano < sin_lock / 5.0, "el foot locking apenas mejora: no es él quien lo arregla"
        # **La guarda contra un lock que esconde el problema.** Sin ella, C8 mide
        # el residual —que el lock deja siempre pequeño— y no el patinaje real.
        assert tapado <= self.UMBRAL_TAPADO, (
            f"el lock tapa {tapado:.3f} % de la velocidad del personaje: "
            f"hay patinaje escondido, no ausencia de patinaje"
        )


class TestFootLock:
    def test_al_cambiar_de_pie_se_reengancha_en_vez_de_corregir(self) -> None:
        """La distancia entre los dos pies no es deslizamiento, es geometría.
        Corregirla teletransportaría al personaje media zancada en un frame."""
        fl = FootLock()
        assert np.allclose(fl.correction(np.array([0.0, 0.0, 0.0]), 8), 0.0)
        # Mismo pie, movido: corrige.
        c = fl.correction(np.array([0.3, 0.0, 0.0]), 8)
        assert np.allclose(c, [-0.3, 0.0, 0.0])
        # Pie distinto: se reengancha, sin corrección.
        assert np.allclose(fl.correction(np.array([9.0, 0.0, 9.0]), 9), 0.0)
        assert fl.anchored_node == 9

    def test_sin_pie_de_apoyo_suelta_el_ancla(self) -> None:
        fl = FootLock()
        fl.correction(np.array([1.0, 0.0, 1.0]), PIE_IZQ)
        assert fl.anchored_node == PIE_IZQ
        assert np.allclose(fl.correction(np.array([2.0, 0.0, 2.0]), None), 0.0)
        assert fl.anchored_node is None

    def test_solo_corrige_en_el_plano(self) -> None:
        """La vertical la lleva el clip: el balanceo de cadera es parte del
        gesto, y corregirlo aplanaría la marcha."""
        fl = FootLock()
        fl.correction(np.array([0.0, 0.0, 0.0]), 8)
        c = fl.correction(np.array([0.1, 0.5, 0.2]), 8)
        assert c[1] == 0.0
        assert np.allclose(c[[0, 2]], [-0.1, -0.2])

    def test_release_desengancha(self) -> None:
        fl = FootLock()
        fl.correction(np.array([1.0, 0.0, 1.0]), 8)
        fl.release()
        assert fl.anchored_node is None
        assert np.allclose(fl.correction(np.array([5.0, 0.0, 5.0]), 8), 0.0)
