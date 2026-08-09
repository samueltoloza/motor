"""Criterio C23 de la Fase 11 — el estado de módulo declarable.

C23: **0 de 400 agentes divergen** tras guardar y cargar sobre el slice real.
Hoy la Fase 10 dejaba 15/400. Sabotaje: omitir una pieza del scratch reproduce
la divergencia. Riesgo medido: reiniciar el scratch la empeora **diez veces**
(216/400).

El criterio grande se mide en `benchmarks/c5_conductual.py`, que corre el slice
entero durante 180 frames. Aquí viven las puertas que hacen que ese banco
signifique algo: que una pieza que falta **falle** en vez de rellenarse con
ceros, y que restaurar escriba **en el array de siempre** y no en uno nuevo.
"""

import numpy as np
import pytest

from engine.ecs import World, component, f32
from engine.serial import (
    ModuleScratch,
    ScratchMismatch,
    load,
    registered,
    restore_all,
    save,
    snapshot_all,
)
from engine.serial.scratch import clear_registry


@component
class Pos:
    xyz: tuple[f32, 3]


class _Contador:
    def __init__(self) -> None:
        self.turno = 0


@pytest.fixture
def limpio():
    """Registro vacío por test. El registro es global porque el estado que
    describe también lo es, así que un test que lo ensucie ensucia al siguiente."""
    from engine.serial.scratch import _REGISTRY

    previo = dict(_REGISTRY)
    clear_registry()
    yield
    clear_registry()
    _REGISTRY.update(previo)


class TestDeclaracion:
    def test_lo_declarado_se_puede_preguntar(self, limpio) -> None:
        """El punto entero: un módulo puede decir qué estado tiene.

        Antes no se podía, y por eso el banco de C5(d) enumeraba el scratch a
        mano en un fichero lejano — cada pieza nueva había que acordarse.
        """
        s = ModuleScratch("juego.prueba")
        s.array("mapa", np.zeros((4, 3), dtype=np.float32))
        s.field("turno", _Contador(), "turno")
        assert registered() == ("juego.prueba",)
        assert sorted(s.pieces) == ["mapa", "turno"]

    def test_la_foto_es_copia_y_no_vista(self, limpio) -> None:
        """El mundo sigue simulando entre el `snapshot` y el `save`."""
        s = ModuleScratch("juego.prueba")
        arr = s.array("mapa", np.zeros(4, dtype=np.float32))
        foto = s.snapshot()
        arr[0] = 99.0
        assert foto["mapa"][0] == 0.0, "la foto se movió con el original"

    def test_restaurar_escribe_en_el_array_de_siempre(self, limpio) -> None:
        """`arr[...] = v` y no `arr = v`, y la diferencia no es de estilo.

        El módulo tiene referencias vivas a ESE array —vistas, rebanadas que los
        sistemas guardaron al arrancar— y sustituir el objeto dejaría a esos
        sistemas escribiendo en el anterior. No lanza: simula sobre memoria que
        ya no lee nadie.
        """
        s = ModuleScratch("juego.prueba")
        arr = s.array("mapa", np.zeros(4, dtype=np.float32))
        vista = arr[:2]  # lo que un sistema se habría guardado
        s.restore({"mapa": np.array([1.0, 2.0, 3.0, 4.0], dtype=np.float32)})
        assert arr[0] == 1.0
        assert vista[0] == 1.0, "la vista quedó apuntando al array anterior"

    def test_una_pieza_declarada_dos_veces_se_rechaza(self, limpio) -> None:
        s = ModuleScratch("juego.prueba")
        s.array("mapa", np.zeros(4, dtype=np.float32))
        with pytest.raises(ValueError, match="dos veces"):
            s.array("mapa", np.zeros(4, dtype=np.float32))

    def test_un_atributo_que_no_existe_se_rechaza_al_declararlo(self, limpio) -> None:
        s = ModuleScratch("juego.prueba")
        with pytest.raises(AttributeError, match="no tiene"):
            s.field("turno", _Contador(), "vuelta")


