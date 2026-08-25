"""Criterio `S7` de la Fase 20: plataformas móviles y transporte.

El `S7` del diseño v1 no arbitraba por tres razones que el panel midió:

1. **Su puerta de 1 cm era el suelo de ruido.** La implementación *correcta*
   deriva 0,53 cm a radio 0,5 y 0,81 a radio 1,5 — margen ×1,24. Y esa deriva ni
   siquiera es del transporte: es **gravedad × teselación** dentro del
   resolvedor, y con la placa sin teselar desaparece (0,0009 cm).
2. **Su sabotaje no separaba** cuando el cuerpo se apoya sobre el eje de giro:
   0,0000 cm contra 0,0000 cm, porque ahí el delta rotacional es exactamente
   cero. Por eso el radio al eje es **parte del criterio**, no detalle del banco.
3. **Prometía el caso de dos plataformas y no escribía su condición de fallo.**

Se parte en tres: `S7a` con puerta dura y sin gravedad, `S7b` con gravedad y
número publicado, y `S7c` con las tres configuraciones y sus tres condiciones.
"""

import numpy as np

from engine.collision.dynamic import (
    STATIC_SOURCE,
    DynamicMesh,
    DynamicWorld,
    invert_rigid,
    rigid,
    rotation_y,
)
from engine.collision.grid import TriangleGrid
from engine.collision.mesh import CollisionMesh
from engine.collision.resolve import BODY_RADIUS, DT

FRAMES = 600


def _placa(size: float = 8.0, divisions: int = 8) -> TriangleGrid:
    """Placa horizontal centrada en el origen local, teselada o de una pieza."""
    verts: list = []
    step = size / divisions
    half = size / 2.0
    for i in range(divisions):
        for j in range(divisions):
            x0, x1 = -half + i * step, -half + (i + 1) * step
            z0, z1 = -half + j * step, -half + (j + 1) * step
            verts += [
                [x0, 0.0, z0],
                [x0, 0.0, z1],
                [x1, 0.0, z1],
                [x0, 0.0, z0],
                [x1, 0.0, z1],
                [x1, 0.0, z0],
            ]
    mesh = CollisionMesh(np.array(verts, dtype=np.float32), np.arange(len(verts), dtype=np.uint32))
    return TriangleGrid(mesh, cell_size=max(step, 0.5))


def _rot_z(angulo: float) -> np.ndarray:
    """Rotación alrededor de Z: inclina la placa sin sacarla del plano XZ."""
    c, s = np.cos(angulo), np.sin(angulo)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)


def _mundo(instancias):
    mundo = DynamicWorld()
    for m in instancias:
        mundo.add(m)
    return mundo


def _asentar(mundo, p, v):
    """Un paso quieto para que el soporte quede establecido antes de medir.

    Sin él, el primer frame no transporta a nadie —no hay soporte del frame
    anterior— y la medida arrancaría con un frame de retraso que se lee como
    deriva del transporte.
    """
    return mundo.step(p, v, dt=DT)


