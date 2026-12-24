"""La frontera del Nivel C — subsistemas 16, 17 y 18 de la Fase 11.

Cubre los criterios C3 (misma física), C4 (determinismo), C5 (el fallback vive),
C6 (la frontera está aislada) y C7 (la construcción es reproducible).

**Todo esto corre sin GPU**: el Nivel C es CPU, y un criterio que necesitara
adaptador se saltaría en el CI por omisión.

La regla que ordena el fichero: el camino de numpy **no es código muerto que se
conserva por cortesía**. Es el oráculo. Cada test que compara los dos caminos
está comprobando que el nativo no se inventó una física más rápida.
"""

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from engine.native import expected_path
from engine.physics.collision import CollisionWorld

RAIZ = Path(__file__).resolve().parent.parent
LADO = 110.0
RADIO = 0.5
PASADAS = 3

#: Los tests que **exigen** la library. El resto tiene que pasar sin ella:
#: eso es literalmente el criterio C5.
#:
#: La condición mira **si el fichero existe**, no llama a `available()`: eso
#: cargaría la DLL durante la recolección de pytest y Windows la bloquearía para
#: el resto de la sesión — el test de reproducibilidad no podría reconstruir.
requiere_nativo = pytest.mark.skipif(
    not expected_path().exists(), reason="no hay biblioteca nativa construida"
)


def _mundo(n: int, *, nativo, cota=10**9, semilla=0):
    return CollisionWorld(
        origin=(-LADO - 10, -LADO - 10),
        extent=(2 * (LADO + 10), 2 * (LADO + 10)),
        radio=RADIO,
        capacidad=n,
        cota_pares=cota,
        pasadas=PASADAS,
        semilla=semilla,
        nativo=nativo,
    )


def _en_subproceso(codigo: str) -> None:
    """Ejecuta `codigo` en un intérprete limpio y exige que imprima OK.

    Hace falta para todo lo que manipule el artefacto: **Windows bloquea una DLL
    cargada**, y el proceso de pytest la tiene abierta en cuanto un test la usa.
    Además el subproceso es el escenario real —una máquina que nunca la tuvo—,
    no una simulación de él.
    """
    proc = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, capture_output=True, text=True)
    assert proc.returncode == 0 and "OK" in proc.stdout, (
        f"subproceso falló ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
    )


def _escena(n: int, *, semilla: int = 7, lado: float = LADO) -> np.ndarray:
    rng = np.random.default_rng(semilla)
    pos = np.zeros((n, 3), dtype=np.float32)
    pos[:, 0] = rng.uniform(-lado, lado, n)
    pos[:, 2] = rng.uniform(-lado, lado, n)
    return pos


# --- C6: la frontera está aislada -------------------------------------------


class TestFrontera:
    """`engine.native` es el único que sabe que existe `ctypes`."""

    def test_solo_engine_native_importa_ctypes(self) -> None:
        """La misma regla que aísla wgpu y glfw en L0, aplicada al Nivel C.

        Sin esto, el día que alguien llame a `ctypes` desde `engine.physics`, el
        motor deja de arrancar en una máquina sin library **y nadie se entera
        hasta que esa máquina existe**.
        """
        culpables = []
        for fichero in (RAIZ / "src" / "engine").rglob("*.py"):
            if "native" in fichero.parts:
                continue
            texto = fichero.read_text(encoding="utf-8")
            for linea in texto.splitlines():
                despojada = linea.strip()
                if despojada.startswith(("import ctypes", "from ctypes")):
                    culpables.append(f"{fichero.relative_to(RAIZ)}: {despojada}")
        assert not culpables, "ctypes fuera de engine.native:\n" + "\n".join(culpables)

    def test_el_motor_arranca_sin_biblioteca(self) -> None:
        """Con la library **oculta**, el motor arranca y la física funciona.

        Corre en un subproceso limpio: Windows bloquea la DLL cargada, así
        que renombrarla desde el proceso que la tiene abierta da
        `PermissionError`. Y el subproceso **es** el escenario real.
        """
        _en_subproceso(
            """
import numpy as np
from engine.native import available, reason, expected_path
path = expected_path()
oculto = path.with_suffix(path.suffix + ".oculto")
movido = False
if path.exists():
    path.rename(oculto)
    movido = True
try:
    assert available() is False, "deberia degradar"
    assert "no hay biblioteca nativa" in reason(), reason()
    from engine.physics.collision import CollisionWorld
    m = CollisionWorld(origin=(-30.0, -30.0), extent=(60.0, 60.0), radio=0.5,
                       capacidad=200, cota_pares=10**9, pasadas=3, nativo=None)
    rng = np.random.default_rng(3)
    pos = np.zeros((200, 3), dtype=np.float32)
    pos[:, 0] = rng.uniform(-20, 20, 200)
    pos[:, 2] = rng.uniform(-20, 20, 200)
    assert m.step(pos).pares_candidatos > 0, "no resolvio nada"
finally:
    if movido:
        oculto.rename(path)
print("OK")
"""
        )

    def test_exigir_el_nativo_sin_biblioteca_lanza(self) -> None:
        """`nativo=True` sin library **no degrada en silencio**.

        «No hay library» es un estado normal; «la pedí y no está» es un
        error de instalación. Confundirlos es cómo se entrega un motor
        cuatro veces más lento sin que nadie lo note.
        """
        _en_subproceso(
            """
from engine.native import expected_path
path = expected_path()
oculto = path.with_suffix(path.suffix + ".oculto2")
movido = False
if path.exists():
    path.rename(oculto)
    movido = True
try:
    from engine.physics.collision import CollisionWorld
    try:
        CollisionWorld(origin=(-30.0, -30.0), extent=(60.0, 60.0), radio=0.5,
                       capacidad=100, cota_pares=10**9, pasadas=3, nativo=True)
    except RuntimeError as exc:
        assert "camino nativo" in str(exc), str(exc)
    else:
        raise AssertionError("deberia haber lanzado")
finally:
    if movido:
        oculto.rename(path)
print("OK")
"""
        )

    def test_una_biblioteca_rota_no_se_confunde_con_ausencia(self) -> None:
        """Si el fichero existe y no carga, el reason lo dice.

        Es la distinción que el módulo promete: degradar por ausencia sí,
        tragarse un fallo de carga no.
        """
        _en_subproceso(
            """
from engine.native import available, reason, expected_path
path = expected_path()
copia = path.with_suffix(path.suffix + ".copia")
tenia = path.exists()
if tenia:
    path.rename(copia)
try:
    path.write_bytes(b"esto no es una library")
    assert available() is False
    assert "existe pero no carga" in reason(), reason()
finally:
    path.unlink(missing_ok=True)
    if tenia:
        copia.rename(path)
print("OK")
"""
        )


