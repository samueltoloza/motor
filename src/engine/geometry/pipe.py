"""Lenguaje declarativo seguro en tubería (`pipe`) para sólidos (L2).

Subsistema 87b de la Fase 24. **Sin `eval` ni `exec`**: tokenizador propio y
despacho por tabla explícita de constructores y modificadores, con cotas de
operaciones (`max_ops`), triángulos (`max_triangles`), teselación y profundidad.
"""

import math
from dataclasses import dataclass

from engine.geometry.errors import GeometryError
from engine.geometry.solid import Solid

DEFAULT_MAX_OPS = 256
DEFAULT_MAX_TRIANGLES = 200_000
MAX_PIPE_SEGMENTS = 1024
MAX_PIPE_RINGS = 512
MAX_PIPE_ARRAY = 4096
MAX_PIPE_DEPTH = 64
_MAX_FLOAT32 = 3.4e38
_MIN_INT32 = -2_147_483_648
_MAX_INT32 = 2_147_483_647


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
        if ch == "#":
            # Comentario hasta fin de línea (fuera de cadenas).
            break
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
            seen_exp = False
            while j < n:
                cj = text[j]
                if cj.isdigit():
                    j += 1
                elif cj == "." and not seen_dot and not seen_exp:
                    seen_dot = True
                    j += 1
                elif cj in ("e", "E") and not seen_exp:
                    seen_exp = True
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


def _expect_float(
    args: list[float | str],
    index: int,
    op: str,
    *,
    check_f32: bool = True,
) -> float:
    val = args[index]
    if not isinstance(val, (int, float)):
        raise GeometryError(f"{op}: el argumento {index + 1} debe ser numérico, no {val!r}")
    fval = float(val)
    if not math.isfinite(fval):
        raise GeometryError(f"{op}: el argumento {index + 1} debe ser finito, no {val!r}")
    if check_f32 and abs(fval) > _MAX_FLOAT32:
        raise GeometryError(f"{op}: el argumento {index + 1} desborda float32: {val!r}")
    return fval


def _expect_int(args: list[float | str], index: int, op: str) -> int:
    val = _expect_float(args, index, op, check_f32=False)
    if not val.is_integer():
        raise GeometryError(f"{op}: el argumento {index + 1} debe ser entero, no {val}")
    if val < _MIN_INT32 or val > _MAX_INT32:
        raise GeometryError(f"{op}: el argumento {index + 1} fuera de rango int32: {val!r}")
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


def _check_tri_budget(count: int, max_triangles: int, op: str) -> None:
    if count > max_triangles:
        raise GeometryError(
            f"{op}: superó el límite de triángulos ({count} > max_triangles={max_triangles})"
        )


def _call_constructor(name: str, args: list[float | str], max_triangles: int) -> Solid:
    if name == "box":
        _check_arity(name, args, 1, 3)
        sx = _expect_float(args, 0, name)
        sy = _expect_float(args, 1, name) if len(args) >= 2 else sx
        sz = _expect_float(args, 2, name) if len(args) >= 3 else sx
        _check_tri_budget(12, max_triangles, name)
        return Solid.box((sx, sy, sz))
    if name == "ramp":
        _check_arity(name, args, 3, 3)
        _check_tri_budget(8, max_triangles, name)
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
        if seg > MAX_PIPE_SEGMENTS:
            raise GeometryError(
                f"{name}: segments={seg} supera el máximo permitido ({MAX_PIPE_SEGMENTS})"
            )
        _check_tri_budget(4 * seg, max_triangles, name)
        return Solid.cylinder(_expect_float(args, 0, name), _expect_float(args, 1, name), seg)
    if name == "cone":
        _check_arity(name, args, 2, 3)
        seg = _expect_int(args, 2, name) if len(args) >= 3 else 24
        if seg > MAX_PIPE_SEGMENTS:
            raise GeometryError(
                f"{name}: segments={seg} supera el máximo permitido ({MAX_PIPE_SEGMENTS})"
            )
        _check_tri_budget(2 * seg, max_triangles, name)
        return Solid.cone(_expect_float(args, 0, name), _expect_float(args, 1, name), seg)
    if name == "sphere":
        _check_arity(name, args, 1, 3)
        rings = _expect_int(args, 1, name) if len(args) >= 2 else 12
        seg = _expect_int(args, 2, name) if len(args) >= 3 else 24
        if rings > MAX_PIPE_RINGS:
            raise GeometryError(
                f"{name}: rings={rings} supera el máximo permitido ({MAX_PIPE_RINGS})"
            )
        if seg > MAX_PIPE_SEGMENTS:
            raise GeometryError(
                f"{name}: segments={seg} supera el máximo permitido ({MAX_PIPE_SEGMENTS})"
            )
        est_tris = 2 * seg * max(rings - 1, 1)
        _check_tri_budget(est_tris, max_triangles, name)
        return Solid.sphere(_expect_float(args, 0, name), rings, seg)
    raise GeometryError(f"constructor desconocido en pipe: {name!r}")


