"""Subsistema 56 de la Fase 15 — el marcado por entidad. Aquí vive **N2b**.

El diff pregunta «¿cambió esto desde la base?» comparando todas las columnas. El
panel del diseño midió que esa pregunta es el **59–60 %** del coste —y dentro,
`cmp_pos` el 42 %— sobre 28.340 pares por tick.

Y lo que la hace cara no es cuánto compara: es **que compara**. Con B = 18 la
base tiene unos nueve ticks, y a 71,7 % de entidades moviéndose por tick, para
cuando se compara **casi todo ha cambiado**. El diff hace 28.340 filas de trabajo
para descubrir que el 99 % cambió.

`modified_tick` invierte quién contesta: lo escribe **quien muta el estado**, y la
pregunta pasa a ser un entero contra un entero.

## El corruptor que esto introduce, y por qué N2b existe

Un contrato que alguien tiene que cumplir es un contrato que alguien puede
incumplir. **Un sistema que muta y no marca deja al cliente con estado viejo para
siempre, y ningún error lo nombra** — es el fantasma al revés que la Fase 14
midió con las altas, un piso más abajo.

Por eso el criterio no es «va más rápido»: es **que los dos conjuntos coincidan**.
Lo que cambió y lo que está marcado tienen que ser el mismo conjunto, y el
sabotaje declarado es un sistema que se olvida de marcar.
"""

import pathlib

import numpy as np

from engine.net import DeltaEncoder, FieldSpec, WireSchema

ESQUEMA = WireSchema(
    [
        FieldSpec("pos", "float32", width=3),
        FieldSpec("accion", "uint8"),
    ]
)

ENTIDADES = 2_000
#: Fracción que cambia por tick, parámetro normativo de la fase.
FRACCION_MOVIL = 0.717


class _Mundo:
    """Un mundo con marcado: quien muta, marca. Es el contrato del 56."""

    def __init__(self, seed: int) -> None:
        self.rng = np.random.default_rng(seed)
        self.pos = self.rng.uniform(-50.0, 50.0, (ENTIDADES, 3)).astype(np.float32)
        self.accion = self.rng.integers(0, 4, ENTIDADES, dtype=np.uint8)
        #: **El tick en que cada entidad cambió por última vez.** −1 es «nunca»,
        #: y no 0: el tick 0 es un tick legítimo, y confundirlos haría que en el
        #: primer delta no viajara nada.
        self.modified = np.full(ENTIDADES, -1, dtype=np.int64)

    def mover(self, tick: int, *, marcar: bool = True) -> np.ndarray:
        """Mueve la fracción normativa. `marcar=False` es **el sabotaje**."""
        cuantos = int(ENTIDADES * FRACCION_MOVIL)
        quienes = self.rng.choice(ENTIDADES, cuantos, replace=False)
        self.pos[quienes] += self.rng.normal(0.0, 0.6, (cuantos, 3)).astype(np.float32)
        if marcar:
            self.modified[quienes] = tick
        return quienes

    @property
    def columnas(self) -> dict[str, np.ndarray]:
        return {"pos": self.pos, "accion": self.accion}


