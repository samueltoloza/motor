"""Lenguaje declarativo seguro en tubería (`pipe`) para sólidos (L2).

Subsistema 87b de la Fase 24. **Sin `eval` ni `exec`**: tokenizador propio y
despacho por tabla explícita de constructores y modificadores, con cota
`max_ops` para evitar explosiones de memoria por repetición encadenada.
"""

import math
from dataclasses import dataclass

from engine.geometry.errors import GeometryError
from engine.geometry.solid import Solid

DEFAULT_MAX_OPS = 256


@dataclass(frozen=True, slots=True)
class _Token:
    kind: str  # "IDENT" | "NUMBER" | "STRING" | "PUNCT"
    value: str


def _tokenize(text: str) -> list[_Token]:
    tokens: list[_Token] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
            continue
        if ch in "(),|+=":
            tokens.append(_Token("PUNCT", ch))
            i += 1
            continue
        if ch in ('"', "'"):
            quote = ch
            j = i + 1
            buf: list[str] = []
            while j < n and text[j] != quote:
                buf.append(text[j])
                j += 1
            if j >= n:
                raise GeometryError("cadena sin cerrar en pipe")
            tokens.append(_Token("STRING", "".join(buf)))
            i = j + 1
            continue
        if (
            ch.isdigit()
            or ch == "."
            or (ch == "-" and i + 1 < n and (text[i + 1].isdigit() or text[i + 1] == "."))
        ):
            j = i + 1
            seen_dot = ch == "."
            while j < n:
                cj = text[j]
                if cj.isdigit():
                    j += 1
                elif cj == "." and not seen_dot:
                    seen_dot = True
                    j += 1
                elif cj in ("e", "E"):
                    j += 1
                    if j < n and text[j] in ("+", "-"):
                        j += 1
                else:
                    break
            tokens.append(_Token("NUMBER", text[i:j]))
            i = j
            continue
        if ch.isalpha() or ch == "_":
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] == "_"):
                j += 1
            tokens.append(_Token("IDENT", text[i:j]))
            i = j
            continue
        raise GeometryError(f"carácter inesperado {ch!r} en pipe")
    return tokens


def _parse_call_args(tokens: list[_Token], pos: int) -> tuple[list[float | str], int]:
    """Parsea `(arg1, arg2, ...)` desde el token `'('`."""
    if pos >= len(tokens) or tokens[pos] != _Token("PUNCT", "("):
        raise GeometryError("se esperaba '(' tras el nombre de operación")
    pos += 1
    args: list[float | str] = []
    if pos < len(tokens) and tokens[pos] == _Token("PUNCT", ")"):
        return args, pos + 1
    while True:
        if pos >= len(tokens):
            raise GeometryError("falta ')' de cierre en llamada")
        tok = tokens[pos]
        if tok.kind == "NUMBER":
            try:
                args.append(float(tok.value))
            except ValueError as exc:
                raise GeometryError(f"número inválido {tok.value!r}") from exc
        elif tok.kind in ("STRING", "IDENT"):
            args.append(tok.value)
        else:
            raise GeometryError(f"argumento inválido {tok.value!r}")
        pos += 1
        if pos >= len(tokens):
            raise GeometryError("falta ')' de cierre en llamada")
        sep = tokens[pos]
        if sep == _Token("PUNCT", ","):
            pos += 1
            continue
        if sep == _Token("PUNCT", ")"):
            return args, pos + 1
        raise GeometryError(f"se esperaba ',' o ')', no {sep.value!r}")


def _expect_float(args: list[float | str], index: int, op: str) -> float:
    val = args[index]
    if not isinstance(val, (int, float)):
        raise GeometryError(f"{op}: el argumento {index + 1} debe ser numérico, no {val!r}")
    return float(val)


def _expect_int(args: list[float | str], index: int, op: str) -> int:
    val = _expect_float(args, index, op)
    if not val.is_integer():
        raise GeometryError(f"{op}: el argumento {index + 1} debe ser entero, no {val}")
    return int(val)