# --- C3: misma física --------------------------------------------------------


@requiere_nativo
class TestMismaFisica:
    """El criterio C3: el kernel nativo no puede resolver otra física."""

    @pytest.mark.parametrize("n", [500, 2000, 5000])
    def test_los_dos_caminos_convergen_al_mismo_estado(self, n: int) -> None:
        """Puertas de C3: penetración dentro del 5 %, pares dentro del 1 %,
        desviación de posición p99 ≤ 1 % del radio.

        Se usa el verificador **honesto** (`penetracion_honesta`), que no
        comparte código con el solver: comparar dos implementaciones con el
        instrumento de una de ellas sería medir una con la regla de la otra.
        """
        pos_np = _escena(n)
        pos_c = pos_np.copy()
        mundo_np = _mundo(n, nativo=False)
        mundo_c = _mundo(n, nativo=True)
        for _ in range(10):
            st_np = mundo_np.step(pos_np)
            st_c = mundo_c.step(pos_c)

        pen_np, sol_np = mundo_np.penetracion_honesta(pos_np, muestra=n)
        pen_c, sol_c = mundo_np.penetracion_honesta(pos_c, muestra=n)

        assert st_np.pares_candidatos == st_c.pares_candidatos
        resueltos = abs(st_np.pares_resueltos - st_c.pares_resueltos)
        assert resueltos <= max(1, int(0.01 * st_np.pares_resueltos)), (
            f"resueltos {st_np.pares_resueltos} contra {st_c.pares_resueltos}"
        )
        assert pen_c <= max(pen_np * 1.05, 1e-6), f"penetración {pen_c} contra {pen_np}"
        assert sol_c <= max(int(sol_np * 1.05), sol_np + 1)
        desv = np.linalg.norm(pos_np[:, ::2] - pos_c[:, ::2], axis=1)
        assert float(np.percentile(desv, 99)) <= 0.01 * RADIO

    def test_sabotaje_el_vecindario_no_cubre_el_contacto(self) -> None:
        """**El sabotaje que exige C3**: un kernel que mira menos de lo que debe.

        Se produce con la celda **menor** que el diámetro de contacto: el anillo
        de 3×3 deja de contener todos los contactos y el residuo mesetea. Es el
        modo de fallo que `collision.py` documenta al fijar `cell_size` =
        diámetro «nunca menor».

        Medido: con celda a la mitad la penetración pasa de 8,37 × 10⁻⁶ a
        **0,4731** y aparecen **46 agentes solapados** donde había 0.

        El primer intento de este sabotaje doblaba el radio, y separaba **al
        revés**: agentes más gordos se empujan más lejos y el residuo salía
        negativo (−0,999991). Un sabotaje que mejora el resultado no es un
        sabotaje, y queda escrito porque costó una corrida descubrirlo.
        """
        from engine.native.colision import NativeCollision

        n = 2000
        mundo = _mundo(n, nativo=True)
        pos_bien = _escena(n)
        for _ in range(10):
            mundo.step(pos_bien)

        celda_corta = 2 * RADIO * 0.5
        lado_celdas = max(int((2 * (LADO + 10)) / celda_corta), 1)
        roto = NativeCollision(capacity=n, cells_x=lado_celdas, cells_z=lado_celdas)
        pos_mal = _escena(n)
        for _ in range(10):
            roto.resolver(
                pos_mal,
                origin=mundo._grid.origin,
                cell_size=celda_corta,
                diametro=2 * RADIO,
                pasadas=PASADAS,
            )

        pen_bien, sol_bien = mundo.penetracion_honesta(pos_bien, muestra=n)
        pen_mal, sol_mal = mundo.penetracion_honesta(pos_mal, muestra=n)
        assert pen_mal > pen_bien * 100, (
            f"el sabotaje deja {pen_mal:.6f} contra {pen_bien:.3e}: no separa"
        )
        assert sol_mal > sol_bien, f"solapados {sol_mal} contra {sol_bien}"

    def test_el_nativo_no_acota_y_eso_se_publica(self) -> None:
        """La divergencia declarada: el nativo resuelve donde numpy difiere.

        Con una cota de 1 par, numpy difiere casi todo y el nativo lo resuelve
        entero. **No es un fallo: es la consecuencia de no materializar la
        lista**, y este test existe para que la diferencia esté atada y no se
        descubra un día como una sorpresa.
        """
        n = 1000
        pos_np, pos_c = _escena(n, lado=20.0), _escena(n, lado=20.0)
        st_np = _mundo(n, nativo=False, cota=1).step(pos_np)
        st_c = _mundo(n, nativo=True, cota=1).step(pos_c)
        assert st_np.cota_alcanzada is True
        assert st_np.agentes_diferidos > 0
        assert st_c.cota_alcanzada is False
        assert st_c.agentes_diferidos == 0
        assert st_c.pares_resueltos > st_np.pares_resueltos


