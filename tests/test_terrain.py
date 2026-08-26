"""Banco del subsistema 43 de la Fase 12 — terreno: datos y muestreo.

Tres criterios viven aquí, y los tres tienen sus **parámetros declarados**
porque en los tres los parámetros son parte del criterio:

- **C10** exige téxel de 1,0 m y pendiente del 20 %. Con 2 % el sabotaje da
  exactamente 1,00 cm y el umbral deja de separar.
- **C11** exige ocho pendientes declaradas y una banda de ±0,5°.
- **C14** exige la cadencia declarada: cuántos agentes se muestrean por frame y
  por qué.
"""

import math
import time

import numpy as np
import pytest

from engine.terrain import HeightCache, HeightMap, ramp
from suelo_fijo import SUELO_DE_REFERENCIA_MS, dispersion, en_suelos, muestrear

#: Los dos parámetros que C10 declara. No son del banco: son del criterio.
TEXEL = 1.0
PENDIENTE = 0.20


class TestHeightMap:
    """La rejilla y sus guardas."""

    def test_una_rejilla_de_un_texel_se_rechaza(self) -> None:
        """Con una sola fila o columna no hay nada que interpolar, y el muestreo
        indexaría fuera. Fallar aquí es mejor que leer basura."""
        with pytest.raises(ValueError, match="al menos 2"):
            HeightMap(np.zeros((1, 8), dtype=np.float32))

    def test_un_texel_no_positivo_se_rechaza(self) -> None:
        with pytest.raises(ValueError, match="positivo"):
            HeightMap(np.zeros((4, 4), dtype=np.float32), texel_size=0.0)

    def test_la_extension_cuenta_intervalos_y_no_texeles(self) -> None:
        """Con dos téxeles se cubre **un** intervalo. Contar téxeles estira el
        terreno un téxel por eje, y eso desplaza todo lo que se coloque sobre
        él sin que nada falle."""
        hm = HeightMap(np.zeros((5, 9), dtype=np.float32), texel_size=2.0)
        assert hm.extent == (16.0, 8.0)

    def test_fuera_del_mapa_hay_suelo(self) -> None:
        """Recortar al borde y no lanzar: un agente que se sale tiene que seguir
        teniendo suelo bajo los pies. Lanzar obligaría a cada llamante a
        comprobar los límites, y el que se olvide tira la simulación entera."""
        hm = ramp(8, 8, slope=PENDIENTE, texel_size=TEXEL)
        assert float(hm.sample(-50.0, -50.0)) == pytest.approx(0.0)
        assert float(hm.sample(1e6, 1e6)) == pytest.approx(7.0 * TEXEL * PENDIENTE)

    def test_el_origen_desplaza_el_muestreo(self) -> None:
        plana = ramp(8, 8, slope=PENDIENTE, texel_size=TEXEL)
        movida = HeightMap(plana.heights, texel_size=TEXEL, origin=(3.0, 0.0))
        assert float(movida.sample(5.0, 0.0)) == pytest.approx(float(plana.sample(2.0, 0.0)))


