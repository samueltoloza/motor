/* Integración del momento angular en ejes locales. Mantener el mismo
   orden de operaciones y los mismos criterios de parada que RigidBody. */
typedef struct { double x, y, z, w; } Quaternion;
typedef struct {
    Vec inertia, force, torque;
    Quaternion rotation;
} Motion;

static Quaternion multiply(Quaternion a, Quaternion b) {
    Quaternion out = {
        a.w*b.x + a.x*b.w + a.y*b.z - a.z*b.y,
        a.w*b.y + a.y*b.w + a.z*b.x - a.x*b.z,
        a.w*b.z + a.z*b.w + a.x*b.y - a.y*b.x,
        a.w*b.w - a.x*b.x - a.y*b.y - a.z*b.z
    };
    return out;
}

/* La norma cambia el número de subdivisiones cerca de un umbral. Usar
   math.hypot de la referencia con el GIL, también en la normalización. */
static double length_of(PyObject *norm, Vec v) {
    PyObject *result = PyObject_CallFunction(norm, "ddd", v.x, v.y, v.z);
    if (!result) return -1;
    double length = PyFloat_AsDouble(result);
    Py_DECREF(result);
    if (PyErr_Occurred()) return -1;
    if (!(length >= 0 && isfinite(length))) {
        PyErr_SetString(PyExc_ValueError, "longitud no finita");
        return -1;
    }
    return length;
}

static int set_rotation(Body *body, Motion *motion, Quaternion q, PyObject *norm) {
    PyObject *result = PyObject_CallFunction(norm, "dddd", q.x, q.y, q.z, q.w);
    if (!result) return 0;
    double length = PyFloat_AsDouble(result);
    Py_DECREF(result);
    if (PyErr_Occurred()) return 0;
    if (!(length >= 1e-12 && isfinite(length))) {
        PyErr_SetString(PyExc_ValueError, "cuaternión inválido");
        return 0;
    }
    double x = q.x/length, y = q.y/length, z = q.z/length, w = q.w/length;
    Quaternion rotation = {x, y, z, w};
    Vec a = {1-2*(y*y+z*z), 2*(x*y+z*w), 2*(x*z-y*w)};
    Vec b = {2*(x*y-z*w), 1-2*(x*x+z*z), 2*(y*z+x*w)};
    Vec c = {2*(x*z+y*w), 2*(y*z-x*w), 1-2*(x*x+y*y)};
    motion->rotation = rotation;
    body->axes[0] = a;
    body->axes[1] = b;
    body->axes[2] = c;
    return 1;
}

static int integrate(Body *body, Motion *motion, double dt, PyObject *norm) {
    body->position = advance(body->position, body->velocity, dt);
    double speed_value = length_of(norm, body->spin);
    if (speed_value < 0) return 0;
    if (speed_value <= 1e-12) return 1;
    Vec inertia = motion->inertia;
    if (inertia.x == inertia.y && inertia.y == inertia.z) {
        double half = speed_value * dt * 0.5;
        Vec turn = scale(body->spin, sin(half)/speed_value);
        Quaternion delta = {turn.x, turn.y, turn.z, cos(half)};
        return set_rotation(body, motion, multiply(delta, motion->rotation), norm);
    }
    Vec momentum = transform(body, body->spin, inertia);
    int count = (int)fmin(128, fmax(1, ceil(dt * speed_value / 0.25)));
    double half = dt / (2*count);
    Vec inv = body->inverse;
    for (int i = 0; i < count; i++) {
        Vec initial = {dot(body->axes[0], momentum), dot(body->axes[1], momentum),
                       dot(body->axes[2], momentum)};
        Vec middle = initial, spin;
        for (int j = 0; j < 16; j++) {
            spin.x = middle.x*inv.x;
            spin.y = middle.y*inv.y;
            spin.z = middle.z*inv.z;
            Vec updated = advance(initial, cross(middle, spin), half);
            /* Lejos del umbral basta una cota. En la frontera se compara
               la norma de la diferencia igual que en math.dist. */
            Vec diff = sub(updated, middle);
            if (fabs(diff.x) < 1e-14 && fabs(diff.y) < 1e-14 && fabs(diff.z) < 1e-14) {
                double distance = length_of(norm, diff);
                if (distance < 0) return 0;
                if (distance < 1e-14) break;
            }
            middle = updated;
        }
        Quaternion delta = {spin.x*half, spin.y*half, spin.z*half, 1};
        if (!set_rotation(body, motion, multiply(motion->rotation, delta), norm)) return 0;
    }
    body->spin = tensor(body, momentum);
    return 1;
}

#define XYZ(v) (v).x, (v).y, (v).z
static PyObject *state_of(Body *body, Motion *motion) {
    Quaternion q = motion->rotation;
    return Py_BuildValue("((ddd)(ddd)(ddd)(dddd)((ddd)(ddd)(ddd)))",
                         XYZ(body->position), XYZ(body->velocity), XYZ(body->spin),
                         q.x, q.y, q.z, q.w,
                         XYZ(body->axes[0]), XYZ(body->axes[1]), XYZ(body->axes[2]));
}

/* Un pivote genera tres filas lineales y, como máximo, una angular.
   Una unión a distancia conserva una sola dirección lineal. */
static Vec rotate(Body *body, Vec local) {
    Vec offset = scale(body->axes[0], local.x);
    offset = advance(offset, body->axes[1], local.y);
    offset = advance(offset, body->axes[2], local.z);
    return offset;
}

static int joint_rows(Row *rows, Body *a, Body *b, Vec local_a, Vec local_b,
                      double length, double swing, double dt, PyObject *norm) {
    static const Vec directions[] = {{1,0,0}, {0,1,0}, {0,0,1}};
    Vec p = add(a->position, rotate(a, local_a));
    Vec q = add(b->position, rotate(b, local_b));
    Vec delta = sub(q, p);
    int count = 0;
    if (length) {
        double distance = length_of(norm, delta);
        if (distance < 0) return -1;
        Vec axis = distance > 1e-12 ? scale(delta, 1/distance) : directions[0];
        prepare(rows + count++, a, b, axis, p, q, 0.2*(length-distance)/dt, 0);
    } else {
        for (int j = 0; j < 3; j++) {
            Vec axis = directions[j];
            prepare(rows + count++, a, b, axis, p, q, -0.2*dot(axis, delta)/dt, 0);
        }
    }
    if (swing < Py_MATH_PI) {
        Vec u = a->axes[1], v = b->axes[1];
        double angle = acos(fmax(-1., fmin(1., dot(u,v))));
        if (angle > swing) {
            Vec correction = cross(v, u);
            double size = length_of(norm, correction);
            if (size < 0) return -1;
            Vec axis = size > 1e-10 ? scale(correction, 1/size) : a->axes[0];
            prepare(rows + count++, a, b, axis, p, q, 0.2*(angle-swing)/dt, 1);
        }
    }
    return count;
}
