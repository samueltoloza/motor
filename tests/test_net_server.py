"""Banco del subsistema 45 de la Fase 13 — el servidor y su bucle de tick.

El servidor no tiene criterio propio: es quien hace **medibles** los de los
demás. Por eso lo que se comprueba aquí es la disciplina —el tick fijo, el techo
de recuperación, el plazo de desconexión, el orden de las fases— y que el
informe separe las partidas que C4 va a juzgar.
"""

import numpy as np
import pytest

from conftest import entrar_en_sesion
from engine.ecs import World, component, f32
from engine.net import DEFAULT_TICK_RATE, Header, LocalLink, Server
from engine.net.protocol import Connection
from engine.serial import ScratchArena
from engine.serial.scratch import ModuleScratch, clear_registry


@component
class Pos:
    x: f32


class _Mundo:
    """Un mundo de mentira con un contador, para medir el bucle sin motor."""

    def __init__(self) -> None:
        self.world = World()
        self.pasos = 0
        self.dts: list[float] = []
        self.entidades: list[int] = []

    def step(self, dt: float) -> None:
        self.pasos += 1
        self.dts.append(dt)

    def vivas(self):
        return self.entidades


def _servidor(**kw):
    m = _Mundo()
    link = LocalLink(**kw.pop("link", {}))
    srv = Server(m.world, step=m.step, link=link, entities=m.vivas, **kw)
    return m, link, srv


class TestBucle:
    def test_el_dt_es_fijo_y_lo_marca_el_tick_rate(self) -> None:
        """Si el servidor tickeara una vez por vuelta del bucle, la simulación
        correría más rápido en una máquina buena y el juego sería otro."""
        m, _link, srv = _servidor()
        for _ in range(10):
            srv.step_once()
        assert m.pasos == 10
        assert set(m.dts) == {1.0 / DEFAULT_TICK_RATE}

    def test_diez_segundos_dan_doscientos_ticks(self) -> None:
        """**Y da igual cómo se reparta el reloj.** El bucle real llega en
        trozos irregulares; el número de ticks no puede depender de eso."""
        m, _link, srv = _servidor(max_catchup=1000)
        rng = np.random.default_rng(4)
        restante = 10.0
        while restante > 1e-9:
            trozo = min(float(rng.uniform(0.001, 0.2)), restante)
            srv.advance(trozo)
            restante -= trozo
        assert m.pasos == 200, f"{m.pasos} ticks en 10 s a 20 Hz"
        assert srv.skipped_ticks == 0

    def test_un_paron_no_dispara_la_espiral_de_la_muerte(self, capsys) -> None:
        """Sin techo, un parón de 5 s manda a simular 100 ticks de golpe, que
        tardan más de 5 s, que generan más retraso. No se sale nunca."""
        m, _link, srv = _servidor(max_catchup=5)
        corridos = srv.advance(5.0)
        with capsys.disabled():
            print(
                f"\n45/tick - paron de 5,0 s a 20 Hz (100 ticks debidos)\n"
                f"  corridos {corridos} (techo {srv.max_catchup}) · "
                f"saltados {srv.skipped_ticks}"
            )
        assert corridos == 5 and m.pasos == 5
        assert srv.skipped_ticks == 95, "lo que se pierde se cuenta, no se acumula"
        # Y el acumulador queda limpio: si guardara el resto, el tick siguiente
        # volvería a intentar recuperarlo y la espiral seguiría.
        srv.advance(0.05)
        assert m.pasos == 6

    def test_el_reloj_no_va_hacia_atras(self) -> None:
        _m, _link, srv = _servidor()
        with pytest.raises(ValueError, match="hacia atrás"):
            srv.advance(-0.1)

    def test_un_tick_rate_nulo_se_rechaza(self) -> None:
        m = _Mundo()
        with pytest.raises(ValueError, match="sin tick"):
            Server(m.world, step=m.step, link=LocalLink(), tick_rate=0.0)