class TestC10:
    """**Criterio C10.** El agente camina sobre el relieve.

    Altura contra el heightmap dentro de **1 cm** en 10.000 posiciones, con
    téxel de 1,0 m y pendiente del 20 % **declarados**.
    """

    UMBRAL_CM = 1.0
    POSICIONES = 10_000

    def test_el_muestreo_bilineal_reproduce_la_rampa(self, capsys) -> None:
        hm = ramp(64, 64, slope=PENDIENTE, texel_size=TEXEL)
        rng = np.random.default_rng(3)
        x = rng.uniform(0.0, 60.0, self.POSICIONES)
        z = rng.uniform(0.0, 60.0, self.POSICIONES)
        # Sobre una rampa la altura exacta es lineal en x, así que el oráculo es
        # cerrado y no otra implementación del mismo muestreo.
        exacta = x * PENDIENTE
        bien = np.abs(hm.sample(x, z) - exacta) * 100.0
        mal = np.abs(hm.sample_nearest(x, z) - exacta) * 100.0
        fuera = int((mal > self.UMBRAL_CM).sum())
        with capsys.disabled():
            print(
                f"\nC10 - {self.POSICIONES} posiciones, texel {TEXEL} m, "
                f"pendiente {PENDIENTE:.0%}\n"
                f"  bilineal:  max {bien.max():.4f} cm (umbral {self.UMBRAL_CM} cm)\n"
                f"  SABOTAJE (vecino mas cercano): max {mal.max():.2f} cm · "
                f"{fuera}/{self.POSICIONES} fuera de umbral"
            )
        assert bien.max() <= self.UMBRAL_CM, f"max {bien.max():.4f} cm"
        assert mal.max() > self.UMBRAL_CM, "el sabotaje no separa: C10 no arbitraría"

    def test_la_ruta_de_produccion_tambien_cumple(self, capsys) -> None:
        """**C10 sobre `HeightCache`, que es lo que el juego usa de verdad.**

        El banco medía `HeightMap.sample`, pero los agentes preguntan a la
        caché. La primera versión de la caché guardaba la altura del punto donde
        el agente cruzó de téxel y la devolvía hasta el cruce siguiente: eso da
        un error de `téxel × pendiente` —**19,9992 cm medidos**, 20 veces el
        umbral y **el doble que `sample_nearest`**, que es el sabotaje que este
        mismo criterio descalifica. El criterio estaba midiendo un camino que el
        juego no recorre.

        Ahora la caché guarda el **téxel** y evalúa la bilineal cada frame, así
        que devuelve exactamente lo mismo que `sample`.
        """
        from engine.terrain import HeightCache

        hm = ramp(64, 64, slope=PENDIENTE, texel_size=TEXEL)
        rng = np.random.default_rng(3)
        n = 10_000
        pos = rng.uniform(20.0, 40.0, (n, 2))
        vel = rng.normal(0.0, 1.0, (n, 2))
        vel /= np.linalg.norm(vel, axis=1, keepdims=True)
        cache = HeightCache(hm, n)
        cache.update(pos[:, 0], pos[:, 1])
        peor_vs_exacta, peor_vs_sample = 0.0, 0.0
        for _ in range(120):
            pos += vel * 1.5 / 60.0
            alturas = cache.update(pos[:, 0], pos[:, 1])
            peor_vs_exacta = max(
                peor_vs_exacta, float(np.abs(alturas - pos[:, 0] * PENDIENTE).max())
            )
            peor_vs_sample = max(
                peor_vs_sample, float(np.abs(alturas - hm.sample(pos[:, 0], pos[:, 1])).max())
            )
        with capsys.disabled():
            print(
                f"\nC10/produccion - {n} agentes moviendose sobre la rampa, 120 frames\n"
                f"  HeightCache contra la rampa exacta: {peor_vs_exacta * 100:.6f} cm "
                f"(umbral {self.UMBRAL_CM} cm)\n"
                f"  HeightCache contra HeightMap.sample: {peor_vs_sample * 100:.6f} cm"
            )
        assert peor_vs_exacta * 100.0 <= self.UMBRAL_CM
        # Y que no sea «parecido» sino **el mismo** muestreo: si la caché
        # divergiera de `sample`, C10 volvería a medir dos cosas distintas.
        assert peor_vs_sample * 100.0 < 0.001, "la caché no coincide con el muestreo directo"

    def test_los_parametros_declarados_son_los_que_hacen_separar(self) -> None:
        """**El criterio incluye sus parámetros, y aquí está por qué.**

        El error del vecino más cercano vale `pendiente × téxel / 2`. Con el 2 %
        de pendiente da exactamente 1,00 cm — el umbral — y el sabotaje pasaría.
        """
        rng = np.random.default_rng(4)
        x = rng.uniform(0.0, 60.0, 2000)
        z = rng.uniform(0.0, 60.0, 2000)
        for pendiente, separa in ((PENDIENTE, True), (0.02, False)):
            hm = ramp(64, 64, slope=pendiente, texel_size=TEXEL)
            mal = np.abs(hm.sample_nearest(x, z) - x * pendiente) * 100.0
            teorico = pendiente * TEXEL / 2.0 * 100.0
            assert mal.max() == pytest.approx(teorico, abs=0.05), (pendiente, mal.max())
            # `bool(...)` y no `is`: `mal.max() > umbral` devuelve un
            # `np.bool_`, y `np.True_ is True` es **False**. Comparar con `is`
            # deja el test fallando con el dato correcto delante.
            assert bool(mal.max() > self.UMBRAL_CM) is separa