def _call_modifier(
    solid: Solid,
    name: str,
    args: list[float | str],
    max_triangles: int,
) -> Solid:
    if name in ("translate", "move"):
        _check_arity(name, args, 3, 3)
        return solid.translate(
            _expect_float(args, 0, name),
            _expect_float(args, 1, name),
            _expect_float(args, 2, name),
        )
    if name == "rotate_x":
        _check_arity(name, args, 1, 1)
        return solid.rotate_x(math.radians(_expect_float(args, 0, name, check_f32=False)))
    if name == "rotate_y":
        _check_arity(name, args, 1, 1)
        return solid.rotate_y(math.radians(_expect_float(args, 0, name, check_f32=False)))
    if name == "rotate_z":
        _check_arity(name, args, 1, 1)
        return solid.rotate_z(math.radians(_expect_float(args, 0, name, check_f32=False)))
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
            _expect_float(args, 3, name, check_f32=False),
            _expect_float(args, 4, name, check_f32=False),
            _expect_float(args, 5, name, check_f32=False),
        )
        cap_mat = _expect_int(args, 6, name) if len(args) == 7 else None
        out = solid.slice_plane(origin, normal, cap=True, cap_material=cap_mat)
        _check_tri_budget(out.triangle_count, max_triangles, name)
        return out
    if name == "paint":
        _check_arity(name, args, 2, 2)
        return solid.paint(_expect_str(args, 0, name), _expect_int(args, 1, name))
    if name == "material":
        _check_arity(name, args, 1, 1)
        return solid.with_material(_expect_int(args, 0, name))
    if name == "array":
        _check_arity(name, args, 4, 4)
        count = _expect_int(args, 0, name)
        if count > MAX_PIPE_ARRAY:
            raise GeometryError(
                f"{name}: count={count} supera el máximo permitido ({MAX_PIPE_ARRAY})"
            )
        _check_tri_budget(solid.triangle_count * count, max_triangles, name)
        return solid.array(
            count,
            (
                _expect_float(args, 1, name),
                _expect_float(args, 2, name),
                _expect_float(args, 3, name),
            ),
        )
    if name == "radial":
        _check_arity(name, args, 2, 3)
        count = _expect_int(args, 0, name)
        if count > MAX_PIPE_ARRAY:
            raise GeometryError(
                f"{name}: count={count} supera el máximo permitido ({MAX_PIPE_ARRAY})"
            )
        _check_tri_budget(solid.triangle_count * count, max_triangles, name)
        axis = _expect_str(args, 2, name) if len(args) == 3 else "y"
        return solid.radial_array(count, _expect_float(args, 1, name), axis)
    if name == "simplify":
        _check_arity(name, args, 0, 0)
        return solid.simplify_coplanar()
    raise GeometryError(f"operación desconocida en pipe: {name!r}")


def _eval_expr(
    tokens: list[_Token],
    env: dict[str, Solid],
    counter: list[int],
    max_ops: int,
    max_triangles: int,
) -> Solid:
    def _bump() -> None:
        counter[0] += 1
        if counter[0] > max_ops:
            raise GeometryError(f"pipe superó el límite de operaciones (max_ops={max_ops})")

    def _parse_sum(
        pos: int,
        depth: int,
        *,
        stop_at_rparen: bool = False,
    ) -> tuple[Solid, int]:
        if depth > MAX_PIPE_DEPTH:
            raise GeometryError(
                f"pipe superó la profundidad máxima de paréntesis ({MAX_PIPE_DEPTH})"
            )
        parts: list[Solid] = []
        total_tris = 0
        while True:
            part, pos = _parse_pipe(pos, depth)
            total_tris += part.triangle_count
            _check_tri_budget(total_tris, max_triangles, "+")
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

    def _parse_pipe(pos: int, depth: int) -> tuple[Solid, int]:
        if pos >= len(tokens):
            raise GeometryError("se esperaba un constructor, variable o '(', no EOF")
        if tokens[pos] == _Token("PUNCT", "("):
            current, pos = _parse_sum(pos + 1, depth + 1, stop_at_rparen=True)
        elif tokens[pos].kind == "IDENT":
            name = tokens[pos].value
            pos += 1
            if pos < len(tokens) and tokens[pos] == _Token("PUNCT", "("):
                args, pos = _parse_call_args(tokens, pos)
                _bump()
                current = _call_constructor(name, args, max_triangles)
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
            current = _call_modifier(current, mod_name, args, max_triangles)
        return current, pos

    result, _end = _parse_sum(0, 0, stop_at_rparen=False)
    return result


def parse_pipe(
    script: str,
    *,
    max_ops: int = DEFAULT_MAX_OPS,
    max_triangles: int = DEFAULT_MAX_TRIANGLES,
) -> Solid:
    """Evalúa un script declarativo seguro y devuelve el `Solid` resultante.

    Soporta comentarios `#`, asignaciones `nombre = expr`, composición `+`,
    subexpresiones `(...)` y tubería `|`. La última expresión evaluada es el
    sólido devuelto. Las rotaciones `rotate_x`, `rotate_y` y `rotate_z` se
    expresan en **grados**.
    """
    if max_ops < 1:
        raise GeometryError(f"max_ops debe ser >= 1, no {max_ops}")
    if max_triangles < 1:
        raise GeometryError(f"max_triangles debe ser >= 1, no {max_triangles}")
    env: dict[str, Solid] = {}
    counter = [0]
    last: Solid | None = None

    for raw_line in script.splitlines():
        tokens = _tokenize(raw_line)
        if not tokens:
            continue
        if len(tokens) >= 2 and tokens[0].kind == "IDENT" and tokens[1] == _Token("PUNCT", "="):
            var_name = tokens[0].value
            if len(tokens) == 2:
                raise GeometryError(f"asignación vacía para {var_name!r}")
            value = _eval_expr(tokens[2:], env, counter, max_ops, max_triangles)
            env[var_name] = value
            last = value
        else:
            last = _eval_expr(tokens, env, counter, max_ops, max_triangles)

    if last is None:
        raise GeometryError("el script pipe está vacío")
    return last
