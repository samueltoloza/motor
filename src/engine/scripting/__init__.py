"""Módulos numéricos de juego. Solo para fuentes locales de confianza.

No se entrega la API de Python, WASI ni el mundo del juego al módulo.
Las cuotas acotan la ejecución de la VM. No aíslan el proceso anfitrión.
"""

import math
from pathlib import Path


class ScriptError(RuntimeError):
    """Error al cargar o ejecutar una función del módulo."""


def _numeric(value):
    if type(value) is int and -(1 << 63) <= value < 1 << 63:
        return value
    if type(value) is float and math.isfinite(value):
        return value
    raise ScriptError("se requiere un escalar finito i64 o de coma flotante")


def _budget(fuel, memory):
    if type(fuel) is not int or not 100 <= fuel <= 100_000_000:
        raise ValueError("presupuesto de instrucciones inválido")
    if type(memory) is not int or not 65536 <= memory <= 256 * 1024 * 1024:
        raise ValueError("presupuesto de memoria inválido")


_LUA_HOST = """
function(source, limit)
    local env = {
        math = {abs=math.abs, ceil=math.ceil, floor=math.floor, max=math.max,
            min=math.min, sqrt=math.sqrt, sin=math.sin, cos=math.cos, pi=math.pi,
            exp=math.exp, log=math.log, atan=math.atan, fmod=math.fmod},
        assert=assert, error=error, type=type, pairs=pairs, ipairs=ipairs,
        tonumber=tonumber
    }
    local function stop() error("presupuesto agotado") end
    local function run(fn, ...)
        debug.sethook(stop, "", limit)
        local results = table.pack(pcall(fn, ...))
        debug.sethook()
        if not results[1] then error("ejecución Lua interrumpida") end
        return results
    end
    local chunk = assert(load(source, "mod", "t", env))
    local exports = run(chunk)[2] or env
    assert(type(exports) == "table")
    return function(name, ...)
        local fn = exports[name]
        assert(type(fn) == "function")
        local signature = debug.getinfo(fn, "u")
        assert(not signature.isvararg and signature.nparams == select("#", ...))
        local results = run(fn, ...)
        assert(results.n == 2)
        return results[2]
    end
end
"""


class _Lua:
    __slots__ = ("invoke",)

    def __init__(self, source, fuel, memory):
        from lupa.lua54 import LuaRuntime

        runtime = LuaRuntime(
            register_eval=False,
            register_builtins=False,
            max_memory=memory,
            unpack_returned_tuples=False,
        )
        self.invoke = runtime.eval(_LUA_HOST)(source, fuel)

    def call(self, name, args):
        return self.invoke(name, *args)

    def close(self):
        self.invoke = None


class _Wasm:
    __slots__ = ("engine", "exports", "fuel", "functions", "store")

    def __init__(self, source, fuel, memory):
        import wasmtime as wasm

        config = wasm.Config()
        config.consume_fuel = True
        config.wasm_threads = False
        config.wasm_multi_memory = False
        config.wasm_memory64 = False
        self.functions = {}
        self.engine = wasm.Engine(config)
        self.fuel = fuel
        self.store = wasm.Store(self.engine)
        self.store.set_limits(
            memory_size=memory, table_elements=1024, instances=1, tables=1, memories=1
        )
        self.store.set_fuel(fuel)
        try:
            with wasm.Module(self.engine, source) as module:
                if module.imports:
                    raise ScriptError("el módulo WASM debe ser autónomo")
                self.exports = wasm.Instance(self.store, module, []).exports(self.store)
        except BaseException:
            self.close()
            raise

    def _resolve(self, name):
        import wasmtime as wasm

        fn = self.exports.get(name)
        if not isinstance(fn, wasm.Func):
            raise ScriptError(f"función WASM inexistente {name}")
        with fn.type(self.store) as signature:
            params = tuple(map(str, signature.params))
            results = signature.results
            if len(results) != 1 or str(results[0]) not in ("i32", "i64", "f32", "f64"):
                raise ScriptError("firma WASM incompatible")
        self.functions[name] = (fn, params)
        return fn, params

    def call(self, name, args):
        fn, params = self.functions.get(name) or self._resolve(name)
        if len(params) != len(args):
            raise ScriptError("firma WASM incompatible")
        converted = []
        for kind, value in zip(params, args, strict=True):
            if kind in ("f32", "f64"):
                if kind == "f32" and abs(value) > 3.4028234663852886e38:
                    raise ScriptError("valor fuera de f32")
                value = float(value)
            elif (
                kind not in ("i32", "i64")
                or type(value) is not int
                or (kind == "i32" and not -(1 << 31) <= value < 1 << 31)
            ):
                raise ScriptError("entero WASM fuera de rango o tipo incompatible")
            converted.append(value)
        self.store.set_fuel(self.fuel)
        return fn(self.store, *converted)

    def close(self):
        self.functions.clear()
        self.exports = None
        self.store.close()
        self.engine.close()


class Script:
    """Una instancia por módulo y por hilo. Una llamada devuelve un número.

    Cada llamada y la inicialización reciben su propia cuota de instrucciones.
    La memoria limita el heap de Lua o la memoria lineal de WASM.
    """

    __slots__ = ("_backend",)

    def __init__(self, language, source, *, fuel=100_000, memory=4 * 1024 * 1024):
        _budget(fuel, memory)
        if language not in ("lua", "wasm"):
            raise ValueError("se espera lua o wasm")
        if not isinstance(source, (str, bytes)) or not source or len(source) > 1024 * 1024:
            raise ValueError("fuente vacía o demasiado grande")
        if isinstance(source, str) and len(source.encode()) > 1024 * 1024:
            raise ValueError("fuente demasiado grande")
        try:
            backend = _Lua if language == "lua" else _Wasm
            self._backend = backend(source, fuel, memory)
        except ScriptError:
            raise
        except Exception as error:
            raise ScriptError(f"falló la carga del módulo {language}") from error

    @classmethod
    def load(cls, path, **options):
        path = Path(path)
        languages = {".lua": "lua", ".wat": "wasm", ".wasm": "wasm"}
        language = languages.get(path.suffix.lower())
        if language is None:
            raise ValueError("extensión de script desconocida")
        with path.open("rb") as handle:
            source = handle.read(1024 * 1024 + 1)
        return cls(language, source, **options)

    def call(self, name, *args):
        if self._backend is None:
            raise ScriptError("módulo cerrado")
        if type(name) is not str or not name.isidentifier() or len(args) > 32:
            raise ScriptError("nombre o número de argumentos inválido")
        for value in args:
            _numeric(value)
        try:
            return _numeric(self._backend.call(name, args))
        except ScriptError:
            raise
        except Exception as error:
            raise ScriptError(f"falló la función {name}") from error

    def close(self):
        if self._backend is not None:
            self._backend.close()
            self._backend = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


__all__ = ["Script", "ScriptError"]
