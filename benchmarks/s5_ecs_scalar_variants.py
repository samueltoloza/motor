# Microbenchmark: coste real de la ruta escalar del ECS v1 (world.iter) en CPython 3.14
# Escenario: 5.000 entidades, columnas float32 numpy, workload representativo:
#   por entidad: leer health, comparar; si < 0.25 -> pos.x += 0.9 ; acumular pos.y
# Se mide ns/entidad por variante + micro-costes sueltos.
import gc
import statistics
import sys
from time import perf_counter

import numpy as np

N = 5000
REPS = 300
THRESH = 0.25
rng = np.random.default_rng(42)


def bench_pass(fn, reps=REPS, warmup=20):
    for _ in range(warmup):
        fn()
    gc.disable()
    times = []
    try:
        for _ in range(reps):
            t0 = perf_counter()
            fn()
            t1 = perf_counter()
            times.append(t1 - t0)
    finally:
        gc.enable()
    times.sort()
    med = statistics.median(times)
    p99 = times[min(len(times) - 1, int(len(times) * 0.99))]
    return med, p99


def report(name, med, p99, per=N):
    print(
        f"{name:58s} med={med * 1e6:9.1f} us  p99={p99 * 1e6:9.1f} us  "
        f"med/ent={med / per * 1e9:8.1f} ns  p99/ent={p99 / per * 1e9:8.1f} ns"
    )


# ---------------------------------------------------------------- tablas
class Table:
    __slots__ = ("count", "entities", "health", "pos_x", "pos_y", "pos_z")

    def __init__(self, n, base_ent):
        self.pos_x = rng.random(n).astype(np.float32)
        self.pos_y = rng.random(n).astype(np.float32)
        self.pos_z = rng.random(n).astype(np.float32)
        self.health = rng.random(n).astype(np.float32)
        self.count = n
        self.entities = list(range(base_ent, base_ent + n))  # lista Python de ids


def make_tables(counts):
    tabs, base = [], 0
    for c in counts:
        tabs.append(Table(c, base))
        base += c
    return tabs