# --- C4: determinismo --------------------------------------------------------


@requiere_nativo
class TestDeterminismo:
    """Guarda de regresión, no puerta nueva: ya estaba obtenido en S19b.

    Se declara así a propósito. El panel señaló que vender como logro de la fase
    algo que ya se cumplía antes de abrirla es inflar el resultado.
    """

    def test_dos_corridas_dan_el_mismo_estado(self) -> None:
        n = 2000
        a, b = _escena(n), _escena(n)
        for _ in range(20):
            _mundo(n, nativo=True).step(a)
        for _ in range(20):
            _mundo(n, nativo=True).step(b)
        assert np.array_equal(a, b)

    @staticmethod
    def _denso(semilla: int, hilos: int, n: int = 4000, lado: float = 16.0) -> np.ndarray:
        """Escena **densa**: n en un cuadrado de lado 16, celda = diámetro.

        La densidad es el eje. La escena de `_escena(2000, lado=60)` que este
        test usaba antes resuelve ~200 pares por paso, y con tan pocos el
        reagrupamiento de sumandos casi nunca cambia el último bit: daba **0 de
        12 semillas divergentes** con el kernel roto, o sea que aprobaba el
        defecto. Con ~26.000 pares por paso, el mismo kernel roto daba **12 de
        12**. Medido en la Fase 18, con el kernel anterior como control.
        """
        from engine.native.colision import NativeCollision

        rng = np.random.default_rng(semilla)
        pos = np.zeros((n, 3), dtype=np.float32)
        pos[:, 0] = rng.uniform(-lado, lado, n)
        pos[:, 2] = rng.uniform(-lado, lado, n)
        celda = 2 * RADIO
        lados = max(int((2 * (lado + 10)) / celda), 1)
        nativo = NativeCollision(capacity=n, cells_x=lados, cells_z=lados, hilos=hilos)
        for _ in range(5):
            nativo.resolver(
                pos,
                origin=(-(lado + 10), -(lado + 10)),
                cell_size=celda,
                diametro=2 * RADIO,
                pasadas=PASADAS,
            )
        return pos

    @pytest.mark.parametrize("semilla", [1, 4, 7, 11])
    def test_el_reparto_por_hilos_no_toca_el_resultado(self, semilla: int) -> None:
        """**El contrato del §7**: una partida se repite igual con cualquier reparto.

        La versión anterior de este test medía en una escena rala y **pasaba en
        verde mientras el defecto existía**. El defecto: con un acumulador por
        HILO, qué carril recibía cada par lo decidía el reparto, y la suma en
        float32 no es asociativa. En el juego se veía —`recolecciones` daba
        61.216 / 61.250 / 61.204 / 61.220 con 1/2/4/8 hilos, **46 partidas de
        61.250**—.

        Varias semillas y no una: la Fase 11 aprobó su C4 con la semilla 7, que
        es **una de las que no divergían** ni siquiera a escala normativa.
        """
        ref = self._denso(semilla, 1)
        for hilos in (2, 4, 8):
            otro = self._denso(semilla, hilos)
            assert np.array_equal(otro, ref), (
                f"semilla {semilla}, {hilos} hilos: máx {float(np.abs(otro - ref).max()):.3e}"
            )

    def test_el_pool_lo_dimensionan_los_CARRILES_y_no_los_hilos(self) -> None:
        """El trinquete del arreglo: si el pool volviera a seguir a los hilos, la
        identidad se rompería otra vez —y en silencio, porque el kernel no lee
        más allá de los carriles que le corresponden—.

        Se pregunta el número a la biblioteca en vez de copiarlo: dos fuentes
        para la misma constante es un sitio donde el pool se queda corto.
        """
        from engine.native.colision import NativeCollision, lanes

        c = lanes()
        assert c >= 1
        for hilos in (1, 2, 4, 8):
            k = NativeCollision(capacity=100, cells_x=8, cells_z=8, hilos=hilos)
            assert k.lanes == c
            assert k._acc_pool.size == 100 * c * 2, (
                f"con {hilos} hilos el pool mide {k._acc_pool.size}, "
                f"no {100 * c * 2}: ha vuelto a seguir al reparto"
            )

    def test_la_politica_de_espera_se_fija_ANTES_de_cargar(self) -> None:
        """U0: `OMP_WAIT_POLICY=PASSIVE`, y **antes** de cargar la biblioteca.

        El runtime de OpenMP lee la variable al inicializarse, y se inicializa
        con la `.dll`: ponerla despues no hace nada, y no hacer nada aqui es
        silencioso. Con la espera activa los hilos que llegan pronto a la barrera
        queman CPU girando; medido en la Fase 18, el frame de la colonia va
        **x1,2897 [1,2497..1,3888]** mas lento, 4 de 4 pares, contra un control
        nulo de **x1,0421**.

        **Este test comprueba el ORDEN, no el valor**, y la diferencia no es
        academica: la revision adversarial movio `_politica_de_espera()` detras
        de `ctypes.CDLL` --lo que tira el 33 % del frame-- y la version anterior
        de este test, que solo miraba el valor final, **pasaba en verde**. Se
        espia la carga: cuando `CDLL` es invocada, la variable ya tiene que
        estar puesta.

        Y no lee el entorno ambiente: lo fija el. La version anterior afirmaba
        `os.environ[...] == "PASSIVE"` a secas, asi que **fallaba cuando alguien
        medía el brazo contrario** --que es lo que el test de al lado declara
        legitimo--. Dos tests del mismo fichero con contratos incompatibles.
        """
        import ctypes as _ctypes
        import os

        import engine.native as nativo

        previo = os.environ.pop("OMP_WAIT_POLICY", None)
        original = _ctypes.CDLL
        visto = []

        def espia(*args, **kwargs):
            visto.append(os.environ.get("OMP_WAIT_POLICY"))
            return original(*args, **kwargs)

        try:
            nativo.reset_native()
            _ctypes.CDLL = espia
            lib = nativo.library()
        finally:
            _ctypes.CDLL = original
            nativo.reset_native()
            if previo is None:
                os.environ.pop("OMP_WAIT_POLICY", None)
            else:
                os.environ["OMP_WAIT_POLICY"] = previo
            nativo.library()  # deja el estado como estaba para el resto

        assert nativo.WAIT_POLICY == "PASSIVE"
        if lib is None:
            pytest.skip("sin biblioteca nativa: no hay carga que espiar")
        assert visto == [nativo.WAIT_POLICY], (
            f"al cargar la .dll la politica valia {visto}: se fija DESPUES, y "
            "entonces el runtime de OpenMP ya no la lee"
        )

    def test_la_politica_puesta_desde_fuera_manda(self) -> None:
        """Un motor que pisa la variable del que mide no se puede medir.

        El banco de U0 necesita correr el brazo contrario --espera activa-- para
        que el numero tenga un denominador. Si el motor la sobrescribiera, ese
        brazo mediria lo mismo que el otro y el cociente saldria 1,00 sin que
        nadie supiera por que.
        """
        import os

        from engine.native import _set_wait_policy

        previo = os.environ.get("OMP_WAIT_POLICY")
        os.environ["OMP_WAIT_POLICY"] = "ACTIVE"
        try:
            _set_wait_policy()
            assert os.environ["OMP_WAIT_POLICY"] == "ACTIVE"
        finally:
            if previo is None:
                del os.environ["OMP_WAIT_POLICY"]
            else:
                os.environ["OMP_WAIT_POLICY"] = previo

    def test_el_kernel_escalar_SE_EJECUTA_y_da_la_misma_fisica(self) -> None:
        """`colision_resolver` dejo de estar en el camino del motor: antes lo
        elegia `hilos=1` y ahora todo pasa por el multihilo, porque desviar un
        hilo al escalar era tener **dos matematicas distintas para el mismo
        juego**.

        Sigue exportado porque `benchmarks/s19_techo_nativo.py` lo usa con su
        propio binding, y sigue siendo una implementacion independiente contra la
        que contrastar el kernel paralelo.

        **La version anterior de este test era `hasattr(lib, "colision_resolver")`
        y no valia nada**: la revision adversarial le puso un `return;` como
        primer statement del kernel escalar y el test paso en verde, junto con la
        bateria entera. Un simbolo exportado que nadie ejecuta es codigo muerto
        con un test de coartada. Este lo **ejecuta** y compara.

        La comparacion es con tolerancia y no bit a bit, y eso es correcto por
        construccion: el escalar suma todas las contribuciones en un acumulador
        en orden de fila, y el paralelo las reparte en `LANES` carriles. Son dos
        agrupaciones distintas de la misma suma en float32, que no es asociativa.
        Lo que tiene que coincidir son los CONTADORES --que son enteros-- y las
        posiciones dentro de la tolerancia de C3.
        """
        import ctypes

        from engine.native import library
        from engine.native.colision import NativeCollision, _Stats

        lib = library()
        assert lib is not None

        n = 2_000
        celda = 2 * RADIO
        lado_celdas = max(int((2 * (LADO + 10)) / celda), 1)
        mundo = _mundo(n, nativo=True)
        origen = mundo._grid.origin

        # Brazo paralelo: el camino del motor, tal cual.
        pos_mt = _escena(n)
        paralelo = NativeCollision(capacity=n, cells_x=lado_celdas, cells_z=lado_celdas)
        st_mt = paralelo.resolver(
            pos_mt, origin=origen, cell_size=celda, diametro=2 * RADIO, pasadas=PASADAS
        )

        # Brazo escalar: se llama al simbolo a mano, porque el envoltorio ya no
        # lo usa. Es la unica forma de comprobar que sigue calculando algo.
        pos_esc = _escena(n)
        aparato = NativeCollision(capacity=n, cells_x=lado_celdas, cells_z=lado_celdas)
        acc = np.zeros(2 * n, dtype=np.float32)
        st = _Stats()
        ptr = aparato._ptr
        lib.colision_resolver(
            ptr(pos_esc[:, 0]),
            ptr(pos_esc[:, 2]),
            ctypes.c_int32(pos_esc.strides[0] // pos_esc.itemsize),
            ctypes.c_int32(n),
            ctypes.c_float(origen[0]),
            ctypes.c_float(origen[1]),
            ctypes.c_float(celda),
            ctypes.c_int32(lado_celdas),
            ctypes.c_int32(lado_celdas),
            ctypes.c_float(2 * RADIO),
            ctypes.c_int32(PASADAS),
            ptr(aparato._cursor, ctypes.c_int32),
            ptr(aparato._start, ctypes.c_int32),
            ptr(aparato._order, ctypes.c_int32),
            ptr(aparato._cell_of, ctypes.c_int32),
            ptr(acc),
            ptr(acc[n:]),
            ctypes.byref(st),
        )

        # Que HIZO algo: un kernel neutralizado deja los contadores a cero y las
        # posiciones intactas, y eso es justo lo que el mutante producia.
        assert int(st.candidatos) > 0, "el kernel escalar no miro ni un par"
        assert int(st.resueltos) > 0, "el kernel escalar no resolvio nada"
        assert not np.array_equal(pos_esc, _escena(n)), "no movio una sola entidad"

        # Y que hizo LO MISMO: los contadores son enteros y tienen que coincidir.
        assert int(st.candidatos) == int(st_mt["candidatos"])
        assert int(st.resueltos) == int(st_mt["resueltos"])
        desv = np.linalg.norm(pos_esc[:, ::2] - pos_mt[:, ::2], axis=1)
        assert float(np.percentile(desv, 99)) <= 0.01 * RADIO, (
            f"escalar contra paralelo: p99 {float(np.percentile(desv, 99)):.3e}"
        )


# --- C5: el fallback vive ----------------------------------------------------


@requiere_nativo
class TestFallbackVivo:
    """El requisito del ADR-0002 que la enmienda 1 **no** relaja."""

    def test_el_camino_de_numpy_sigue_siendo_ejecutable(self) -> None:
        """No es código muerto: se elige por configuración y funciona."""
        n = 500
        pos = _escena(n)
        st = _mundo(n, nativo=False).step(pos)
        assert st.pares_candidatos > 0 and st.pasadas == PASADAS

    def test_una_mutacion_del_kernel_nativo_rompe_C3(self) -> None:
        """**El sabotaje de C5**, y el que da valor al fallback.

        Si el kernel nativo se corrompiera, el camino de numpy tiene que
        delatarlo. Se simula la corrupción resolviendo con un diámetro distinto
        —el error plausible de quien toca las unidades— y se comprueba que la
        comparación de C3 lo caza.
        """
        n = 1000
        pos_np, pos_c = _escena(n), _escena(n)
        mundo_np = _mundo(n, nativo=False)
        mundo_c = _mundo(n, nativo=True)
        for _ in range(5):
            mundo_np.step(pos_np)
        for _ in range(5):
            mundo_c._nativo.resolver(
                pos_c,
                origin=mundo_c._grid.origin,
                cell_size=mundo_c._grid.cell_size,
                diametro=2 * RADIO * 0.5,  # la mutación: la mitad del diámetro
                pasadas=PASADAS,
            )
        desv = float(np.abs(pos_np - pos_c).max())
        assert desv > 0.01 * RADIO, (
            f"la mutación solo movió {desv:.3e}: la comparación no la cazaría"
        )


# --- C7: la construcción ------------------------------------------------------


class TestConstruccion:
    """El criterio C7. No mide velocidad: mide que se pueda repetir."""

    def test_el_script_dice_que_falta_cuando_no_hay_toolchain(self) -> None:
        """El mensaje es el criterio: sin él, quien clone el repo en una
        máquina limpia recibe un `FileNotFoundError` de `cl.exe`."""
        from scripts import build_native

        assert "winget install" in build_native.MENSAJE_SIN_TOOLCHAIN
        assert "funciona sin ella" in build_native.MENSAJE_SIN_TOOLCHAIN

    def test_fp_fast_esta_prohibido_y_dice_por_que(self) -> None:
        """`/fp:fast` reasocia sumas en coma flotante y movería el resultado que
        C3 compara. Un flag que cambia la física no es una optimización."""
        from scripts import build_native

        assert "/fp:fast" in build_native.FLAGS_PROHIBIDOS
        assert "/fp:fast" not in build_native.FLAGS
        assert "/O2" in build_native.FLAGS

    def test_el_artefacto_no_esta_en_el_control_de_versiones(self) -> None:
        output = subprocess.run(
            ["git", "check-ignore", str(expected_path().relative_to(RAIZ))],
            cwd=RAIZ,
            capture_output=True,
            text=True,
        )
        assert output.returncode == 0, "el artefacto nativo NO está ignorado por git"

    @pytest.mark.parametrize("clave", ["Path", "PATH"])
    def test_localiza_compilador_sin_depender_de_mayusculas(self, monkeypatch, clave, tmp_path):
        from scripts import build_native

        entorno = {clave: str(tmp_path)}
        monkeypatch.setattr(build_native, "entorno_msvc", lambda: (entorno, ""))
        rutas = []
        monkeypatch.setattr(build_native.shutil, "which", lambda nombre, path: rutas.append(path))
        assert build_native.construir(verboso=False, destino=tmp_path / "prueba.dll") == 2
        assert rutas == [str(tmp_path)]

    @requiere_nativo
    def test_dos_construcciones_dan_el_mismo_hash(self) -> None:
        """ "Reproducible" definido: dos construcciones consecutivas desde el
        mismo fuente producen el **mismo** artefacto.

        El panel señaló que la v4 decía «reproducible» sin definirlo, así que no
        podía fallar. Esto sí puede — y de hecho falló al escribirlo: sin
        `/Brepro`, MSVC mete una marca de tiempo en la cabecera PE y dos
        construcciones del mismo fuente dan hashes distintos
        (`e78b29d3dab9eabb` contra `451cc72057525095`).
        """
        _en_subproceso(
            """
import hashlib
import pathlib
import tempfile
from scripts import build_native

tmp = pathlib.Path(tempfile.mkdtemp()) / "repro.dll"

def hashear():
    assert build_native.construir(verboso=False, destino=tmp) == 0, "la construccion fallo"
    return hashlib.blake2b(tmp.read_bytes(), digest_size=8).hexdigest()

a, b = hashear(), hashear()
assert a == b, f"no reproducible: {a} / {b}"
print("OK")
"""
        )


def test_ctypes_no_se_importa_al_arrancar_el_motor() -> None:
    """El motor no paga la frontera nativa si nadie la pide.

    Subproceso limpio, igual que hace `test_layering.py` con wgpu y glfw: es un
    contrato, no una convención.
    """
    codigo = (
        "import sys; import engine.core; import engine.ecs; "
        "sys.exit(1 if 'engine.native' in sys.modules else 0)"
    )
    proc = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, capture_output=True)
    assert proc.returncode == 0, "importar el core arrastra engine.native"


