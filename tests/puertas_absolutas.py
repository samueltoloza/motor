"""Busca puertas de TIEMPO por absoluto dentro de la propia bateria.

## El punto ciego que este modulo cierra

`TestN1` de `test_publicabilidad` existe para que ninguna puerta de tiempo se
compare contra una constante sin denominador -- en esta maquina eso mide la
maquina, no el motor. Pero reconoce un banco **por lo que IMPRIME**, y un
`assert` dentro de la bateria no imprime veredicto. Las cuatro puertas por
absoluto que el panel de la Fase 15 destapo estaban todas en `benchmarks/`; las
de `tests/` nunca las vio nadie.

Asi sobrevivio `C14` **seis fases**, hasta que el CI del cierre de la Fase 21
paso de 4 xfailed a 3 xfailed + 1 xpassed sin que nadie tocara el terreno: la
pasada iba rapida, el suelo fijo salio 0,7208 ms contra una referencia de
0,9882, y `p50 <= 0,5 ms` cambio de color. Medido despues sobre ocho corridas,
la puerta vieja habria dado XPASS en **tres de las ocho** mientras el cociente
salia rojo las ocho.

## Que cuenta como defecto, y que no

Un `assert` cuyo lado medido desciende de un reloj y cuyo lado umbral es una
**constante**. NO cuentan, y los tres se decidieron midiendo:

- **Un cociente de dos tiempos contra una constante.** Es adimensional: es la
  forma que el §4.2 admite, o sea el arreglo, no el defecto.
- **Un umbral en cero.** El signo es invariante de escala: multiplicar todos los
  tiempos por cualquier constante positiva no lo voltea.
- **`len(t) == RONDAS`.** Es una longitud, no un tiempo.

## Por que rastrea a traves de llamadas y de fixtures

La primera version daba **cero sobre todo el repositorio**, y era falso: no
propagaba la marca a traves de `muestras.append(t)`, que es el patron mas comun
de todos. Se descubrio probandola contra un positivo conocido -- el `C14` de
antes del arreglo-, y por eso el guardian que consume este modulo trae su
sabotaje: un detector que no se prueba contra algo que TIENE que encontrar es
un detector que no ha demostrado poder encontrar nada.

Del mismo error salio lo demas: si no ve una llamada que devuelve un cociente
-marco como defecto el arreglo de `C14`, cuyo cociente sale de `en_suelos()`-
tampoco ve una que devuelve un tiempo, y esos son falsos NEGATIVOS. Igual con
los fixtures: un test que recibe `observables` no toca ningun reloj en su
cuerpo, y sin mirarlos no se revisaba ni uno de sus asserts.
"""

import ast
import pathlib

RELOJES = {"perf_counter", "perf_counter_ns", "process_time", "monotonic"}


def _nombres(n):
    return {x.id for x in ast.walk(n) if isinstance(x, ast.Name)}


def _llamadas(n):
    """Nombres de todo lo invocado: `f()`, `mod.f()`, `self.f()`."""
    fuera = set()
    for x in ast.walk(n):
        if isinstance(x, ast.Call):
            f = x.func
            if isinstance(f, ast.Name):
                fuera.add(f.id)
            elif isinstance(f, ast.Attribute):
                fuera.add(f.attr)
    return fuera


def _toca_reloj_directo(n):
    return bool(_llamadas(n) & RELOJES)


class Modulo:
    """Un fichero, con sus funciones clasificadas en temporales y de cociente."""

    def __init__(self, ruta):
        self.ruta = ruta
        self.arbol = ast.parse(ruta.read_text(encoding="utf-8"))
        self.funcs = {}
        for n in ast.walk(self.arbol):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.funcs[n.name] = n
        self.fixtures = {
            nom
            for nom, f in self.funcs.items()
            if any("fixture" in ast.unparse(d) for d in f.decorator_list)
        }


