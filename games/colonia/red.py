"""El lazo de red de la colonia — subsistema U1 de la Fase 16.

**Esto es producción, no un banco, y esa distinción es el subsistema entero.**

La revisión de la Fase 12 rehecha en la 16 midió que `engine.net` tenía **cero
usos fuera de `src/engine/net/`**: `DeltaEncoder(` = 0 en `games/`, `Server(` de
red construido fuera de tests = 0. Diez ficheros y 3.269 líneas de motor a los
que solo llamaban sus propios bancos. El 59-60 % del coste del diff que el
subsistema 56 dice haber quitado **no estaba quitado en el producto**, porque el
producto no llamaba al codificador.

Por eso este módulo vive en `games/colonia` y no en `benchmarks/`. Un mecanismo
que solo se ejercita desde su banco es la forma exacta de NET-2 (Fase 13) y de
N2b (Fase 15), y van tres.

## Por qué no está dentro de `__main__.py`

Porque `__main__.py` publica `sim_p50`, y ese número se compara con quince fases.
Meterle el lazo dentro cambiaría el frame que mide y haría incomparable la serie
—que es justo el defecto que el suelo intercalado de la Fase 15 introdujo y que
sigue declarado como deuda—. Aquí el lazo es una pieza que se **construye sobre
un mundo ya montado** y avanza cuando alguien la llama; `__main__.py` la enciende
con `--red` y, sin la bandera, no cambia ni un byte de lo que hacía.

## El marcado es ANCHO, por columna, y no es una concesión

El subsistema 56 recibe `modified[i] = tick` para saber qué entidades cambiaron.
El panel de la Fase 16 midió qué sistemas de esta colonia **pueden** decirlo:

| sistema | entidades tocadas | ¿sabe quiénes? |
|---|---|---|
| `necesidades` | 20.000 | **no** — `np.add(..., out=ag.fatiga)` sobre la columna |
| `mover` | 19.977 | **no** — `pos.xyz += d * escala[:, None]` sobre la columna |
| `colisionar` | 17.203 | **no** — kernel nativo sin índices de salida |
| `decidir` | 9 | sí — tiene `seleccion` |
| `recolectar` | 10 / 1 | sí |

Y la marca **estrecha** —la que serviría para que el delta viajara pequeño—
cuesta **265,80 µs** contra **6,60 µs** de la ancha: **40,3×**. O sea que marcar
fino es caro exactamente donde aportaría.

Consecuencia: se marca la columna entera cuando el sistema corrió. La fracción
marcada real de esta colonia es del **100 % por unión** y del 98,84 % contando
solo posición, contra el 71,7 % del banco sintético del 56. **Los dos números
llevan etiqueta distinta a propósito** (diseño §3): el reparto del diff se midió
al 71,7 % y no se ha revalidado aquí.

Con marca ancha el delta no ahorra bytes en esta colonia. Eso **no es un defecto
de este módulo**: es lo que la colonia es —casi todo su estado replicado cambia
cada tick— y es un número que había que medir en el producto para saberlo. El
tercer camino, `force_baseline`, está aquí al lado para poder compararlo.
"""

from __future__ import annotations

from typing import ClassVar

import numpy as np

from engine.net import (
    NORMATIVE_RADIUS,
    Client,
    DeltaEncoder,
    FieldSpec,
    LocalLink,
    NetIdRegistry,
    Server,
    WireSchema,
    visible,
)
from engine.spatial import SpatialGrid
from games.colonia import gameplay as g

#: El formato de cable de la colonia. **Es el esquema de 25 B/entidad** que C2
#: mide y que el 48b dejó cuantizado; la posición va en `int16` con escala 100,
#: o sea centímetro de resolución sobre ±300 m, medido en 0,9995 cm de error
#: máximo. Sin cuantizar, C10 no cabe: 11,61 MB/s contra un umbral de 10.
ESQUEMA = WireSchema(
    [
        FieldSpec("pos", "int16", width=3, scale=100.0),
        FieldSpec("accion", "uint8"),
        FieldSpec("fatiga", "float16"),
        FieldSpec("carga", "float16"),
        FieldSpec("objetivo", "uint32"),
    ]
)

#: Clientes del escenario normativo (diseño §3).
CLIENTES = 50


