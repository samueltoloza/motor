"""Criterio C5 de la Fase 10 — guardado y carga.

El criterio falla si (a) el mundo cargado no es bit-idéntico al guardado por
checksum; (b) el ciclo guardar→cargar→guardar no converge en el primer paso;
(c) el formato no sobrevive a un cambio de orden de arquetipos; o (d) el
comportamiento tras cargar diverge del que tenía antes de guardar en ≥100
frames.

**El checksum se calcula desde el MUNDO, no desde lo volcado.** Calcularlo sobre
el volcado hace que omitir un componente sea invisible —no está en el volcado,
luego no está en el checksum, luego los dos coinciden—: es el error de la Fase
6b, escrito aquí para no repetirlo.

Los tres sabotajes que exige la enmienda E5 del panel se modelan como **el mundo
que un formato incompleto habría producido**: omitir un componente, omitir las
versiones de change-detection y omitir la free-list. En los tres, el checksum
tiene que cambiar; si no cambiara, el criterio (a) estaría aprobando pérdidas.

Todo esto corre **sin GPU**: el guardado es L2 y no debe necesitar adaptador, y
`tests/test_layering.py` lo verifica.

El banco, con sus números: 61 entidades vivas en **4 arquetipos**, free-list de
**203** índices sobre 264 generaciones, y una tabla con `count=10` y
`capacity=256` — la forma pequeña del 51,9 % de basura de swap-remove que el
panel midió sobre el mundo real. El fichero pesa **6.443 B** y se escribe en
**1,065 ms**.

Esa tabla desproporcionada no es decorativa: **sin ella, la mutación «el
snapshot no recorta a `count`» pasaba sin fallar el subcriterio (a)**, porque
todas las capacidades coincidían entre el mundo de origen y el cargado. Es la
tercera vez en esta fase que el banco elegido esconde una mutación.
"""

import numpy as np
import pytest

from engine.ecs import World, component, f32, i32, system, tag, u32
from engine.serial import SaveError, checksum, load, save

FRAMES = 120  # ≥ 100, como pide el cuarto subcriterio


@component
class Pos:
    xyz: tuple[f32, 3]


@component
class Vel:
    xyz: tuple[f32, 3]


@component
class Vida:
    hp: u32


@component
class Marca:
    valor: i32


@tag
class Enemigo: ...


@tag
class Amigo: ...


def _poblar(world: World, *, invertido: bool = False) -> None:
    """Tres arquetipos. Con `invertido`, se crean en el orden contrario.

    El orden de creación es lo que cambia el orden interno del diccionario de
    tablas, que es exactamente lo que el subcriterio (c) dice que no puede
    importar.
    """
    pasos = [
        lambda: world.spawn_batch(
            40,
            Pos(xyz=np.tile([1.0, 2.0, 3.0], (40, 1)).astype(np.float32)),
            Vel(xyz=np.tile([0.5, 0.0, -0.25], (40, 1)).astype(np.float32)),
            Vida(hp=7),
        ),
        lambda: [
            world.spawn(Pos(xyz=(float(i), 1.0, 0.0)), Marca(valor=-i), Enemigo())
            for i in range(15)
        ],
        lambda: [world.spawn(Vida(hp=i), Amigo()) for i in range(9)],
    ]
    for paso in reversed(pasos) if invertido else pasos:
        paso()


def _con_bajas(world: World) -> None:
    """Mata entidades: llena la free-list, sube generaciones **y deja hueco**.

    Dos cosas a la vez, y las dos hacen falta:

    - Sin bajas, la free-list está vacía y las generaciones son todas 0, así que
      los sabotajes que las tocan no tendrían nada que romper.
    - Sin una **matanza grande**, la capacidad de las tablas del mundo de origen
      coincide con la del mundo cargado, y entonces recortar o no recortar a
      `count` da lo mismo: la mutación «el snapshot no recorta» pasaba sin
      fallar el subcriterio (a). Aquí se matan 190 de 200 para que el origen
      quede con capacidad 256 y el cargado con 64 — que es la forma pequeña del
      51,9 % de basura de swap-remove que el panel midió sobre el mundo real.
    """
    hinchada = [int(world.spawn(Marca(valor=i), Amigo())) for i in range(200)]
    for entidad in hinchada[10:]:
        world.despawn(entidad)
    vivas = []
    for vistas in world.query(Vida, entities=True):
        vivas.extend(int(e) for e in vistas[0])
    for entidad in vivas[::4]:
        world.despawn(entidad)