class TestSabotajes:
    def test_sabotaje_omitir_una_pieza_falla_en_vez_de_rellenar(self, limpio) -> None:
        """**El sabotaje declarado de C23.**

        Rellenar con ceros o ignorar la diferencia daría una partida que se
        comporta distinto sin que nada falle — que es exactamente el defecto
        que este subsistema existe para cerrar, y lo que la Fase 10 midió en
        15 de 400 agentes con un checksum de mundo idéntico.
        """
        s = ModuleScratch("juego.prueba")
        s.array("mapa", np.zeros(4, dtype=np.float32))
        s.field("turno", _Contador(), "turno")
        completo = s.snapshot()
        del completo["turno"]  # el sabotaje: una pieza menos
        with pytest.raises(ScratchMismatch, match="faltan"):
            s.restore(completo)

    def test_una_pieza_de_mas_tambien_falla(self, limpio) -> None:
        """La partida es de otra versión del juego, y hay que decirlo."""
        s = ModuleScratch("juego.prueba")
        s.array("mapa", np.zeros(4, dtype=np.float32))
        datos = s.snapshot()
        datos["extra"] = np.zeros(1, dtype=np.float32)
        with pytest.raises(ScratchMismatch, match="sobran"):
            s.restore(datos)

    def test_una_forma_distinta_falla(self, limpio) -> None:
        """Una partida de otra capacidad no se monta a medias."""
        s = ModuleScratch("juego.prueba")
        s.array("mapa", np.zeros(4, dtype=np.float32))
        with pytest.raises(ScratchMismatch, match="contra"):
            s.restore({"mapa": np.zeros(8, dtype=np.float32)})

    def test_un_modulo_desconocido_falla(self, limpio) -> None:
        ModuleScratch("juego.prueba").array("mapa", np.zeros(2, dtype=np.float32))
        with pytest.raises(ScratchMismatch, match="no están declarados"):
            restore_all({"juego.otro": {"mapa": np.zeros(2, dtype=np.float32)}})


class TestFormato:
    def test_el_scratch_viaja_en_la_partida(self, limpio, tmp_path) -> None:
        """El ciclo entero: guardar, ensuciar, cargar, y volver a estar."""
        s = ModuleScratch("juego.prueba")
        mapa = s.array("mapa", np.arange(6, dtype=np.float32).reshape(2, 3))
        contador = _Contador()
        contador.turno = 7
        s.field("turno", contador, "turno")

        world = World()
        world.spawn_batch(3, Pos(xyz=np.zeros((3, 3), dtype=np.float32)))
        ruta = tmp_path / "p.mw"
        save(world, ruta, frame_index=42)

        mapa[:] = -1.0
        contador.turno = 0
        world.clear()

        info = load(world, ruta)
        assert info.frame_index == 42
        assert info.scratch_modules == ("juego.prueba",)
        assert np.array_equal(mapa, np.arange(6, dtype=np.float32).reshape(2, 3))
        assert contador.turno == 7
        assert isinstance(contador.turno, int), "el tipo del atributo se perdió"

    def test_una_partida_sin_scratch_declarado_no_lo_trae(self, limpio, tmp_path) -> None:
        """Y se publica, porque «la partida no traía» y «el juego no declaró»
        son estados distintos con el mismo síntoma."""
        world = World()
        world.spawn_batch(2, Pos(xyz=np.zeros((2, 3), dtype=np.float32)))
        ruta = tmp_path / "p.mw"
        save(world, ruta)
        world.clear()
        assert load(world, ruta).scratch_modules == ()

    def test_snapshot_all_recoge_todos_los_modulos(self, limpio) -> None:
        ModuleScratch("juego.a").array("x", np.zeros(2, dtype=np.float32))
        ModuleScratch("juego.b").array("y", np.zeros(3, dtype=np.int32))
        foto = snapshot_all()
        assert sorted(foto) == ["juego.a", "juego.b"]
        assert foto["juego.b"]["y"].shape == (3,)

    def test_redeclarar_un_modulo_sustituye(self, limpio) -> None:
        """Es lo que hace falta con recarga en caliente: el módulo se reimporta
        y sus arrays son otros objetos. Conservar los viejos restauraría sobre
        memoria que ya no lee nadie."""
        primero = ModuleScratch("juego.prueba")
        primero.array("x", np.zeros(2, dtype=np.float32))
        segundo = ModuleScratch("juego.prueba")
        nuevo = segundo.array("x", np.ones(2, dtype=np.float32))
        restore_all({"juego.prueba": {"x": np.array([5.0, 6.0], dtype=np.float32)}})
        assert np.array_equal(nuevo, [5.0, 6.0])


