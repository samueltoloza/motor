"""Dinámica tridimensional de cuerpos rígidos. Metros, kg, segundos, Y vertical.

Los cuaterniones usan orden (x, y, z, w). Los pivotes se definen en el
espacio del mundo y se conservan respecto al centro de masa de cada cuerpo.
"""

import math
from dataclasses import dataclass

_ZERO = (0.0, 0.0, 0.0)
_X = (1.0, 0.0, 0.0)
_Y = (0.0, 1.0, 0.0)
_Z = (0.0, 0.0, 1.0)
_AXES = (_X, _Y, _Z)
_IDENTITY = (0.0, 0.0, 0.0, 1.0)


def _vec(value):
    data = tuple(float(v) for v in value)
    if len(data) != 3 or not all(math.isfinite(v) for v in data):
        raise ValueError("se esperaba un vector finito de tres componentes")
    return data


def _add(a, b):
    return a[0] + b[0], a[1] + b[1], a[2] + b[2]


def _sub(a, b):
    return a[0] - b[0], a[1] - b[1], a[2] - b[2]


def _scale(v, s):
    return v[0] * s, v[1] * s, v[2] * s


def _advance(a, b, s):
    return a[0] + b[0] * s, a[1] + b[1] * s, a[2] + b[2] * s


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def _unit(v):
    length = math.hypot(*v)
    if not math.isfinite(length) or length < 1e-12:
        raise ValueError("eje o rotación nulos")
    return _scale(v, 1 / length)


def _rotate(axes, v):
    a, b, c = axes
    x, y, z = v
    return (
        a[0] * x + b[0] * y + c[0] * z,
        a[1] * x + b[1] * y + c[1] * z,
        a[2] * x + b[2] * y + c[2] * z,
    )


def _unrotate(axes, v):
    return _dot(axes[0], v), _dot(axes[1], v), _dot(axes[2], v)


def _tensor(axes, diagonal, v):
    x, y, z = _unrotate(axes, v)
    return _rotate(axes, (x * diagonal[0], y * diagonal[1], z * diagonal[2]))


def _multiply(a, b):
    x, y, z, w = a
    X, Y, Z, W = b
    return (
        w * X + x * W + y * Z - z * Y,
        w * Y + y * W + z * X - x * Z,
        w * Z + z * W + x * Y - y * X,
        w * W - x * X - y * Y - z * Z,
    )


def axis_angle(axis, angle):
    """Cuaternión de giro de mano derecha en radianes."""
    direction = _unit(_vec(axis))
    if not math.isfinite(angle):
        raise ValueError("ángulo no finito")
    return (*_scale(direction, math.sin(angle / 2)), math.cos(angle / 2))


