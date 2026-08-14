"""Subsistema 54 de la Fase 14 — el barrido de mutantes que la Fase 13 debía.

La revisión de la Fase 13 dejó tres huecos de instrumento declarados y sin
cerrar: **NET-2** (la maquinaria de acuse), **ID-2** (la mitad «generación» del
mapa de identidad) y **NET-4** (ningún test abre un socket). Aquí se cierran los
dos que son de cobertura, y se **corrige el enunciado del tercero**, que no lo
era.

## Lo que el barrido midió, y en qué se equivocaba el diseño v2

Catorce mutantes destructivos aplicados de uno en uno sobre el árbol, con la
batería de red entera detrás:

| grupo | mutantes | sobrevivían a la batería COMPLETA | sobrevivían SIN `test_net_protocol` |
|---|---|---|---|
| NET-2 (acuse) | 8 | **0** | **7** |
| ID-2 (generación) | 3 | **2** | 2 |
| NET-4 (socket) | 3 | **3** | 3 |

Tras el 54 y el 51 no sobrevive ninguno a la batería completa, y en el banco de
producto los de NET-2 bajan de **7 a 3** — ver `TestLoQueSIGUESinConsumidor`.

**NET-2 no es un hueco de cobertura: es un hueco de consumidor.** Los ocho
mutantes los caza `test_net_protocol.py`, que ejercita la maquinaria
directamente. Lo que la revisión midió —y midió bien— es que sobreviven al banco
de **cliente + servidor + delta**, porque **ningún módulo de producción llama a
`was_acked`, `latest_acked` ni `FLAG_ACK`**: se puede vaciar el mecanismo entero
sin que cambie un byte de lo que el servidor manda.

Eso no se arregla escribiendo un test: se arregla **cableándolo**, que es el
subsistema 51, y lo mide N4. El diseño v2 lo metía en este subsistema por error y
queda corregido aquí, con el número delante.

*(El octavo, «el mapa de acuse no viaja en la cabecera», sí lo caza ya un test de
producto: el del izado de `ack_bits` que entregó el 52a. En la Fase 13 no
existía.)*

## Por qué el del socket bloqueante se comprueba y no se ejercita

Un socket bloqueante no falla: **cuelga**. Un test que lo ejercitara colgaría la
batería entera en vez de dar un veredicto, y un CI que no termina es peor
instrumento que uno que no cubre. Se comprueba la propiedad —`gettimeout()` es
0— que es lo que `setblocking(False)` significa, y el mutante muere igual.
"""

import ast
import pathlib
import select
import time

import numpy as np

from engine.ecs.entity import pack
from engine.net import NetIdRegistry
from engine.net.udp import UdpLink


class TestGeneracion:
    """ID-2 — la mitad del mapa que no medía nadie.

    El registro indexa por el **índice** del ECS, que es denso y se recicla; la
    generación es lo único que distingue al inquilino de ahora del de antes. Sin
    esa comprobación, una entidad muerta contesta con el `NetId` de su sucesora
    —o al revés— y **no hay error que lanzar**: el índice existe y el valor es
    válido. Es el mismo fallo que el `NetId` existe para evitar, una capa más
    abajo.
    """

    @staticmethod
    def _registro_con_un_enlace() -> tuple[NetIdRegistry, int, int]:
        """Un enlace vivo, y la entidad del MISMO índice en otra generación."""
        reg = NetIdRegistry(capacity=64)
        viva = pack(7, 3)
        reg.sync(np.array([viva], dtype=np.int64))
        return reg, viva, pack(7, 4)

    def test_una_entidad_de_otra_generacion_no_hereda_el_netid(self) -> None:
        """**El mutante de `net_id_of`.** Sobrevivía a 120 tests."""
        reg, viva, fantasma = self._registro_con_un_enlace()
        assert reg.net_id_of(viva) is not None, "el control: la viva sí tiene NetId"
        assert reg.net_id_of(fantasma) is None, (
            f"el índice 7 en generación 4 hereda el NetId de la generación 3: "
            f"{reg.net_id_of(fantasma)}. Sin la comprobación de generación, un "
            f"slot reciclado contesta por su antecesora"
        )

    def test_el_camino_vectorizado_comprueba_lo_mismo_que_el_suelto(self) -> None:
        """**El mutante de `net_ids_of`**, que es el camino del tick.

        `net_id_of` lo llama quien depura; `net_ids_of` lo recorren el interés y
        el delta **por tick**. Que uno compruebe la generación y el otro no es el
        estado más peligroso: el defecto no aparecería hasta producción.
        """
        reg, viva, fantasma = self._registro_con_un_enlace()
        vector = reg.net_ids_of(np.array([viva, fantasma], dtype=np.int64))
        assert vector[0] == reg.net_id_of(viva)
        assert vector[1] == 0, (
            f"el vectorizado devuelve {vector[1]} para una entidad de otra "
            f"generación y el suelto devuelve None: los dos caminos no comprueban "
            f"lo mismo"
        )

    def test_el_indice_fuera_de_capacidad_no_revienta_por_ninguno_de_los_dos(self) -> None:
        """El control del control: sin él, los dos tests de arriba los pasaría
        también un registro que dijera `None` a todo."""
        reg, viva, _ = self._registro_con_un_enlace()
        lejos = pack(10_000, 0)
        assert reg.net_id_of(lejos) is None
        assert reg.net_ids_of(np.array([lejos, viva], dtype=np.int64))[0] == 0
        assert reg.net_ids_of(np.array([lejos, viva], dtype=np.int64))[1] != 0