class TestElSliceLoDeclara:
    def test_la_colonia_declara_su_scratch(self) -> None:
        """El consumidor real. Sin esto el subsistema no lo pide nadie.

        Las cinco piezas son las que la Fase 10 tuvo que enumerar a mano en el
        banco de C5(d). Que estén aquí y no allí es el subsistema entero.
        """
        from games.colonia import gameplay as g

        assert "games.colonia.gameplay" in registered()
        assert sorted(g.SCRATCH.pieces) == [
            "almacen",
            "destinos",
            "elegidos",
            "turno",
            "turnos_ultimo",
        ]

    def test_los_buferes_de_trabajo_NO_se_declaran(self) -> None:
        """Y es deliberado, no un olvido.

        `_features`, `_scratch_u8` y `_scratch_bool` los reescribe entero cada
        sistema antes de leerlos, así que su contenido entre frames no lo
        observa nadie. Declararlos engordaría la partida sin cambiar una sola
        decisión del juego.
        """
        from games.colonia import gameplay as g

        declarados = set(g.SCRATCH.pieces)
        assert not declarados & {"features", "scratch_u8", "scratch_bool"}


class TestSCR1:
    """**SCR-1 de la revisión adversarial.** El silencio del sentido contrario.

    `restore_all` comprobaba un solo sentido: un módulo en la partida que ya no
    está declarado era error, y un módulo **declarado y ausente de la partida**
    se saltaba sin aviso, dejando su estado vivo encima de la partida nueva.
    Sobre el slice eso son agentes divergiendo con `load()` sin lanzar.

    Hacían falta DOS parches, porque con W01/W02 `restore_all` ni se llamaba.
    """

    def test_una_partida_sin_scratch_no_se_carga_en_silencio(self, limpio, tmp_path) -> None:
        """El caso real: una partida guardada antes de que el módulo existiera."""
        world = World()
        world.spawn_batch(2, Pos(xyz=np.zeros((2, 3), dtype=np.float32)))
        ruta = tmp_path / "vieja.mw"
        save(world, ruta)  # sin módulos declarados: la partida no trae scratch
        world.clear()

        s = ModuleScratch("juego.prueba")
        vivo = s.array("mapa", np.array([1.0, 2.0, 3.0, 4.0], dtype=np.float32))
        vivo[:] = 99.0  # estado de la partida ANTERIOR, que no debe sobrevivir
        with pytest.raises(ScratchMismatch, match="no trae el scratch"):
            load(world, ruta)

    def test_el_mensaje_dice_que_es_una_migracion_y_no_una_carga(self, limpio, tmp_path) -> None:
        """Un error que no dice qué hacer se acaba silenciando con un `try`."""
        world = World()
        world.spawn_batch(1, Pos(xyz=np.zeros((1, 3), dtype=np.float32)))
        ruta = tmp_path / "v.mw"
        save(world, ruta)
        world.clear()
        ModuleScratch("juego.prueba").array("mapa", np.zeros(2, dtype=np.float32))
        with pytest.raises(ScratchMismatch) as exc:
            load(world, ruta)
        assert "migración" in str(exc.value)

    def test_los_dos_sentidos_fallan_igual(self, limpio) -> None:
        """Simetría. El sentido que faltaba tenía cobertura CERO: quitarle la
        guarda al parche no cambia ni uno de los tests que ya había."""
        ModuleScratch("juego.a").array("x", np.zeros(2, dtype=np.float32))
        with pytest.raises(ScratchMismatch):
            restore_all({"juego.b": {"x": np.zeros(2, dtype=np.float32)}})
        with pytest.raises(ScratchMismatch, match="no trae el scratch"):
            restore_all({})

    def test_lo_que_si_casa_sigue_cargando(self, limpio, tmp_path) -> None:
        """La guarda no puede haber roto el camino bueno."""
        s = ModuleScratch("juego.prueba")
        arr = s.array("mapa", np.array([7.0, 8.0], dtype=np.float32))
        world = World()
        world.spawn_batch(1, Pos(xyz=np.zeros((1, 3), dtype=np.float32)))
        ruta = tmp_path / "n.mw"
        save(world, ruta)
        arr[:] = 0.0
        world.clear()
        info = load(world, ruta)
        assert info.scratch_modules == ("juego.prueba",)
        assert np.array_equal(arr, [7.0, 8.0])