class RigidBody:
    """Caja o esfera centrada. Masa cero representa geometría fija."""

    __slots__ = (
        "_axes",
        "_force",
        "_inverse",
        "_rotation",
        "_spin",
        "_torque",
        "friction",
        "half",
        "inertia",
        "inverse_mass",
        "mass",
        "position",
        "radius",
        "restitution",
        "shape",
        "velocity",
    )

    @classmethod
    def sphere(cls, radius, **options):
        return cls("sphere", (radius,) * 3, **options)

    @classmethod
    def box(cls, size, **options):
        return cls("box", _scale(_vec(size), 0.5), **options)

    def __init__(
        self,
        shape,
        half,
        *,
        mass=1.0,
        position=_ZERO,
        velocity=_ZERO,
        rotation=_IDENTITY,
        angular_velocity=_ZERO,
        friction=0.6,
        restitution=0.0,
    ):
        if shape not in ("box", "sphere", "plane"):
            raise ValueError("forma desconocida")
        self.half = _vec(half)
        if (
            min(self.half) < 1e-6
            or max(self.half) > 1e6
            or (shape == "sphere" and len(set(self.half)) != 1)
        ):
            raise ValueError("dimensiones fuera de intervalo")
        if not (mass == 0 or 1e-9 <= mass <= 1e12) or (shape == "plane" and mass != 0):
            raise ValueError("masa inválida")
        if not 0 <= friction <= 10 or not 0 <= restitution <= 1:
            raise ValueError("parámetros de contacto inválidos")
        self.shape = shape
        self.mass = float(mass)
        self.inverse_mass = 1 / self.mass if mass else 0.0
        self.position = _vec(position)
        self.velocity = _vec(velocity)
        self.rotation = rotation
        self.friction = float(friction)
        self.restitution = float(restitution)
        x, y, z = self.half
        self.radius = x if shape == "sphere" else math.hypot(x, y, z)
        if shape == "sphere":
            self.inertia = (0.4 * self.mass * x * x,) * 3
        else:
            self.inertia = _scale((y * y + z * z, x * x + z * z, x * x + y * y), self.mass / 3)
        self._inverse = tuple(1 / v if v else 0.0 for v in self.inertia)
        self._spin = _vec(angular_velocity)
        if not mass and (self.velocity != _ZERO or self._spin != _ZERO):
            raise ValueError("un cuerpo fijo no admite velocidad")
        self._force = self._torque = _ZERO

    @property
    def rotation(self):
        return self._rotation

    @rotation.setter
    def rotation(self, value):
        x, y, z, w = map(float, value)
        norm = math.hypot(x, y, z, w)
        if norm < 1e-12 or not math.isfinite(norm):
            raise ValueError("cuaternión inválido")
        x, y, z, w = self._rotation = (x / norm, y / norm, z / norm, w / norm)
        self._axes = (
            (1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w)),
            (2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w)),
            (2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y)),
        )

    @property
    def axes(self):
        return self._axes

    @property
    def angular_velocity(self):
        return self._spin

    @angular_velocity.setter
    def angular_velocity(self, value):
        value = _vec(value)
        if not self.mass and value != _ZERO:
            raise ValueError("giro en cuerpo fijo")
        self._spin = value

    @property
    def angular_momentum(self):
        return _tensor(self._axes, self.inertia, self._spin)

    def inverse_inertia(self, vector):
        """Producto del tensor inverso mundial por un vector mundial."""
        return _tensor(self._axes, self._inverse, vector)

    def local_point(self, point):
        return _unrotate(self._axes, _sub(point, self.position))

    def world_point(self, point):
        return _add(self.position, _rotate(self._axes, point))

    def apply_impulse(self, impulse, point=None):
        impulse = _vec(impulse)
        arm = _sub(_vec(point), self.position) if point is not None else _ZERO
        if self.inverse_mass:
            self.velocity = _advance(self.velocity, impulse, self.inverse_mass)
            self._spin = _add(self._spin, self.inverse_inertia(_cross(arm, impulse)))

    def apply_force(self, force, point=None):
        """La fuerza persiste durante todos los subpasos del siguiente paso."""
        force = _vec(force)
        arm = _sub(_vec(point), self.position) if point is not None else _ZERO
        self._force = _add(self._force, force)
        self._torque = _add(self._torque, _cross(arm, force))

    def apply_torque(self, torque):
        self._torque = _add(self._torque, _vec(torque))

    def _integrate(self, dt):
        self.position = _advance(self.position, self.velocity, dt)
        speed = math.hypot(*self._spin)
        if speed <= 1e-12:
            return
        if self.inertia[0] == self.inertia[1] == self.inertia[2]:
            half = speed * dt * 0.5
            delta = (*_scale(self._spin, math.sin(half) / speed), math.cos(half))
            self.rotation = _multiply(delta, self.rotation)
            return
        # Punto medio implícito de Euler en coordenadas del cuerpo.
        # El giro de Cayley conserva el momento mundial y la energía libre.
        momentum = self.angular_momentum
        count = min(128, max(1, math.ceil(dt * speed / 0.25)))
        half = dt / (2 * count)
        ix, iy, iz = self._inverse
        for _ in range(count):
            initial = _unrotate(self.axes, momentum)
            middle = initial
            for _ in range(16):
                spin = (middle[0] * ix, middle[1] * iy, middle[2] * iz)
                updated = _advance(initial, _cross(middle, spin), half)
                if math.dist(updated, middle) < 1e-14:
                    break
                middle = updated
            self.rotation = _multiply(self.rotation, (*_scale(spin, half), 1.0))
        self._spin = self.inverse_inertia(momentum)


