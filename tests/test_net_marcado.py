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