class TestSesiones:
    def _cliente(self, link, nombre, srv):
        """Un cliente de mentira: manda su primer paquete y guarda lo que le
        llega."""
        recibidos: list[bytes] = []
        conn = Connection()

        def entra(_src, d):
            # **Repite el `connection_id` que le emitió el servidor** (58). Sin
            # esto cada datagrama suyo llega sin sesión y abre una nueva.
            recibidos.append(d)
            cabecera, _ = Header.unpack(d)
            if cabecera.connection_id and not conn.connection_id:
                conn.connection_id = cabecera.connection_id

        link.bind(nombre, entra)
        entrar_en_sesion(link, srv, conn, nombre, tick=srv.tick)
        return conn, recibidos

    def test_un_cliente_desconocido_abre_sesion(self) -> None:
        _m, link, srv = _servidor()
        conn = Connection()
        link.bind("a", lambda _s, _d: None)
        # **A mano y sin el ayudante**, porque lo que se mide es el alta y el
        # ayudante la consumiría en sus propios `pump`.
        for d in conn.send(b"hola"):
            link.send("a", srv.address, d, tick=0)
        srv.step_once()
        assert len(srv.sessions) == 1
        assert srv.session("a") is not None
        assert srv.last_report.joined == 1
        # Y todavía no se le manda nada: no ha probado que la dirección es suya.
        assert srv.last_report.unconfirmed == 1

    def test_un_cliente_nuevo_pide_foto_completa(self) -> None:
        """Un cliente que entra a mitad de partida **no puede** recibir un
        delta: no tiene contra qué aplicarlo."""
        _m, link, srv = _servidor()
        self._cliente(link, "a", srv)
        srv.step_once()
        assert srv.session("a").needs_baseline

    def test_el_que_calla_se_da_por_ido(self, capsys) -> None:
        """Sin plazo, cada cliente que cierra el juego de golpe deja su sesión
        viva para siempre y el servidor gasta un paquete por tick en hablarle a
        nadie."""
        _m, link, srv = _servidor(timeout_ticks=10)
        self._cliente(link, "a", srv)
        srv.step_once()
        assert len(srv.sessions) == 1
        for _ in range(11):
            srv.step_once()
        with capsys.disabled():
            print(
                f"\n45/sesiones - plazo de {srv.timeout_ticks} ticks\n"
                f"  sesiones tras callar: {len(srv.sessions)}"
            )
        assert len(srv.sessions) == 0

    def test_el_que_habla_se_queda(self) -> None:
        _m, link, srv = _servidor(timeout_ticks=10)
        conn, _ = self._cliente(link, "a", srv)
        for _ in range(30):
            for d in conn.send(b"sigo"):
                link.send("a", srv.address, d, tick=srv.tick)
            srv.step_once()
        assert len(srv.sessions) == 1

    def test_un_datagrama_corrupto_no_tira_el_tick(self) -> None:
        """Lanzar aquí convertiría a cualquiera con un puerto abierto en alguien
        que puede parar el servidor mandando basura."""
        m, link, srv = _servidor()
        # Primero una sesión de verdad, y luego la basura: desde el 58 un
        # datagrama que no se puede ni descabezar **no abre sesión**, así que sin
        # el cliente bueno delante este test comprobaría 0 == 1.
        self._cliente(link, "bueno", srv)
        link.bind("malo", lambda _s, _d: None)
        link.send("malo", srv.address, b"esto no es un paquete", tick=0)
        srv.step_once()
        assert m.pasos == 1, "el tick se completó"
        assert len(srv.sessions) == 1, "la sesión sigue viva pese al datagrama malo"


