"""Subsistema 53 de la Fase 14 — los bancos, sobre el producto. **N5, N6 y N7.**

Los tres criterios que la Fase 13 publicó en verde y que su propia revisión
adversarial midió que **no arbitran**. Aquí se vuelven a emitir con el enunciado
corregido y el número que derribó al anterior.

| criterio nuevo | era | por qué no arbitraba |
|---|---|---|
| **N5** | C6 | su banco **reimplementaba el delta dentro del test**: al lazo real
  la tasa cae de 242/300 al 10–14 % |
| **N6** | C3 | solo separa con **latencia cero**: a retraso 2 da 0,9356 contra un
  umbral de 0,85 |
| **N7** | C5 | el banco colocaba a los clientes **lejos del borde**: dos
  implementaciones ciegas en el filo pasaban 250 tests |

## Lo que este subsistema añade, medido

Dos mutantes sobre el interés, con la batería de la Fase 13 detrás y con ésta:

| mutante | batería F13 | con el 53 |
|---|---|---|
| **ciego en el filo** (`visible_blind_at_edge`) | **SOBREVIVE** | cazado |
| radio al cuadrado un 2 % de más | cazado | cazado |

El segundo lo cazaba ya `test_coincide_con_la_fuerza_bruta`, así que la Fase 13
**no** era ciega a todo: era ciega **al borde**, que es exactamente lo que su
revisión midió y lo único que este subsistema tenía que arreglar del 47.

**Los criterios de la Fase 13 siguen en su sitio** (`test_net_protocol.py`,
`test_net_delta.py`, `test_net_interest.py`). No se borran: son el registro de lo
que aquella fase midió, y borrarlos dejaría la afirmación «no arbitraban» sin
nada contra lo que comprobarse.

## Lo que el panel corrigió de mis enunciados, y va medido

- **N5 no puede juzgarse por la tasa aplicada.** Con ese estadístico el criterio
  está **invertido**: el sabotaje aplica **21,00 %** de los ticks y el código
  correcto **14,83 %**, separación 0,71×. La razón es que el sabotaje manda
  deltas más pequeños, caben en menos fragmentos y sobreviven mejor a la
  pérdida — **el estadístico premiaba mandar menos, y mandar mal es mandar
  menos**. El separador es la **divergencia**; la tasa se publica al lado.
- **N6 necesita la pérdida dentro.** Sin ella la tasa aplicable vale 1,0000 en
  los dos brazos.
- **N7 no puede exigir el ±5 % por cliente.** Es ruido binomial irreducible: el
  **60,0 %** de los clientes de esquina y el **39,2 %** de los de filo quedan
  fuera **siendo correctos**. El ±5 % va sobre la **media de los k clientes**, y
  el oráculo pasa a ser un conteo por fuerza bruta, que no tiene ruido de
  muestreo.
"""

import numpy as np

from conftest import entrar_en_sesion
from engine.net import (
    Client,
    DeltaEncoder,
    FieldSpec,
    LocalLink,
    Server,
    WireSchema,
)
from engine.net.interest import (
    NORMATIVE_DENSITY,
    NORMATIVE_RADIUS,
    expected_views,
    visible,
    visible_all,
    visible_blind_at_edge,
    visible_nearest_only,
)
from engine.spatial import SpatialGrid

ESQUEMA = WireSchema([FieldSpec("pos", "float32", width=3), FieldSpec("accion", "uint8")])

#: La terna normativa de la fase (diseño v2 §3).
ENTIDADES = 20_000
CLIENTES = 50
LADO, CELDA = 240.0, 12.0
PERDIDA = 0.20
LATENCIA_ACUSE = 2
#: Fracción que cambia por tick, parámetro normativo de la fase (§3).
FRACCION_MOVIL = 0.717
#: Umbral de N6, heredado de C3.
N6_UMBRAL = 0.85

#: Lo que este banco compara (N1). Ver `benchmarks/m56_diff.py`.
PUERTAS = {
    "N6/bytes": {
        "magnitud": "bytes",
        "denominador": "la foto completa del mismo tick",
        "umbral": 0.85,  # literal: ver `benchmarks/m56_diff.PUERTAS`
        "constante": "N6_UMBRAL",
    },
    "N5/divergencia": {"magnitud": "distancia", "denominador": None, "umbral": 0.0},
}