@requiere_nativo
def test_el_envoltorio_rechaza_lo_que_no_puede_leer() -> None:
    """Lo que el kernel no sabe leer se rechaza; lo que sí, se lee.

    **Reescrito por N2.** Antes este test exigía C-contiguo y daba por buena la
    exigencia: «aceptar una vista *strided* sería devolver un resultado plausible
    sobre datos equivocados». La premisa era falsa —el kernel toma el paso como
    parámetro desde el subsistema 17, justo para leer columnas del ECS— y el
    precio de la exigencia falsa fue peor que el fallo que evitaba: el llamante
    la esquivaba copiando y **perdía el resultado entero**.

    La línea queda donde de verdad está: paso positivo y múltiplo del elemento.
    """
    from engine.native.colision import NativeCollision

    nativo = NativeCollision(capacity=10, cells_x=4, cells_z=4)
    kw = {"origin": (0.0, 0.0), "cell_size": 1.0, "diametro": 1.0, "pasadas": 1}
    with pytest.raises(TypeError, match="float32"):
        nativo.resolver(np.zeros((5, 3), dtype=np.float64), **kw)
    with pytest.raises(ValueError, match="forma"):
        nativo.resolver(np.zeros((5, 4), dtype=np.float32), **kw)
    with pytest.raises(ValueError, match="strides"):
        nativo.resolver(np.zeros((5, 3), dtype=np.float32)[::-1], **kw)
    with pytest.raises(ValueError, match="capacidad"):
        nativo.resolver(np.zeros((50, 3), dtype=np.float32), **kw)
    # Y la vista con relleno, que es el caso de N2, NO se rechaza.
    nativo.resolver(np.zeros((5, 6), dtype=np.float32)[:, :3], **kw)