class LazoDeRed:
    """Un servidor autoritativo sobre el mundo de la colonia, con sus clientes.

    `verificadores` clientes son `engine.net.Client` de verdad: materializan el
    mundo replicado en su propio `World`-de-diccionario y permiten contar
    **divergencias** contra el servidor, que es lo que P1 mide. El resto son
    **espejos**: reensamblan el mensaje y lo desempaquetan con el mismo esquema,
    pero no materializan nada.

    **Los dos números se publican**, porque un lazo que dijera «50 clientes
    verificados» comprobando uno sería el mismo engaño que la Fase 15 encontró en
    P1: el testigo que no separa.

    Los espejos **sí devuelven la prueba de recepción** del subsistema 58, y eso
    es legítimo: la prueba certifica haber recibido el mensaje **entero**, no
    haberlo pintado. Si no la devolvieran, el servidor les mandaría foto completa
    para siempre y la medición de bytes no valdría nada.
    """

    def __init__(
        self,
        world,
        *,
        clientes: int = CLIENTES,
        verificadores: int = 1,
        radio: float = NORMATIVE_RADIUS,
        # **La colonia vive centrada en el origen, de −110 a +110**, no en
        # [0, lado] como el banco sintético del 56. Suponerlo costó la primera
        # corrida de este lazo: media población caía fuera de la rejilla y las
        # cámaras miraban al vacío, así que el cliente aplicaba paquetes de un
        # conjunto **vacío** —5 de 5 «fotos completas» de nada— y el banco
        # publicaba 831 pares como si midiera algo.
        mundo: float = 110.0,
        celda: float = 12.0,
        force_baseline: bool = False,
        marcar: bool = True,
        seed: int = 17,
    ) -> None:
        if verificadores > clientes:
            raise ValueError(f"{verificadores} verificadores de {clientes} clientes")
        self.world = world
        self.radio = float(radio)
        self.force_baseline = bool(force_baseline)
        self.marcar = bool(marcar)
        self.link = LocalLink()
        self.netids = NetIdRegistry()
        self.mundo = float(mundo)
        self.grid = SpatialGrid(
            origin=(-self.mundo, -self.mundo),
            extent=(2.0 * self.mundo, 2.0 * self.mundo),
            cell_size=celda,
        )

        rng = np.random.default_rng(seed)
        self.camaras = rng.uniform(-self.mundo, self.mundo, (clientes, 2)).astype(np.float32)

        #: `tick -> ` en el que cada entidad se tocó por última vez. Índice
        #: DENSO de fila, igual que las columnas del ECS: convertirlo a `NetId`
        #: aquí y no allí sería una traducción por tick de 20.000 elementos.
        self._modified = np.full(0, -1, dtype=np.int64)
        self._encoders: dict[object, DeltaEncoder] = {}
        self._conjunto = None
        self._ids_red = np.zeros(0, dtype=np.uint32)
        self._columnas: dict[str, np.ndarray] = {}
        self._filas_vivas = np.zeros(0, dtype=np.int64)
        self._xz = np.zeros((0, 2), dtype=np.float32)
        #: `dirección -> índice de cámara`. El servidor indexa sesiones por
        #: `connection_id` desde el 58, así que el índice de cliente no vive en
        #: la sesión: se deriva de la dirección, que es lo único que este lazo
        #: controla. Si un día dos clientes compartieran dirección —dos jugadores
        #: detrás del mismo NAT— esto tendría que cambiar, y por eso se dice.
        self._indice_de = {f"c{i}": i for i in range(clientes)}
        #: Acumuladores de divergencia POR TICK. Ver `acumular_divergencia`.
        self.div_total = 0
        self.div_max = 0
        self.div_peor_error = 0.0
        self.div_comparadas = 0
        self.ticks_medidos = 0
        self.ticks_con_divergencia = 0
        self.div_por_columna: dict[str, int] = {}

        self.server = Server(
            world,
            step=lambda _dt: None,  # el mundo lo avanza el juego, no el servidor
            link=self.link,
            state_for=self.estado_para,
            entities=lambda: self._filas_vivas,
            address="colonia",
        )

        self.verificadores: list[_ClienteVerificador] = []
        self.espejos: list[_Espejo] = []
        for i in range(clientes):
            nombre = f"c{i}"
            if i < verificadores:
                self.verificadores.append(_ClienteVerificador(self.link, self.server, nombre))
            else:
                self.espejos.append(_Espejo(self.link, self.server, nombre))

    # -- lo que el servidor le pide -----------------------------------------

    def estado_para(self, session, tick: int) -> bytes:
        """Lo que ve UN cliente. Se llama una vez por sesión y por tick.

        El tramo del conjunto de interés se toma por `offsets`, que es lo que
        `visible()` devuelve: rebanar aquí y no antes es lo que hace que el eje
        que se recorre en Python sea el de clientes y no el de pares.
        """
        i = self._indice_de.get(session.address)
        if self._conjunto is None or i is None:
            return b""
        tramo = slice(int(self._conjunto.offsets[i]), int(self._conjunto.offsets[i + 1]))
        filas = self._conjunto.members[tramo]
        encoder = self._encoders.get(session.connection_id)
        if encoder is None:
            encoder = self._encoders[session.connection_id] = DeltaEncoder(ESQUEMA)
        return encoder.encode(
            self._ids_red[filas],
            {nombre: col[filas] for nombre, col in self._columnas.items()},
            tick=tick,
            acked_tick=session.acked_tick,
            force_baseline=self.force_baseline,
            # **`modified[filas]`, no el array global**, y eso cuesta: el panel
            # midió el *gather* en 0,34 ms/tick a 50 clientes. Pasar el global
            # sería desalinearlo, que es el defecto que pasa mudo (P3).
            modified=self._modified[filas] if self.marcar else None,
        )

    # -- el tick ------------------------------------------------------------

    def acumular_divergencia(self, cual: int = 0) -> None:
        """Mide la divergencia **de este tick** y la acumula.

        La revision adversarial midio que llamar a `divergencia()` una sola vez
        al final no separa: una foto completa barre el mundo del cliente, asi que
        un servidor que entregue **solo el ultimo tick** da 0 divergencias con el
        peor error identico al del honesto. Tasa de entrega real 1 de 8.
        """
        d, peor, comparadas, por_columna = self.divergencia(cual)
        self.div_total += d
        self.div_max = max(self.div_max, d)
        self.div_peor_error = max(self.div_peor_error, peor)
        self.ticks_medidos += 1
        self.ticks_con_divergencia += 1 if d else 0
        self.div_comparadas += comparadas
        for nombre, n in por_columna.items():
            self.div_por_columna[nombre] = self.div_por_columna.get(nombre, 0) + n

    def tick(self, frame: int):
        """Un tick de red sobre el estado actual del mundo. Devuelve el informe.

        El orden importa: primero se saca el estado del ECS, luego se reconstruye
        la rejilla, luego el interés, y solo entonces el servidor produce. Si el
        interés se calculara con posiciones del tick anterior, un cliente que se
        mueve recibiría lo que veía antes y nadie lo notaría.
        """
        self.extraer()
        self._conjunto = visible(self.grid, self.camaras, self._xz, radius=self.radio)
        report = self.server.step_once()
        self.link.pump(frame)
        for c in self.verificadores:
            c.ack(tick=frame)
        for e in self.espejos:
            e.ack(tick=frame)
        self.link.pump(frame)
        return report

    def extraer(self) -> None:
        """Copia el estado replicable del ECS a columnas planas.

        Una sola tabla en esta colonia, pero se recorre la query igual: con dos
        arquetipos que casen, concatenar aquí es lo correcto y suponer que hay
        uno solo es el defecto INS-N4 de la Fase 12 —los offsets por tabla sin
        arbitrar—.
        """
        posiciones = []
        columnas: dict[str, list[np.ndarray]] = {
            k: [] for k in ("accion", "fatiga", "carga", "objetivo")
        }
        for pos, ag in self.world.query(g.Pos, g.Agente):
            posiciones.append(np.asarray(pos.xyz))
            columnas["accion"].append(np.asarray(ag.accion))
            columnas["fatiga"].append(np.asarray(ag.fatiga))
            columnas["carga"].append(np.asarray(ag.carga))
            columnas["objetivo"].append(np.asarray(ag.objetivo))
        if not posiciones:
            self._filas_vivas = np.zeros(0, dtype=np.int64)
            self._xz = np.zeros((0, 2), dtype=np.float32)
            self._ids_red = np.zeros(0, dtype=np.uint32)
            self._columnas = {}
            return
        pos = np.concatenate(posiciones) if len(posiciones) > 1 else posiciones[0]
        self._columnas = {
            "pos": np.ascontiguousarray(pos, dtype=np.float32),
            **{k: (np.concatenate(v) if len(v) > 1 else v[0]) for k, v in columnas.items()},
        }
        n = self._columnas["pos"].shape[0]
        self._xz = np.ascontiguousarray(self._columnas["pos"][:, [0, 2]], dtype=np.float32)
        self.grid.rebuild(self._xz)
        # **Identidad de red por fila.** `NetId` monótono, que es lo que impide
        # que un slot reciclado herede el estado del muerto (C1 de la Fase 13).
        self._filas_vivas = np.arange(n, dtype=np.int64)
        self.netids.sync(self._filas_vivas)
        self._ids_red = self.netids.net_ids_of(self._filas_vivas).astype(np.uint32)
        if self._modified.size != n:
            self._modified = np.full(n, -1, dtype=np.int64)

    def stats_de_codificadores(self):
        """Los `DeltaStats` de cada cliente. Es API pública porque el banco los
        necesita: sin `fallbacks` publicado, un lazo donde el delta no ahorra un
        byte se lee igual que uno donde ahorra la mitad."""
        return [e.stats for e in self._encoders.values()]

    @property
    def ids_de_red(self):
        """Los `NetId` del tick actual, por fila. Lo que el servidor mandó."""
        return self._ids_red

    @property
    def columnas(self):
        """El estado replicable del tick actual, en columnas planas."""
        return self._columnas

    @property
    def pares_vistos(self) -> int:
        """Pares cliente-entidad de este tick. **El eje que U2 quiere abaratar.**"""
        return 0 if self._conjunto is None else int(self._conjunto.offsets[-1])

    def divergencia(self, cual: int = 0) -> tuple[int, float, int, dict]:
        """Compara el mundo del verificador `cual` con **lo que debería tener**.

        Y «lo que debería tener» es su **tramo del interés**, no el mundo entero.
        Compararlo contra el mundo completo daba 2.000 divergencias de 2.000 en
        la primera corrida de este banco, con el peor error en 0,0000 cm: el
        número decía «todo mal» y el mecanismo decía «todo bien», que es la
        firma de un testigo que mide otra cosa.

        Devuelve `(divergentes, peor error en metros, entidades comparadas)`. El
        tercero va porque una comparación de cero entidades da cero divergencias
        y pasaría el criterio sin verificar nada.
        """
        verificador = self.verificadores[cual]
        if self._conjunto is None:
            return 0, 0.0, 0, {}
        tramo = slice(int(self._conjunto.offsets[cual]), int(self._conjunto.offsets[cual + 1]))
        filas = self._conjunto.members[tramo]
        return verificador.divergencia(
            self._ids_red[filas],
            {nombre: col[filas] for nombre, col in self._columnas.items()},
        )

    def marcar_todo(self, tick: int) -> None:
        """La marca ANCHA: todos los que el sistema pudo tocar.

        Es lo que la colonia puede decir de verdad, y el porqué está en la
        cabecera del módulo: tres de sus cinco sistemas escriben la columna
        entera con un `ufunc` y **no saben quiénes cambiaron**. La marca estrecha
        cuesta 40,3× más justo donde serviría.
        """
        self._modified[:] = int(tick)


