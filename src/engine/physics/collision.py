"""Colisión de círculos en XZ, vectorizada (L3).

Lo que el slice pedía: en `games/colonia` los agentes se atraviesan entre sí y
atraviesan los montones. Aquí dejan de hacerlo.

**Todo lo que este módulo prescribe está medido**, y varias prescripciones son
contraintuitivas. Se anotan donde se aplican, no aquí.

Alcance de v1, declarado: círculos en XZ, sin rotación, sin masas, sin impulsos,
sin *continuous collision*. Un agente rápido puede atravesar un obstáculo fino.

## La escala, declarada antes de implementar

El panel de diseño midió la física completa contra el presupuesto residual del
slice y la respuesta es un rango, no un sí:

| régimen | agentes | pares/frame | física p50 | available | ¿cabe? |
|---|---|---|---|---|---|
| permanente | 2.000 | 851 | 0,89 ms | 1,17 ms | sí, marginal |
| permanente | 5.000 | 3.789 | 1,98 ms | 0,88 ms | no, 2,2× |
| apelotonado | 2.000 | 19.404 | 4,30 ms | 1,17 ms | no, 3,7× |

**El coste no es función del número de agentes sino de la carga de pares por
frame**: a igual *n*, apelotonarse multiplica los pares por 22,8 y el coste por
4,8. Por eso `PhysicsStats.pares_candidatos` es el número que hay que vigilar, y
no el de agentes.
"""

from dataclasses import dataclass

import numpy as np

from engine.spatial import SpatialGrid

# Medio vecindario. Cada par de celdas vecinas aparece **una sola vez**: la
# celda propia se empareja consigo misma en triangular, y estos cuatro offsets
# cubren los ocho vecinos sin repetir ninguno. La alternativa —3×3 completo y
# filtrar `i<j` después— genera cada par dos veces y luego tira la mitad.
_OFFSETS = ((1, 0), (-1, 1), (0, 1), (1, 1))


@dataclass(slots=True, frozen=True, kw_only=True)
class PhysicsStats:
    """Los contadores del frame. **Son criterio de salida, no telemetría.**

    Las dos últimas revisiones adversariales del proyecto encontraron 26
    defectos y ninguno en el motor: todos estaban en los aparatos de medir. Y
    el panel de esta fase midió que el criterio de corrección, sin
    `pares_resueltos`, **lo pasa una física que teletransporta a los agentes
    fuera del mundo resolviendo cero pares**. Estos números son lo que
    distingue «funcionó» de «se llamó».
    """

    pares_candidatos: int = 0
    pares_evaluados: int = 0
    pares_resueltos: int = 0
    penetracion_max: float = 0.0
    desplazamiento_max: float = 0.0
    pasadas: int = 0
    # Pares exactamente coincidentes: punto fijo real del solver, la normal no
    # está definida y no se separan nunca. El docstring de §6 del diseño lo
    # prometía como campo y no existía.
    pares_coincidentes: int = 0
    cota_alcanzada: bool = False
    agentes_diferidos: int = 0
    racha_max: int = 0
    estaticos_resueltos: int = 0

    @property
    def inactiva(self) -> bool:
        """`True` si esta física no hizo nada. El instrumento del criterio D."""
        return self.pares_resueltos == 0 and self.estaticos_resueltos == 0