@dataclass(slots=True, frozen=True)
class Contact:
    first: RigidBody
    second: RigidBody
    point: tuple
    normal: tuple
    depth: float


def _sphere_pair(a, b):
    delta = _sub(b.position, a.position)
    length = math.hypot(*delta)
    depth = a.radius + b.radius - length
    if depth >= 0:
        normal = _scale(delta, 1 / length) if length > 1e-12 else _X
        yield Contact(a, b, _advance(a.position, normal, a.radius - depth * 0.5), normal, depth)


def _box_sphere(a, b):
    local = a.local_point(b.position)
    closest = tuple(max(-h, min(h, v)) for h, v in zip(a.half, local, strict=True))
    delta = _sub(local, closest)
    distance = math.hypot(*delta)
    if distance > b.radius:
        return
    if distance > 1e-12:
        normal = _rotate(a.axes, _scale(delta, 1 / distance))
        depth = b.radius - distance
    else:
        index = min(range(3), key=lambda i: a.half[i] - abs(local[i]))
        normal = _scale(a.axes[index], 1 if local[index] >= 0 else -1)
        depth = b.radius + a.half[index] - abs(local[index])
    yield Contact(a, b, _advance(b.position, normal, depth * 0.5 - b.radius), normal, depth)


def _face(body, axis, normal):
    center = _advance(
        body.position,
        body.axes[axis],
        math.copysign(body.half[axis], _dot(body.axes[axis], normal)),
    )
    i, j = (axis + 1) % 3, (axis + 2) % 3
    u = _scale(body.axes[i], body.half[i])
    v = _scale(body.axes[j], body.half[j])
    return [
        _sub(_sub(center, u), v),
        _add(_sub(center, v), u),
        _add(_add(center, u), v),
        _add(_sub(center, u), v),
    ]


def _plane(body, other):
    normal = body.axes[1]
    distance = _dot(_sub(other.position, body.position), normal)
    if distance > other.radius:
        return
    if other.shape == "sphere":
        depth = other.radius - distance
        if depth >= 0:
            yield Contact(
                body, other, _advance(other.position, normal, -other.radius), normal, depth
            )
    else:
        for index in (0, 1):
            for point in _face(other, 0, _scale(other.axes[0], 1 if index else -1)):
                depth = _dot(_sub(body.position, point), normal)
                if depth >= -1e-9:
                    yield Contact(body, other, point, normal, max(0.0, depth))


def _extent(body, axis):
    x, y, z = _unrotate(body.axes, axis)
    h = body.half
    return abs(x) * h[0] + abs(y) * h[1] + abs(z) * h[2]


def _clip(polygon, center, axis, extent):
    if not polygon:
        return []
    result = []
    previous = polygon[-1]
    start = _dot(_sub(previous, center), axis) - extent
    for current in polygon:
        end = _dot(_sub(current, center), axis) - extent
        if (start > 0) != (end > 0):
            result.append(_advance(previous, _sub(current, previous), start / (start - end)))
        if end <= 0:
            result.append(current)
        start, previous = end, current
    return result


def _edge(body, index, normal):
    center = body.position
    for i, axis in enumerate(body.axes):
        if i != index:
            center = _advance(center, axis, math.copysign(body.half[i], _dot(axis, normal)))
    return center