def _mundo(*, invertido: bool = False) -> World:
    world = World()
    _poblar(world, invertido=invertido)
    _con_bajas(world)
    return world


def _simular(world: World, frames: int) -> None:
    """Simulación determinista y vectorizada: posición += velocidad.

    Es deliberadamente aburrida. Lo que el subcriterio (d) mide no es la física:
    es que el mundo cargado **evolucione igual**, y para eso la regla tiene que
    ser reproducible bit a bit.
    """
    for _ in range(frames):
        for vistas in world.query(Pos, Vel, write=(Pos,)):
            pos, vel = vistas
            pos.xyz += vel.xyz * np.float32(0.01)


class TestSubcriterios:
    def test_a_el_mundo_cargado_es_bit_identico(self, tmp_path) -> None:
        origen = _mundo()
        esperado = checksum(origen)
        ruta = tmp_path / "partida.mw"
        save(origen, ruta)
        destino = World()
        load(destino, ruta)
        assert checksum(destino) == esperado

    def test_b_el_ciclo_converge_en_el_primer_paso(self, tmp_path) -> None:
        """guardar → cargar → guardar tiene que dar el MISMO fichero.

        Que converja «en el segundo paso» sería un formato que normaliza al
        cargar: cada partida guardada desde una cargada sería otro fichero, y la
        cadena de guardados nunca se estabilizaría.
        """
        origen = _mundo()
        a = tmp_path / "a.mw"
        b = tmp_path / "b.mw"
        save(origen, a)
        medio = World()
        load(medio, a)
        save(medio, b)
        assert a.read_bytes() == b.read_bytes()

    def test_c_sobrevive_a_un_cambio_de_orden_de_arquetipos(self, tmp_path) -> None:
        """Mismo contenido, arquetipos en otro orden interno.

        El orden se cambia **reordenando el diccionario de tablas**, no
        poblando al revés: poblar al revés reparte otras identidades de entidad,
        así que los dos mundos serían de verdad distintos y el checksum tendría
        razón al separarlos. Lo que el subcriterio pide es que el orden de las
        *tablas* no importe, y eso es lo que se prueba.
        """
        directo = _mundo()
        reordenado = _mundo()
        assert checksum(directo) == checksum(reordenado), "el banco no es determinista"

        claves = list(reordenado._tables)
        assert len(claves) >= 3, "hacen falta varios arquetipos para que el orden signifique algo"
        reordenado._tables = {k: reordenado._tables[k] for k in reversed(claves)}
        assert list(reordenado._tables) != list(directo._tables), (
            "el reordenado no cambió nada: el test no probaría nada"
        )
        assert checksum(directo) == checksum(reordenado), (
            "el orden de los arquetipos cambia la huella"
        )

        ruta = tmp_path / "reordenado.mw"
        save(reordenado, ruta)
        cargado = World()
        load(cargado, ruta)
        assert checksum(cargado) == checksum(directo)

    def test_d_el_comportamiento_no_diverge_en_120_frames(self, tmp_path) -> None:
        """El subcriterio conductual: **un mundo bit-idéntico puede comportarse
        distinto**, y esto es lo único que lo comprueba.

        El panel lo reprodujo con el slice: dos cargas con estado ECS idéntico y
        scratch de módulo distinto dieron el mismo checksum y divergieron a los
        60 frames, 88 agentes de 400. Aquí la regla de simulación no tiene
        scratch, así que **debe** converger; el día que lo tenga, este test es el
        que lo dirá.
        """
        origen = _mundo()
        ruta = tmp_path / "p.mw"
        save(origen, ruta)
        cargado = World()
        load(cargado, ruta)

        _simular(origen, FRAMES)
        _simular(cargado, FRAMES)
        assert checksum(cargado) == checksum(origen), (
            f"tras {FRAMES} frames los dos mundos ya no coinciden"
        )

    def test_control_el_instrumento_distingue_dos_mundos_distintos(self) -> None:
        """El control de todo lo anterior: si el checksum no separase mundos
        distintos, los cuatro subcriterios pasarían con cualquier cosa."""
        a = _mundo()
        b = _mundo()
        assert checksum(a) == checksum(b)
        _simular(b, 1)
        assert checksum(a) != checksum(b), "un frame de simulación no cambió la huella"