class CollisionWorld:
    """Broad phase + narrow phase + separación posicional, sobre rejilla uniforme.

    La rejilla es **suya y solo suya**. No se comparte con la de la IA: indexan
    cosas distintas (agentes contra recursos), con celda distinta (el diámetro
    contra ~9,8) y cadencia distinta (cada frame contra 1 de cada 8). Compartir
    instancia y que los conteos coincidan por casualidad hace que `nearest`
    devuelva el objetivo equivocado en el 91–97 % de las consultas, en silencio.
    """

    __slots__ = (
        "_acc_x",
        "_acc_z",
        "_cap",
        "_cuantos",
        "_est_centros",
        "_est_conteo",
        "_est_gen",
        "_est_items",
        "_est_radio",
        "_grid",
        "_grid_est",
        "_nativo",
        "_racha",
        "_rng",
        "_rot",
        "_static_start",
        "cota_pares",
        "diametro",
        "grid",
        "pasadas",
        "radio",
        "tolerancia",
    )

    def __init__(
        self,
        *,
        origin: tuple[float, float],
        extent: tuple[float, float],
        radio: float,
        capacidad: int,
        cota_pares: int,
        pasadas: int = 3,
        tolerancia: float | None = None,
        semilla: int = 0,
        nativo: bool | None = None,
    ) -> None:
        if radio <= 0:
            raise ValueError(f"radio={radio}: debe ser positivo")
        if pasadas < 1:
            raise ValueError(f"pasadas={pasadas}: al menos una")
        self.radio = float(radio)
        self.diametro = 2.0 * float(radio)
        self.pasadas = int(pasadas)
        # La tolerancia se expresa en **fracción del diámetro**, no en metros:
        # el residuo escala con el tamaño del agente, y un umbral absoluto
        # significa cosas distintas según el radio.
        self.tolerancia = float(tolerancia) if tolerancia is not None else 0.02 * self.diametro
        self.cota_pares = int(cota_pares)
        # `cell_size` = diámetro de contacto, **nunca menor**. Con celda más
        # fina el vecindario de 3×3 deja de contener todos los contactos y el
        # residuo mesetea en 0,38–0,51 del diámetro haga las pasadas que haga:
        # es un fallo silencioso que parece «la relajación no converge».
        self.grid = SpatialGrid(origin=origin, extent=extent, cell_size=self.diametro)
        self._grid = self.grid
        # Preasignado y reutilizado (Constitución §5). `_cuantos` guarda, por
        # slot, cuántos pares genera cada agente en cada uno de los cinco
        # barridos: hace falta ANTES de expandir para poder aplicar la cota.
        self._cuantos = np.zeros((1 + len(_OFFSETS), capacidad), dtype=np.int64)
        self._acc_x = np.zeros(capacidad, dtype=np.float32)
        self._acc_z = np.zeros(capacidad, dtype=np.float32)
        self._racha = np.zeros(capacidad, dtype=np.int32)
        self._cap = capacidad
        # Rejilla de estáticos: se crea a la primera llamada con estáticos,
        # porque su tamaño de celda depende del radio del obstáculo y ese lo
        # trae el llamante, no el constructor.
        self._grid_est = None
        self._est_gen = None
        self._est_radio = None
        self._est_centros = None
        self._est_conteo = None
        self._static_start = None
        self._est_items = None
        self._rot = 0
        self._rng = np.random.default_rng(semilla)
        # --- Nivel C: el camino nativo, si lo hay y si se quiere -------------
        #
        # `nativo=None` es «úsalo si está»; `True` lo exige y `False` lo prohíbe.
        # El camino de numpy de este mismo fichero **sigue siendo la referencia
        # y el test** (ADR-0002, requisito que la enmienda 1 no relaja): no es
        # código muerto, es el oráculo contra el que el criterio C3 compara.
        self._nativo = None
        if nativo is not False:
            from engine.native import available, reason

            if available():
                from engine.native.colision import NativeCollision

                self._nativo = NativeCollision(
                    capacity=capacidad,
                    cells_x=self._grid.cells_x,
                    cells_z=self._grid.cells_z,
                )
            elif nativo is True:
                # Pedido explícitamente y no está: eso es un error de
                # instalación, no una degradación silenciosa.
                raise RuntimeError(f"se exigió el camino nativo y {reason()}")

    # -- broad phase ---------------------------------------------------------

    def _conteos(self, n: int) -> np.ndarray:
        """Cuántos pares genera cada slot, por barrido. **Sin expandir nada.**

        Esto es la mitad del criterio E. La cota de pares se evalúa aquí —dos
        `bincount` que la rejilla ya calculó, más una suma— y es **exacta**:
        coincide con el número de pares materializados, verificado en 12 escenas
        y 5 escalas. Una cota evaluada solo sobre los pares intra-celda ve el
        13 % del total bajo estampida y deja pasar la explosión entera.
        """
        grid = self._grid
        counts, start = grid.counts, grid.start
        cuantos = self._cuantos[:, :n]
        # Celda de cada slot, en **O(n)**. La forma natural
        # —`np.repeat(arange(n_cells), conteo)`— es O(celdas) y no depende del
        # número de agentes: con celda igual al diámetro, el mundo del slice
        # tiene 57.600 celdas contra 2.000 agentes, y ese suelo era la partida
        # dominante del frame (3,68 ms, la mayor parte sin ser pares).
        celda_slot = grid.cell_of_point[grid.order]
        rango = np.arange(n, dtype=np.int64) - start[celda_slot]
        # Barrido 0: la celda propia, en triangular. Cada slot se empareja con
        # los que van DESPUÉS de él en su celda, así que ningún par se repite.
        np.subtract(counts[celda_slot] - 1, rango, out=cuantos[0])
        cx = celda_slot % grid.cells_x
        cz = celda_slot // grid.cells_x
        for k, (dx, dz) in enumerate(_OFFSETS, start=1):
            vx = cx + dx
            vz = cz + dz
            dentro = (vx >= 0) & (vx < grid.cells_x) & (vz >= 0) & (vz < grid.cells_z)
            vecina = np.where(dentro, vz * grid.cells_x + vx, 0)
            np.copyto(cuantos[k], np.where(dentro, counts[vecina], 0))
        return cuantos

    def _expandir(self, n: int, cuantos: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Materializa la lista de pares. Expansión **por agente**, O(n).

        No por celda. La formulación que recorre las celdas ocupadas en cada
        offset cuesta entre 1,8× y 19× más —a 20.000 agentes, 11,9 ms contra
        0,9— y es la que parece natural porque la rejilla está indexada por
        celda. El objetivo no es «sin bucles»: el bucle de cinco barridos que
        hay aquí es acotado y **más rápido** que cualquier formulación que los
        aplane (0,39–0,81× medido).
        """
        grid = self._grid
        order, start = grid.order, grid.start
        celda_slot = grid.cell_of_point[order]
        cx = celda_slot % grid.cells_x
        cz = celda_slot // grid.cells_x
        slots = np.arange(n, dtype=np.int64)
        trozos_a: list[np.ndarray] = []
        trozos_b: list[np.ndarray] = []
        for k in range(1 + len(_OFFSETS)):
            c = cuantos[k]
            total = int(c.sum())
            if total == 0:
                continue
            base = np.cumsum(c) - c
            desp = np.arange(total, dtype=np.int64) - np.repeat(base, c)
            a_slot = np.repeat(slots, c)
            if k == 0:
                # Celda propia: los compañeros son los slots inmediatamente
                # posteriores, porque `orden` los dejó contiguos.
                b_slot = np.repeat(slots + 1, c) + desp
            else:
                dx, dz = _OFFSETS[k - 1]
                vecina = (cz + dz) * grid.cells_x + (cx + dx)
                # `c` ya vale 0 donde la vecina cae fuera, así que `repeat` no
                # materializa nada de esas filas y el índice no llega a usarse.
                b_slot = np.repeat(start[np.clip(vecina, 0, grid.n_cells - 1)], c) + desp
            trozos_a.append(order[a_slot])
            trozos_b.append(order[b_slot])
        if not trozos_a:
            vacio = np.empty(0, dtype=np.int32)
            return vacio, vacio
        return np.concatenate(trozos_a), np.concatenate(trozos_b)

    def _aplicar_cota(self, n: int, cuantos: np.ndarray) -> tuple[int, int, int]:
        """Recorta a la cota **antes de expandir**, y de forma NO absorbente.

        El fallback de la consulta espacial de la Fase 6 era un estado
        absorbente y mató la colonia en el frame 1213 de 2.500 con la
        conservación intacta. Aquí el descarte rota sobre la **identidad del
        agente**, no sobre su posición en la lista: `orden` se reordena cada
        frame, así que una ventana indexada por posición no acota la racha de
        nadie —medido, deja a un agente sin atender 150–225 frames seguidos—
        mientras que rotar por identidad la acota en `ceil(total/cota)`.
        """
        order = self._grid.order
        por_slot = cuantos.sum(axis=0)
        total = int(por_slot.sum())
        racha = self._racha[:n]
        if total <= self.cota_pares:
            racha[:] = 0
            return total, total, 0

        # Coste por agente, en espacio de agente (no de slot): es lo que hace
        # que la rotación sea estable entre frames.
        por_agente = np.zeros(n, dtype=np.int64)
        por_agente[order] = por_slot
        rot = self._rot % n
        rotado = np.arange(n, dtype=np.int64)
        rotado += rot
        np.mod(rotado, n, out=rotado)
        acumulado = np.cumsum(por_agente[rotado])
        atendidos = rotado[acumulado <= self.cota_pares]
        servido = np.zeros(n, dtype=bool)
        servido[atendidos] = True
        # Quien no entra este frame entra el siguiente: la ventana avanza
        # exactamente por donde se quedó.
        self._rot = (rot + len(atendidos)) % n if len(atendidos) else (rot + 1) % n
        diferidos = n - int(servido.sum())
        racha[~servido] += 1
        racha[servido] = 0
        cuantos *= servido[order]
        return total, int(cuantos.sum()), diferidos

    # -- el paso -------------------------------------------------------------

    def _step_nativo(self, pos: np.ndarray, *, radio_estatico: float | None) -> PhysicsStats:
        """El mismo paso, resuelto por el kernel nativo.

        Tres diferencias con el camino de numpy, y las tres se publican en vez
        de esconderse:

        1. **No hay cota de pares.** El kernel no materializa la lista, así que
           no hay nada que acotar: `cota_alcanzada` sale `False` y
           `agentes_diferidos` 0 **siempre**. En los frames en que numpy habría
           acotado, los dos caminos divergen — numpy difiere agentes y este los
           resuelve todos. Es una mejora, pero es un cambio de comportamiento y
           así se declara.
        2. **`pares_evaluados` es `pares_candidatos`**, por lo mismo.
        3. **La racha no se cuenta**: era el instrumento de la cota.

        Los estáticos siguen resolviéndose en numpy: son otra rejilla y otro
        problema, y moverlos sin criterio propio sería colar trabajo.
        """
        n = len(pos)
        # **N2.** Aquí había un `ascontiguousarray` para vistas no contiguas, y
        # era un no-operativo silencioso: el kernel resolvía sobre la copia, la
        # copia se descartaba al volver y `pos` no se movía, con los contadores
        # publicando el trabajo del camino bueno. Medido con n=800 sobre
        # `(n,4)[:, :3]`: numpy 668 agentes movidos, nativo **0**, `resueltos`
        # idéntico en los dos. `PhysicsStats.inactiva` tampoco lo veía, porque
        # mira pares resueltos y no desplazamiento.
        #
        # No se sustituye por un `raise`: el kernel sabe leer con stride desde
        # el subsistema 17 y ahora el envoltorio se lo dice. Se resuelve **en su
        # sitio**, que es lo que promete el docstring de `step`.
        st = self._nativo.resolver(
            pos[:n],
            origin=self._grid.origin,
            cell_size=self._grid.cell_size,
            diametro=self.diametro,
            pasadas=self.pasadas,
        )
        pen_max = st["penetracion_max"]
        est_resueltos = 0
        if radio_estatico is not None and self._est_gen is not None:
            est_resueltos, pen_est = self._resolver_estaticos(pos, radio_estatico)
            pen_max = max(pen_max, pen_est)
        return PhysicsStats(
            pares_candidatos=st["candidatos"],
            pares_evaluados=st["candidatos"],
            pares_resueltos=st["resueltos"],
            penetracion_max=pen_max,
            desplazamiento_max=st["desplazamiento_max"],
            pasadas=st["pasadas"],
            pares_coincidentes=st["coincidentes"],
            cota_alcanzada=False,
            agentes_diferidos=0,
            racha_max=0,
            estaticos_resueltos=est_resueltos,
        )

    def step(
        self,
        pos: np.ndarray,
        *,
        radio_estatico: float | None = None,
        inv_mass: np.ndarray | None = None,
    ) -> PhysicsStats:
        """Resuelve las colisiones sobre `pos` (n, 3), en su sitio.

        Devuelve los contadores del frame. **Léelos**: son lo único que
        distingue esta función de una que no hace nada.

        `inv_mass` es `(n,)` de masas inversas (subsistema 22): la corrección de
        cada par se reparte `w_i/(w_i+w_j)`, y un cuerpo con `w = 0` no se mueve.
        Sin él, el reparto es mitad y mitad — que es el caso `w_i = w_j` y por
        tanto no un caso aparte.

        **Pasar masas fuerza el camino de numpy**, y se dice aquí en vez de
        degradar en silencio: el kernel nativo del subsistema 17 reparte 50/50
        dentro del bucle en C y no recibe pesos. La colonia no pasa masas, así
        que el criterio C1 conserva su camino nativo; un juego que las use paga
        el precio de numpy y lo sabe.
        """
        n = len(pos)
        if n == 0:
            return PhysicsStats()
        if n > self._cap:
            raise ValueError(f"n={n} supera la capacidad declarada {self._cap}")
        if inv_mass is not None:
            inv_mass = np.asarray(inv_mass, dtype=np.float32)
            if len(inv_mass) != n:
                raise ValueError(f"inv_mass de {len(inv_mass)} contra {n} cuerpos")
        if self._nativo is not None and inv_mass is None:
            return self._step_nativo(pos, radio_estatico=radio_estatico)
        xz = pos[:, ::2]  # vista, no copia: columnas x y z
        self._grid.rebuild(xz)
        cuantos = self._conteos(n)
        candidatos, tras_cota, diferidos = self._aplicar_cota(n, cuantos)
        i, j = self._expandir(n, cuantos)

        d2_limite = np.float32(self.diametro * self.diametro)
        acc_x = self._acc_x[:n]
        acc_z = self._acc_z[:n]
        pen_max = 0.0
        desp_max = 0.0
        resueltos = 0
        coincidentes = 0
        pasadas = 0
        px = pos[:, 0]
        pz = pos[:, 2]
        for _ in range(self.pasadas):
            pasadas += 1
            dx = px[j] - px[i]
            dz = pz[j] - pz[i]
            d2 = dx * dx + dz * dz
            contacto = d2 < d2_limite
            if not contacto.any():
                # Corte temprano. Ahorra 19–48 % en los frames tranquilos, que
                # son la mayoría en régimen permanente.
                break
            ci = i[contacto]
            cj = j[contacto]
            dist = np.sqrt(d2[contacto], dtype=np.float32)
            pen = np.float32(self.diametro) - dist
            pen_max = max(pen_max, float(pen.max()))
            # Dos agentes exactamente coincidentes son un punto fijo del solver:
            # la normal no está definida y no se separan nunca. Se cuentan
            # aparte (criterio D) y no se inventa una normal que nadie ha
            # medido; con la regla de movimiento del slice no ocurre.
            seguro = dist > np.float32(1e-6)
            # El reparto de la corrección entre los dos cuerpos del par. Sin
            # masas es 0,5 y 0,5; con masas es `w/(w_i+w_j)`, que **coincide**
            # con 0,5 cuando los dos pesan igual — o sea que no son dos caminos
            # sino uno parametrizado, y por eso el caso sin masas sigue siendo
            # bit a bit el de antes (el escalar 0,5 se aplica igual).
            if inv_mass is None:
                escala = np.zeros_like(dist)
                np.divide(pen * np.float32(0.5), dist, out=escala, where=seguro)
                cx = (dx[contacto] * escala).astype(np.float32)
                cz_ = (dz[contacto] * escala).astype(np.float32)
                fi = fj = None
                mov = seguro
            else:
                # **S22-4.** Una masa inversa negativa se lee como cero, igual
                # que en `motion.integrate` (`motion.py:101`): es un dato
                # corrupto, y el solver no puede repartir una corrección entre
                # un cuerpo que empuja y otro que tira. Sin esto, `w=[1,-0,5]`
                # da `suma=0,5 > 0`, `fi=2` y `fj=-1`: el par se separa **y** su
                # centro salta 0,6 m de la nada, medido, y se queda ahí. El
                # `maximum` escribe sobre la copia que ya hace el indexado, así
                # que no asigna nada nuevo en el camino caliente.
                wi = inv_mass[ci]
                wj = inv_mass[cj]
                np.maximum(wi, np.float32(0.0), out=wi)
                np.maximum(wj, np.float32(0.0), out=wj)
                suma = wi + wj
                # Dos cuerpos inmóviles no se separan: la corrección no tiene a
                # quién repartirse. Dividir sin esta guarda daría 0/0 y un NaN
                # que viaja a `pos` y no vuelve — el modo de fallo más caro que
                # tiene este solver, porque contamina el estado y no lanza.
                mov = seguro & (suma > np.float32(0.0))
                unidad = np.zeros_like(dist)
                np.divide(pen, dist, out=unidad, where=mov)
                fi = np.zeros_like(dist)
                fj = np.zeros_like(dist)
                np.divide(wi, suma, out=fi, where=mov)
                np.divide(wj, suma, out=fj, where=mov)
                cx = (dx[contacto] * unidad).astype(np.float32)
                cz_ = (dz[contacto] * unidad).astype(np.float32)
            # **S22-2.** `resueltos` cuenta los que SE SEPARAN, no los que se
            # miran, y con masas «separarse» es `mov` y no `seguro`: dos cuerpos
            # de masa infinita en contacto no se mueven y no son un par resuelto.
            # La rama de masas reintrodujo exactamente el modo de fallo que este
            # contador existe para cerrar — medido, 800 props con w=0 solapados
            # publicaban `pares_resueltos=2397` con `desplazamiento_max=0,0` e
            # `inactiva=False`, mientras `penetracion_residual` daba 799 pares
            # sobre tolerancia. La física era correcta; el instrumento mentía.
            resueltos += int(mov.sum())
            coincidentes += int(len(ci) - seguro.sum())
            acc_x[:] = 0.0
            acc_z[:] = 0.0
            # `np.add.at` **1-D y con los dtypes casados**. Las dos formas malas
            # están medidas y una sale sola en este motor: la forma `(n,2)` de
            # golpe cuesta 2,2–8,8×, y mezclar destino float32 con pesos
            # float64 —lo que pasa si un escalar de Python se cuela en el
            # cálculo— cuesta 8,9–40,7×. El `.astype(np.float32)` de arriba no
            # es cosmético: es lo que evita ese factor 40.
            if fi is None:
                np.add.at(acc_x, ci, -cx)
                np.add.at(acc_x, cj, cx)
                np.add.at(acc_z, ci, -cz_)
                np.add.at(acc_z, cj, cz_)
            else:
                np.add.at(acc_x, ci, (-cx * fi).astype(np.float32))
                np.add.at(acc_x, cj, (cx * fj).astype(np.float32))
                np.add.at(acc_z, ci, (-cz_ * fi).astype(np.float32))
                np.add.at(acc_z, cj, (cz_ * fj).astype(np.float32))
            desp_max = max(desp_max, float(np.abs(acc_x).max()), float(np.abs(acc_z).max()))
            px += acc_x
            pz += acc_z

        est_resueltos = 0
        if radio_estatico is not None and self._est_gen is not None:
            est_resueltos, pen_est = self._resolver_estaticos(pos, radio_estatico, inv_mass)
            pen_max = max(pen_max, pen_est)

        return PhysicsStats(
            pares_candidatos=candidatos,
            pares_evaluados=tras_cota,
            pares_resueltos=resueltos,
            penetracion_max=pen_max,
            desplazamiento_max=desp_max,
            pasadas=pasadas,
            pares_coincidentes=coincidentes,
            cota_alcanzada=candidatos > self.cota_pares,
            agentes_diferidos=diferidos,
            racha_max=int(self._racha[:n].max()) if n else 0,
            estaticos_resueltos=est_resueltos,
        )

    @property
    def tiene_estaticos(self) -> bool:
        """Si ya se declararon obstáculos. El juego lo consulta para no
        redeclararlos cada frame, y es API pública porque el test de frontera
        motor/juego —con razón— prohíbe que el juego mire dentro."""
        return self._est_gen is not None

    def set_estaticos(self, centers_xz: np.ndarray, radio_estatico: float) -> int:
        """Declara los obstáculos inmóviles. **Se llama cuando cambian, no cada frame.**

        Es explícito a propósito. La primera versión intentaba detectar el cambio
        sola, con `id(centros)` como firma, y eso es exactamente tan frágil como
        suena: el llamante natural pasa una **vista nueva** en cada frame
        (`montones[:, ::2]`), así que la firma cambiaba siempre, el índice se
        recalculaba siempre, y el frame de física pasó de 2,6 a 12,6 ms — 5×
        peor por una optimización. Una invalidación que el llamante no controla
        es una invalidación que no funciona.

        Devuelve cuántas entradas ocupa el índice dilatado, que es lo que hay
        que vigilar si algún día los estáticos dejan de ser pocos.
        """
        n_est = len(centers_xz)
        if n_est == 0:
            self._est_gen = None
            return 0
        suma_radios = float(self.radio + radio_estatico)
        if self._grid_est is None or self._grid_est.cell_size != suma_radios:
            self._grid_est = SpatialGrid(
                origin=self.grid.origin,
                extent=(
                    self.grid.cells_x * self.grid.cell_size,
                    self.grid.cells_z * self.grid.cell_size,
                ),
                cell_size=suma_radios,
            )
        self._est_centros = np.ascontiguousarray(centers_xz, dtype=np.float32)
        self._grid_est.rebuild(self._est_centros)
        self._dilatar_estaticos()
        self._est_gen = n_est
        # Se guarda el radio con el que se construyó el índice. `step` lo recibía
        # otra vez por su cuenta y **nada comprobaba que coincidieran**: con
        # set=0,5 y step=3,0 el agente atravesaba el obstáculo y la física
        # publicaba «cero estáticos resueltos».
        self._est_radio = float(radio_estatico)
        return len(self._est_items)

    def _dilatar_estaticos(self) -> None:
        """Precalcula, por celda, **todos los estáticos de su vecindario 3×3**.

        Los estáticos no se mueven, así que recorrer nueve offsets en cada frame
        es pagar nueve veces por una respuesta que no cambia: medido, 2,14 de
        los 4,76 ms del frame a 2.000 agentes y 800 montones, y ninguno de esos
        milisegundos era trabajo nuevo. Se dilata una vez —O(celdas + entradas)—
        y el frame hace **un solo barrido**.

        El precio es memoria: cada estático aparece en las nueve celdas que lo
        pueden ver. Con 800 montones son ~7.200 entradas, y ese número está en
        `estaticos_dilatados` por si algún día deja de ser barato.
        """
        grid = self._grid_est
        n_c = grid.n_cells
        celdas = np.arange(n_c, dtype=np.int64)
        cx = celdas % grid.cells_x
        cz = celdas // grid.cells_x
        vecinas = []
        conteo_dil = np.zeros(n_c, dtype=np.int64)
        for dz in (-1, 0, 1):
            for dx in (-1, 0, 1):
                vx = cx + dx
                vz = cz + dz
                dentro = (vx >= 0) & (vx < grid.cells_x) & (vz >= 0) & (vz < grid.cells_z)
                v = np.where(dentro, vz * grid.cells_x + vx, 0)
                cuantos = np.where(dentro, grid.counts[v], 0).astype(np.int64)
                vecinas.append((v, cuantos))
                conteo_dil += cuantos
        dilated_start = np.zeros(n_c + 1, dtype=np.int64)
        np.cumsum(conteo_dil, out=dilated_start[1:])
        items = np.empty(int(dilated_start[-1]), dtype=np.int64)
        cursor = dilated_start[:-1].copy()
        for v, cuantos in vecinas:
            total = int(cuantos.sum())
            if total == 0:
                continue
            base = np.cumsum(cuantos) - cuantos
            desp = np.arange(total, dtype=np.int64) - np.repeat(base, cuantos)
            destino = np.repeat(cursor, cuantos) + desp
            items[destino] = grid.order[np.repeat(grid.start[v], cuantos) + desp]
            cursor += cuantos
        self._est_conteo = conteo_dil
        self._static_start = dilated_start
        self._est_items = items

    def _pares_contra_estaticos(self, xz: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Pares (agente, estático) leyendo **una sola celda** por agente.

        La celda ya trae dilatado su vecindario, así que aquí no hay bucle de
        offsets: es una expansión por agente y se acabó.
        """
        grid = self._grid_est
        n = len(xz)
        cx = ((xz[:, 0] - grid.origin[0]) / grid.cell_size).astype(np.int64)
        cz = ((xz[:, 1] - grid.origin[1]) / grid.cell_size).astype(np.int64)
        np.clip(cx, 0, grid.cells_x - 1, out=cx)
        np.clip(cz, 0, grid.cells_z - 1, out=cz)
        celda = cz * grid.cells_x + cx
        cuantos = self._est_conteo[celda]
        total = int(cuantos.sum())
        if total == 0:
            vacio = np.empty(0, dtype=np.int64)
            return vacio, vacio
        base = np.cumsum(cuantos) - cuantos
        desp = np.arange(total, dtype=np.int64) - np.repeat(base, cuantos)
        filas = np.repeat(np.arange(n, dtype=np.int64), cuantos)
        cols = self._est_items[np.repeat(self._static_start[celda], cuantos) + desp]
        return filas, cols

    def _resolver_estaticos(
        self,
        pos: np.ndarray,
        radio_estatico: float,
        inv_mass: np.ndarray | None = None,
    ) -> tuple[int, float]:
        """Agentes contra obstáculos inmóviles. **Solo se mueve el agente.**

        La aritmética no es la misma que entre agentes: el empuje es **completo**
        y no medio, porque el otro lado no cede. Por eso este camino existe
        aparte y no reutiliza el de arriba.

        **S22-3.** `inv_mass` llegaba hasta el bucle agente-agente y no hasta
        aquí, así que un cuerpo con `w = 0` —o sea, declarado inamovible— cedía
        el empuje **entero** contra un obstáculo. Medido: un cuerpo único con
        `inv_mass=[0.0]` contra un estático en x=0,6 pasaba de `pos_x = 0,0` a
        **−0,4000000059604645**, exactamente como si pesara 1. Un cuerpo con
        masa infinita que los obstáculos empujan no es una aproximación: es lo
        contrario de lo que la palabra significa.

        Ninguna lente del panel midió este caso, y la primera implementación lo
        pagó: fuerza bruta densa sobre la suposición de que «los estáticos son
        decenas». En el slice son **800 montones** contra 2.000 agentes, o sea
        1,6 millones de entradas materializadas por frame, y el `sim` del slice
        se fue de 1,83 a 38,3 ms. Va sobre rejilla propia, reconstruida solo
        cuando los estáticos cambian —no se mueven— y por eso su `rebuild` no
        entra en el coste del frame.
        """
        if self._est_gen is None or len(pos) == 0:
            return 0, 0.0
        if abs(radio_estatico - self._est_radio) > 1e-9:
            raise ValueError(
                f"radio_estatico={radio_estatico} no coincide con el declarado en "
                f"set_estaticos ({self._est_radio}): el indice esta construido para otro radio"
            )
        suma_radios = np.float32(self.radio + radio_estatico)
        fa, fe = self._pares_contra_estaticos(pos[:, ::2])
        if len(fa) == 0:
            return 0, 0.0
        centros = self._est_centros
        dx = pos[fa, 0] - centros[fe, 0]
        dz = pos[fa, 2] - centros[fe, 1]
        d2 = dx * dx + dz * dz
        choca = d2 < (suma_radios * suma_radios)
        if not choca.any():
            return 0, 0.0
        fa = fa[choca]
        dist = np.sqrt(d2[choca], dtype=np.float32)
        pen = suma_radios - dist
        seguro = dist > np.float32(1e-6)
        if inv_mass is not None:
            # `w <= 0` es inmóvil y `w < 0` es dato corrupto: los dos se leen
            # como «este cuerpo no cede», igual que arriba y que en `motion`. No
            # se escala por `w`: el empuje contra un estático es completo o no
            # es, porque el otro lado no reparte nada. Escalarlo por `w` haría
            # que un cuerpo ligero se hundiera en la roca, que es peor.
            seguro = seguro & (inv_mass[fa] > np.float32(0.0))
        escala = np.zeros_like(dist)
        np.divide(pen, dist, out=escala, where=seguro)
        acc_x = self._acc_x[: len(pos)]
        acc_z = self._acc_z[: len(pos)]
        acc_x[:] = 0.0
        acc_z[:] = 0.0
        np.add.at(acc_x, fa, (dx[choca] * escala).astype(np.float32))
        np.add.at(acc_z, fa, (dz[choca] * escala).astype(np.float32))
        pos[:, 0] += acc_x
        pos[:, 2] += acc_z
        # `seguro.sum()` y no `len(fa)`, por lo mismo que S22-2 arriba: lo que se
        # publica es lo que se separó. Sin masas los dos números coinciden salvo
        # en el caso coincidente.
        return int(seguro.sum()), float(pen.max())

    # -- verificación --------------------------------------------------------

    def penetracion_residual(self, pos: np.ndarray) -> tuple[float, int]:
        """El verificador **barato** del criterio D: reutiliza la lista de pares.

        Cuesta el 2,4–9,5 % del paso, contra duplicarlo si se reconstruye una
        broad phase nueva. La equivalencia con el verificador honesto se midió
        —coincidieron en 180/180 frames— y vale mientras `cell_size` ≥ diámetro
        y el desplazamiento por pasada ≤ radio. Un verificador que duplica el
        frame acaba apagado, y un criterio apagado no mide nada.
        """
        n = len(pos)
        if n == 0:
            return 0.0, 0
        xz = pos[:, ::2]
        self._grid.rebuild(xz)
        cuantos = self._conteos(n)
        i, j = self._expandir(n, cuantos)
        if len(i) == 0:
            return 0.0, 0
        dx = pos[j, 0] - pos[i, 0]
        dz = pos[j, 2] - pos[i, 2]
        dist = np.sqrt(dx * dx + dz * dz, dtype=np.float32)
        pen = np.float32(self.diametro) - dist
        sobre = pen > self.tolerancia
        return (float(pen.max()) if len(pen) else 0.0), int(np.count_nonzero(sobre))

    def penetracion_honesta(self, pos: np.ndarray, *, muestra: int = 4096) -> tuple[float, int]:
        """El verificador **independiente**, que no comparte código con nada.

        Existe por un defecto que el sabotaje de esta misma fase encontró el
        primer día: `penetracion_residual` reutiliza la broad phase, así que una
        broad phase corrompida **ciega a su propio verificador**. Con los pares
        forzados a cero, el verificador barato publicaba 0,0 de penetración y
        cero pares sobre tolerancia — o sea, la corrupción firmaba su propio
        certificado.

        Aquí no hay rejilla, ni `_expandir`, ni `_conteos`: fuerza bruta O(m²)
        sobre una muestra aleatoria de `muestra` agentes. Es caro y por eso no
        corre cada frame; corre lo bastante para que un camino corrupto no pueda
        esconderse una corrida entera. **Un verificador que comparte camino con
        lo verificado no es un verificador.**
        """
        n = len(pos)
        if n < 2:
            return 0.0, 0
        # `self._rng`, no un RNG literal recreado en cada llamada: con semilla
        # fija el verificador tiene un **punto ciego determinista**, y la
        # revisión colocó un par catastrófico en dos índices que la muestra no
        # elige nunca — el honesto publicó 0,97 donde el barato veía 1,00.
        idx = np.arange(n) if n <= muestra else self._rng.choice(n, muestra, False)
        x = pos[idx, 0].astype(np.float64)
        z = pos[idx, 2].astype(np.float64)
        dx = x[:, None] - x[None, :]
        dz = z[:, None] - z[None, :]
        d2 = dx * dx + dz * dz
        np.fill_diagonal(d2, np.inf)
        pen = self.diametro - np.sqrt(d2)
        # Un NaN en `pos` hacía que TODO saliera NaN y que `pen > tolerancia`
        # fuera False en todas partes: el verificador publicaba «cero pares
        # sobre tolerancia» con el mundo entero corrompido, y el test de
        # separación pasaba. Los no finitos se cuentan como violación.
        no_finitos = int(np.count_nonzero(~np.isfinite(x) | ~np.isfinite(z)))
        if no_finitos:
            return float("inf"), no_finitos
        peor = float(pen.max())
        # `//2` porque la matriz cuenta cada par dos veces.
        return peor, int(np.count_nonzero(pen > self.tolerancia)) // 2
