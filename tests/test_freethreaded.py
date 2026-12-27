"""Pruebas del diagnóstico sin GIL que también corren en CPython estándar."""

import subprocess
import sys
import sysconfig

import pytest
from scripts import smoke_freethreaded as smoke

from engine.core import Application


def test_standard_build_rejected_under_optimization():
    if sysconfig.get_config_var("Py_GIL_DISABLED"):
        pytest.skip("este caso requiere el intérprete estándar")
    result = subprocess.run(
        [sys.executable, "-I", "-X", "utf8", "-O", smoke.__file__],
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode != 0
    assert "compilación de CPython sin GIL" in result.stderr
    assert "free-threaded OK" not in result.stdout


@pytest.mark.parametrize("release", [(3, 14, 3), (3, 14, 4), (3, 15, 0)])
def test_unsupported_release(monkeypatch, release):
    monkeypatch.setattr(sys, "version_info", release)
    with pytest.raises(RuntimeError, match=r"3\.14\.5"):
        smoke.check_runtime()


@pytest.mark.parametrize("forced", [True, False])
def test_reject_forced_or_active_gil(monkeypatch, forced):
    monkeypatch.setattr(sysconfig, "get_config_var", lambda name: 1)
    monkeypatch.setattr(sys, "_is_gil_enabled", lambda: not forced)
    monkeypatch.setattr(sys, "_xoptions", {"gil": "0"} if forced else {})
    with pytest.raises(RuntimeError, match="sin forzar" if forced else "GIL activo"):
        smoke.check_runtime()


def test_dependency_must_not_enable_gil(monkeypatch):
    imported = []
    monkeypatch.setattr(smoke, "import_module", imported.append)
    monkeypatch.setattr(sys, "_is_gil_enabled", lambda: bool(imported))
    with pytest.raises(RuntimeError, match=r"GIL activo.*glfw"):
        smoke.check_dependencies()
    assert imported == ["glfw"]


def test_dependency_must_match_lock(monkeypatch):
    monkeypatch.setattr(smoke, "import_module", lambda name: None)
    monkeypatch.setattr(smoke, "version", lambda name: "0.0.0")
    monkeypatch.setattr(sys, "_is_gil_enabled", lambda: False)
    with pytest.raises(RuntimeError, match=r"difiere de uv\.lock"):
        smoke.check_dependencies()


@pytest.mark.parametrize("failure", ["empty", "frame", "shutdown"])
def test_frame_and_shutdown(monkeypatch, failure):
    monkeypatch.setattr(smoke, "check_runtime", lambda: None)
    monkeypatch.setattr(smoke, "check_dependencies", lambda: None)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    states = iter([False, failure == "frame", failure == "shutdown"])
    monkeypatch.setattr(sys, "_is_gil_enabled", lambda: next(states))
    if failure == "empty":
        monkeypatch.setattr(Application, "run", lambda self, callback, frames: None)
    expected = {"empty": "un frame", "frame": "GIL activo.*frame", "shutdown": "GIL activo.*cierre"}
    with pytest.raises(RuntimeError, match=expected[failure]):
        smoke.main()