class TestSabotajes:
    """Los tres del panel, modelados como el mundo que produciría cada omisión."""

    def test_sabotaje_omitir_un_componente(self, tmp_path) -> None:
        """Un formato que se dejase una columna fuera.

        El mundo cargado tendría esa columna a ceros. Con el checksum calculado
        **desde el volcado** esto sería invisible; desde el mundo, no.
        """
        origen = _mundo()
        ruta = tmp_path / "p.mw"
        save(origen, ruta)
        mutilado = World()
        load(mutilado, ruta)
        for tabla in mutilado._tables.values():
            for campos in tabla.columns.values():
                for col in campos.values():
                    col[: tabla.count] = 0
                break
            break
        assert checksum(mutilado) != checksum(origen)

    def test_sabotaje_omitir_las_versiones(self, tmp_path) -> None:
        """Un formato sin las versiones de change-detection.

        El mundo se ve igual y `query(changed=)` se comporta distinto: es el
        caso que la enmienda E5 describe como «incluirlas suspende, excluirlas
        cambia el comportamiento». Se incluyen, y el checksum lo nota.
        """
        origen = _mundo()
        ruta = tmp_path / "p.mw"
        save(origen, ruta)
        sin_versiones = World()
        load(sin_versiones, ruta)
        for tabla in sin_versiones._tables.values():
            for cid in tabla.versions:
                tabla.versions[cid] = 0
        assert checksum(sin_versiones) != checksum(origen)

    def test_sabotaje_omitir_la_free_list(self, tmp_path) -> None:
        """Un formato que no guardase la free-list.

        La consecuencia no es cosmética: el siguiente `spawn` recicla otro
        índice, y dos partidas que venían de la misma guardada empiezan a
        repartir identidades distintas.
        """
        origen = _mundo()
        ruta = tmp_path / "p.mw"
        save(origen, ruta)
        sin_libres = World()
        load(sin_libres, ruta)
        assert sin_libres._allocator.free_list, "el banco no tiene free-list que perder"
        antes = checksum(sin_libres)
        sin_libres._allocator.restore(sin_libres._allocator.generations, [], 0)
        assert checksum(sin_libres) != antes

        # Y la consecuencia observable, que es la que importa: la entidad
        # siguiente ya no es la misma.
        con = World()
        load(con, ruta)
        sin = World()
        load(sin, ruta)
        sin._allocator.restore(sin._allocator.generations, [], 0)
        assert con.spawn(Vida(hp=1)) != sin.spawn(Vida(hp=1))

    def test_sabotaje_reordenar_la_free_list(self, tmp_path) -> None:
        """Guardarla como conjunto en vez de como pila. Mismo contenido, otro
        orden: el índice que se recicla primero cambia."""
        origen = _mundo()
        ruta = tmp_path / "p.mw"
        save(origen, ruta)
        mundo = World()
        load(mundo, ruta)
        libres = list(mundo._allocator.free_list)
        if len(libres) < 2:
            pytest.skip("hacen falta al menos dos índices libres")
        antes = checksum(mundo)
        mundo._allocator.restore(
            mundo._allocator.generations, list(reversed(libres)), mundo._allocator.retired
        )
        assert checksum(mundo) != antes


class TestFormato:
    def test_cargar_sobre_un_mundo_poblado_se_niega(self, tmp_path) -> None:
        origen = _mundo()
        ruta = tmp_path / "p.mw"
        save(origen, ruta)
        ocupado = _mundo()
        with pytest.raises(SaveError, match="mundo vacío"):
            load(ocupado, ruta)

    def test_un_fichero_ajeno_se_rechaza(self, tmp_path) -> None:
        ruta = tmp_path / "otro.bin"
        ruta.write_bytes(b"NOSOYUNMUNDO" + b"\x00" * 64)
        with pytest.raises(SaveError, match="no es un mundo"):
            load(World(), ruta)

    def test_un_componente_desconocido_se_dice_por_su_nombre(self, tmp_path) -> None:
        """El fallo tiene que nombrar el componente que falta. Un KeyError con
        un entero no le dice a nadie qué módulo se olvidó de importar."""
        from engine.serial import formato

        origen = _mundo()
        ruta = tmp_path / "p.mw"
        save(origen, ruta)
        registro = dict(formato_registro := _registro())
        try:
            for nombre in list(registro):
                if nombre.endswith(".Marca"):
                    formato_registro.pop(nombre)
            with pytest.raises(SaveError, match="Marca"):
                load(World(), ruta)
        finally:
            formato_registro.clear()
            formato_registro.update(registro)
        assert formato is not None