#: Umbral de N7 sobre la MEDIA de los clientes, no por cliente — y **derivado de
#: la dispersión del propio oráculo**, no heredado.
#:
#: El ±5 % viene de C5, que medía en el interior: allí un cliente ve 628
#: entidades, la desviación binomial es del 4 % y sobre 50 clientes queda en
#: **1,29 %** medida sobre 30 semillas, así que ±5 % son casi cuatro sigmas y
#: **0 de 30** se salen.
#:
#: En la esquina no vale, y la razón no es la que el panel supuso. Con las
#: posiciones ya repartidas —50 únicas de 50— la sigma medida es **2,75 %**,
#: 2,5× la binomial que le tocaría: promediar clientes **no cancela la
#: fluctuación del mundo**, porque los 20.000 entes son la misma realización
#: para todos y los discos de la esquina se solapan sobre ella. A ±5 % se salen
#: **3 de 30 siendo correctas**; a ±3σ ≈ 9 % se salen **0 de 30**.
#:
#: Ensanchar la banda no afloja el criterio: quien manda de más o de menos lo
#: caza la comparación de conjuntos contra fuerza bruta, que es exacta —el ciego
#: en el filo se pasa por **26.129** entidades—. Esta mitad solo comprueba que
#: la escena tiene la densidad declarada.
N7_TOLERANCIA = 0.05
N7_TOLERANCIA_ESQUINA = 0.09


# -- N7: el interés en el borde -------------------------------------------


def _area_de_circulo_recortado(cx: float, cz: float, radio: float, lado: float) -> float:
    """Área del círculo del cliente **cortada por el mundo**, por cuadratura.

    Es el oráculo de la predicción de N7. Se calcula por cuadratura determinista
    y no por Monte Carlo: una predicción con ruido propio no puede juzgar un
    conteo, que es exacto.
    """
    pasos = 2000
    borde = np.linspace(-radio, radio, pasos)
    dx, dz = np.meshgrid(borde, borde, indexing="ij")
    dentro_circulo = dx * dx + dz * dz <= radio * radio
    dentro_mundo = (cx + dx >= 0.0) & (cx + dx <= lado) & (cz + dz >= 0.0) & (cz + dz <= lado)
    celda = (2.0 * radio / (pasos - 1)) ** 2
    return float(np.count_nonzero(dentro_circulo & dentro_mundo) * celda)


def _por_fuerza_bruta(clientes: np.ndarray, xz: np.ndarray, radio: float) -> list[np.ndarray]:
    """Quién ve cada cliente, calculado sin rejilla. **El oráculo de N7.**

    O(n·k) —un millón de distancias a la terna normativa— y por eso no puede ser
    el camino de producción; pero es exacto, y contra un conteo exacto no hay
    discusión sobre el margen.
    """
    fuera = []
    for i in range(len(clientes)):
        d = xz - clientes[i]
        fuera.append(np.flatnonzero((d * d).sum(axis=1) <= radio * radio))
    return fuera