def test_el_control_del_test_de_frontera() -> None:
    """`engine.native` **sí** importa `ctypes`, y aquí se comprueba.

    Sin este control, el test que prohíbe `ctypes` fuera de `engine.native`
    pasaría igual si nadie lo importara en ninguna parte: estaría midiendo la
    ausencia de código, no el aislamiento de una frontera.
    """
    fuente = (RAIZ / "src" / "engine" / "native" / "__init__.py").read_text(encoding="utf-8")
    assert "import ctypes" in fuente


# --- C8 y C9: `asignar_objetivos` y la consulta `nearest` --------------------


@requiere_nativo
class TestNearestNativo:
    """El subsistema 20: el 72,9–83,8 % de `asignar_objetivos`, en C.

    C9 exige **identidad exacta** de los índices, no cercanía: son enteros y la
    consulta es determinista. Un «casi» aquí significaría que dos agentes eligen
    recursos distintos según por qué camino entre la consulta, y eso cambia la
    partida sin cambiar ningún número que nadie mire.
    """

    @staticmethod
    def _caso(n: int, m: int, rings: int, semilla: int = 11):
        from engine.spatial import SpatialGrid

        rng = np.random.default_rng(semilla)
        grid = SpatialGrid(
            origin=(-LADO - 10, -LADO - 10),
            extent=(2 * (LADO + 10), 2 * (LADO + 10)),
            cell_size=9.8,
        )
        objetivos = rng.uniform(-LADO, LADO, (m, 3)).astype(np.float32)
        grid.rebuild(objetivos[:, ::2])
        consultas = rng.uniform(-LADO, LADO, (n, 3)).astype(np.float32)
        libre = rng.random(m) > 0.3
        return grid, consultas, objetivos, libre, rings

    @staticmethod
    def _por_los_dos_caminos(grid, consultas, objetivos, libre, rings):
        """Resuelve por el camino nativo y por el de numpy, y devuelve ambos.

        El de numpy se fuerza inutilizando el envoltorio, no borrando la
        library: así los dos caminos corren en el mismo proceso, sobre los
        mismos datos y en la misma corrida.
        """
        from engine.native import vecino

        n = len(consultas)
        salida_c = np.empty(n, dtype=np.int32)
        grid.nearest(consultas[:, ::2], objetivos[:, ::2], free=libre, rings=rings, out=salida_c)
        real = vecino.nearest
        vecino.nearest = lambda *a, **k: False
        try:
            salida_np = np.empty(n, dtype=np.int32)
            grid.nearest(
                consultas[:, ::2], objetivos[:, ::2], free=libre, rings=rings, out=salida_np
            )
        finally:
            vecino.nearest = real
        return salida_c, salida_np

    @pytest.mark.parametrize(
        ("n", "m", "rings", "espera_fallback"),
        [(500, 200, 1, True), (5000, 2000, 2, False), (300, 50, 1, True)],
    )
    def test_los_indices_son_identicos(
        self, n: int, m: int, rings: int, espera_fallback: bool
    ) -> None:
        """**Identidad exacta**, incluidos los `-1` de «sin candidato».

        El caso (300, 50) está elegido para que MUCHAS consultas se queden sin
        candidato —170 de 300 medidas—: un kernel que devolviera 0 en vez de −1
        pasaría un test donde siempre hay recurso cerca, y dejaría al 16 % de los
        agentes eligiendo el recurso 0 en silencio.
        """
        caso = self._caso(n, m, rings)
        salida_c, salida_np = self._por_los_dos_caminos(*caso)
        distintos = int(np.count_nonzero(salida_c != salida_np))
        assert distintos == 0, f"{distintos} de {n} índices difieren"
        # Cada caso declara si debe ejercitar el fallback: sin esto, un caso
        # denso donde siempre hay recurso cerca «cubriría» el −1 sin tocarlo.
        hubo_fallback = bool((salida_np < 0).any())
        assert hubo_fallback == espera_fallback, (
            f"fallback={hubo_fallback}, esperado {espera_fallback}: el caso no "
            f"mide lo que dice medir"
        )

    def test_el_kernel_respeta_la_mascara_de_libres(self) -> None:
        """Un objetivo ocupado no puede salir elegido. Nunca."""
        grid, consultas, objetivos, libre, rings = self._caso(2000, 500, 2)
        output, _ = self._por_los_dos_caminos(grid, consultas, objetivos, libre, rings)
        elegidos = output[output >= 0]
        assert len(elegidos) > 0
        assert bool(libre[elegidos].all()), "se eligió un objetivo ocupado"

    def test_sabotaje_el_empate_lo_gana_el_primero(self) -> None:
        """**El sabotaje de C9**: la regla de desempate.

        numpy compara `distancias < mejor` —estricto— así que en un empate gana
        el candidato que se visita antes. Un `<=` en el kernel devolvería el
        último, y el resultado seguiría siendo «un recurso a la misma distancia»:
        plausible, distinto, y con la partida cambiada.

        Se construye el empate a mano: objetivos simétricos respecto de cada
        consulta. Si los dos caminos coinciden aquí, la regla está clavada.
        """
        from engine.spatial import SpatialGrid

        grid = SpatialGrid(origin=(-50.0, -50.0), extent=(100.0, 100.0), cell_size=10.0)
        # Cuatro objetivos equidistantes del origen: empate a cuatro bandas.
        objetivos = np.array(
            [[3.0, 0.0, 0.0], [-3.0, 0.0, 0.0], [0.0, 0.0, 3.0], [0.0, 0.0, -3.0]],
            dtype=np.float32,
        )
        grid.rebuild(objetivos[:, ::2])
        consultas = np.zeros((16, 3), dtype=np.float32)
        libre = np.ones(4, dtype=bool)
        salida_c, salida_np = self._por_los_dos_caminos(grid, consultas, objetivos, libre, 1)
        assert np.array_equal(salida_c, salida_np), (
            f"con empate exacto los caminos difieren: {salida_c[:4]} contra {salida_np[:4]}"
        )
        # Y el empate se resuelve igual para todas las consultas idénticas.
        assert len(set(salida_c.tolist())) == 1, "el desempate no es determinista"

    def test_el_envoltorio_se_niega_en_vez_de_leer_mal(self) -> None:
        """Si el stride o el dtype no son los que el kernel asume, cae a numpy.

        Negarse es la mitad del valor del envoltorio: hacerse cargo a medias
        devolvería índices plausibles calculados sobre memoria mal interpretada.
        """
        from engine.native import vecino
        from engine.spatial import SpatialGrid

        grid = SpatialGrid(origin=(-50.0, -50.0), extent=(100.0, 100.0), cell_size=10.0)
        objetivos = np.zeros((4, 3), dtype=np.float32)
        grid.rebuild(objetivos[:, ::2])
        output = np.empty(2, dtype=np.int32)
        kw = {"free": None, "rings": 1, "output": output}

        # float64 en vez de float32
        assert not vecino.nearest(grid, np.zeros((2, 2), dtype=np.float64), objetivos[:, ::2], **kw)
        # tres columnas en vez de dos
        assert not vecino.nearest(grid, np.zeros((2, 3), dtype=np.float32), objetivos[:, ::2], **kw)
        # salida de otro dtype
        assert not vecino.nearest(
            grid,
            np.zeros((2, 2), dtype=np.float32),
            objetivos[:, ::2],
            free=None,
            rings=1,
            output=np.empty(2, dtype=np.int64),
        )