class _Espejo:
    """Recibe, reensambla y desempaqueta. No materializa nada.

    Existe porque cincuenta mundos replicados de 20.000 entidades no caben en
    esta máquina, y porque lo que el escenario normativo necesita de los
    cuarenta y nueve restantes es que **ejerzan el protocolo**: que acusen, que
    devuelvan la prueba del 58 y que por tanto muevan la base del delta.

    Lo que NO hace se dice: no comprueba divergencia. Los que la comprueban son
    los `_ClienteVerificador`, y su número se publica al lado.
    """

    def __init__(self, link, srv, address: str) -> None:
        from engine.net import Connection

        self.connection = Connection()
        self.address = address
        self.server = srv.address
        self._link = link
        self.recibidos = 0
        self.aplicados = 0
        self.tick = 0
        link.bind(address, self.entra)

    def entra(self, _origen, datagrama: bytes) -> None:
        self.recibidos += 1
        cabecera, mensaje = self.connection.receive(datagrama)
        if cabecera.connection_id and not self.connection.connection_id:
            self.connection.connection_id = cabecera.connection_id
            self.manda(b"", self.tick)
        if mensaje:
            # Se desempaqueta de verdad: un espejo que no lo hiciera no
            # detectaría un paquete que el esquema no puede leer, y entonces
            # «49 clientes recibiendo» sería una afirmación vacía.
            ESQUEMA.unpack(mensaje)
            self.aplicados += 1
            self.connection.outgoing_token = self.connection.incoming_proof

    def manda(self, carga: bytes, tick: int) -> None:
        for d in self.connection.send(carga):
            self._link.send(self.address, self.server, d, tick=tick)

    def ack(self, *, tick: int) -> None:
        self.tick = tick
        self.manda(b"ack" if self.connection.connection_id else b"hola", tick)