def _escena_en_el_filo(seed: int, *, esquina: bool):
    """El 36,7 % del mundo que el banco de la Fase 13 no cubría."""
    rng = np.random.default_rng(seed)
    xz = rng.uniform(0.0, LADO, (ENTIDADES, 2)).astype(np.float32)
    grid = SpatialGrid(origin=(0.0, 0.0), extent=(LADO, LADO), cell_size=CELDA)
    grid.rebuild(xz)
    if esquina:
        # Las cuatro esquinas: donde el recorte del mundo se lleva 3/4 del disco.
        # **Las posiciones tienen que ser DISTINTAS entre sí**, y esto costó un
        # hallazgo de la revisión adversarial. La primera versión repetía cuatro
        # puntos con un jitter de ±1 m y luego los recortaba con `np.clip`: los
        # 50 clientes colapsaban en **38 posiciones únicas**, así que la media
        # promediaba unas 4 muestras y no 50 —sigma observada 4,22 % contra el
        # 1,12 % binomial que le tocaba— y el criterio **suspendía al código
        # correcto en 6 de 30 semillas**.
        #
        # Repartirlos por la banda de la esquina da 50 muestras de verdad, sigue
        # siendo territorio de esquina —el radio son 24 m— y no toca el umbral.
        cual = rng.integers(0, 4, CLIENTES)
        cerca = rng.uniform(0.0, NORMATIVE_RADIUS / 2.0, (CLIENTES, 2)).astype(np.float32)
        clientes = np.empty((CLIENTES, 2), np.float32)
        clientes[:, 0] = np.where(cual % 2 == 0, cerca[:, 0], LADO - cerca[:, 0])
        clientes[:, 1] = np.where(cual < 2, cerca[:, 1], LADO - cerca[:, 1])
    else:
        # Pegados a un borde, repartidos a lo largo.
        largo = rng.uniform(0.0, LADO, CLIENTES).astype(np.float32)
        cerca = rng.uniform(0.0, 2.0, CLIENTES).astype(np.float32)
        lado_de = rng.integers(0, 4, CLIENTES)
        clientes = np.empty((CLIENTES, 2), np.float32)
        clientes[lado_de == 0] = np.stack([largo, cerca], 1)[lado_de == 0]
        clientes[lado_de == 1] = np.stack([largo, LADO - cerca], 1)[lado_de == 1]
        clientes[lado_de == 2] = np.stack([cerca, largo], 1)[lado_de == 2]
        clientes[lado_de == 3] = np.stack([LADO - cerca, largo], 1)[lado_de == 3]
    return grid, clientes, xz


# -- N5 y N6: el lazo real, con fragmentación y pérdida --------------------


class _MundoLocal:
    """El mundo del cliente: columnas por entidad local, sin ECS.

    El cliente no conoce los componentes del juego; recibe columnas y las escribe
    por tres invocables. Aquí van contra un diccionario, que es lo mínimo que
    demuestra el contrato.
    """

    def __init__(self) -> None:
        self.siguiente = 0
        self.filas: dict[int, dict] = {}

    def spawn(self, n: int) -> np.ndarray:
        ents = np.arange(self.siguiente, self.siguiente + n, dtype=np.int64)
        self.siguiente += n
        for e in ents.tolist():
            self.filas[e] = {}
        return ents

    def despawn(self, ents: np.ndarray) -> None:
        for e in np.asarray(ents).reshape(-1).tolist():
            self.filas.pop(int(e), None)

    def write(self, ents: np.ndarray, columns: dict[str, np.ndarray]) -> None:
        for i, e in enumerate(np.asarray(ents).reshape(-1).tolist()):
            self.filas[int(e)] = {k: v[i] for k, v in columns.items()}