class TestN2b:
    """**N2b — ningún sistema muta sin marcar.**"""

    def test_lo_que_cambio_y_lo_que_esta_marcado_son_el_mismo_conjunto(self) -> None:
        """El criterio, por conjuntos y no por confianza.

        Se compara contra la **verdad**: qué filas cambiaron de verdad respecto a
        la foto de la base, calculado columna a columna. Si el marcado dice menos,
        hay entidades que no viajan; si dice más, se manda de sobra.
        """
        mundo = _Mundo(3)
        ids = np.arange(1, ENTIDADES + 1, dtype=np.uint32)
        base_pos = mundo.pos.copy()
        base_tick = 0

        for tick in range(1, 6):
            mundo.mover(tick)

        de_verdad = np.flatnonzero((mundo.pos != base_pos).any(axis=1))
        marcadas = np.flatnonzero(mundo.modified > base_tick)
        faltan = set(de_verdad.tolist()) - set(marcadas.tolist())
        sobran = set(marcadas.tolist()) - set(de_verdad.tolist())
        assert not faltan, (
            f"{len(faltan)} entidades cambiaron y no están marcadas: el cliente se "
            f"queda con su estado viejo para siempre y ningún error lo nombra"
        )
        assert not sobran, f"{len(sobran)} marcadas sin haber cambiado: se manda de más"
        del ids

    def test_el_sabotaje_es_un_sistema_que_muta_y_no_marca(self, capsys) -> None:
        """**El corruptor declarado.** Sin este brazo, N2b no arbitra: cualquier
        implementación pasa el test de arriba si nadie muta a escondidas."""
        mundo = _Mundo(5)
        base_pos = mundo.pos.copy()
        base_tick = 0
        for tick in range(1, 4):
            mundo.mover(tick)
        mundo.mover(4, marcar=False)  # el sistema que se olvida

        de_verdad = np.flatnonzero((mundo.pos != base_pos).any(axis=1))
        marcadas = np.flatnonzero(mundo.modified > base_tick)
        faltan = set(de_verdad.tolist()) - set(marcadas.tolist())
        with capsys.disabled():
            print(
                f"\n56/N2b sabotaje - un sistema muta {FRACCION_MOVIL:.1%} y no marca\n"
                f"  cambiaron de verdad: {len(de_verdad)}\n"
                f"  marcadas:            {len(marcadas)}\n"
                f"  SIN MARCAR:          {len(faltan)}  <- estado viejo en el cliente"
            )
        assert faltan, "el sabotaje no deja nada sin marcar: N2b no arbitraría"

    def test_el_codificador_manda_lo_mismo_por_los_dos_caminos(self) -> None:
        """**La igualdad byte a byte**, que es lo que hace creíble el cociente.

        Comparar columnas y mirar el marcado tienen que producir **el mismo
        paquete**. Si no, el banco del 56 estaría comparando dos productos
        distintos — el error que la Fase 14 evitó con N1.
        """
        mundo = _Mundo(11)
        ids = np.arange(1, ENTIDADES + 1, dtype=np.uint32)
        por_columnas = DeltaEncoder(ESQUEMA)
        por_marcado = DeltaEncoder(ESQUEMA)
        a = por_columnas.encode(ids, mundo.columnas, tick=0)
        b = por_marcado.encode(ids, mundo.columnas, tick=0, modified=mundo.modified)
        assert a == b, "la foto completa ya difiere"

        for tick in range(1, 8):
            mundo.mover(tick)
            a = por_columnas.encode(ids, mundo.columnas, tick=tick, acked_tick=tick - 1)
            b = por_marcado.encode(
                ids,
                mundo.columnas,
                tick=tick,
                acked_tick=tick - 1,
                modified=mundo.modified,
            )
            assert a == b, f"tick {tick}: {len(a)} B por columnas contra {len(b)} B por marcado"

    def test_el_marcado_en_el_tick_base_no_se_reenvia(self) -> None:
        """`>` y no `>=`, y la diferencia no es cosmética.

        El estado marcado **en** el tick base ya viajó con esa foto. Con `>=` se
        reenviaría entero en cada delta y el ahorro sería cero — un defecto que
        no da error, solo caudal.
        """
        mundo = _Mundo(7)
        ids = np.arange(1, ENTIDADES + 1, dtype=np.uint32)
        enc = DeltaEncoder(ESQUEMA)
        mundo.mover(0)
        enc.encode(ids, mundo.columnas, tick=0, modified=mundo.modified)
        datos = enc.encode(ids, mundo.columnas, tick=1, acked_tick=0, modified=mundo.modified)
        paquete = ESQUEMA.unpack(datos)
        assert paquete.net_ids.size == 0, (
            f"{paquete.net_ids.size} entidades reenviadas sin haber cambiado desde la "
            f"base: el marcado se está comparando con `>=` en vez de con `>`"
        )