def clasificar(modulos):
    """Punto fijo global: que funciones devuelven tiempo y cuales cociente.

    Interprocedural y entre ficheros, porque los ayudantes de `tests/` viven en
    modulos aparte -`suelo_fijo`, `anim_fixtures`- y una puerta escondida detras
    de uno de ellos es exactamente la que hay que encontrar.
    """
    devuelve_tiempo, devuelve_cociente = set(), set()
    for _ in range(6):
        cambio = False
        for m in modulos.values():
            for nom, f in m.funcs.items():
                temporales, cocientes = _rastrear(f, devuelve_tiempo, devuelve_cociente)
                # **Los parametros, y SOLO para decidir si devuelve cociente.**
                # `en_suelos(ms, suelos)` devuelve `ms / median(suelos)`: los dos
                # lados son parametros, asi que sin esto no se reconoce como
                # cociente y el arreglo de `C14` sale marcado como el defecto que
                # arregla. Sembrarlos tambien en el escaneo de asserts seria otra
                # cosa -- `self` y `capsys` pasarian por tiempos.
                params = {a.arg for a in f.args.args if a.arg not in ("self", "cls")}
                for r in [x for x in ast.walk(f) if isinstance(x, ast.Return) and x.value]:
                    v = r.value
                    es_t = _es_temporal(v, temporales, devuelve_tiempo)
                    es_c = _es_cociente(v, temporales | params, cocientes, devuelve_cociente)
                    if es_c and nom not in devuelve_cociente:
                        devuelve_cociente.add(nom)
                        cambio = True
                    if es_t and not es_c and nom not in devuelve_tiempo:
                        devuelve_tiempo.add(nom)
                        cambio = True
        if not cambio:
            break
    return devuelve_tiempo, devuelve_cociente


def _es_temporal(n, temporales, devuelve_tiempo):
    if _toca_reloj_directo(n):
        return True
    if _nombres(n) & temporales:
        return True
    return bool(_llamadas(n) & devuelve_tiempo)


def _es_cociente(n, temporales, cocientes, devuelve_cociente):
    """Tiempo dividido por tiempo -> adimensional. `t / 1000` NO lo es."""
    if isinstance(n, ast.Name):
        return n.id in cocientes
    if _llamadas(n) & devuelve_cociente:
        return True
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div):
        izq = _es_temporal(n.left, temporales, set())
        der = _es_temporal(n.right, temporales, set())
        if izq and der:
            return True
    for h in ast.iter_child_nodes(n):
        if _es_cociente(h, temporales, cocientes, devuelve_cociente):
            return True
    return False


def _rastrear(fn, devuelve_tiempo, devuelve_cociente):
    """Que variables de esta funcion son tiempos, y cuales cocientes."""
    temporales, cocientes = set(), set()

    def marcar(destinos, es_coc):
        for d in destinos:
            for x in ast.walk(d):
                if isinstance(x, ast.Name):
                    temporales.add(x.id)
                    (cocientes.add if es_coc else cocientes.discard)(x.id)

    for _ in range(4):
        for n in ast.walk(fn):
            if isinstance(n, (ast.Assign, ast.AugAssign, ast.AnnAssign)) and n.value:
                v = n.value
                if not _es_temporal(v, temporales, devuelve_tiempo):
                    continue
                destinos = n.targets if isinstance(n, ast.Assign) else [n.target]
                marcar(destinos, _es_cociente(v, temporales, cocientes, devuelve_cociente))
            # **Acumuladores.** `muestras.append(t)` es una LLAMADA, no una
            # asignacion: sin esto la marca no se propaga y no se ve el patron
            # mas comun de todos -medir en un bucle y juzgar la mediana-.
            acumula = (
                isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute)
                and n.func.attr in ("append", "extend", "add", "update", "insert")
                and isinstance(n.func.value, ast.Name)
            )
            if acumula and (
                _es_temporal(n, temporales, devuelve_tiempo)
                or any(_es_temporal(a, temporales, devuelve_tiempo) for a in n.args)
            ):
                base = n.func.value.id
                temporales.add(base)
                # **La condicion de COCIENTE tambien se propaga al acumulador.**
                # Sin esto, `cocientes.append(a / b)` marcaba la lista como
                # temporal pero no como adimensional, y su mediana comparada
                # contra una constante salia como puerta por absoluto. Lo cazo
                # el propio guardian sobre un banco de la Fase 22 cuyo `p50` es
                # un cociente pareado: un falso positivo, y el arreglo va aqui
                # y no en el banco.
                if n.args and all(
                    _es_cociente(a, temporales, cocientes, devuelve_cociente) for a in n.args
                ):
                    cocientes.add(base)
            if isinstance(n, (ast.For, ast.comprehension)) and _es_temporal(
                n.iter, temporales, devuelve_tiempo
            ):
                marcar([n.target], False)
            if (
                isinstance(n, ast.withitem)
                and n.optional_vars is not None
                and _es_temporal(n.context_expr, temporales, devuelve_tiempo)
            ):
                marcar([n.optional_vars], False)
    return temporales, cocientes