def _lazo_real(*, base: str, seed: int, ticks: int = 300, perdida: float = PERDIDA):
    """Servidor + transporte + cliente, con interés y fragmentación de verdad.

    `base` elige de dónde sale el tick contra el que se calcula el delta:

    - `"acuse"`: lo que el servidor sabe reconocido (51). **El camino correcto.**
    - `"enviada"`: la última foto **enviada**. **El sabotaje declarado**, que
      acumula error tras cada pérdida.
    - `"degradada"`: el acuse menos tres ticks. **El tercer brazo, que el panel
      pidió**: una implementación plausiblemente mal ajustada, para comprobar
      que el criterio la distingue del camino sano y no solo del sabotaje burdo.
    """
    link = LocalLink(loss=perdida, seed=seed)
    rng = np.random.default_rng(seed)
    xz = rng.uniform(0.0, LADO, (ENTIDADES, 2)).astype(np.float32)
    grid = SpatialGrid(origin=(0.0, 0.0), extent=(LADO, LADO), cell_size=CELDA)
    grid.rebuild(xz)
    columnas = {
        "pos": np.zeros((ENTIDADES, 3), np.float32),
        "accion": rng.integers(0, 4, ENTIDADES, dtype=np.uint8),
    }
    columnas["pos"][:, :2] = xz
    cliente_xz = np.array([[LADO / 2, LADO / 2]], np.float32)
    velocidad = np.array([0.9, 0.45], np.float32)

    enc = DeltaEncoder(ESQUEMA)
    historia: dict[int, dict[int, np.ndarray]] = {}
    fragmentos: list[int] = []

    def state_for(session, tick):
        conjunto = visible(grid, cliente_xz, xz, radius=NORMATIVE_RADIUS)
        vistos = conjunto.for_client(0)
        sub = {k: v[vistos] for k, v in columnas.items()}
        netids = (vistos + 1).astype(np.uint32)
        historia[tick] = dict(zip(netids.tolist(), sub["pos"], strict=True))
        if base == "acuse":
            acuse = session.acked_tick
        elif base == "enviada":
            acuse = tick - 1 if tick else None
        else:
            acuse = None if session.acked_tick is None else session.acked_tick - 3
        datos = enc.encode(netids, sub, tick=tick, acked_tick=acuse)
        fragmentos.append(max(1, -(-len(datos) // 1188)))
        return datos

    srv = Server(object(), step=lambda _dt: None, link=link, state_for=state_for)
    mundo = _MundoLocal()
    cli = Client(
        mundo,
        link=link,
        schema=ESQUEMA,
        spawn=mundo.spawn,
        despawn=mundo.despawn,
        write=mundo.write,
        address="cli",
    )
    # **El saludo se reintenta hasta que la sesión abre.** Con un 20 % de
    # pérdida, el saludo se cae en el **17,5 %** de las semillas (7 de 40
    # medidas por la revisión adversarial) y entonces `state_for` no se llama ni
    # una vez: el criterio firmaría «divergencia 0,000000» sobre un lazo por el
    # que no viajó un byte. Las tres semillas del banco sobrevivían por suerte.
    for intento in range(20):
        entrar_en_sesion(link, srv, cli.connection, "cli", tick=intento)
        link.pump(intento)
        if srv.session("cli") is not None:
            break

    cuantos = int(ENTIDADES * FRACCION_MOVIL)
    for t in range(ticks):
        # **La escena es parte del criterio** (Constitución §4, regla 7). Se mueve
        # la fracción normativa —no todo— porque con el mundo entero cambiando el
        # delta no ahorra nada, la vuelta atrás manda la foto y los tres brazos
        # dan lo mismo: el banco no separaría por construcción.
        quienes = rng.choice(ENTIDADES, cuantos, replace=False)
        xz[quienes] += rng.normal(0.0, 0.6, (cuantos, 2)).astype(np.float32)
        np.clip(xz, 0.0, LADO, out=xz)
        columnas["pos"][:, :2] = xz
        grid.rebuild(xz)
        # **Y el cliente se mueve.** El ahorro grande del delta no está en los
        # campos quietos: está en las entidades que ENTRAN y SALEN del interés,
        # y con el cliente parado ese término desaparece.
        # **Rebota, no se clava.** Con `clip` el cliente acababa pegado a una
        # esquina viendo **158** entidades contra las 628 que la terna predice, y
        # el paquete caía a 5 fragmentos contra los 10 normativos: el banco
        # dejaba de medir la población de la fase a mitad de corrida.
        cliente_xz[0] += velocidad
        for eje in (0, 1):
            if cliente_xz[0, eje] < 0.0 or cliente_xz[0, eje] > LADO:
                velocidad[eje] = -velocidad[eje]
                cliente_xz[0, eje] = min(max(cliente_xz[0, eje], 0.0), LADO)
        srv.step_once()
        link.pump(t)
        if t >= LATENCIA_ACUSE and cli.owes_ack:
            cli.ack(tick=t)
        link.pump(t)

    # Divergencia: el mundo del cliente contra el del servidor **en el tick que
    # el cliente aplicó**, no contra el actual. Compararlo con el actual mediría
    # la latencia, que no es un defecto.
    peor = 0.0
    if cli.last_applied_tick is not None:
        esperado = historia.get(int(cli.last_applied_tick), {})
        for net, pos in esperado.items():
            local = cli.netids.entity_of(int(net))
            if local is None or "pos" not in mundo.filas.get(local, {}):
                peor = float("inf")
                break
            peor = max(peor, float(np.abs(mundo.filas[local]["pos"] - pos).max()))
    if not fragmentos:
        raise AssertionError(
            "el lazo no produjo ni un paquete: `state_for` no se llamó nunca, así "
            "que cualquier divergencia que se publique es la de un lazo vacío"
        )
    return {
        "aplicados": cli.stats.applied,
        "inservibles": cli.stats.unusable,
        "divergencia": peor,
        "ratio": enc.stats.ratio,
        "fragmentos": int(np.median(fragmentos)),
        "fragmentos_max": int(np.max(fragmentos)),
        "ticks": ticks,
    }


class TestN5:
    """**N5 — el transporte recupera, medido sobre el producto.**

    El banco de C6 en la Fase 13 **reimplementaba el delta dentro del test**, y
    ahí el separador entre banco y producto era la fragmentación: a un fragmento
    los dos coinciden (79,7–80,3 %), y a nueve la tasa real cae al 10–14 %.
    """

    def test_el_cliente_no_diverge_aunque_pierda_uno_de_cada_cinco(self, capsys) -> None:
        """**El separador es la divergencia, no la tasa.**

        Con la tasa, el criterio está invertido: el sabotaje aplica el 21,00 % y
        el correcto el 14,83 % —separación 0,71×— porque manda deltas más
        pequeños, que caben en menos fragmentos y sobreviven mejor a la pérdida.
        """
        sano = _lazo_real(base="acuse", seed=21)
        roto = _lazo_real(base="enviada", seed=21)
        degradado = _lazo_real(base="degradada", seed=21)
        with capsys.disabled():
            print(
                f"\nN5 - lazo real, {sano['ticks']} ticks, perdida {PERDIDA:.0%}, "
                f"{sano['fragmentos']} fragmentos/tick (F normativo = 10)\n"
                f"  CORRECTO (base = lo que el servidor sabe reconocido)\n"
                f"    aplicados {sano['aplicados']} · divergencia "
                f"{sano['divergencia']:.6f} m · inservibles {sano['inservibles']}\n"
                f"  SABOTAJE (base = la ultima ENVIADA)\n"
                f"    aplicados {roto['aplicados']} · divergencia "
                f"{roto['divergencia']:.6f} m\n"
                f"  DEGRADADO (base = acuse - 3)\n"
                f"    aplicados {degradado['aplicados']} · divergencia "
                f"{degradado['divergencia']:.6f} m\n"
                f"  tasas aplicadas: sano {sano['aplicados'] / sano['ticks']:.1%} · "
                f"sabotaje {roto['aplicados'] / roto['ticks']:.1%}"
                f"  <- por eso la tasa NO es el separador"
            )
        assert sano["fragmentos"] > 1, (
            f"{sano['fragmentos']} fragmento(s): sin fragmentación este banco es "
            f"el simulacro que la Fase 13 midió, no el producto"
        )
        assert sano["aplicados"] > 0, (
            "el cliente no aplicó ni un tick: «divergencia 0,000000» sobre un mundo "
            "vacío no dice nada del transporte"
        )
        assert sano["divergencia"] <= 1e-3, (
            f"el camino correcto diverge {sano['divergencia']:.6f} m contra el "
            f"estado del servidor en el tick que el cliente aplicó"
        )
        assert roto["divergencia"] > sano["divergencia"], (
            f"el sabotaje no diverge más que el camino sano: {roto['divergencia']} "
            f"contra {sano['divergencia']}. N5 no separa"
        )

    def test_el_brazo_degradado_no_se_confunde_con_el_sano(self) -> None:
        """El tercer sabotaje del panel: una implementación **plausible**.

        Un criterio que solo distingue el camino correcto del disparate no dice
        nada sobre los errores que de verdad se cometen.
        """
        sano = _lazo_real(base="acuse", seed=33)
        degradado = _lazo_real(base="degradada", seed=33)
        # **Sin `or`.** La primera versión aceptaba «diverge más O gasta más
        # bytes», y los bytes son justo el estadístico que N6 acaba de retirar
        # por estar invertido: un criterio no puede aprobarse con la vara que la
        # misma fase declara inválida. Se juzga por bytes **y se dice por qué**:
        # el brazo degradado no diverge —usa una base válida, solo más vieja— así
        # que lo único que empeora es lo que manda.
        assert degradado["ratio"] > sano["ratio"], (
            f"el brazo degradado es indistinguible del sano: ratio "
            f"{degradado['ratio']:.4f} contra {sano['ratio']:.4f}. Sus divergencias "
            f"son {degradado['divergencia']} y {sano['divergencia']}"
        )


class TestN6:
    """**N6 — C3 con latencia y con pérdida, y se queda SIN VEREDICTO.**

    El enunciado de la v2 decía «el delta pesa ≤85 % del completo a retraso 2 y
    con el 20 % de pérdida». Ejecutado, el criterio **está invertido en su propio
    estadístico**: el sabotaje pesa menos que el camino correcto, porque calcular
    el delta contra una base que el cliente no tiene produce paquetes más
    pequeños — precisamente por estar mal.

    Un umbral sobre bytes no puede juzgar esto, y bajarlo o subirlo no arregla el
    signo. **N6 se emite como medición sin veredicto**, con el número, igual que
    C7 en la Fase 13, y el mecanismo lo juzga N5 por divergencia.
    """

    def test_el_ratio_de_bytes_no_puede_arbitrar_y_se_publica_el_numero(self, capsys) -> None:
        sano = _lazo_real(base="acuse", seed=47, ticks=120)
        roto = _lazo_real(base="enviada", seed=47, ticks=120)
        with capsys.disabled():
            print(
                f"\nN6 - ratio de bytes delta/completo, retraso {LATENCIA_ACUSE}, "
                f"perdida {PERDIDA:.0%}, 120 ticks\n"
                f"  CORRECTO: {sano['ratio']:.4f}  (umbral heredado de C3: {N6_UMBRAL})\n"
                f"  SABOTAJE: {roto['ratio']:.4f}\n"
                f"  el sabotaje pesa {'MENOS' if roto['ratio'] < sano['ratio'] else 'mas'} "
                f"que el correcto -> SIN VEREDICTO, el separador es la divergencia (N5)"
            )
        assert roto["ratio"] < sano["ratio"], (
            f"el sabotaje ya no pesa menos que el correcto ({roto['ratio']:.4f} "
            f"contra {sano['ratio']:.4f}): el ratio de bytes vuelve a poder "
            f"arbitrar y N6 puede recuperar su umbral"
        )


class TestN7:
    """**N7 — el interés no manda lo que no se ve, tampoco en el filo.**"""

    def test_en_el_filo_no_sobra_ni_falta_ni_una_entidad(self, capsys) -> None:
        """Conjunto contra conjunto, contra el oráculo de fuerza bruta.

        Esta mitad **no cambia** respecto a C5: era correcta y sigue siéndolo. Lo
        que cambia es dónde se ejecuta.
        """
        for nombre, esquina in (("filo", False), ("esquina", True)):
            grid, clientes, xz = _escena_en_el_filo(3, esquina=esquina)
            conjunto = visible(grid, clientes, xz, radius=NORMATIVE_RADIUS)
            verdad = _por_fuerza_bruta(clientes, xz, NORMATIVE_RADIUS)
            sobran = faltan = 0
            for i, ciertas in enumerate(verdad):
                vistas = set(conjunto.for_client(i).tolist())
                sobran += len(vistas - set(ciertas.tolist()))
                faltan += len(set(ciertas.tolist()) - vistas)
            with capsys.disabled():
                print(
                    f"\nN7/{nombre} - {CLIENTES} clientes en el borde, "
                    f"{ENTIDADES:,} entidades, radio {NORMATIVE_RADIUS} m\n"
                    f"  entidades fuera del radio enviadas: {sobran}\n"
                    f"  entidades dentro del radio omitidas: {faltan}\n"
                    f"  vistas medias: {conjunto.pairs / CLIENTES:.1f}"
                )
            assert sobran == 0 and faltan == 0, f"{nombre}: {sobran} de más, {faltan} de menos"

    def test_la_media_de_vistas_casa_con_el_disco_RECORTADO(self, capsys) -> None:
        """**La mitad que el panel reescribió.**

        El ±5 % por cliente suspende al código correcto —60,0 % de los de esquina
        quedan fuera por ruido binomial— así que la puerta va sobre la **media**,
        y la predicción tiene que ser el disco **recortado por el mundo**: un
        cliente de esquina ve un cuarto de círculo, y compararlo contra el círculo
        entero suspendería a cualquier implementación correcta.
        """
        for nombre, esquina in (("filo", False), ("esquina", True)):
            grid, clientes, xz = _escena_en_el_filo(11, esquina=esquina)
            conjunto = visible(grid, clientes, xz, radius=NORMATIVE_RADIUS)
            areas = [
                _area_de_circulo_recortado(float(c[0]), float(c[1]), NORMATIVE_RADIUS, LADO)
                for c in clientes
            ]
            prediccion = float(np.mean(areas)) * NORMATIVE_DENSITY
            medido = conjunto.pairs / CLIENTES
            desvio = medido / prediccion - 1.0
            entero = expected_views(NORMATIVE_RADIUS, NORMATIVE_DENSITY)
            tolerancia = N7_TOLERANCIA_ESQUINA if esquina else N7_TOLERANCIA
            with capsys.disabled():
                print(
                    f"\nN7/{nombre} - vistas medidas contra el disco RECORTADO\n"
                    f"  medidas:   {medido:.1f} por cliente\n"
                    f"  prediccion (disco recortado): {prediccion:.1f}  "
                    f"-> desvio {desvio:+.2%}\n"
                    f"  el disco ENTERO predice {entero:.1f}: usarlo daria "
                    f"{medido / entero - 1.0:+.2%} y suspenderia al codigo correcto\n"
                    f"  banda: +-{tolerancia:.0%} (derivada de la sigma medida en 30 semillas)"
                )
            assert abs(desvio) <= tolerancia, (
                f"{nombre}: la media se desvía {desvio:+.2%} de la predicción "
                f"corregida por el borde, con una banda de ±{tolerancia:.0%}"
            )

    def test_los_tres_sabotajes_suspenden_en_el_filo(self, capsys) -> None:
        """Los dos de la Fase 13 más el que su revisión encontró.

        El tercero —la implementación **ciega en el filo**— es el que importa
        aquí: pasaba 250 tests porque el banco de la 13 no ponía a nadie cerca
        del borde.
        """
        grid, clientes, xz = _escena_en_el_filo(7, esquina=True)
        verdad = _por_fuerza_bruta(clientes, xz, NORMATIVE_RADIUS)
        ciertas = [set(v.tolist()) for v in verdad]

        def cuenta(conjunto) -> tuple[int, int]:
            sobran = faltan = 0
            for i, buenas in enumerate(ciertas):
                vistas = set(conjunto.for_client(i).tolist())
                sobran += len(vistas - buenas)
                faltan += len(buenas - vistas)
            return sobran, faltan

        sano = cuenta(visible(grid, clientes, xz, radius=NORMATIVE_RADIUS))
        infinito = cuenta(visible_all(CLIENTES, ENTIDADES))
        proximo = cuenta(visible_nearest_only(grid, clientes, xz))
        ciego = cuenta(visible_blind_at_edge(grid, clientes, xz, radius=NORMATIVE_RADIUS))
        with capsys.disabled():
            print(
                f"\nN7/sabotajes - {CLIENTES} clientes en la ESQUINA "
                f"(sobran / faltan contra fuerza bruta)\n"
                f"  camino sano:            {sano[0]:>7,} / {sano[1]:>7,}\n"
                f"  radio infinito:         {infinito[0]:>7,} / {infinito[1]:>7,}\n"
                f"  solo el mas proximo:    {proximo[0]:>7,} / {proximo[1]:>7,}\n"
                f"  CIEGO EN EL FILO:       {ciego[0]:>7,} / {ciego[1]:>7,}"
                f"   <- pasaba 250 tests"
            )
        assert sano == (0, 0)
        assert infinito[0] > 0, "el radio infinito no manda de más: revisar la escena"
        assert proximo[1] > 0, "el vecino más próximo no omite nada: revisar la escena"
        assert ciego[0] + ciego[1] > 0, (
            "la implementación ciega en el filo pasa el criterio: N7 sigue sin "
            "arbitrar y el banco no cubre el borde"
        )
