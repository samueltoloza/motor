"""U1 de la Fase 19: el ejecutable de escritorio.

**Lo que separa «biblioteca» de «aplicación».** Hasta esta fase, publicar un juego
del motor exigía que el jugador tuviera CPython 3.14 instalado.

El criterio `P1` del diseño dice que esto **no se comprueba mirando el bundle sino
ejecutándolo**, y la razón es un modo de fallo concreto: si `motor_native.dll` no
viaja, el motor **no revienta** — degrada al camino de numpy y sigue. Un `.exe` que
existe y arranca degradado parece entregado y no lo está.

Y la degradación **no se ve en el cronómetro**: medido al escribir este fichero, a
2.000 agentes el camino de numpy da 1,509 ms de física contra 1,111 del nativo
—×1,36— y ×1,66 en el frame. El ruido de un portátil pasivo se come esa diferencia,
así que el juego **publica** si el kernel viajó, y el test lo pregunta.
"""

import json
import os
import pathlib
import subprocess
import sys

import pytest

RAIZ = pathlib.Path(__file__).resolve().parents[1]
EXE = RAIZ / "dist" / "colonia" / "colonia.exe"


def _build_app():
    import importlib.util

    ruta = RAIZ / "scripts" / "build_app.py"
    spec = importlib.util.spec_from_file_location("build_app", ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


class TestElConstructor:
    """Lo barato: que el script recoja lo que hay que recoger.

    Corre siempre, sin construir nada. Su valor es cazar el día en que una rueda
    nueva de `wgpu` o de `glfw` mueva sus binarios de sitio — que es un fallo que
    aparecería en la máquina del jugador y no aquí.
    """

    def test_recoge_los_TRES_origenes_de_binario_nativo(self) -> None:
        pytest.importorskip("PyInstaller")
        datos = _build_app()._datos_nativos()
        nombres = {pathlib.Path(o).name.lower() for o, _ in datos}

        assert any("wgpu_native" in n for n in nombres), (
            f"falta el wgpu-native: sin él no hay GPU. Recogidos: {sorted(nombres)}"
        )
        assert "glfw3.dll" in nombres, f"falta glfw3: sin él no hay ventana. {sorted(nombres)}"
        assert "motor_native.dll" in nombres, (
            "falta la biblioteca del motor: el juego arrancaría degradado al "
            "camino de numpy **sin decirlo**, que es la peor forma de fallar"
        )

    def test_cada_binario_va_a_la_ruta_donde_el_motor_lo_BUSCA(self) -> None:
        """`expected_path()` busca la `.dll` **junto al módulo que la usa**, así que
        el destino dentro del bundle no es decorativo: si cambia, `library()`
        devuelve `None` y el motor degrada en silencio."""
        pytest.importorskip("PyInstaller")
        destinos = {pathlib.Path(o).name.lower(): d for o, d in _build_app()._datos_nativos()}
        assert destinos["motor_native.dll"] == "engine/native"
        assert destinos["glfw3.dll"] == "glfw"


@pytest.mark.gpu
class TestElEjecutable:
    """Lo que importa: que **arranque**, y que no arranque degradado.

    Va con `--hardware` porque construirlo cuesta 43 s y ejecutarlo abre el camino
    de GPU. Se salta —con motivo— si nadie ha construido el ejecutable todavía:
    un test que construye 67 MB en cada corrida de CI no lo quiere nadie.
    """

    def test_arranca_con_el_PATH_limpio_y_NO_degrada(self) -> None:
        if not EXE.exists():
            pytest.skip(
                "no hay ejecutable; constrúyelo con `uv run python scripts/build_app.py colonia`"
            )

        # **Sin el `.venv` ni Python en el PATH**: es lo más cerca de una máquina
        # ajena que se puede montar sin tener otra máquina. Un ejecutable que solo
        # arranca donde se construyó no está entregado.
        limpio = os.pathsep.join(
            p
            for p in os.environ.get("PATH", "").split(os.pathsep)
            if p and "venv" not in p.lower() and "python" not in p.lower()
        )
        entorno = {**os.environ, "PATH": limpio}
        for var in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV"):
            entorno.pop(var, None)

        res = subprocess.run(
            [str(EXE), "2000", "--headless"],
            cwd=EXE.parent,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=entorno,
            timeout=600,
            check=False,
        )
        assert res.returncode == 0, f"el ejecutable salió {res.returncode}:\n{res.stderr[-2000:]}"

        lineas = [ln for ln in res.stdout.splitlines() if ln.startswith("{")]
        assert lineas, f"no publicó JSON:\n{res.stdout[-1500:]}"
        d = json.loads(lineas[-1])

        # Que simuló de verdad, no que abrió y cerró.
        assert d["frames"] >= 600 and d["recolecciones"] > 0

        # **Y que el kernel nativo viajó.** Sin esta comprobación el test aprueba
        # un ejecutable degradado, que es exactamente lo que `P1` persigue.
        #
        # Se pregunta, no se cronometra. La primera versión de este test infería
        # la degradación del tiempo de física con un listón de 2,5 ms, y **no
        # cazaba nada**: medido con la `.dll` retirada del bundle, a 2.000 agentes
        # el camino de numpy da 1,509 ms contra 1,111 del nativo —×1,36— y el
        # frame entero ×1,66. Dos números que el ruido de un portátil pasivo se
        # come. Por eso el juego **publica** `nativo`, que es exacto y no depende
        # de la máquina.
        assert d["fisica"] == "on"
        assert d["nativo"] is True, (
            f"el ejecutable corre DEGRADADO al camino de numpy: {d['nativo_motivo']}. "
            "`motor_native.dll` no viajó en el bundle o no se encontró donde "
            "`expected_path()` la busca"
        )

    @pytest.mark.skipif(sys.platform != "win32", reason="el ejecutable es de Windows")
    def test_el_bundle_lleva_las_tres_dll_donde_toca(self) -> None:
        if not EXE.exists():
            pytest.skip("no hay ejecutable; ver el test de arriba")
        interno = EXE.parent / "_internal"
        assert (interno / "engine" / "native" / "motor_native.dll").exists()
        assert (interno / "glfw" / "glfw3.dll").exists()
        assert list((interno / "wgpu" / "resources").glob("wgpu_native*.dll"))