class TestS7aTransporteFiel:
    def _correr(self, *, omega: float, vx: float, rho: float, sabotaje: str | None = None):
        grid = _placa()
        placa = DynamicMesh(grid, source_id=1)
        mundo = _mundo([placa])

        p = np.array([[rho, BODY_RADIUS, 0.0]], dtype=np.float32)
        v = np.zeros((1, 3), dtype=np.float32)
        p, v = _asentar(mundo, p, v)
        local_inicial = (invert_rigid(placa.transform) @ np.append(p[0], 1.0))[:3]

        for frame in range(1, FRAMES + 1):
            t = frame * DT
            matriz = rigid(rotation_y(omega * t), (vx * t, 0.0, 0.0))
            placa.set_transform(matriz)

            # **Los sabotajes transportan UNA vez, igual que el camino sano.**
            # Antes aplicaban su transporte y luego `step` volvía a transportar
            # con el delta correcto: 1.201 llamadas en 600 frames, y las cifras
            # publicadas —357,6 y 408,6 cm— eran de «transportar doble», no del
            # defecto declarado. Con `transport=False` el frame no transporta y
            # el banco mide el sabotaje que dice medir.
            if sabotaje == "solo_traslacion":
                # El delta pierde la rotación: la plataforma gira debajo del
                # cuerpo y el cuerpo no se entera.
                solo_t = rigid(None, (vx * DT, 0.0, 0.0))
                p = np.ascontiguousarray(
                    (p.astype(np.float64) @ solo_t[:3, :3].T + solo_t[:3, 3]), dtype=np.float32
                )
            elif sabotaje == "euler":
                # Integrar v + ω×r por Euler en vez de aplicar la transformada.
                centro = np.array([vx * t, 0.0, 0.0], dtype=np.float64)
                r = p[0].astype(np.float64) - centro
                giro = np.cross(np.array([0.0, omega, 0.0]), r)
                p = (p[0].astype(np.float64) + (giro + np.array([vx, 0.0, 0.0])) * DT).astype(
                    np.float32
                )[None, :]

            p, v = mundo.step(p, v, dt=DT, transport=sabotaje is None)

        local_final = (invert_rigid(placa.transform) @ np.append(p[0], 1.0))[:3]
        return float(np.linalg.norm(local_final - local_inicial)) * 100.0  # cm

    def test_el_transporte_correcto_deriva_menos_de_un_milimetro(self) -> None:
        """La puerta dura, sin gravedad y con el radio al eje declarado."""
        deriva = self._correr(omega=1.0, vx=2.0, rho=1.5)
        print(f"\nS7a deriva del camino correcto: {deriva:.5f} cm")
        assert deriva < 0.1, f"{deriva:.5f} cm de deriva en {FRAMES} frames"

    def test_el_sabotaje_de_solo_traslacion_separa(self) -> None:
        """Perder la rotación en el delta tiene que dar metros, no milímetros."""
        deriva = self._correr(omega=1.0, vx=2.0, rho=1.5, sabotaje="solo_traslacion")
        print(f"S7a sabotaje solo-traslación: {deriva:.3f} cm")
        assert deriva >= 100.0, f"el sabotaje solo produjo {deriva:.3f} cm"

    def test_el_sabotaje_de_euler_separa(self) -> None:
        """El sabotaje que importa: el error que se comete de verdad.

        Integrar la velocidad del sólido rígido (`v + ω×r`) por Euler en vez de
        aplicar la transformada es lo que escribe alguien que entiende el
        problema. El `S7` del v1 ni lo nombraba.
        """
        deriva = self._correr(omega=1.0, vx=2.0, rho=1.5, sabotaje="euler")
        print(f"S7a sabotaje Euler: {deriva:.3f} cm")
        assert deriva >= 5.0, f"el sabotaje de Euler solo produjo {deriva:.3f} cm"

    def test_sobre_el_eje_el_sabotaje_no_separa(self) -> None:
        """El control que justifica que el radio sea parte del criterio.

        Sobre el eje de giro el delta rotacional es **exactamente cero** y el
        código saboteado es indistinguible del correcto. Un criterio que no dice
        dónde poner el cuerpo puede pasar en verde con el transporte rotacional
        sin implementar.
        """
        correcto = self._correr(omega=1.0, vx=0.0, rho=0.0)
        saboteado = self._correr(omega=1.0, vx=0.0, rho=0.0, sabotaje="solo_traslacion")
        print(f"S7a sobre el eje: correcto {correcto:.5f} cm, saboteado {saboteado:.5f} cm")
        assert abs(correcto - saboteado) < 0.1, (
            "sobre el eje el sabotaje SÍ separó, lo que invalida el motivo por el "
            "que S7a declara el radio"
        )