def _registro() -> dict:
    from engine.ecs.components import _registry_by_name

    return _registry_by_name


#: Frames antes de guardar y después. **Ninguno es múltiplo de los 3 turnos de
#: `_por_turnos`, y los dos lo eran en el primer intento.**
#:
#: Con 60 antes, el frame de guardado cae en el turno 0, que es justo donde
#: arranca un mundo cargado sin restaurar el reloj: los dos brazos van en fase y
#: el control no diverge. Con 120 después, cada entidad se mueve exactamente 40
#: veces empiece donde empiece, y tampoco. Dos veces seguidas el banco aprobaba
#: sin el arreglo — noveno y décimo caso de «banco que esconde su propia
#: mutación» de esta fase, los dos cazados al ejecutarlo.
_ANTES = 61
_DESPUES = 121


class TestContadorDeFrame:
    """El contador de frames viaja en la partida (deuda pagada de C5(d)).

    El subcriterio conductual de la Fase 10 dejó dos culpables medidos: el
    contador de frames del `Engine` —que explicaba el 29 % de la divergencia— y
    el scratch de módulo del gameplay. Esto cierra el primero. El segundo no lo
    puede cerrar el motor y sigue declarado como deuda.

    El banco necesita una regla que **dependa de `ctx.frame`**: con la regla
    aburrida de `_simular` este arreglo sería infalsable, porque una simulación
    que no mira el frame se comporta igual empiece donde empiece. Ese es el caso
    cómodo que hay que no elegir.
    """

    def _motor(self):
        from engine.core import EngineConfig, RunMode
        from engine.runtime import Engine

        engine = Engine(EngineConfig(app_name="c5d", mode=RunMode.PERF), headless=True)
        engine.add_system(_por_turnos)
        return engine

    def _huella(self, world: World) -> dict:
        """Posición **por entidad**, no por orden de iteración.

        Comparar listas en orden de query compararía además el orden de las
        tablas, que el mundo cargado reordena a canónico (subcriterio (c)): el
        primer intento de este banco daba divergencia en los dos brazos por eso,
        y habría marcado como fallo del contador algo que era del recorrido.
        """
        huella = {}
        for ids, pos in world.query(Pos, entities=True):
            for entidad, xyz in zip(np.asarray(ids), np.asarray(pos.xyz), strict=True):
                huella[int(entidad)] = np.array(xyz, copy=True)
        return huella

    @staticmethod
    def _iguales(a: dict, b: dict) -> bool:
        return a.keys() == b.keys() and all(np.array_equal(a[k], b[k]) for k in a)

    def test_el_indice_de_frame_viaja_en_el_fichero(self, tmp_path) -> None:
        ruta = tmp_path / "partida.mw"
        save(_mundo(), ruta, frame_index=1234)
        destino = World()
        info = load(destino, ruta)
        assert info.frame_index == 1234

    def test_sin_frame_index_el_fichero_dice_cero_y_no_none(self, tmp_path) -> None:
        """Cero es un frame; `None` sería «no sé», y el llamante tendría que
        decidir qué hacer con eso en el sitio donde menos contexto tiene."""
        ruta = tmp_path / "partida.mw"
        save(_mundo(), ruta)
        assert load(World(), ruta).frame_index == 0

    def _W01(self, tmp_path):
        """Un fichero de la versión vieja: el bloque nuevo es un sufijo."""
        from engine.serial.formato import MAGIC

        ruta = tmp_path / "vieja.mw"
        save(_mundo(), ruta, frame_index=99)
        crudo = ruta.read_bytes()
        assert crudo[: len(MAGIC)] == MAGIC
        ruta.write_bytes(b"MOTORW01" + crudo[len(MAGIC) : -8])
        return ruta

    def test_un_fichero_W01_se_sigue_montando(self, tmp_path) -> None:
        """Sin scratch declarado, la versión vieja se lee y se monta con frame 0,
        que es lo que esos ficheros significaban.

        El registro se vacía **explícitamente** porque es global: hasta SCR-1 este
        test dependía de que ningún test anterior hubiera importado un juego, y esa
        dependencia era justo el agujero (ver el test de abajo).
        """
        from engine.serial.scratch import _REGISTRY, clear_registry

        previo = dict(_REGISTRY)
        clear_registry()
        try:
            destino = World()
            info = load(destino, self._W01(tmp_path))
        finally:
            clear_registry()
            _REGISTRY.update(previo)
        assert info.frame_index == 0
        assert checksum(destino) == checksum(_mundo())

    def test_un_W01_con_scratch_declarado_es_una_migracion_y_no_una_carga(self, tmp_path) -> None:
        """**SCR-1.** El contrapositivo, y el motivo de que el de arriba cambiara.

        Un W01 no trae bloque de scratch. Si el juego sí declara módulos, montarlo
        deja el estado vivo de esos módulos encima de la partida nueva: el mundo
        cuadra —el checksum de arriba pasa— y el juego se comporta distinto. Eso es
        la divergencia de la Fase 10 a granularidad de módulo, y `load` la callaba.
        """
        from engine.serial.scratch import _REGISTRY, ModuleScratch, ScratchMismatch, clear_registry

        previo = dict(_REGISTRY)
        clear_registry()
        try:
            ruta = self._W01(tmp_path)
            ModuleScratch("juego.prueba").array("mapa", np.zeros(2, dtype=np.float32))
            with pytest.raises(ScratchMismatch, match="migración"):
                load(World(), ruta)
        finally:
            clear_registry()
            _REGISTRY.update(previo)

    def test_un_W02_truncado_no_se_monta_en_silencio(self, tmp_path) -> None:
        ruta = tmp_path / "rota.mw"
        save(_mundo(), ruta, frame_index=7)
        ruta.write_bytes(ruta.read_bytes()[:-4])
        with pytest.raises(SaveError, match="truncado"):
            load(World(), ruta)

    def test_un_frame_negativo_se_rechaza_al_guardar(self, tmp_path) -> None:
        with pytest.raises(ValueError):
            save(_mundo(), tmp_path / "x.mw", frame_index=-1)

    def test_el_motor_restaura_el_contador_y_el_comportamiento_converge(self, tmp_path) -> None:
        """El criterio: cargar y seguir 120 frames da lo mismo que no guardar.

        Y el brazo de control, que es lo que hace que este test valga algo: con
        `load()` a pelo —sin restaurar el reloj— el mismo mundo, con el mismo
        checksum, **tiene que divergir**. Si no divergiera, la regla no dependería
        del frame y el test estaría aprobándose a sí mismo.
        """
        ruta = tmp_path / "partida.mw"

        vivo = self._motor()
        vivo.start(scene=_poblar)
        for _ in range(_ANTES):
            vivo.step(1 / 60, tick=True)
        vivo.save_game(ruta)
        huella_guardado = checksum(vivo.world)
        for _ in range(_DESPUES):
            vivo.step(1 / 60, tick=True)
        referencia = self._huella(vivo.world)
        vivo.close()

        bueno = self._motor()
        bueno.start(scene=lambda w: None)
        info = bueno.load_game(ruta)
        assert info.frame_index == _ANTES
        assert bueno.app.clock.frame_index == _ANTES
        assert checksum(bueno.world) == huella_guardado, "el estado ECS cargado ya difiere"
        for _ in range(_DESPUES):
            bueno.step(1 / 60, tick=True)
        restaurado = self._huella(bueno.world)
        bueno.close()

        malo = self._motor()
        malo.start(scene=lambda w: None)
        load(malo.world, ruta)  # el camino de L2, sin tocar el reloj
        assert checksum(malo.world) == huella_guardado
        for _ in range(_DESPUES):
            malo.step(1 / 60, tick=True)
        sin_restaurar = self._huella(malo.world)
        malo.close()

        assert self._iguales(referencia, restaurado)
        assert not self._iguales(referencia, sin_restaurar), (
            "el brazo de control no diverge: la regla no depende de ctx.frame y el banco no vale"
        )