class TestC11:
    """**Criterio C11.** La pendiente máxima se respeta, con banda de ±0,5°."""

    BANDA = 0.5
    #: Las ocho pendientes declaradas, en grados.
    PENDIENTES = (5.0, 10.0, 15.0, 20.0, 25.0, 30.0, 35.0, 40.0)

    @pytest.mark.parametrize("grados", PENDIENTES)
    def test_la_pendiente_medida_es_la_del_terreno(self, grados: float) -> None:
        hm = ramp(32, 32, slope=math.tan(math.radians(grados)), texel_size=TEXEL)
        rng = np.random.default_rng(9)
        x = rng.uniform(1.0, 28.0, 500)
        z = rng.uniform(1.0, 28.0, 500)
        medida = np.degrees(hm.slope(x, z))
        # 1e−3 grados y no 1e−6: el heightmap es **float32**, así que el ruido
        # de la propia rejilla ya vale 5,6e−5 grados. Pedir menos sería pedir
        # algo que el formato no puede dar — y sigue siendo 500 veces más fino
        # que la banda de ±0,5° que el criterio usa para decidir.
        assert np.abs(medida - grados).max() < 1e-3, f"{grados}°: medida {medida.mean():.4f}°"

    def test_la_banda_decide_quien_sube(self, capsys) -> None:
        """Sube **todas** las pendientes ≤ θ − 0,5° y **ninguna** ≥ θ + 0,5°."""
        limite = 30.0
        suben, no_suben = [], []
        for grados in self.PENDIENTES:
            hm = ramp(32, 32, slope=math.tan(math.radians(grados)), texel_size=TEXEL)
            angulo = float(np.degrees(hm.slope(np.array([15.0]), np.array([15.0])))[0])
            (suben if angulo <= limite else no_suben).append(grados)
        with capsys.disabled():
            print(
                f"\nC11 - limite {limite}°, banda ±{self.BANDA}°\n"
                f"  suben: {suben}\n  no suben: {no_suben}"
            )
        for grados in self.PENDIENTES:
            if grados <= limite - self.BANDA:
                assert grados in suben, f"{grados}° debería subir"
            if grados >= limite + self.BANDA:
                assert grados not in suben, f"{grados}° no debería subir"

    def test_el_gradiente_es_el_de_la_bilineal(self) -> None:
        """**Y no el de la normal del triángulo.** Se comprueba contra la
        derivada numérica de `sample`, que es la superficie sobre la que el
        agente camina de verdad."""
        rng = np.random.default_rng(11)
        hm = HeightMap(rng.uniform(0.0, 5.0, (32, 32)).astype(np.float32), texel_size=TEXEL)
        # Los puntos se colocan **en el interior de su téxel**, no en cualquier
        # sitio: la bilineal es lineal a trozos, así que su derivada es
        # **discontinua** en los bordes de téxel y una diferencia centrada que
        # cruce uno mezcla dos celdas distintas. Medido sin esta precaución: el
        # error salta a 2,33 en los puntos que caen a menos de `h` del borde, y
        # eso no es un fallo del gradiente sino de dónde se le pregunta.
        x = rng.integers(2, 28, 400) + rng.uniform(0.2, 0.8, 400)
        z = rng.integers(2, 28, 400) + rng.uniform(0.2, 0.8, 400)
        # **h = 1e−2 y no 1e−4.** `sample` interpola en float32, así que su
        # ruido relativo es ~1e−7; dividirlo por un paso de 2e−4 lo amplifica a
        # 2,5e−2 en el gradiente y el test fallaría midiendo el formato, no la
        # derivada. Con 1e−2 el ruido queda en 2,5e−4 y el error de truncamiento
        # de la diferencia centrada sigue siendo despreciable, porque la
        # bilineal es **lineal a trozos**: dentro de un téxel su derivada es
        # exacta.
        h = 1e-2
        dx_num = (hm.sample(x + h, z) - hm.sample(x - h, z)) / (2 * h)
        dz_num = (hm.sample(x, z + h) - hm.sample(x, z - h)) / (2 * h)
        dx, dz = hm.gradient(x, z)
        assert np.abs(dx - dx_num).max() < 5e-3
        assert np.abs(dz - dz_num).max() < 5e-3