class TestS7bApoyoConGravedad:
    def test_la_deriva_con_gravedad_se_publica_con_sus_controles(self) -> None:
        """Número publicado, sin puerta — y **con los dos controles**.

        Sin ellos, los 0,8 cm que el panel midió se leen como error de transporte
        y son artefacto del resolvedor: el cuerpo se hunde por la gravedad y,
        cuando el punto más cercano cae en una arista interior de la teselación,
        la dirección de salida tiene componente horizontal.
        """
        medidas = {}
        for nombre, divisions, mueve in (
            ("completo", 8, True),
            ("control nulo: plataforma quieta", 8, False),
            ("placa sin teselar", 1, True),
        ):
            grid = _placa(divisions=divisions)
            placa = DynamicMesh(grid, source_id=1)
            mundo = _mundo([placa])
            p = np.array([[1.5, BODY_RADIUS, 0.0]], dtype=np.float32)
            v = np.zeros((1, 3), dtype=np.float32)
            p, v = _asentar(mundo, p, v)
            inicial = (invert_rigid(placa.transform) @ np.append(p[0], 1.0))[:3]

            for frame in range(1, FRAMES + 1):
                t = frame * DT
                if mueve:
                    placa.set_transform(rigid(rotation_y(1.0 * t), (2.0 * t, 0.0, 0.0)))
                p, v = mundo.step(p, v, dt=DT, gravity=-9.81)

            final = (invert_rigid(placa.transform) @ np.append(p[0], 1.0))[:3]
            medidas[nombre] = float(np.linalg.norm(final - inicial)) * 100.0

        print("\nS7b deriva con gravedad:")
        for nombre, cm in medidas.items():
            print(f"  {nombre}: {cm:.5f} cm")

        assert medidas["control nulo: plataforma quieta"] < 0.01, (
            "con la plataforma quieta hubo deriva: no es del transporte y el "
            "control no aísla lo que dice aislar"
        )
        assert medidas["completo"] < 5.0, "la deriva con gravedad se disparó"