def _boxes(a, b):
    # SAT: seis normales de cara y nueve productos cruzados de aristas.
    delta = _sub(b.position, a.position)
    best = math.inf
    for k in range(15):
        if k < 3:
            axis = a.axes[k]
        elif k < 6:
            axis = b.axes[k - 3]
        else:
            axis = _cross(a.axes[k // 3 - 2], b.axes[k % 3])
            norm = math.hypot(*axis)
            if norm < 1e-8:
                continue
            axis = _scale(axis, 1 / norm)
        projection = _dot(axis, delta)
        depth = _extent(a, axis) + _extent(b, axis) - abs(projection)
        if depth < -1e-9:
            return
        if depth < best - 1e-8:
            best = depth
            winner = k
            normal = axis if projection >= 0 else _scale(axis, -1)
    if winner >= 6:
        i, j = winner // 3 - 2, winner % 3
        u, v = a.axes[i], b.axes[j]
        p = _edge(a, i, normal)
        q = _edge(b, j, _scale(normal, -1))
        d = _sub(q, p)
        cosine = _dot(u, v)
        t = (_dot(d, u) - cosine * _dot(d, v)) / max(1e-15, 1 - cosine * cosine)
        t = max(-a.half[i], min(a.half[i], t))
        s = max(-b.half[j], min(b.half[j], cosine * t - _dot(d, v)))
        t = max(-a.half[i], min(a.half[i], _dot(d, u) + cosine * s))
        point = _scale(_add(_advance(p, u, t), _advance(q, v, s)), 0.5)
        yield Contact(a, b, point, normal, max(0.0, best))
        return
    if winner >= 3:
        a, b = b, a
        normal = _scale(normal, -1)
        winner -= 3
    index = max(range(3), key=lambda i: abs(_dot(b.axes[i], normal)))
    polygon = _face(b, index, _scale(normal, -1))
    for i, axis in enumerate(a.axes):
        if i != winner:
            polygon = _clip(polygon, a.position, axis, a.half[i])
            polygon = _clip(polygon, a.position, _scale(axis, -1), a.half[i])
    for point in dict.fromkeys(polygon):
        depth = a.half[winner] - _dot(_sub(point, a.position), normal)
        if depth >= -1e-8:
            yield Contact(a, b, _advance(point, normal, depth * 0.5), normal, max(0.0, depth))


def _contacts(a, b):
    if a.shape == "plane":
        return _plane(a, b)
    if b.shape == "plane":
        return _plane(b, a)
    if a.shape == "sphere":
        return _sphere_pair(a, b) if b.shape == "sphere" else _box_sphere(b, a)
    return _box_sphere(a, b) if b.shape == "sphere" else _boxes(a, b)


class _Row:
    """Fila escalar de la restricción con masa efectiva precalculada."""

    __slots__ = ("a", "axis", "b", "da", "db", "ia", "ib", "mass", "ra", "rb", "target", "total")

    def __init__(self, a, b, axis, point_a, point_b, target, *, angular=False):
        self.a = a
        self.b = b
        self.axis = _ZERO if angular else axis
        self.ra = axis if angular else _cross(_sub(point_a, a.position), axis)
        self.rb = axis if angular else _cross(_sub(point_b, b.position), axis)
        self.ia = a.inverse_inertia(self.ra)
        self.ib = b.inverse_inertia(self.rb)
        self.da = _scale(self.axis, -a.inverse_mass)
        self.db = _scale(self.axis, b.inverse_mass)
        inverse = 0 if angular else a.inverse_mass + b.inverse_mass
        inverse += _dot(self.ra, self.ia) + _dot(self.rb, self.ib)
        self.mass = 1 / inverse if inverse else 0.0
        self.target = target
        self.total = 0.0

    def speed(self):
        a, b = self.a, self.b
        return (
            _dot(b.velocity, self.axis)
            - _dot(a.velocity, self.axis)
            + _dot(b._spin, self.rb)
            - _dot(a._spin, self.ra)
        )

    def solve(self, lower=-math.inf, upper=math.inf):
        candidate = self.total + (self.target - self.speed()) * self.mass
        value = max(lower, min(upper, candidate))
        self.commit(value)

    def commit(self, value):
        change = value - self.total
        self.total = value
        if abs(change) < 1e-14:
            return
        a, b = self.a, self.b
        if a.inverse_mass:
            a.velocity = _advance(a.velocity, self.da, change)
            a._spin = _advance(a._spin, self.ia, -change)
        if b.inverse_mass:
            b.velocity = _advance(b.velocity, self.db, change)
            b._spin = _advance(b._spin, self.ib, change)


class _ContactSolver:
    __slots__ = ("first", "friction", "normal", "second")

    def __init__(self, contact, dt):
        a, b, n, p = contact.first, contact.second, contact.normal, contact.point
        normal = self.normal = _Row(a, b, n, p, p, 0.0)
        velocity = normal.speed()
        bounce = -max(a.restitution, b.restitution) * velocity if velocity < -0.5 else 0.0
        normal.target = max(bounce, min(3.0, 0.2 * max(0.0, contact.depth - 0.0005) / dt))
        tangent = _cross(n, _Y if abs(n[1]) < 0.9 else _X)
        u = _scale(tangent, 1 / math.sqrt(_dot(tangent, tangent)))
        self.first = _Row(a, b, u, p, p, 0.0)
        self.second = _Row(a, b, _cross(n, u), p, p, 0.0)
        self.friction = math.sqrt(a.friction * b.friction)

    def solve(self):
        self.normal.solve(0.0)
        limit = self.normal.total * self.friction
        if not limit and not self.first.total and not self.second.total:
            return
        # Proyectar conjuntamente ambas componentes sobre el disco de Coulomb.
        x = self.first.total - self.first.speed() * self.first.mass
        y = self.second.total - self.second.speed() * self.second.mass
        squared = x * x + y * y
        if squared > limit * limit:
            factor = limit / math.sqrt(squared)
            x *= factor
            y *= factor
        self.first.commit(x)
        self.second.commit(y)


@dataclass(frozen=True, slots=True)
class Joint:
    """Dos anclajes locales. Longitud cero une los pivotes en tres ejes."""

    first: RigidBody
    second: RigidBody
    local_a: tuple
    local_b: tuple
    length: float
    max_swing: float

    @property
    def error(self):
        a = self.first.world_point(self.local_a)
        b = self.second.world_point(self.local_b)
        return abs(math.dist(a, b) - self.length)

    def _rows(self, dt):
        a, b = self.first, self.second
        p, q = a.world_point(self.local_a), b.world_point(self.local_b)
        delta = _sub(q, p)
        if self.length:
            distance = math.hypot(*delta)
            axis = _scale(delta, 1 / distance) if distance > 1e-12 else _X
            yield a, b, axis, p, q, 0.2 * (self.length - distance) / dt, False
        else:
            for direction in _AXES:
                yield a, b, direction, p, q, -0.2 * _dot(direction, delta) / dt, False
        if self.max_swing < math.pi:
            u, v = a.axes[1], b.axes[1]
            angle = math.acos(max(-1.0, min(1.0, _dot(u, v))))
            if angle > self.max_swing:
                correction = _cross(v, u)
                axis = _unit(correction) if math.hypot(*correction) > 1e-10 else a.axes[0]
                yield a, b, axis, p, q, 0.2 * (angle - self.max_swing) / dt, True


class RigidWorld:
    """Integrador de paso discreto con impulsos secuenciales y barrido en X."""

    __slots__ = (
        "_accelerator",
        "_anchors",
        "_bodies",
        "_custom_bodies",
        "_joints",
        "_kernel",
        "_linked",
        "contacts",
        "gravity",
        "iterations",
        "substeps",
    )

    def __init__(self, *, gravity=(0, -9.81, 0), iterations=8, substeps=2, native=None):
        if (
            type(iterations) is not int
            or not 1 <= iterations <= 128
            or type(substeps) is not int
            or not 1 <= substeps <= 128
        ):
            raise ValueError("iteraciones y subpasos deben estar entre 1 y 128")
        self._anchors = ()
        self._custom_bodies = False
        self._accelerator = None
        self._kernel = None
        if native is not False:
            try:
                import engine.native.rigid_ext as rigid_ext
            except ModuleNotFoundError:
                if native:
                    raise RuntimeError("falta compilar rigid_ext") from None
            else:
                self._kernel = rigid_ext.solve
                # El binario de la fase 37 sigue soportando los impulsos aislados.
                self._accelerator = getattr(rigid_ext, "step", None)
        self.gravity = _vec(gravity)
        self.iterations = iterations
        self.substeps = substeps
        self._bodies = []
        self._joints = []
        self._linked = set()
        self.contacts = ()

    @property
    def bodies(self):
        return tuple(self._bodies)

    @property
    def joints(self):
        return tuple(self._joints)

    def add(self, body):
        if not isinstance(body, RigidBody) or body in self._bodies:
            raise ValueError("cuerpo inválido o duplicado")
        self._bodies.append(body)
        self._custom_bodies = self._custom_bodies or type(body) is not RigidBody
        return body

    def add_plane(self, normal=_Y, offset=0.0, *, friction=0.6, restitution=0.0):
        """Semiespacio fijo definido por producto(normal, punto) >= offset."""
        normal = _unit(_vec(normal))
        axis = _cross(_Y, normal)
        angle = math.acos(max(-1.0, min(1.0, normal[1])))
        rotation = axis_angle(axis if math.hypot(*axis) > 1e-12 else _X, angle)
        return self.add(
            RigidBody(
                "plane",
                (1, 1, 1),
                mass=0,
                position=_scale(normal, offset),
                rotation=rotation,
                friction=friction,
                restitution=restitution,
            )
        )

    def remove(self, body):
        self._bodies.remove(body)
        self._custom_bodies = any(type(item) is not RigidBody for item in self._bodies)
        self._anchors = None
        self._joints[:] = [
            joint for joint in self._joints if body not in (joint.first, joint.second)
        ]
        self._linked = {pair for pair in self._linked if body not in pair}
        self.contacts = ()

    def _attach(self, a, b, p, q, length, max_swing):
        if a is b or a not in self._bodies or b not in self._bodies or not (a.mass or b.mass):
            raise ValueError("par de cuerpos inválido")
        if not 0 <= max_swing <= math.pi or not math.isfinite(length) or length < 0:
            raise ValueError("límite de articulación inválido")
        joint = Joint(
            a, b, a.local_point(_vec(p)), b.local_point(_vec(q)), float(length), float(max_swing)
        )
        self._joints.append(joint)
        self._anchors = None
        self._linked.update(((a, b), (b, a)))
        return joint

    def pivot(self, a, b, point, *, max_swing=math.pi):
        """Pivote esférico con límite de inclinación entre los ejes Y locales."""
        return self._attach(a, b, point, point, 0.0, max_swing)

    def distance(self, a, b, *, length=None, point_a=None, point_b=None):
        p = a.position if point_a is None else _vec(point_a)
        q = b.position if point_b is None else _vec(point_b)
        return self._attach(a, b, p, q, math.dist(p, q) if length is None else length, math.pi)

    def _pairs(self):
        planes = [body for body in self._bodies if body.shape == "plane"]
        solids = sorted(
            (body for body in self._bodies if body.shape != "plane"),
            key=lambda body: body.position[0] - body.radius,
        )
        active = []
        for b in solids:
            if b.inverse_mass:
                for plane in planes:
                    if (plane, b) not in self._linked:
                        yield plane, b
            left = b.position[0] - b.radius
            active[:] = [a for a in active if a.position[0] + a.radius >= left]
            for a in active:
                if not (a.inverse_mass or b.inverse_mass) or (a, b) in self._linked:
                    continue
                if math.dist(a.position, b.position) <= a.radius + b.radius:
                    yield a, b
            active.append(b)

    def detect(self):
        return tuple(contact for a, b in self._pairs() for contact in _contacts(a, b))

    @property
    def native(self):
        return self._kernel is not None

    def _solve(self, dt):
        constraints = [row for joint in self._joints for row in joint._rows(dt)]
        if self._kernel is None:
            contacts = [_ContactSolver(contact, dt) for contact in self.contacts]
            rows = [
                (_Row(a, b, axis, p, q, target, angular=limited), limited)
                for a, b, axis, p, q, target, limited in constraints
            ]
            for _ in range(self.iterations):
                for row, limited in rows:
                    row.solve(0.0 if limited else -math.inf)
                for solver in contacts:
                    solver.solve()
            return
        body_ids = {body: i for i, body in enumerate(self._bodies)}
        bodies = tuple(
            (
                b.position,
                b.velocity,
                b._spin,
                b.axes,
                b._inverse,
                b.inverse_mass,
                b.restitution,
                b.friction,
            )
            for b in self._bodies
        )
        joints = tuple(
            (body_ids[a], body_ids[b], axis, p, q, target, limited)
            for a, b, axis, p, q, target, limited in constraints
        )
        hits = tuple(
            (body_ids[c.first], body_ids[c.second], c.normal, c.point, c.depth)
            for c in self.contacts
        )
        result = self._kernel(bodies, joints, hits, self.iterations, dt)
        for body, (velocity, spin) in zip(self._bodies, result, strict=True):
            body.velocity = velocity
            body._spin = spin

    def _native_step(self, dt):
        # Solo se almacenan anclajes inmutables. Añadir cuerpos al final no
        # cambia sus índices. Retirar uno o crear una unión invalida el lote.
        if self._anchors is None:
            ids = {body: i for i, body in enumerate(self._bodies)}
            self._anchors = tuple(
                (ids[j.first], ids[j.second], j.local_a, j.local_b, j.length, j.max_swing)
                for j in self._joints
            )
        bodies = self._bodies
        batch = tuple(
            (
                b.position,
                b.velocity,
                b._spin,
                b.axes,
                b._inverse,
                b.inverse_mass,
                b.restitution,
                b.friction,
                b.inertia,
                b.rotation,
                b._force,
                b._torque,
                b.shape,
                b.half,
                b.radius,
            )
            for b in bodies
        )
        states, hits = self._accelerator(
            batch,
            self._anchors,
            tuple(self.gravity),
            self.iterations,
            self.substeps,
            dt,
            math.hypot,
        )
        self.contacts = tuple(
            Contact(bodies[i], bodies[j], point, normal, depth)
            for i, j, point, normal, depth in hits
        )
        for body, state in zip(bodies, states, strict=True):
            if state is not None:
                body.position, body.velocity, body._spin, body._rotation, body._axes = state
                body._force = body._torque = _ZERO

    def step(self, dt):
        """Avanzar un paso fijo. Ajustar subpasos para evitar atravesar formas delgadas."""
        if not math.isfinite(dt) or not 1e-9 <= dt <= 1:
            raise ValueError("paso físico fuera de intervalo")
        # Respetar métodos sobrescritos de detección, inercia o anclaje.
        if self._accelerator is not None and type(self) is RigidWorld and not self._custom_bodies:
            self._native_step(dt)
            return
        h = dt / self.substeps
        moving = [body for body in self._bodies if body.inverse_mass]
        for _ in range(self.substeps):
            for body in moving:
                acceleration = _advance(self.gravity, body._force, body.inverse_mass)
                body.velocity = _advance(body.velocity, acceleration, h)
                body._spin = _advance(body._spin, body.inverse_inertia(body._torque), h)
            self.contacts = self.detect()
            if self.contacts or self._joints:
                self._solve(h)
            for body in moving:
                body._integrate(h)
        for body in moving:
            body._force = body._torque = _ZERO


def add_ragdoll(world, origin=(0, 0, 0)):
    """Figura articulada de once cuerpos. El origen está entre los pies."""
    origin = _vec(origin)
    parts = {}

    def segment(name, center, size, mass):
        position = _add(origin, center)
        if isinstance(size, float):
            body = RigidBody.sphere(size, mass=mass, position=position)
        else:
            body = RigidBody.box(size, mass=mass, position=position)
        parts[name] = world.add(body)
        return body

    def join(parent, child, point, angle):
        world.pivot(parent, child, _add(origin, point), max_swing=math.radians(angle))

    hips = segment("hips", (0, 0.92, 0), (0.34, 0.2, 0.22), 9)
    torso = segment("torso", (0, 1.265, 0), (0.4, 0.48, 0.22), 18)
    join(hips, torso, (0, 1.02, 0), 35)
    head = segment("head", (0, 1.65, 0), 0.14, 5)
    join(torso, head, (0, 1.51, 0), 45)
    for sign, side in ((-1, "left"), (1, "right")):
        x = sign * 0.28
        arm = segment(side + "_arm", (x, 1.29, 0), (0.13, 0.32, 0.13), 3)
        hand = segment(side + "_forearm", (x, 0.955, 0), (0.11, 0.34, 0.11), 2)
        join(torso, arm, (x, 1.45, 0), 125)
        join(arm, hand, (x, 1.13, 0), 125)
        x = sign * 0.10
        thigh = segment(side + "_thigh", (x, 0.62, 0), (0.16, 0.4, 0.18), 7)
        shin = segment(side + "_shin", (x, 0.21, 0), (0.14, 0.41, 0.16), 4)
        join(hips, thigh, (x, 0.82, 0), 95)
        join(thigh, shin, (x, 0.42, 0), 110)
    return parts