@system(
    queries=[dict(comps=(Pos, Vel), write=(Pos,))],
    reads=(Pos, Vel),
    writes=(Pos,),
)
def _por_turnos(ctx) -> None:
    """Mueve **un tercio** de las entidades por frame, el turno que toca.

    Es el patrón que la Fase 6 entrega y que el gameplay real usa: trocear
    trabajo por `ctx.frame` para repartir el coste. Aquí está reducido a lo
    mínimo que hace falta para que empezar en el frame 0 en vez de en el 60 sea
    observable.
    """
    turno = int(ctx.frame) % 3
    for pos, vel in ctx.queries[0]:
        n = len(pos.xyz)
        pos.xyz[turno:n:3] += vel.xyz[turno:n:3] * np.float32(0.01)


class TestSnapshot:
    """`world.snapshot()`, la deuda que la Fase 6 dejó nombrada."""

    def test_recorta_a_count_y_no_arrastra_la_basura_del_swap_remove(self) -> None:
        """Medido por el panel sobre el mundo real: el **51,9 %** de los bytes
        de las columnas está por encima de `count`. Incluirlo hace que el
        checksum no converja jamás, porque un mundo reconstruido compacta."""
        mundo = _mundo()
        foto = mundo.snapshot()
        for tabla_snapshot in foto.tables:
            n = len(tabla_snapshot.entities)
            for col in tabla_snapshot.columns.values():
                assert len(col) == n
        vivas = sum(t.count for t in mundo._tables.values())
        assert foto.entity_count == vivas

    def test_una_tabla_vaciada_no_cambia_la_huella(self) -> None:
        """Un arquetipo creado y vaciado **no es contenido**.

        Antes lo era: el mundo cargado tenía una tabla vacía menos que el
        original y el checksum decía que era otro mundo —`9f2158d0c0f678e0`
        contra `06ea98c03ed4775b`— con las entidades vivas e idénticas. El daño
        iba sobre el **oráculo** del subcriterio (a) de C5, que es peor que
        sobre el estado: el instrumento acusaba a un mundo correcto.

        El banco anterior no lo veía porque vaciaba un arquetipo de la **misma
        firma** que otro poblado, y ahí los dos mundos convergen igual: sexto
        caso de banco que esconde su propia mutación (hallazgo 12).
        """
        poblado = _mundo()
        referencia = checksum(poblado)

        con_hueco = _mundo()
        # La tabla vacía se crea por el MISMO camino que la crea `load()`
        # —`_table_for` sobre una firma nueva— y no con spawn+despawn: eso
        # movería generaciones y free-list, que sí son estado y sí cuentan. Lo
        # que se mide aquí es la tabla vacía sola.
        from engine.ecs.components import _registry_by_name

        firma = frozenset({_registry_by_name["test_serial.Marca"].id})
        con_hueco._table_for(firma)

        vivas_poblado = sum(t.count for t in poblado._tables.values())
        vivas_hueco = sum(t.count for t in con_hueco._tables.values())
        assert vivas_poblado == vivas_hueco, "los dos mundos no tienen el mismo contenido"
        assert len(con_hueco._tables) > len(poblado._tables), (
            "el banco no creó ninguna tabla de más: no probaría nada"
        )
        assert checksum(con_hueco) == referencia, (
            "una tabla vacía cambia la huella: el checksum acusa a un mundo correcto"
        )

    def test_es_una_copia_y_no_una_vista(self) -> None:
        """Una foto que cambia cuando el mundo sigue simulando no es una foto:
        comparar «antes y después» compararía el después consigo mismo."""
        mundo = _mundo()
        foto = mundo.snapshot()
        # La clave lleva la firma de la tabla: dos arquetipos distintos pueden
        # tener el mismo componente, y sin la firma el diccionario los pisa —la
        # primera versión de este test comparaba `Vida.hp` de una tabla contra
        # la de otra y fallaba por su propio error de indexación.
        copia = {(t.signature, k): v.copy() for t in foto.tables for k, v in t.columns.items()}
        _simular(mundo, 10)
        for tabla_snapshot in foto.tables:
            for clave, col in tabla_snapshot.columns.items():
                assert np.array_equal(col, copia[(tabla_snapshot.signature, clave)])

    def test_el_orden_de_tablas_es_canonico(self) -> None:
        directo = _mundo().snapshot()
        inverso = _mundo(invertido=True).snapshot()
        assert [t.signature for t in directo.tables] == [t.signature for t in inverso.tables]