class TestS7cDosPlataformas:
    def _dos_placas(self):
        """Dos placas coplanarias **solapadas**, no dos placas que se rozan.

        Con placas pequeñas que solo se tocan en una costura, el cuerpo se cae de
        ellas a los pocos frames y **el sabotaje deja de tener dónde
        realimentarse**: acumular deltas daba 5,4 m contra 3,9 del camino sano,
        un cociente de 1,4 que no separa nada. El defecto que `S7c` persigue es
        realimentación positiva —el delta rotacional crece con la distancia al
        eje, el cuerpo se aleja, el delta crece más— y para que exista el cuerpo
        tiene que **seguir sostenido por las dos** mientras se aleja.

        Es la tercera vez en esta fase que un banco pasa en verde sin visitar el
        régimen del defecto.
        """
        grid = _placa(size=16.0, divisions=8)
        a = DynamicMesh(grid, source_id=1, transform=rigid(None, (-0.5, 0.0, 0.0)))
        b = DynamicMesh(grid, source_id=2, transform=rigid(None, (0.5, 0.0, 0.0)))
        return a, b

    def _dos_placas_inclinadas(self, angulo: float = 0.15):
        """Dos placas **inclinadas**, que es donde el defecto de C3 existe.

        Con placas horizontales el resolvedor secuencial da **0,000e+00** de
        diferencia entre permutaciones: la revisión escribió el defecto y lo
        midió, y el brazo lo dejaba pasar en verde. El diseño midió sus 12,6 cm
        con inclinaciones de 0,15 y 0,35 rad, y el banco las había puesto planas.
        Con 0,15 rad el defecto reaparece: 0,113 m.
        """
        grid = _placa(size=16.0, divisions=8)
        inclina_a = rigid(_rot_z(angulo), (-0.5, 0.0, 0.0))
        inclina_b = rigid(_rot_z(-angulo), (0.5, 0.0, 0.0))
        return (
            DynamicMesh(grid, source_id=1, transform=inclina_a),
            DynamicMesh(grid, source_id=2, transform=inclina_b),
        )

    def _correr(self, config: str, *, orden_invertido=False, politica="single"):
        a, b = self._dos_placas()
        mundo = _mundo([b, a] if orden_invertido else [a, b])

        p = np.array([[0.0, BODY_RADIUS, 0.0]], dtype=np.float32)
        v = np.zeros((1, 3), dtype=np.float32)
        p, v = _asentar(mundo, p, v)

        sin_apoyo = 0
        for frame in range(1, FRAMES + 1):
            t = frame * DT
            if config == "opuestas":
                a.set_transform(rigid(None, (-0.5 - 2.0 * t, 0.0, 0.0)))
                b.set_transform(rigid(None, (0.5 + 2.0 * t, 0.0, 0.0)))
            elif config == "misma":
                a.set_transform(rigid(None, (-0.5 + 2.0 * t, 0.0, 0.0)))
                b.set_transform(rigid(None, (0.5 + 2.0 * t, 0.0, 0.0)))
            elif config == "una_quieta":
                # A no se mueve, B traslada. Es el régimen donde promediar
                # rompe: la media de un delta nulo y uno vivo no es ninguna de
                # las dos respuestas correctas, sino la mitad de una de ellas.
                b.set_transform(rigid(None, (0.5 + 2.0 * t, 0.0, 0.0)))
            elif config == "gira_y_traslada":
                a.set_transform(rigid(rotation_y(1.0 * t), (-0.5, 0.0, 0.0)))
                b.set_transform(rigid(None, (0.5 + 2.0 * t, 0.0, 0.0)))

            p, v = mundo.step(p, v, dt=DT, policy=politica)
            if mundo.support is not None and mundo.support[0] < STATIC_SOURCE:
                sin_apoyo += 1
        return p, sin_apoyo, mundo

    def test_c1_el_cuerpo_no_se_queda_sin_apoyo(self) -> None:
        """Con las placas yéndose en sentidos opuestos, el cuerpo elige una."""
        _, sin_apoyo, mundo = self._correr("opuestas")
        assert sin_apoyo == 0, f"{sin_apoyo} frames sin fuente soportante"
        assert mundo.support[0] in (1, 2)

    def test_c2_la_deriva_en_el_marco_elegido_es_pequena(self) -> None:
        """Con las dos moviéndose igual, el cuerpo va con ellas sin deslizar."""
        p, _, mundo = self._correr("misma")
        elegida = int(mundo.support[0])
        esperado = 2.0 * FRAMES * DT
        deriva = abs(float(p[0, 0]) - esperado) * 100.0
        print(f"\nS7c deriva con la política de fuente única: {deriva:.4f} cm (fuente {elegida})")
        assert deriva < 1.0, f"{deriva:.4f} cm de deslizamiento"

    def test_el_sabotaje_de_acumular_deltas_separa(self) -> None:
        """Acumular los deltas desplaza al cuerpo mucho más que elegir una fuente.

        **El número del panel no reproduce aquí, y se dice en vez de forzarlo.**
        Aquél midió 402,409 m contra 3,834 del camino correcto; esta
        implementación mide del orden de 4,3 contra 1,1 — un cociente de 4×, no
        de 105×. La causa está identificada: la divergencia exponencial que el
        panel describe necesita que el cuerpo **siga sostenido por la placa que
        gira** mientras se aleja del eje, y aquí la placa que traslada se lo
        lleva fuera de la que gira a los pocos segundos, con lo que a partir de
        ahí solo acumula una fuente y la realimentación se corta.

        Se podría perseguir el 402 ajustando la geometría hasta que saliera, y
        eso sería peor: sería fabricar un banco para reproducir el número de otro
        prototipo. El listón se fija sobre **lo medido aquí**, y queda declarado
        que se fijó después de medir las dos ramas y no antes.

        Lo que el criterio exige sigue siendo lo que tiene que exigir: que
        acumular se distinga de elegir, con margen a los dos lados.
        """
        p_sano, _, _ = self._correr("gira_y_traslada")
        p_roto, _, _ = self._correr("gira_y_traslada", politica="sum")
        recorrido_sano = float(np.linalg.norm(p_sano[0]))
        recorrido_roto = float(np.linalg.norm(p_roto[0]))
        cociente = recorrido_roto / max(recorrido_sano, 1e-6)
        print(
            f"S7c sano {recorrido_sano:.3f} m · acumulando deltas {recorrido_roto:.3f} m "
            f"· cociente {cociente:.2f}× (el panel midió 105×)"
        )
        assert recorrido_roto >= 3.0, (
            f"acumular deltas solo desplazó {recorrido_roto:.3f} m: el sabotaje no separa"
        )
        assert cociente >= 3.0, f"el sabotaje solo separó {cociente:.2f}× del camino sano"

    def test_promediar_los_deltas_tambien_separa(self) -> None:
        """La tercera política, y la que el panel llamó la peor de todas.

        Promediar dos respuestas correctas produce una tercera que no lo es: con
        una plataforma y el suelo estático, el panel midió que deja al cuerpo en
        x=4,150 cuando las dos respuestas válidas eran 0 y 20.

        **La configuración importa, y el primer intento la eligió mal.** Con las
        dos placas moviéndose igual, promediar da exactamente lo mismo que elegir
        —la media de dos deltas idénticos es ese delta— y el sabotaje medía
        0,0000 contra 0,0000. Hace falta que las fuentes **discrepen**: aquí una
        está quieta y la otra traslada, y entonces la media es la mitad de un
        desplazamiento que debería ser entero o nulo.
        """
        p_sano, _, _ = self._correr("una_quieta")
        p_media, _, _ = self._correr("una_quieta", politica="mean")
        x_sano = float(p_sano[0, 0])
        x_media = float(p_media[0, 0])
        recorrido = 2.0 * FRAMES * DT
        print(f"S7c una quieta: fuente única x={x_sano:.4f} m · promediando x={x_media:.4f} m")

        # Las dos respuestas defendibles son «me quedo con la quieta» (x≈0) y «me
        # voy con la que traslada» (x≈recorrido). La media no es ninguna.
        distancia_sano = min(abs(x_sano), abs(x_sano - recorrido))
        distancia_media = min(abs(x_media), abs(x_media - recorrido))
        assert distancia_sano < 0.5, (
            f"el camino correcto acabó en x={x_sano:.4f}, que no es ninguna de las "
            f"dos respuestas válidas (0 o {recorrido:.1f})"
        )
        assert distancia_media > 1.0, (
            f"promediar acabó en x={x_media:.4f}, a {distancia_media:.4f} m de una "
            "respuesta válida: no separa"
        )

    def test_c3_el_resultado_no_depende_del_orden_de_la_lista(self) -> None:
        """El brazo que caza la resolución secuencial, **en placas inclinadas**.

        El panel midió **12,6 cm** de diferencia entre resolver A→B y B→A **con
        penetración residual exactamente cero** en las dos. `S5` no puede verlo:
        mide penetración, y la penetración está resuelta.

        **Y el banco lo medía donde el defecto no existe.** La revisión escribió
        el resolvedor secuencial y sobre placas horizontales dio 0,000e+00 en las
        dos permutaciones: el brazo pasaba en verde con el defecto sembrado. El
        régimen de la tabla del diseño son placas **inclinadas**, y ahí el mismo
        defecto da 0,113 m. Con la V, el cuerpo se encaja entre dos superficies
        no paralelas y el orden empieza a importar.
        """
        a, b = self._dos_placas_inclinadas()
        directo = _mundo([a, b])
        a2, b2 = self._dos_placas_inclinadas()
        invertido = _mundo([b2, a2])

        p1 = np.array([[0.0, BODY_RADIUS + 0.2, 0.0]], dtype=np.float32)
        p2 = p1.copy()
        v1 = np.zeros((1, 3), dtype=np.float32)
        v2 = v1.copy()
        for _ in range(240):
            p1, v1 = directo.step(p1, v1, dt=DT, gravity=-9.81)
            p2, v2 = invertido.step(p2, v2, dt=DT, gravity=-9.81)

        diferencia = float(np.max(np.abs(p1 - p2)))
        print(f"S7c dependencia del orden (placas inclinadas): {diferencia:.3e} m")
        assert diferencia <= 1e-4, (
            f"{diferencia:.3e} m de diferencia entre las dos permutaciones: la "
            "resolución no es unificada"
        )