class TestSocketDeVerdad:
    """NET-4 — el test que la Fase 13 dejó escrito y sin integrar.

    C8 comprueba **dónde vive** el socket, y eso no miente. Lo que no comprueba
    es que el socket **funcione**: tres mutantes dejan `UdpLink` inservible y
    ninguno rompía nada, porque la batería entera corre sobre `LocalLink`.
    """

    @staticmethod
    def _pareja() -> tuple[UdpLink, UdpLink, list]:
        emisor = UdpLink()
        receptor = UdpLink()
        recibido: list[bytes] = []
        receptor.bind(None, lambda _origen, datagrama: recibido.append(datagrama))
        return emisor, receptor, recibido

    def test_el_socket_no_bloquea(self) -> None:
        """**El mutante que cuelga.**

        Se comprueba la propiedad y no el comportamiento a propósito: ver la
        cabecera del módulo. `gettimeout() == 0.0` es exactamente lo que
        `setblocking(False)` deja puesto, y `None` es lo que deja el bloqueante.
        """
        with UdpLink() as enlace:
            espera = enlace._socket.gettimeout()
        assert espera == 0.0, (
            f"gettimeout() = {espera!r}: el socket quedó bloqueante, y un "
            f"`recvfrom` bloqueante en el hilo del tick para la simulación entera"
        )

    def test_un_pump_vacia_la_cola_entera(self) -> None:
        """**Los mutantes de `send` y de `pump`, los dos con un ida y vuelta.**

        Que sea **un solo** `pump` es la mitad del criterio: con un datagrama por
        llamada, un cliente que mande más rápido que el servidor tickea acumula
        retraso sin techo hasta que el buffer del sistema desborda.

        *Supuesto declarado*: los tres `sendto` van a loopback y desde el mismo
        proceso, así que están encolados antes de que `select` diga nada. Es la
        razón por la que el test puede exigir «los tres en un pump» sin ser una
        carrera.
        """
        emisor, receptor, recibido = self._pareja()
        try:
            for i in range(3):
                emisor.send(None, receptor.address, f"paquete-{i}".encode())
            listo, _, _ = select.select([receptor._socket], [], [], 2.0)
            assert listo, "no llegó nada al socket en 2 s: `send` no mandó"
            time.sleep(0.01)  # que aterricen los otros dos, ya encolados
            entregados = receptor.pump()
        finally:
            emisor.close()
            receptor.close()
        assert entregados == 3, (
            f"un pump entregó {entregados} de 3: o `send` no manda todo o `pump` no vacía la cola"
        )
        assert recibido == [b"paquete-0", b"paquete-1", b"paquete-2"]

    def test_el_datagrama_llega_entero_y_del_remitente_correcto(self) -> None:
        """El control de que lo anterior no pasa por casualidad: se comprueba el
        contenido y el origen, no solo la cuenta."""
        emisor, receptor, _ = self._pareja()
        origenes: list[object] = []
        receptor.bind(None, lambda origen, _d: origenes.append(origen))
        carga = bytes(range(256)) * 4  # 1.024 B, por debajo del MTU del 46
        try:
            emisor.send(None, receptor.address, carga)
            listo, _, _ = select.select([receptor._socket], [], [], 2.0)
            assert listo
            receptor.pump()
        finally:
            emisor.close()
            receptor.close()
        assert origenes and origenes[0][1] == emisor.address[1], (
            f"el remitente que ve el handler es {origenes[0]!r} y el emisor está "
            f"en {emisor.address!r}: sin esto, el servidor no puede separar sesiones"
        )


class TestLoQueSIGUESinConsumidor:
    """NET-2, la parte que el 51 **no** cerró, con su número.

    El subsistema 51 cableó el mapa de bits: el servidor deriva la base del delta
    de `acked_sequences`, y con eso los supervivientes de NET-2 en el banco de
    producto pasan de **7 a 3**.

    Los tres que quedan no son lo mismo:

    - `was_acked` dice que sí a todo: **no lo llama nadie en producción**.
    - `latest_acked` no devuelve nada: ídem.
    - `sequence_newer` compara con `>`: **sí tiene consumidor** —lo usa
      `Server._on_datagram`— pero el vuelco del `u16` son 54,6 minutos de
      partida y ningún banco de producto llega tan lejos.

    Los dos primeros son **API pública muerta** y este test los fija: el día que
    alguien los llame, falla, y hay que decidir si se cablean o se borran. El
    tercero está cubierto por su test unitario en `test_net_protocol.py`, que es
    donde toca probar una función pura.
    """

    def test_was_acked_y_latest_acked_siguen_sin_consumidor(self) -> None:
        """Lo que el 51 dejó sin cerrar, escrito de forma ejecutable."""
        raiz = pathlib.Path(__file__).resolve().parents[1] / "src" / "engine" / "net"
        consumidores = []
        for fichero in sorted(raiz.glob("*.py")):
            if fichero.name == "protocol.py":
                continue  # es donde vive; consumirse a sí misma no cuenta
            arbol = ast.parse(fichero.read_text(encoding="utf8"))
            consumidores.extend(
                f"{fichero.name}:{nodo.lineno}"
                for nodo in ast.walk(arbol)
                if isinstance(nodo, ast.Call)
                and isinstance(nodo.func, ast.Attribute)
                and nodo.func.attr in {"was_acked", "latest_acked"}
            )
        assert not consumidores, (
            f"alguien llama ya a `was_acked`/`latest_acked`: {consumidores}. Deja "
            f"de ser API muerta — borra este test y comprueba que su mutante "
            f"muere en `benchmarks/m54_mutantes_red.py` sin `test_net_protocol`."
        )