class TestU4ElMarcadoDesalineado:
    """U4 de la Fase 19: un `modified` desalineado dejaba al cliente corrupto y mudo.

    El subsistema 56 sustituye «¿cambió esta fila?» por leer un entero que escribe
    el juego. Si ese array llega **desalineado por orden** —mismo tamaño, otro
    orden— el codificador manda el conjunto equivocado y **no pasa nada visible**:
    mismos bytes, ninguna excepción, ningún contador.

    Medido antes de arreglarlo, 1.000 entidades y la mitad cambiando: **el 25,7 %
    de las entidades le quedan mal al cliente**, y así se quedan.

    La comprobación completa existía desde la Fase 16 (`verify=True`) y estaba
    **apagada por omisión**, que para este defecto es lo mismo que no tenerla:
    nadie enciende un modo de diagnóstico antes de tener el problema.
    """

    ESQ = WireSchema([FieldSpec("v", "uint32")])
    N = 1000

    def _sesion(self, *, desalinear: bool, ticks: int = 80):
        """Un cliente que sigue el estado tick a tick, como el de verdad."""
        from engine.net import apply_packet

        rng = np.random.default_rng(7)
        enc = DeltaEncoder(self.ESQ)
        ids = np.arange(1, self.N + 1, dtype=np.uint32)
        verdad = rng.integers(0, 1000, self.N, dtype=np.uint32)
        cliente = apply_packet(
            {}, self.ESQ.unpack(enc.encode(ids, {"v": verdad}, tick=0)), self.ESQ
        )

        for tick in range(1, ticks + 1):
            cambian = rng.choice(self.N, self.N // 2, replace=False)
            verdad = verdad.copy()
            verdad[cambian] = (verdad[cambian] + 1) % 1000
            marcas = np.zeros(self.N, dtype=np.int64)
            marcas[cambian] = tick
            if desalinear:
                marcas = np.roll(marcas, 1)
            datos = enc.encode(ids, {"v": verdad}, tick=tick, acked_tick=tick - 1, modified=marcas)
            cliente = apply_packet(cliente, self.ESQ.unpack(datos), self.ESQ)

        mal = sum(
            1
            for i, netid in enumerate(ids)
            if int(cliente.get(int(netid), {}).get("v", -1)) != int(verdad[i])
        )
        return mal, enc.stats

    def test_un_marcado_desalineado_se_CAZA_sin_encender_nada(self) -> None:
        """El criterio del frente. **Sin `verify=True`**: por omisión.

        La detección va muestreada —una de cada `VERIFICACION_CADA`— porque la
        completa duplica el trabajo que el 56 vino a quitar. Muestrear la deja
        encendida siempre y una desalineación aparece dentro de los primeros 64
        envíos: a 20 Hz y 50 clientes, en menos de un tick.
        """
        _, stats = self._sesion(desalinear=True)
        assert stats.marking_disabled >= 1, (
            "el marcado desalineado pasó mudo: el cliente diverge y nadie se entera"
        )

    def test_y_el_cliente_ACABA_CORRECTO_porque_se_deja_de_usar_el_marcado(
        self,
    ) -> None:
        """Detectar no basta: lo que importa es que deje de corromper.

        Al cazarlo, el codificador **deja de fiarse del marcado** y compara
        columnas — más lento y correcto—, así que el cliente converge. Antes la
        divergencia era permanente.
        """
        mal, _ = self._sesion(desalinear=True)
        assert mal == 0, f"{mal} de {self.N} entidades siguen mal en el cliente"

    def test_con_el_marcado_ALINEADO_no_se_apaga_nada(self) -> None:
        """El otro lado, y es el que más daño haría si fallara.

        Un falso positivo apagaría el 56 en todas las partidas y las haría más
        lentas sin que nadie supiera por qué. El test que solo comprueba que caza
        el defecto aprueba un detector que salta siempre.
        """
        mal, stats = self._sesion(desalinear=False)
        assert mal == 0
        assert stats.marking_disabled == 0, "falso positivo: apagó un marcado sano"
        assert stats.marking_checks >= 1, (
            "no llegó a comprobar ni una vez: el muestreo no está corriendo y el "
            "test de arriba aprobaría por casualidad"
        )

    def test_MARCAR_DE_MAS_no_apaga_nada(self) -> None:
        """El test que faltaba, y su ausencia era el defecto.

        Marcar de más **es legal**: manda de más, nunca de menos. Y es lo que la
        colonia hace — `marcar_todo` escribe la columna entera porque tres de sus
        cinco sistemas usan `ufunc` y no saben quiénes cambiaron.

        La primera versión de este frente comparaba los dos conjuntos con `!=`,
        que es simétrico, así que **la marca ancha apagaba el subsistema 56 en la
        primera comprobación** con cero entidades mal en el cliente, y el aviso
        acusaba al juego de un defecto que no tenía. La revisión adversarial midió
        además por qué la colonia no lo destapaba: sobrevive por un margen de
        **exactamente cero filas**, porque hoy el 100 % de su conjunto de interés
        cambia cada tick.

        El test anterior no lo veía porque usaba una marca **exactamente igual** al
        conjunto que cambió, que es el único régimen donde los dos criterios
        coinciden.
        """
        from engine.net import apply_packet

        rng = np.random.default_rng(11)
        enc = DeltaEncoder(self.ESQ)
        ids = np.arange(1, self.N + 1, dtype=np.uint32)
        verdad = rng.integers(0, 1000, self.N, dtype=np.uint32)
        cliente = apply_packet(
            {}, self.ESQ.unpack(enc.encode(ids, {"v": verdad}, tick=0)), self.ESQ
        )
        for tick in range(1, 81):
            cambian = rng.choice(self.N, self.N // 2, replace=False)
            verdad = verdad.copy()
            verdad[cambian] = (verdad[cambian] + 1) % 1000
            # **La marca ANCHA**: la columna entera, como `marcar_todo`.
            marcas = np.full(self.N, tick, dtype=np.int64)
            datos = enc.encode(ids, {"v": verdad}, tick=tick, acked_tick=tick - 1, modified=marcas)
            cliente = apply_packet(cliente, self.ESQ.unpack(datos), self.ESQ)

        assert enc.stats.marking_checks >= 1, "no llegó a comprobar: el test no mide nada"
        assert enc.stats.marking_disabled == 0, (
            "apagó el marcado con una marca ANCHA, que es correcta: marcar de más "
            "manda de más, nunca de menos"
        )
        mal = sum(
            1
            for i, netid in enumerate(ids)
            if int(cliente.get(int(netid), {}).get("v", -1)) != int(verdad[i])
        )
        assert mal == 0

    def test_la_ruta_del_ORACULO_tambien_comprueba(self) -> None:
        """El segundo bloqueante: `pairing="sort"` no comprobaba nada.

        Y no es una ruta exótica: la tabla inversa **cae al oráculo** cuando la
        base se desperdiga y pasa el techo de memoria de la Fase 18. Medido por la
        revisión antes del arreglo: **70 de 200 entidades permanentemente mal con
        `marking_checks = 0`**.

        Un oráculo que no hace lo mismo que el camino que juzga deja de ser un
        oráculo, que es justo lo que la Constitución §2 le exige.
        """
        from engine.net import apply_packet

        rng = np.random.default_rng(23)
        enc = DeltaEncoder(self.ESQ, pairing="sort")
        ids = np.arange(1, self.N + 1, dtype=np.uint32)
        verdad = rng.integers(0, 1000, self.N, dtype=np.uint32)
        apply_packet({}, self.ESQ.unpack(enc.encode(ids, {"v": verdad}, tick=0)), self.ESQ)
        for tick in range(1, 81):
            cambian = rng.choice(self.N, self.N // 2, replace=False)
            verdad = verdad.copy()
            verdad[cambian] = (verdad[cambian] + 1) % 1000
            marcas = np.zeros(self.N, dtype=np.int64)
            marcas[cambian] = tick
            marcas = np.roll(marcas, 1)  # desalineado por orden
            enc.encode(ids, {"v": verdad}, tick=tick, acked_tick=tick - 1, modified=marcas)

        assert enc.stats.marking_checks >= 1, "la ruta del oráculo no comprueba nunca"
        assert enc.stats.marking_disabled >= 1, (
            'el marcado desalineado pasa mudo por `pairing="sort"`'
        )

    def test_el_marcado_se_REACTIVA_cuando_vuelve_a_cubrir(self) -> None:
        """Un tick raro no puede condenar la sesión entera.

        Quedarse apagado cuesta **+38,6 %** en la ruta de codificación, medido por
        la revisión, y si el apagón fue por un `NaN` quieto o un valor que fue y
        volvió, se paga a cambio de nada. Con reintento, el motor vuelve solo.
        """
        from engine.net import delta as _delta

        rng = np.random.default_rng(31)
        enc = DeltaEncoder(self.ESQ)
        ids = np.arange(1, self.N + 1, dtype=np.uint32)
        verdad = rng.integers(0, 1000, self.N, dtype=np.uint32)
        enc.encode(ids, {"v": verdad}, tick=0)

        tick = 0
        # Primero, roto: se marca al revés hasta que lo caza.
        while not enc.stats.marking_disabled and tick < 400:
            tick += 1
            cambian = rng.choice(self.N, self.N // 2, replace=False)
            verdad = verdad.copy()
            verdad[cambian] = (verdad[cambian] + 1) % 1000
            marcas = np.zeros(self.N, dtype=np.int64)
            marcas[cambian] = tick
            enc.encode(
                ids,
                {"v": verdad},
                tick=tick,
                acked_tick=tick - 1,
                modified=np.roll(marcas, 1),
            )
        assert enc.stats.marking_disabled == 1, "no llegó a apagarse"

        # Y ahora el juego lo arregla: marca bien y espera al reintento.
        for _ in range(_delta.RETRY_EVERY + 2):
            tick += 1
            cambian = rng.choice(self.N, self.N // 2, replace=False)
            verdad = verdad.copy()
            verdad[cambian] = (verdad[cambian] + 1) % 1000
            marcas = np.zeros(self.N, dtype=np.int64)
            marcas[cambian] = tick
            enc.encode(ids, {"v": verdad}, tick=tick, acked_tick=tick - 1, modified=marcas)

        assert enc.stats.marking_restored >= 1, (
            "el juego arregló el marcado y el motor sigue pagando el camino lento"
        )

    def test_el_contrato_de_orden_de_fase_esta_escrito(self) -> None:
        """La deuda 17: «marcar antes de serializar» era un contrato **sin escribir**.

        300 filas mutadas tarde dan 200 divergentes permanentes. No se puede
        comprobar desde el motor —el motor no ve el orden en que el juego llama—,
        así que lo que se exige es que el mensaje de error **lo diga**: quien se
        encuentre el aviso tiene que saber qué mirar.
        """
        import engine.net.delta as _d

        fuente = pathlib.Path(_d.__file__).read_text(encoding="utf-8")
        assert "MARCAR ANTES DE SERIALIZAR" in fuente, (
            "el aviso no nombra el contrato de orden de fase, que es la causa "
            "más probable de un `modified` desalineado"
        )