TABLES_1 = make_tables([N])  # 1 tabla x 5000
TABLES_10 = make_tables([N // 10] * 10)  # 10 tablas x 500 (fragmentado)

# snapshot para restaurar y que el % de escrituras no cambie entre pasadas
SNAP_1 = [t.pos_x.copy() for t in TABLES_1]
SNAP_10 = [t.pos_x.copy() for t in TABLES_10]


def restore():
    for t, s in zip(TABLES_1, SNAP_1, strict=False):
        t.pos_x[:] = s
    for t, s in zip(TABLES_10, SNAP_10, strict=False):
        t.pos_x[:] = s


# ------------------------------------ baseline: objetos Python puros (fase 1: ~362 ns sostenido)
class Ent:
    __slots__ = ("health", "x", "y", "z")

    def __init__(self, x, y, z, h):
        self.x = x
        self.y = y
        self.z = z
        self.health = h


PY_ENTS = [
    Ent(float(a), float(b), float(c), float(h))
    for a, b, c, h in zip(
        TABLES_1[0].pos_x, TABLES_1[0].pos_y, TABLES_1[0].pos_z, TABLES_1[0].health, strict=False
    )
]


def run_baseline_pyobj():
    total = 0.0
    for e in PY_ENTS:
        if e.health < THRESH:
            e.x = e.x + 0.9
        total += e.y
    return total


# ------------------------------- (a) proxy __slots__ + property por campo (self._t.col[self._r])
class PosProxyA:
    __slots__ = ("_r", "_t")

    def __init__(self, t, r):
        self._t = t
        self._r = r

    @property
    def x(self):
        return self._t.pos_x[self._r]

    @x.setter
    def x(self, v):
        self._t.pos_x[self._r] = v

    @property
    def y(self):
        return self._t.pos_y[self._r]

    @property
    def z(self):
        return self._t.pos_z[self._r]


class HealthProxyA:
    __slots__ = ("_r", "_t")

    def __init__(self, t, r):
        self._t = t
        self._r = r

    @property
    def value(self):
        return self._t.health[self._r]


def iter_a(tables):
    for t in tables:
        ents = t.entities
        for r in range(t.count):
            yield ents[r], PosProxyA(t, r), HealthProxyA(t, r)


def run_a(tables=TABLES_1):
    total = 0.0
    for _e, pos, h in iter_a(tables):
        if h.value < THRESH:
            pos.x = pos.x + 0.9
        total += pos.y
    return total


# ------------------------------------------- (b) proxy con columnas pre-ligadas (sin hop por _t)
class PosProxyB:
    __slots__ = ("_r", "_x", "_y", "_z")

    def __init__(self, x, y, z, r):
        self._x = x
        self._y = y
        self._z = z
        self._r = r

    @property
    def x(self):
        return self._x[self._r]

    @x.setter
    def x(self, v):
        self._x[self._r] = v

    @property
    def y(self):
        return self._y[self._r]


class HealthProxyB:
    __slots__ = ("_r", "_v")

    def __init__(self, v, r):
        self._v = v
        self._r = r

    @property
    def value(self):
        return self._v[self._r]


def iter_b(tables):
    for t in tables:
        px, py, pz, hv, ents = t.pos_x, t.pos_y, t.pos_z, t.health, t.entities
        for r in range(t.count):
            yield ents[r], PosProxyB(px, py, pz, r), HealthProxyB(hv, r)


def run_b(tables=TABLES_1):
    total = 0.0
    for _e, pos, h in iter_b(tables):
        if h.value < THRESH:
            pos.x = pos.x + 0.9
        total += pos.y
    return total


# ------------------------------------------ (b2) proxy flyweight: UN proxy por tabla, se muta _r
def iter_b2(tables):
    for t in tables:
        pos = PosProxyB(t.pos_x, t.pos_y, t.pos_z, 0)
        h = HealthProxyB(t.health, 0)
        ents = t.entities
        for r in range(t.count):
            pos._r = r
            h._r = r
            yield ents[r], pos, h


def run_b2(tables=TABLES_1):
    total = 0.0
    for _e, pos, h in iter_b2(tables):
        if h.value < THRESH:
            pos.x = pos.x + 0.9
        total += pos.y
    return total


# ------------------------------- (c) sin proxy: yield (entity, table, row); acceso manual col[r]
def iter_c(tables):
    for t in tables:
        ents = t.entities
        for r in range(t.count):
            yield ents[r], t, r


def run_c(tables=TABLES_1):
    total = 0.0
    for _e, t, r in iter_c(tables):
        if t.health[r] < THRESH:
            t.pos_x[r] = t.pos_x[r] + 0.9
        total += t.pos_y[r]
    return total


# (c2) sin proxy y sin generador: bucle del usuario por tabla con columnas hoisted
def run_c2(tables=TABLES_1):
    total = 0.0
    for t in tables:
        px, py, hv, ents = t.pos_x, t.pos_y, t.health, t.entities
        for r in range(t.count):
            ents[r]
            if hv[r] < THRESH:
                px[r] = px[r] + 0.9
            total += py[r]
    return total


# ------------------------------------ (d) tolist(): desboxeo vectorizado + writeback vectorizado
def run_d(tables=TABLES_1):
    total = 0.0
    for t in tables:
        xs = t.pos_x.tolist()
        ys = t.pos_y.tolist()
        hs = t.health.tolist()
        ents = t.entities
        dirty = False
        for r in range(t.count):
            ents[r]
            if hs[r] < THRESH:
                xs[r] = xs[r] + 0.9
                dirty = True
            total += ys[r]
        if dirty:
            t.pos_x[:] = xs
    return total


# (d2) tolist + zip (sin indexado; sin entity para ver el suelo)
def run_d2(tables=TABLES_1):
    total = 0.0
    for t in tables:
        xs = t.pos_x.tolist()
        ys = t.pos_y.tolist()
        hs = t.health.tolist()
        out = xs
        for i, (x, y, h, _e) in enumerate(zip(xs, ys, hs, t.entities, strict=False)):
            if h < THRESH:
                out[i] = x + 0.9
            total += y
        t.pos_x[:] = out
    return total


# ---------------------------------------------------------------- correctness sanity
def checksum(fn):
    restore()
    v = fn()
    restore()
    return v


base_sum = checksum(run_baseline_pyobj)
for name, fn in [
    ("a", run_a),
    ("b", run_b),
    ("b2", run_b2),
    ("c", run_c),
    ("c2", run_c2),
    ("d", run_d),
    ("d2", run_d2),
]:
    v = checksum(fn)
    if abs(float(v) - float(base_sum)) > 1.0:
        print(f"WARN checksum {name}: {v} vs {base_sum}")

print(f"CPython {sys.version.split()[0]}  numpy {np.__version__}  N={N}  REPS={REPS}")
print("presupuesto escalar del disenio: 5000 ents en ~1.5 ms de margen -> <=300 ns/ent")
print("-" * 110)

VARIANTS = [
    ("baseline: objetos Python __slots__ (ref fase1 ~362ns)", run_baseline_pyobj),
    ("(a) proxy __slots__ + property (t.col[r])", run_a),
    ("(b) proxy property con columnas pre-ligadas", run_b),
    ("(b2) proxy flyweight reutilizado (muta _r)", run_b2),
    ("(c) sin proxy: yield (e,t,r) + col[r] manual", run_c),
    ("(c2) sin proxy, sin generador: bucle por tabla hoisted", run_c2),
    ("(d) tolist() por tabla + writeback vectorizado", run_d),
    ("(d2) tolist() + zip + writeback", run_d2),
]

results = {}
for name, fn in VARIANTS:
    restore()
    med, p99 = bench_pass(fn)
    results[name] = med
    report(name, med, p99)

print("-" * 110)
print("fragmentacion: mismas variantes con 10 tablas x 500")
for name, fn in [
    ("(b) pre-ligado, 10 tablas", lambda: run_b(TABLES_10)),
    ("(c2) hoisted, 10 tablas", lambda: run_c2(TABLES_10)),
    ("(d) tolist, 10 tablas", lambda: run_d(TABLES_10)),
    ("(d2) tolist+zip, 10 tablas", lambda: run_d2(TABLES_10)),
]:
    restore()
    med, p99 = bench_pass(fn)
    report(name, med, p99)

# ---------------------------------------------------------------- micro-costes
print("-" * 110)
print("micro-costes (ns por operacion)")
M = 100_000
arr = rng.random(M).astype(np.float32)
lst = arr.tolist()
IDX = list(range(N))


def micro(name, fn, per):
    med, _p99 = bench_pass(fn, reps=60, warmup=5)
    print(f"{name:58s} med={med / per * 1e9:8.1f} ns/op   (pasada {med * 1e6:7.1f} us)")
    return med / per


def loop_pure():
    s = 0
    for _i in IDX:
        s += 1
    return s


def gen_yield():
    def g():
        yield from IDX

    s = 0
    for _i in g():
        s += 1
    return s


def gen_yield_tuple():
    t0 = TABLES_1[0]

    def g():
        for i in IDX:
            yield i, t0, i

    s = 0
    for _e, _t, _r in g():
        s += 1
    return s


c_loop = micro("bucle for puro sobre lista (base)", loop_pure, N)
c_gen = micro("mismo bucle a traves de generador (yield i)", gen_yield, N)
c_gent = micro("generador yield tupla (e,t,r) + desempaquetado", gen_yield_tuple, N)
print(f"{'  -> sobrecoste yield simple':58s} {(c_gen - c_loop) * 1e9:8.1f} ns/ent")
print(f"{'  -> sobrecoste yield tupla+unpack':58s} {(c_gent - c_loop) * 1e9:8.1f} ns/ent")


def alloc_proxy():
    t = TABLES_1[0]
    for r in IDX:
        PosProxyA(t, r)


micro("alloc de un proxy __slots__ (2 attrs)", alloc_proxy, N)


def np_read():
    s = 0.0
    a = arr
    for i in IDX:
        s += a[i]
    return s


def np_item():
    s = 0.0
    a = arr
    for i in IDX:
        s += a.item(i)
    return s


def np_write():
    a = arr
    for i in IDX:
        a[i] = 0.5


def list_read():
    s = 0.0
    a = lst
    for i in IDX:
        s += a[i]
    return s


c_npr = micro("lectura escalar numpy a[i] (float32, en bucle+suma)", np_read, N)
micro("lectura a.item(i) -> float Python", np_item, N)
micro("escritura escalar numpy a[i]=v", np_write, N)
c_lr = micro("lectura lista Python l[i] (misma suma)", list_read, N)
print(f"{'  -> sobrecoste indexado numpy vs lista':58s} {(c_npr - c_lr) * 1e9:8.1f} ns/acceso")

f32 = arr[0]


def f32_arith():
    v = f32
    s = v
    for _i in IDX:
        s = v + 0.9
    return s


def py_arith():
    v = 0.5
    s = v
    for _i in IDX:
        s = v + 0.9
    return s


c_f32 = micro("aritmetica np.float32 + float", f32_arith, N)
c_pyf = micro("aritmetica float + float", py_arith, N)
print(f"{'  -> sobrecoste aritmetica con escalar numpy':58s} {(c_f32 - c_pyf) * 1e9:8.1f} ns/op")

# world.get estilo diccionario / indice denso
ent_to_loc = {e: (TABLES_1[0], e) for e in range(N)}
gens_np = np.zeros(N, dtype=np.int64)
gens_list = [0] * N
tab_list = [TABLES_1[0]] * N
row_list = list(range(N))


def get_dict_proxy():
    d = ent_to_loc
    for e in IDX:
        t, r = d[e]
        PosProxyA(t, r)


def get_dense_np_gen():
    for e in IDX:
        if gens_np[e] == 0:
            t = tab_list[e]
            r = row_list[e]
            PosProxyA(t, r)


def get_dense_list_gen():
    g = gens_list
    tl = tab_list
    rl = row_list
    for e in IDX:
        if g[e] == 0:
            PosProxyA(tl[e], rl[e])


micro("world.get(): dict e->(t,r) + alloc proxy", get_dict_proxy, N)
micro("world.get(): indice denso, generaciones en numpy", get_dense_np_gen, N)
micro("world.get(): indice denso, generaciones en lista", get_dense_list_gen, N)

# re-slice de vistas por tabla + creacion de objetos-columna
K = 10_000
t0 = TABLES_1[0]


def reslice():
    c = t0.count
    for _ in range(K):
        t0.pos_x[:c]


class Cols:
    __slots__ = ("x", "y", "z")

    def __init__(self, x, y, z):
        self.x = x
        self.y = y
        self.z = z


def make_view_obj():
    c = t0.count
    for _ in range(K):
        Cols(t0.pos_x[:c], t0.pos_y[:c], t0.pos_z[:c])


micro("re-slice col[:count] (1 columna)", reslice, K)
micro("objeto-columna: 3 slices + alloc __slots__", make_view_obj, K)


# coste tolist / writeback a esta escala
def tolist_5000():
    t0.pos_x.tolist()


def writeback_5000():
    t0.pos_x[:] = SNAP_1[0]


lst5000 = t0.pos_x.tolist()


def writeback_list_5000():
    t0.pos_x[:] = lst5000


micro("tolist() de 5000 float32 (por columna)", tolist_5000, 1)
micro("writeback col[:] = lista de 5000 floats", writeback_list_5000, 1)

# --------------------------------------------- sanity vectorizado: 3 sistemas x ~4 ops sobre 1e5
NV = 100_000
vx = rng.random(NV).astype(np.float32)
vy = rng.random(NV).astype(np.float32)
px = rng.random(NV).astype(np.float32)
py = rng.random(NV).astype(np.float32)
hp = rng.random(NV).astype(np.float32)
dmg = rng.random(NV).astype(np.float32)
out = np.empty(NV, dtype=np.float32)
DT = np.float32(0.016)


DRAG = np.float32(0.99)
LOW = np.float32(0.1)


def vec_frame():
    # sistema 1: integracion (2 comps x 2 ops)
    np.add(px, vx * DT, out=px)
    np.add(py, vy * DT, out=py)
    # sistema 2: drag
    np.multiply(vx, DRAG, out=vx)
    np.multiply(vy, DRAG, out=vy)
    # sistema 3: danio + clamp + mascara
    np.subtract(hp, dmg * DT, out=hp)
    np.maximum(hp, np.float32(0.0), out=hp)
    m = hp < LOW
    m.any()


med, p99 = bench_pass(vec_frame, reps=200, warmup=20)
print("-" * 110)
print(
    f"{'3 sistemas vectorizados (~9 ops numpy) sobre 1e5':58s} "
    f"med={med * 1e6:9.1f} us  p99={p99 * 1e6:9.1f} us"
)
print("FIN")