@requiere_nativo
class TestRecorteDeHilos:
    """El envoltorio recorta a los carriles, y lo dice.

    El kernel paraleliza sobre `LANES` iteraciones, así que los hilos por encima
    no reciben trabajo — y no son gratis: medido en la revisión adversarial,
    pedir 32 hilos es **×1,60 más lento** que pedir 8 en escena densa (3,6004
    contra 2,2498 ms) con la misma física. Antes se guardaba `hilos=32` tal cual
    y el llamante se quedaba creyendo que los usaba.
    """

    def test_pedir_mas_hilos_que_carriles_se_recorta_y_queda_registrado(self) -> None:
        from engine.native.colision import NativeCollision, lanes

        carriles = lanes()
        k = NativeCollision(capacity=100, cells_x=8, cells_z=8, hilos=carriles * 4)
        assert k.hilos == carriles, "no recortó: el llamante cree que usa más"
        assert k.hilos_pedidos == carriles * 4, (
            "recortó en silencio: sin `hilos_pedidos` un informe no puede "
            "publicar la diferencia entre lo pedido y lo usado"
        )

    def test_por_debajo_de_los_carriles_se_respeta_lo_pedido(self) -> None:
        from engine.native.colision import NativeCollision, lanes

        k = NativeCollision(capacity=100, cells_x=8, cells_z=8, hilos=2)
        assert (k.hilos, k.hilos_pedidos) == (2, 2)
        assert lanes() >= 2

    def test_el_pool_se_dimensiona_a_los_CARRILES_y_no_a_los_hilos(self) -> None:
        """El pool corto no revienta: **escribe fuera del montón**.

        Si volviera a seguir al número de hilos, con `hilos=1` serían `n · 1 · 2`
        floats y el kernel indexaría hasta `n · LANES · 2`. Es el mismo tipo de
        defecto que N3, movido de la pila al montón.
        """
        from engine.native.colision import NativeCollision, lanes

        n = 100
        for hilos in (1, 2, lanes()):
            k = NativeCollision(capacity=n, cells_x=8, cells_z=8, hilos=hilos)
            assert k._acc_pool.size == n * lanes() * 2, (
                f"con hilos={hilos} el pool tiene {k._acc_pool.size} floats y el "
                f"kernel indexa hasta {n * lanes() * 2}"
            )