def _expect_str(args: list[float | str], index: int, op: str) -> str:
    val = args[index]
    if not isinstance(val, str):
        raise GeometryError(f"{op}: el argumento {index + 1} debe ser texto, no {val!r}")
    return val


def _check_arity(op: str, args: list[float | str], lo: int, hi: int) -> None:
    if not (lo <= len(args) <= hi):
        expected = f"{lo}" if lo == hi else f"{lo}..{hi}"
        raise GeometryError(f"{op}: se esperaban {expected} argumentos, llegaron {len(args)}")


def _call_constructor(name: str, args: list[float | str]) -> Solid:
    if name == "box":
        _check_arity(name, args, 1, 3)
        sx = _expect_float(args, 0, name)
        sy = _expect_float(args, 1, name) if len(args) >= 2 else sx
        sz = _expect_float(args, 2, name) if len(args) >= 3 else sx
        return Solid.box((sx, sy, sz))
    if name == "ramp":
        _check_arity(name, args, 3, 3)
        return Solid.ramp(
            (
                _expect_float(args, 0, name),
                _expect_float(args, 1, name),
                _expect_float(args, 2, name),
            )
        )
    if name == "cylinder":
        _check_arity(name, args, 2, 3)
        seg = _expect_int(args, 2, name) if len(args) >= 3 else 24
        return Solid.cylinder(_expect_float(args, 0, name), _expect_float(args, 1, name), seg)
    if name == "cone":
        _check_arity(name, args, 2, 3)
        seg = _expect_int(args, 2, name) if len(args) >= 3 else 24
        return Solid.cone(_expect_float(args, 0, name), _expect_float(args, 1, name), seg)
    if name == "sphere":
        _check_arity(name, args, 1, 3)
        rings = _expect_int(args, 1, name) if len(args) >= 2 else 12
        seg = _expect_int(args, 2, name) if len(args) >= 3 else 24
        return Solid.sphere(_expect_float(args, 0, name), rings, seg)
    raise GeometryError(f"constructor desconocido en pipe: {name!r}")


def _call_modifier(solid: Solid, name: str, args: list[float | str]) -> Solid:
    if name in ("translate", "move"):
        _check_arity(name, args, 3, 3)
        return solid.translate(
            _expect_float(args, 0, name),
            _expect_float(args, 1, name),
            _expect_float(args, 2, name),
        )
    if name == "rotate_x":
        _check_arity(name, args, 1, 1)
        return solid.rotate_x(math.radians(_expect_float(args, 0, name)))
    if name == "rotate_y":
        _check_arity(name, args, 1, 1)
        return solid.rotate_y(math.radians(_expect_float(args, 0, name)))
    if name == "rotate_z":
        _check_arity(name, args, 1, 1)
        return solid.rotate_z(math.radians(_expect_float(args, 0, name)))
    if name == "scale":
        _check_arity(name, args, 1, 3)
        sx = _expect_float(args, 0, name)
        sy = _expect_float(args, 1, name) if len(args) >= 2 else None
        sz = _expect_float(args, 2, name) if len(args) >= 3 else None
        return solid.scale(sx, sy, sz)
    if name == "mirror":
        _check_arity(name, args, 1, 1)
        return solid.mirror(_expect_str(args, 0, name))
    if name == "slice":
        _check_arity(name, args, 6, 7)
        origin = (
            _expect_float(args, 0, name),
            _expect_float(args, 1, name),
            _expect_float(args, 2, name),
        )
        normal = (
            _expect_float(args, 3, name),
            _expect_float(args, 4, name),
            _expect_float(args, 5, name),
        )
        cap_mat = _expect_int(args, 6, name) if len(args) == 7 else None
        return solid.slice_plane(origin, normal, cap=True, cap_material=cap_mat)
    if name == "paint":
        _check_arity(name, args, 2, 2)
        return solid.paint(_expect_str(args, 0, name), _expect_int(args, 1, name))
    if name == "material":
        _check_arity(name, args, 1, 1)
        return solid.with_material(_expect_int(args, 0, name))
    if name == "array":
        _check_arity(name, args, 4, 4)
        return solid.array(
            _expect_int(args, 0, name),
            (
                _expect_float(args, 1, name),
                _expect_float(args, 2, name),
                _expect_float(args, 3, name),
            ),
        )
    if name == "radial":
        _check_arity(name, args, 2, 3)
        axis = _expect_str(args, 2, name) if len(args) == 3 else "y"
        return solid.radial_array(_expect_int(args, 0, name), _expect_float(args, 1, name), axis)
    if name == "simplify":
        _check_arity(name, args, 0, 0)
        return solid.simplify_coplanar()
    raise GeometryError(f"operación desconocida en pipe: {name!r}")