class TestC14:
    """**Criterio C14.** El muestreo de altura cabe en el presupuesto.

    ≤ **0,5 ms p50** a 32.000 agentes, con dispersión publicada y la cadencia
    declarada. Es el criterio que el panel añadió para que el bloqueante B7 no
    se descubriera a mitad de implementación — y B7 era real: replicado en esta
    máquina, muestrear a los 32.000 cada frame cuesta **6,53 ms**, el 218 % del
    presupuesto de simulación entero.
    """

    AGENTES = 32_000

    #: **El presupuesto del criterio, y su forma corregida en la Fase 21.**
    #:
    #: El criterio dice 0,5 ms, y durante seis fases la puerta comparó
    #: milisegundos contra ese 0,5 **sin denominador**. En esta máquina eso mide
    #: la máquina: el 2026-08-25 el `xfail` de abajo salió **XPASS** en el CI sin
    #: que nadie tocara el terreno, sencillamente porque la pasada iba rápida —el
    #: suelo fijo salió 0,7208 ms contra una referencia de 0,9882 en esa misma
    #: sesión—. Un criterio que cambia de color con la velocidad de la máquina no
    #: dice nada sobre el motor.
    #:
    #: **Y sobrevivió al trinquete que existe para matarlo.** `TestN1` de
    #: `test_publicabilidad` reconoce un banco por lo que **imprime**, y un
    #: `assert` dentro de la batería no imprime veredicto: el descubridor no
    #: puede ver las puertas que viven aquí. Las cuatro que el panel de la Fase
    #: 15 destapó estaban en `benchmarks/`; ésta no, y por eso duró.
    #:
    #: **No se afloja al convertirla**: es el mismo 0,5 dividido por la unidad
    #: que sigue a la máquina, que es la forma que el §4.2 admite.
    UMBRAL_MS = 0.5
    UMBRAL_SOBRE_SUELO = round(UMBRAL_MS / SUELO_DE_REFERENCIA_MS, 4)

    VELOCIDAD = 1.5  # m/s, la de la marcha del banco de U2
    #: Cinco bloques de 60 frames. El criterio se evalúa sobre el **p50 global**,
    #: que es el estadístico que el criterio nombra.
    #:
    #: La versión anterior lo evaluaba sobre *la mediana del mejor bloque*, y la
    #: revisión adversarial lo tumbó con razón: el p50 honesto excedía el umbral
    #: mientras el test pasaba, y en aislamiento el criterio fallaba 2 de cada 3
    #: corridas. Cambiar el estadístico cuando el número no sale es exactamente
    #: lo que este proyecto prohíbe, y aquí se hizo.
    BLOQUES = 5
    FRAMES = 60

    def _escena(self):
        rng = np.random.default_rng(7)
        hm = HeightMap(rng.uniform(0.0, 30.0, (1024, 1024)).astype(np.float32), texel_size=TEXEL)
        pos = rng.uniform(50.0, 950.0, (self.AGENTES, 2))
        vel = rng.normal(0.0, 1.0, (self.AGENTES, 2))
        vel /= np.linalg.norm(vel, axis=1, keepdims=True)
        return hm, pos, vel

    @pytest.mark.xfail(
        reason="C14 NO se supera con la caché exacta. Medido en OCHO corridas, "
        "con el suelo de la máquina oscilando de 0,6897 a 1,0337 ms (×1,50): el "
        "p50 global se quedó entre 0,6046 y 0,7290 suelos contra un umbral de "
        "0,5060 — entre el 119 % y el 144 %, ROJO las ocho veces. Los mismos "
        "datos en milisegundos oscilan de 0,4411 a 0,7536 (×1,71) y la puerta "
        "vieja habría dado XPASS en TRES de las ocho. El defecto es "
        "arquitectónico; lo que flapeaba era el instrumento. El diseño fijó "
        "0,5 ms suponiendo que "
        "bastaba con cachear la ALTURA, pero esa caché da 20 cm de error —el "
        "doble que el sabotaje que C10 descalifica—, así que la implementación "
        "correcta evalúa la bilineal cada frame y cuesta más. C10 y C14 no se "
        "cumplen a la vez con esta arquitectura; la disyuntiva está en el informe "
        "de fase. **`strict=True`**: con denominador el cociente ya no depende de "
        "lo rápida que vaya la pasada, así que si esto pasa alguna vez es una "
        "noticia sobre el motor y el CI tiene que decirlo. Con `strict=False` no "
        "lo dijo: salió XPASS en silencio el 2026-08-25.",
        strict=True,
    )
    def test_la_cadencia_hace_que_quepa(self, capsys) -> None:
        hm, pos, vel = self._escena()
        cache = HeightCache(hm, self.AGENTES)
        p = pos.copy()
        cache.update(p[:, 0], p[:, 1])
        dt = 1.0 / 60.0
        por_bloque, remuestreados, todas = [], [], []
        # **El suelo se intercala, no se toma al final.** Un denominador medido
        # entero antes o entero después no cancela la deriva: la mide.
        #
        # Y se calienta antes de contar: `bloque()` reserva sus arrays dentro, así
        # que la primera llamada mide la reserva y no los flops.
        #
        # **Lo que el calentamiento NO arregla, dicho porque lo escribí al revés
        # antes de medirlo:** la dispersión publicada sigue saliendo entre 1,38 y
        # 2,41 con él puesto. No la inflaba el arranque en frío — la infla que
        # este portátil pasivo no está quieto. Por eso la dispersión se publica
        # como diagnóstico y no gobierna nada: si gobernara, este test no
        # arbitraría casi nunca, y el cociente sí arbitra —ocho corridas, ocho
        # rojos, con el suelo moviéndose ×1,50 entre ellas—.
        muestrear(2)
        suelos = muestrear()
        for _ in range(self.BLOQUES):
            bloque = []
            for _ in range(self.FRAMES):
                p += vel * self.VELOCIDAD * dt
                t0 = time.perf_counter()
                cache.update(p[:, 0], p[:, 1])
                bloque.append((time.perf_counter() - t0) * 1e3)
                remuestreados.append(cache.resampled)
            por_bloque.append(float(np.median(bloque)))
            todas.extend(bloque)
            suelos.extend(muestrear())
        mejor = min(por_bloque)
        # **El estadístico no se toca**: sigue siendo el p50 GLOBAL que el
        # criterio nombra. Lo que cambia es contra qué se compara. La revisión
        # adversarial ya tumbó una versión que evaluaba «la mediana del mejor
        # bloque», y cambiar el estadístico cuando el número no sale es
        # exactamente lo que este proyecto prohíbe.
        p50 = float(np.median(todas))
        cociente = en_suelos(p50, suelos)
        suelo_p50 = float(np.median(suelos))
        t = np.array(todas)
        r = np.array(remuestreados)
        with capsys.disabled():
            print(
                f"\nC14 - {self.AGENTES} agentes a {self.VELOCIDAD} m/s, "
                f"texel {TEXEL} m, heightmap 1024x1024\n"
                f"  suelo fijo intercalado: p50 {suelo_p50:.4f} ms · "
                f"dispersion {dispersion(suelos):.3f} · "
                f"deriva {suelo_p50 / SUELO_DE_REFERENCIA_MS:.3f} "
                f"(diagnostico, no puerta)\n"
                f"  medianas por bloque: {[round(v, 4) for v in por_bloque]}\n"
                f"  p50 GLOBAL {cociente:.4f} suelos (umbral "
                f"{self.UMBRAL_SOBRE_SUELO}) -> {cociente / self.UMBRAL_SOBRE_SUELO:.0%}\n"
                f"  informativo, NO es la puerta: {p50:.4f} ms · "
                f"mejor bloque {mejor:.4f} ms\n"
                f"  global: p50 {np.median(t):.4f} - p99 "
                f"{np.percentile(t, 99):.4f} - max {t.max():.4f}\n"
                f"  estado termico: no controlado, portatil pasivo\n"
                f"  CADENCIA: {np.median(r):.0f} agentes remuestreados por frame "
                f"({np.median(r) / self.AGENTES:.2%})"
            )
        assert cociente <= self.UMBRAL_SOBRE_SUELO, (
            f"p50 global {cociente:.4f} suelos ({p50:.4f} ms sobre un suelo de "
            f"{suelo_p50:.4f}), umbral {self.UMBRAL_SOBRE_SUELO}"
        )

    def test_el_sabotaje_es_muestrear_a_todos(self, capsys) -> None:
        """**B7, replicado.** Es el camino que el diseno daba por imposible.

        **Cociente PAREADO, no un absoluto en milisegundos.** La guarda anterior
        comparaba `np.median(t)` contra `UMBRAL_MS * 2` y **fallo dos veces en el
        CI de la Fase 15 con el arbol intacto**, mientras aislada pasaba 3 de 3
        (2,36 / 3,23 / 2,43 ms): la maquina estaba rapida y el sabotaje «cabia».
        Su propio comentario ya decia que el coste varia «entre 1,82 y 6,53 ms en
        esta misma sesion», o sea que se sabia fragil cuando se escribio.

        Es una de las cuatro puertas por absoluto que el panel de la Fase 15
        destapo, y la unica que se arregla ahi. Lo que el criterio afirma no es
        «el sabotaje tarda X»: es **«el sabotaje cuesta mucho mas que el camino
        correcto»**, y eso es un cociente. Los dos brazos se miden alternando con
        el orden invertido intra-par (Constitucion §4.2), asi que la deriva se
        cancela en vez de decidir el veredicto.
        """
        hm, pos, _vel = self._escena()
        x, z = pos[:, 0], pos[:, 1]
        cache = HeightCache(hm, self.AGENTES)
        for _ in range(3):
            hm.sample(x, z)
            cache.update(x, z)

        saboteo, correcto = [], []
        for ronda in range(20):
            if ronda % 2 == 0:
                t0 = time.perf_counter()
                hm.sample(x, z)
                saboteo.append((time.perf_counter() - t0) * 1e3)
                t0 = time.perf_counter()
                cache.update(x, z)
                correcto.append((time.perf_counter() - t0) * 1e3)
            else:
                t0 = time.perf_counter()
                cache.update(x, z)
                correcto.append((time.perf_counter() - t0) * 1e3)
                t0 = time.perf_counter()
                hm.sample(x, z)
                saboteo.append((time.perf_counter() - t0) * 1e3)
        por_ronda = [s / c for s, c in zip(saboteo, correcto, strict=True)]
        razon = float(np.median(por_ronda))
        with capsys.disabled():
            print(
                f"\nC14/sabotaje - muestrear los {self.AGENTES} cada frame\n"
                f"  SABOTAJE (todos):    p50 {np.median(saboteo):.4f} ms\n"
                f"  CORRECTO (cadencia): p50 {np.median(correcto):.4f} ms\n"
                f"  razon pareada: {razon:.2f}x   (umbral 2,0x)\n"
                f"  banda por ronda [{min(por_ronda):.2f} .. {max(por_ronda):.2f}]"
            )
        assert razon > 2.0, (
            f"el sabotaje solo cuesta {razon:.2f}x lo que el camino correcto: C14 no arbitraria"
        )

    def test_la_cache_da_la_misma_altura_que_el_muestreo_directo(self) -> None:
        """El control sin el que C14 lo pasaría una caché que no muestrea nada.

        Con el agente quieto la caché no re-muestrea —ese es su trabajo— así que
        se comprueba **después de moverlo**, que es cuando tiene que haberse
        puesto al día.
        """
        hm, pos, vel = self._escena()
        cache = HeightCache(hm, self.AGENTES)
        p = pos.copy()
        cache.update(p[:, 0], p[:, 1])
        for _ in range(90):
            p += vel * self.VELOCIDAD / 60.0
            cache.update(p[:, 0], p[:, 1])
        # **La caché coincide con el muestreo directo en TODO momento**, no solo
        # justo después de cruzar. Esa es la propiedad que la hace utilizable: lo
        # que se cachea es el téxel, y la bilineal se evalúa cada frame.
        #
        # La versión anterior de este control comparaba contra un rango
        # («las alturas están en [0, 30]»), y la revisión adversarial demostró
        # que no medía nada: un mutante que detectara el cruce **cada 4 téxeles**
        # —error cuatro veces mayor, 80 cm— pasaba el banco entero sin un fallo.
        directa = hm.sample(p[:, 0], p[:, 1])
        peor = float(np.abs(cache.heights - directa).max())
        # 5 mm y no 0,1: las esquinas se guardan en **float32** y `sample`
        # interpola en float64, así que sobre alturas de decenas de metros el
        # epsilon del formato ya vale ~1,3 mm. Sigue siendo el 0,5 % del
        # centímetro que C10 exige.
        assert peor < 5e-3, f"la caché diverge del muestreo directo en {peor:.6f} m"
        assert cache.resampled > 0, "la caché no re-muestreó nada: no está haciendo su trabajo"
        # Y que tras invalidar coincide **exactamente** con el muestreo directo:
        # ahí sí se compara el mismo punto contra el mismo punto.
        cache.invalidate()
        cache.update(p[:, 0], p[:, 1])
        # `atol` explícito: la caché interpola en float32 y `sample` en float64,
        # así que la tolerancia por defecto de `allclose` (rtol 1e-5) es más fina
        # que el propio formato sobre alturas de decenas de metros.
        assert np.allclose(cache.heights, hm.sample(p[:, 0], p[:, 1]), atol=5e-3)

    def test_invalidate_fuerza_el_remuestreo(self) -> None:
        """Si el terreno cambia bajo la caché, los agentes se quedarían con la
        altura del anterior hasta cruzar de téxel — un error que aparece minutos
        después de su causa."""
        hm, pos, _ = self._escena()
        cache = HeightCache(hm, self.AGENTES)
        cache.update(pos[:, 0], pos[:, 1])
        cache.update(pos[:, 0], pos[:, 1])
        assert cache.resampled == 0
        cache.invalidate()
        cache.update(pos[:, 0], pos[:, 1])
        assert cache.resampled == self.AGENTES

    def test_el_primer_update_muestrea_a_todos(self) -> None:
        """Incluso a los que están en coordenadas negativas. Con `-1` como
        centinela, esos nunca se muestrearían: `NaN != NaN` no tiene ese
        agujero."""
        hm = ramp(32, 32, slope=PENDIENTE, texel_size=TEXEL)
        cache = HeightCache(hm, 4)
        x = np.array([-5.0, 0.0, 1.5, 100.0])
        z = np.array([-5.0, 0.0, 1.5, 100.0])
        cache.update(x, z)
        assert cache.resampled == 4
        assert np.allclose(cache.heights, hm.sample(x, z), atol=5e-3)