@requiere_nativo
class TestN3:
    """**N3.** `hilos` sin cota, y lo que queda de aquel defecto.

    **El desbordamiento de pila que motivó N3 ya no existe.** Lo mató la Fase 18
    sin proponérselo: los dos arrays pasaron de `[MAX_HILOS]` a `[LANES]`, así
    que `hilos` no dimensiona nada en la pila. La revisión adversarial lo midió —
    quitó el recorte del kernel y los dos tests de esta clase siguieron en verde:
    **un guardián que no puede fallar**.

    Lo que se conserva y sí puede fallar: el recorte protege ahora de pedirle al
    sistema **mil hilos** para ocho carriles de trabajo, que es coste de recursos
    y no corrupción; y el contrato del pool sigue siendo del llamante. El test de
    abajo se reescribió contra eso.

    El histórico, que explica por qué el recorte está en el kernel y no solo en
    el envoltorio: `colision_resolver_mt` reservaba `Stats por_hilo[64]` y
    `int32_t hubo_hilo[64]` en la pila y `hilos` solo se validaba con `hilos < 1`.
    Medido con n=400 sobre una máquina de 8 núcleos: de 1 a 64 los contadores
    salen constantes (candidatos=463, resueltos=392, pen=0,908195); con **65**
    `resueltos = −4545820873877094008`; con 80, `458384229924211`; con 128,
    `4791464250569497`; con 256, `OSError: access violation`.

    Lo silencioso era que las **posiciones no se tocaban**: con 4, 65, 80 y 128
    hilos salían bit a bit idénticas, `max|delta| = 0,000e+00`. El daño se
    quedaba entero dentro de los contadores, o sea dentro del instrumento.
    """

    def _escena(self):
        rng = np.random.default_rng(5)
        pos = np.zeros((400, 3), dtype=np.float32)
        pos[:, ::2] = rng.uniform(-8.0, 8.0, (400, 2)).astype(np.float32)
        return pos

    def test_un_numero_de_hilos_imposible_se_rechaza_al_construir(self) -> None:
        """En el envoltorio, que es donde está el llamante."""
        from engine.native.colision import MAX_THREADS, NativeCollision

        with pytest.raises(ValueError, match="máximo"):
            NativeCollision(capacity=16, cells_x=4, cells_z=4, hilos=MAX_THREADS + 1)
        with pytest.raises(ValueError, match="al menos uno"):
            NativeCollision(capacity=16, cells_x=4, cells_z=4, hilos=0)
        # Y el límite exacto sí construye: una cota que rechaza el caso bueno
        # se acaba subiendo a ojo.
        NativeCollision(capacity=16, cells_x=4, cells_z=4, hilos=MAX_THREADS)

    def test_el_kernel_recorta_por_su_cuenta_y_no_corrompe_la_pila(self) -> None:
        """Saltándose el envoltorio, que es lo que hace quien usa ctypes.

        Se llama al símbolo con 200 hilos. Antes eso escribía 136 entradas fuera
        de dos arrays de pila; ahora el kernel recorta a 64 y los contadores
        tienen que salir **iguales** que con 4.
        """
        import ctypes

        from engine.native.colision import NativeCollision, _Stats

        pos = self._escena()
        salidas = {}
        # El contrato del pool es del llamante: **`acc_pool` tiene `n · LANES ·
        # 2` floats**, y ya no depende del número de hilos — ese fue el cambio de
        # la Fase 18 y es lo que hace que el resultado no siga al reparto. Aquí se
        # sobredimensiona para que el pool nunca sea la variable bajo prueba.
        pool = np.zeros(len(pos) * 200 * 2, dtype=np.float32)
        for hilos in (64, 200):
            k = NativeCollision(capacity=len(pos), cells_x=20, cells_z=20, hilos=4)
            k._acc_pool = pool
            p = np.array(pos, copy=True)
            st = _Stats()
            base = p.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
            zcol = ctypes.cast(
                ctypes.addressof(base.contents) + 2 * p.strides[1],
                ctypes.POINTER(ctypes.c_float),
            )
            k._fn_mt(
                base,
                zcol,
                ctypes.c_int32(p.strides[0] // p.itemsize),
                ctypes.c_int32(len(p)),
                ctypes.c_float(-10.0),
                ctypes.c_float(-10.0),
                ctypes.c_float(1.0),
                ctypes.c_int32(20),
                ctypes.c_int32(20),
                ctypes.c_float(1.0),
                ctypes.c_int32(1),
                ctypes.c_int32(hilos),
                k._ptr(k._cursor, ctypes.c_int32),
                k._ptr(k._start, ctypes.c_int32),
                k._ptr(k._order, ctypes.c_int32),
                k._ptr(k._cell_of, ctypes.c_int32),
                k._ptr(k._acc_pool),
                ctypes.byref(st),
            )
            salidas[hilos] = (int(st.resueltos), int(st.candidatos), p)
        # Se compara contra **64** porque el recorte lleva los 200 a 64. Y desde
        # la Fase 18 **también las posiciones tienen que coincidir**: la afirmación
        # que había aquí —«entre 4 y 64 hilos la reducción suma en distinto orden,
        # así que las posiciones difieren por redondeo»— era cierta antes y es
        # falsa ahora. Medido en la revisión: `max|Δ| = 0` entre 1 y 64 hilos, en
        # las 12 configuraciones probadas.
        # `[:2]` y no la tupla entera: el tercer elemento es un array y `==`
        # sobre él da un array, no un bool. Las posiciones se comparan abajo con
        # `array_equal`, que es lo correcto.
        assert salidas[200][:2] == salidas[64][:2], (
            f"con 200 hilos sale {salidas[200][:2]} y con 64 {salidas[64][:2]}"
        )
        assert int(salidas[200][0]) >= 0, "un contador negativo es basura de pila"
        assert np.array_equal(salidas[200][2], salidas[64][2])