def _eval_expr(
    tokens: list[_Token],
    env: dict[str, Solid],
    counter: list[int],
    max_ops: int,
) -> Solid:
    def _bump() -> None:
        counter[0] += 1
        if counter[0] > max_ops:
            raise GeometryError(f"pipe superó el límite de operaciones (max_ops={max_ops})")

    def _parse_sum(pos: int, *, stop_at_rparen: bool = False) -> tuple[Solid, int]:
        parts: list[Solid] = []
        while True:
            part, pos = _parse_pipe(pos)
            parts.append(part)
            if pos >= len(tokens):
                if stop_at_rparen:
                    raise GeometryError("falta ')' de cierre en subexpresión")
                break
            if stop_at_rparen and tokens[pos] == _Token("PUNCT", ")"):
                pos += 1
                break
            if tokens[pos] == _Token("PUNCT", "+"):
                pos += 1
                _bump()
                continue
            raise GeometryError(f"token inesperado {tokens[pos].value!r} en pipe")
        return (Solid.merge(*parts) if len(parts) > 1 else parts[0]), pos

    def _parse_pipe(pos: int) -> tuple[Solid, int]:
        if pos >= len(tokens):
            raise GeometryError("se esperaba un constructor, variable o '(', no EOF")
        if tokens[pos] == _Token("PUNCT", "("):
            current, pos = _parse_sum(pos + 1, stop_at_rparen=True)
        elif tokens[pos].kind == "IDENT":
            name = tokens[pos].value
            pos += 1
            if pos < len(tokens) and tokens[pos] == _Token("PUNCT", "("):
                args, pos = _parse_call_args(tokens, pos)
                _bump()
                current = _call_constructor(name, args)
            elif name in env:
                current = env[name]
            else:
                raise GeometryError(f"identificador desconocido en pipe: {name!r}")
        else:
            raise GeometryError(f"se esperaba un constructor o variable, no {tokens[pos].value!r}")

        while pos < len(tokens) and tokens[pos] == _Token("PUNCT", "|"):
            pos += 1
            if pos >= len(tokens) or tokens[pos].kind != "IDENT":
                raise GeometryError("se esperaba una operación tras '|'")
            mod_name = tokens[pos].value
            pos += 1
            args, pos = _parse_call_args(tokens, pos)
            _bump()
            current = _call_modifier(current, mod_name, args)
        return current, pos

    result, _end = _parse_sum(0, stop_at_rparen=False)
    return result


def parse_pipe(script: str, *, max_ops: int = DEFAULT_MAX_OPS) -> Solid:
    """Evalúa un script declarativo seguro y devuelve el `Solid` resultante.

    Soporta comentarios `#`, asignaciones `nombre = expr`, composición `+` y
    tubería `|`. La última expresión evaluada es el sólido devuelto.
    """
    if max_ops < 1:
        raise GeometryError(f"max_ops debe ser >= 1, no {max_ops}")
    env: dict[str, Solid] = {}
    counter = [0]
    last: Solid | None = None

    for raw_line in script.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        tokens = _tokenize(line)
        if not tokens:
            continue
        if len(tokens) >= 2 and tokens[0].kind == "IDENT" and tokens[1] == _Token("PUNCT", "="):
            var_name = tokens[0].value
            if len(tokens) == 2:
                raise GeometryError(f"asignación vacía para {var_name!r}")
            value = _eval_expr(tokens[2:], env, counter, max_ops)
            env[var_name] = value
            last = value
        else:
            last = _eval_expr(tokens, env, counter, max_ops)

    if last is None:
        raise GeometryError("el script pipe está vacío")
    return last