def _es_len(n):
    return isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "len"


def _cero(n):
    return isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and n.value == 0


def _constante(n, temporales, devuelve_tiempo):
    if isinstance(n, ast.Constant):
        return isinstance(n.value, (int, float))
    if _es_temporal(n, temporales, devuelve_tiempo):
        return False
    return isinstance(n, (ast.Attribute, ast.Name, ast.BinOp))


def analizar(m, modulos, devuelve_tiempo, devuelve_cociente):
    hallazgos = []
    for nom, fn in m.funcs.items():
        temporales, cocientes = _rastrear(fn, devuelve_tiempo, devuelve_cociente)
        # **Los fixtures.** Un test que recibe `observables` no toca reloj: el
        # reloj esta en el fixture. Sin esto no se mira ni uno de sus asserts.
        for arg in fn.args.args:
            if arg.arg in devuelve_tiempo:
                temporales.add(arg.arg)
        # **No basta con `temporales`.** `assert medir() < 2.0` no asigna nada,
        # asi que la funcion salia entera del barrido y la puerta era invisible.
        # Es el segundo agujero que el sabotaje de otro modulo destapo.
        llama_a_tiempo = bool(_llamadas(fn) & devuelve_tiempo)
        if not temporales and not llama_a_tiempo:
            continue
        for n in ast.walk(fn):
            if not isinstance(n, ast.Assert):
                continue
            for c in [x for x in ast.walk(n.test) if isinstance(x, ast.Compare)]:
                # **Solo desigualdades.** Un presupuesto se escribe `<`, `<=`,
                # `>` o `>=`; un `==` contra una constante compara identidad, no
                # coste, y marcarlo llenaba el barrido de comparaciones de
                # enteros sacadas de un JSON que ademas traia tiempos.
                if not all(isinstance(o, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)) for o in c.ops):
                    continue
                lados = [c.left, *c.comparators]
                if any(_es_len(ld) for ld in lados):
                    continue  # longitudes, no tiempos
                medidos = [ld for ld in lados if _es_temporal(ld, temporales, devuelve_tiempo)]
                otros = [ld for ld in lados if ld not in medidos]
                if not medidos or not otros:
                    continue
                if any(_cero(o) for o in otros):
                    continue  # el signo es invariante de escala
                if not all(_constante(o, temporales, devuelve_tiempo) for o in otros):
                    continue
                adim = all(
                    _es_cociente(md, temporales, cocientes, devuelve_cociente) for md in medidos
                )
                hallazgos.append(
                    {
                        "cociente": adim,
                        "funcion": nom,
                        "linea": n.lineno,
                        "assert": ast.unparse(n.test)[:100],
                    }
                )
    return hallazgos


def barrer(carpeta: pathlib.Path) -> list[dict]:
    """Todas las puertas por absoluto de tiempo de los `.py` de `carpeta`.

    Devuelve solo los defectos. Los cocientes se descartan aqui: quien los quiera
    ver para depurar tiene `analizar`, que los devuelve marcados.
    """
    modulos = {}
    for ruta in sorted(carpeta.glob("*.py")):
        if "__pycache__" in ruta.parts:
            continue
        modulos[ruta.stem] = Modulo(ruta)
    devuelve_tiempo, devuelve_cociente = clasificar(modulos)
    fuera = []
    for nombre in sorted(modulos):
        hallazgos = analizar(modulos[nombre], modulos, devuelve_tiempo, devuelve_cociente)
        fuera.extend({"fichero": f"{nombre}.py", **h} for h in hallazgos if not h["cociente"])
    return fuera


def barrer_fuente(fuente: str, nombre: str = "sembrado", *, con=()) -> list[dict]:
    """Igual, pero sobre codigo en memoria. Es lo que usan los sabotajes.

    `con` son nombres de modulos REALES de esta carpeta que hay que copiar al
    lado -- `suelo_fijo`, tipicamente. Sin ellos el detector no puede saber que
    `en_suelos()` devuelve un cociente, y marcaria el arreglo como el defecto.
    """
    import tempfile

    aqui = pathlib.Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory() as tmp:
        carpeta = pathlib.Path(tmp)
        (carpeta / f"{nombre}.py").write_text(fuente, encoding="utf-8")
        for extra in con:
            destino = carpeta / f"{extra}.py"
            destino.write_text((aqui / f"{extra}.py").read_text(encoding="utf-8"), encoding="utf-8")
        return barrer(carpeta)