class TestOrdenDeLasFases:
    def test_la_entrada_se_procesa_antes_de_simular(self) -> None:
        """Una orden que llega en el tick T tiene que influir en el tick T.
        Procesarla después la retrasa uno entero: 50 ms a 20 Hz."""
        visto = []
        m = _Mundo()
        link = LocalLink()
        srv = Server(m.world, step=lambda dt: visto.append(len(srv.sessions)), link=link)
        conn = Connection()
        link.bind("a", lambda _s, _d: None)
        entrar_en_sesion(link, srv, conn, "a", tick=0)
        srv.step_once()
        assert visto == [1], "el mundo simuló sin ver al cliente que ya había llegado"

    def test_la_identidad_se_sincroniza_cada_tick(self) -> None:
        m, _link, srv = _servidor()
        m.entidades = list(m.world.spawn_batch(5, Pos(x=np.zeros(5, np.float32))))
        srv.step_once()
        assert len(srv.netids) == 5
        m.entidades = m.entidades[:3]
        srv.step_once()
        assert len(srv.netids) == 3, "los que se fueron siguen enlazados"

    def test_el_scratch_del_mundo_esta_puesto_al_simular(self) -> None:
        """La arena se usa **siempre**, aunque haya un solo mundo: no cuesta
        nada y deja el camino abierto al segundo."""
        from engine.serial.scratch import _REGISTRY

        previo = dict(_REGISTRY)
        clear_registry()
        try:
            estado = np.zeros(4, dtype=np.float32)
            ModuleScratch("tests.servidor").array("marca", estado)
            arena = ScratchArena()
            m = _Mundo()
            otro = World()
            arena.register(otro)
            srv = Server(m.world, step=lambda _dt: None, link=LocalLink(), arena=arena)
            # Otro mundo ensucia el scratch de módulo...
            with arena.bound(otro):
                estado[:] = 9.0
            visto = []
            srv._step = lambda _dt: visto.append(float(estado.max()))
            srv.step_once()
            assert visto == [0.0], "el servidor simuló con el scratch del otro mundo"
        finally:
            clear_registry()
            _REGISTRY.update(previo)


class TestInforme:
    """El informe separa las partidas que C4 juzga. El panel derribó al diseño
    v1 por dejar el envío fuera de la contabilidad."""

    def test_las_partidas_estan_separadas(self, capsys) -> None:
        m = _Mundo()
        link = LocalLink()
        srv = Server(
            m.world,
            step=m.step,
            link=link,
            entities=m.vivas,
            state_for=lambda _s, _t: b"x" * 512,
        )
        m.entidades = list(m.world.spawn_batch(200, Pos(x=np.zeros(200, np.float32))))
        recibidos = []
        conn = Connection()
        link.bind("a", lambda _s, d: recibidos.append(d))
        entrar_en_sesion(link, srv, conn, "a", tick=0)
        srv.step_once()
        for _ in range(20):
            srv.step_once()
        r = srv.last_report
        with capsys.disabled():
            print(
                f"\n45/informe - partidas de un tick con 1 cliente y 200 entidades\n"
                f"  sim {r.sim_ms:.4f} · identidad {r.identity_ms:.4f} · "
                f"producir {r.produce_ms:.4f} · enviar {r.send_ms:.4f} ms\n"
                f"  red total {r.net_ms:.4f} ms · red/sim {r.net_over_sim:.2f}x\n"
                f"  bytes {r.bytes_sent} en {r.packets_sent} paquetes · "
                f"clientes {r.clients}"
            )
        assert r.clients == 1
        assert r.packets_sent == 1 and r.bytes_sent > 512
        # **El envío está contado.** Es la comprobación que el diseño v1 no
        # habría pasado: su ciclo de red no tenía esta partida.
        assert r.send_ms > 0.0
        assert r.net_ms == pytest.approx(r.identity_ms + r.produce_ms + r.send_ms)

    def test_sin_carga_no_se_manda_nada(self) -> None:
        """El `state_for` por defecto devuelve vacío, y un servidor que mandara
        paquetes vacíos gastaría 14 B de cabecera por cliente y tick en decir
        nada — a 1.000 clientes, 280 KB/s."""
        _m, link, srv = _servidor()
        conn = Connection()
        link.bind("a", lambda _s, _d: None)
        entrar_en_sesion(link, srv, conn, "a", tick=0)
        srv.step_once()
        srv.step_once()
        assert srv.last_report.packets_sent == 0