class TestC11EnRelieveReal:
    """**T3**, de la revisión adversarial: C11 se medía solo sobre rampas.

    Sobre una rampa la superficie es plana, así que su gradiente es constante y
    **cada triángulo tiene exactamente esa misma normal**: el sabotaje que el
    diseño declara —usar la normal del triángulo— separa **0,000°**, y el
    criterio lo pasaba sin poder distinguirlo de la implementación correcta.

    Medido sobre relieve con ruido: **p50 4,66°, p95 29,98°, máximo 68,63°**, del
    orden de los 50,3° de p95 que el panel había publicado.
    """

    def test_sobre_rampa_el_sabotaje_no_separa(self) -> None:
        """La demostración de por qué el criterio necesitaba otro terreno."""
        from engine.terrain import triangle_slope

        hm = ramp(64, 64, slope=math.tan(math.radians(25.0)), texel_size=TEXEL)
        rng = np.random.default_rng(11)
        x = rng.uniform(2.0, 60.0, 2000)
        z = rng.uniform(2.0, 60.0, 2000)
        dif = np.abs(np.degrees(hm.slope(x, z)) - np.degrees(triangle_slope(hm, x, z)))
        assert float(dif.max()) < 1e-6, (
            f"sobre rampa el sabotaje separa {dif.max():.4f}°: la premisa de este "
            f"test es falsa y C11 sí arbitraría con rampas"
        )

    def test_sobre_relieve_real_el_gradiente_y_el_triangulo_difieren(self, capsys) -> None:
        """Y aquí el criterio sí arbitra."""
        from engine.terrain import triangle_slope

        rng = np.random.default_rng(11)
        hm = HeightMap(rng.uniform(0.0, 5.0, (64, 64)).astype(np.float32), texel_size=TEXEL)
        x = rng.uniform(2.0, 60.0, 4000)
        z = rng.uniform(2.0, 60.0, 4000)
        dif = np.abs(np.degrees(hm.slope(x, z)) - np.degrees(triangle_slope(hm, x, z)))
        with capsys.disabled():
            print(
                f"\nC11/relieve - gradiente bilineal contra normal del triangulo\n"
                f"  p50 {np.median(dif):.3f}° · p95 {np.percentile(dif, 95):.3f}° · "
                f"max {dif.max():.3f}°  (sobre rampa: 0,000°)"
            )
        assert float(np.percentile(dif, 95)) > 10.0, (
            "el sabotaje no separa ni sobre relieve: C11 no arbitraría en ningún terreno"
        )

    def test_el_gradiente_sigue_siendo_el_de_la_bilineal_en_relieve(self) -> None:
        """Y el que el motor usa es el bueno: se comprueba contra la derivada
        numérica de `sample`, que es la superficie sobre la que se camina."""
        rng = np.random.default_rng(12)
        hm = HeightMap(rng.uniform(0.0, 5.0, (64, 64)).astype(np.float32), texel_size=TEXEL)
        x = rng.integers(2, 60, 500) + rng.uniform(0.2, 0.8, 500)
        z = rng.integers(2, 60, 500) + rng.uniform(0.2, 0.8, 500)
        h = 1e-2
        dx_num = (hm.sample(x + h, z) - hm.sample(x - h, z)) / (2 * h)
        dz_num = (hm.sample(x, z + h) - hm.sample(x, z - h)) / (2 * h)
        dx, dz = hm.gradient(x, z)
        assert np.abs(dx - dx_num).max() < 5e-3
        assert np.abs(dz - dz_num).max() < 5e-3