class _ClienteVerificador:
    """Un `engine.net.Client` de verdad, con su mundo replicado.

    El mundo es un diccionario `fila -> columnas`: no hace falta un `World` del
    ECS para comprobar divergencia, y montar uno metería L3 dentro de la
    comparación. Lo que importa es que el camino de `Client._apply` —altas,
    bajas, escritura y descarte de lo viejo— es el de producción y no una copia.
    """

    def __init__(self, link, srv, address: str) -> None:
        self.filas: dict[int, dict[str, np.ndarray]] = {}
        self._siguiente = 0
        self.cliente = Client(
            object(),
            link=link,
            schema=ESQUEMA,
            spawn=self.spawn_filas,
            despawn=self.despawn_filas,
            write=self.escribir_filas,
            address=address,
            server=srv.address,
        )
        for d in self.cliente.connection.send(b"hola"):
            link.send(address, srv.address, d, tick=0)

    def spawn_filas(self, cuantos: int) -> np.ndarray:
        nuevas = np.arange(self._siguiente, self._siguiente + cuantos, dtype=np.int64)
        self._siguiente += cuantos
        for f in nuevas.tolist():
            self.filas[f] = {}
        return nuevas

    def despawn_filas(self, filas: np.ndarray) -> None:
        for f in np.asarray(filas).tolist():
            self.filas.pop(int(f), None)

    def escribir_filas(self, filas: np.ndarray, columnas: dict[str, np.ndarray]) -> None:
        for i, f in enumerate(np.asarray(filas).tolist()):
            destino = self.filas.setdefault(int(f), {})
            for nombre, col in columnas.items():
                destino[nombre] = np.array(col[i], copy=True)

    def ack(self, *, tick: int) -> int:
        return self.cliente.ack(tick=tick)

    @property
    def stats(self):
        return self.cliente.stats

    #: Tolerancia por tipo de cable. **El umbral no puede ser uno solo**: la
    #: posicion viaja en `int16` con escala 100 —1 cm, medido en 0,9995— y
    #: `fatiga`/`carga` en `float16`, que tiene ~3 decimales. Exigir igualdad
    #: exacta suspenderia al codigo correcto; exigir 1 cm en todas dejaria pasar
    #: un `objetivo` equivocado.
    TOLERANCIA: ClassVar[dict[str, float]] = {
        "pos": 0.011,
        "fatiga": 1e-3,
        "carga": 1e-3,
        "accion": 0.0,
        "objetivo": 0.0,
    }

    def divergencia(self, ids_red, columnas) -> tuple[int, float, int, dict]:
        """Cuantas entidades tiene distintas del servidor, **columna a columna**.

        **Es el testigo de P1, y la revision adversarial midio que comparaba una
        de cinco.** Solo leia `pos`: un servidor que corrompiera `accion`,
        `fatiga`, `carga` y `objetivo` —el 80 % del esquema— daba **0 de 52
        divergencias** y P1 salia SUPERADO, con el peor error de posicion
        identico al del honesto (0,9903 cm). Reproducido tambien en el regimen
        normativo: 0 de 814.

        Devuelve `(divergentes, peor error relativo, comparadas, por columna)`.
        El recuento por columna va porque un total sin desglose no dice **que**
        se rompio, y porque el sabotaje de P1 es ahora por columna.
        """
        por_columna = dict.fromkeys(columnas, 0)
        por_columna["_ausentes"] = 0
        distintas = 0
        peor = 0.0
        ids = np.asarray(ids_red).tolist()
        for i, net in enumerate(ids):
            fila = self.cliente.netids.entity_of(int(net))
            mio = self.filas.get(int(fila), {}) if fila is not None else {}
            if not mio:
                # **Una fila que falta va a su propio cubo, no a las cinco
                # columnas.** Sumarla en todas era lo que mantenia vivo al
                # mutante `p1-solo-pos`: reducido el bucle a `pos`, el recuento
                # por columna seguia dando **50 en las cinco** porque salia de
                # aqui y no del bucle. Un desglose que se llena solo cuando NO se
                # compara nada dice «todo roto» sin haber mirado ninguna columna,
                # que es la firma de un testigo que mide otra cosa.
                distintas += 1
                por_columna["_ausentes"] += 1
                continue
            mal = False
            for nombre, col in columnas.items():
                if nombre not in mio:
                    por_columna[nombre] += 1
                    mal = True
                    continue
                error = float(
                    np.abs(
                        np.asarray(mio[nombre], dtype=np.float64)
                        - np.asarray(col[i], dtype=np.float64)
                    ).max()
                )
                if error > self.TOLERANCIA.get(nombre, 0.0):
                    por_columna[nombre] += 1
                    mal = True
                peor = max(peor, error)
            distintas += mal
        return distintas, peor, len(ids), por_columna
