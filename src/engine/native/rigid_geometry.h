/* Detección discreta. Los pares se recorren en el orden estable del barrido
   en X y cada polígono conserva la secuencia de la referencia de Python. */
typedef struct {
    Body *a, *b;
    Vec normal, point;
    double depth;
} Hit;
typedef struct {
    Hit *data;
    Py_ssize_t count, capacity;
} Hits;

static int record_hit(Hits *hits, Body *a, Body *b, Vec n, Vec p, double depth) {
    if (hits->count == hits->capacity) {
        if (hits->capacity > PY_SSIZE_T_MAX / (2 * (Py_ssize_t)sizeof(Hit))) {
            PyErr_NoMemory();
            return 0;
        }
        Py_ssize_t size = hits->capacity ? hits->capacity*2 : 16;
        Hit *data = PyMem_Realloc(hits->data, size*sizeof(Hit));
        if (!data) {
            PyErr_NoMemory();
            return 0;
        }
        hits->capacity = size;
        hits->data = data;
    }
    Hit hit = {a, b, n, p, depth};
    hits->data[hits->count++] = hit;
    return 1;
}

static double component(Vec v, int i) {
    return i == 0 ? v.x : i == 1 ? v.y : v.z;
}

static void face(Body *box, int axis, Vec normal, Vec *points) {
    Vec direction = box->axes[axis];
    double distance = copysign(component(box->half, axis), dot(direction, normal));
    Vec center = advance(box->position, direction, distance);
    int i = (axis+1)%3, j = (axis+2)%3;
    Vec u = scale(box->axes[i], component(box->half, i));
    Vec v = scale(box->axes[j], component(box->half, j));
    points[0] = sub(sub(center, u), v);
    points[1] = add(sub(center, v), u);
    points[2] = add(add(center, u), v);
    points[3] = add(sub(center, u), v);
}

static int plane_hits(Hits *hits, Body *plane, Body *other) {
    Vec normal = plane->axes[1];
    double distance = dot(sub(other->position, plane->position), normal);
    if (distance > other->radius) return 1;
    if (other->shape == SPHERE) {
        Vec point = advance(other->position, normal, -other->radius);
        return record_hit(hits, plane, other, normal, point, other->radius-distance);
    }
    for (int sign = -1; sign <= 1; sign += 2) {
        Vec vertices[4];
        face(other, 0, scale(other->axes[0], sign), vertices);
        for (int i = 0; i < 4; i++) {
            double depth = dot(sub(plane->position, vertices[i]), normal);
            if (depth >= -1e-9 &&
                !record_hit(hits, plane, other, normal, vertices[i], fmax(0, depth))) return 0;
        }
    }
    return 1;
}

static double clamp_extent(double value, double extent) {
    return fmax(-extent, fmin(extent, value));
}

static int sphere_hit(Hits *hits, Body *a, Body *b, double distance, PyObject *norm) {
    Vec delta = sub(b->position, a->position);
    if (a->shape == SPHERE) {
        double depth = a->radius + b->radius - distance;
        Vec axis = {1,0,0};
        Vec normal = distance > 1e-12 ? scale(delta, 1/distance) : axis;
        Vec point = advance(a->position, normal, a->radius - depth*0.5);
        return record_hit(hits, a, b, normal, point, depth);
    }
    Vec v = {dot(a->axes[0], delta), dot(a->axes[1], delta), dot(a->axes[2], delta)};
    Vec closest = {clamp_extent(v.x, a->half.x), clamp_extent(v.y, a->half.y),
                   clamp_extent(v.z, a->half.z)};
    delta = sub(v, closest);
    distance = length_of(norm, delta);
    if (distance < 0) return 0;
    if (distance > b->radius) return 1;
    double depth;
    Vec normal;
    if (distance > 1e-12) {
        normal = rotate(a, scale(delta, 1/distance));
        depth = b->radius - distance;
    } else {
        int index = 0;
        double nearest = INFINITY;
        for (int i = 0; i < 3; i++) {
            double gap = component(a->half, i) - fabs(component(v, i));
            if (gap < nearest) {
                index = i;
                nearest = gap;
            }
        }
        normal = scale(a->axes[index], component(v,index) >= 0 ? 1 : -1);
        depth = b->radius + component(a->half,index) - fabs(component(v,index));
    }
    Vec point = advance(b->position, normal, depth*0.5-b->radius);
    return record_hit(hits, a, b, normal, point, depth);
}

static Vec edge(Body *box, int axis, Vec normal) {
    Vec center = box->position;
    for (int i = 0; i < 3; i++) {
        if (i == axis) continue;
        Vec direction = box->axes[i];
        double distance = copysign(component(box->half, i), dot(direction, normal));
        center = advance(center, direction, distance);
    }
    return center;
}

/* Cota incluso con entradas degeneradas. Cada uno de los cuatro recortes
   puede emitir a lo sumo dos puntos por vértice entrante (4 * 2^4). */
static int clip(Vec *points, int count, Vec *output, Vec center, Vec axis, double extent) {
    if (!count) return 0;
    Vec previous = points[count-1];
    double start = dot(sub(previous, center), axis) - extent;
    int used = 0;
    for (int i = 0; i < count; i++) {
        Vec current = points[i];
        double end = dot(sub(current, center), axis) - extent;
        if ((start > 0) != (end > 0)) {
            output[used++] = advance(previous, sub(current, previous), start/(start-end));
        }
        if (end <= 0) output[used++] = current;
        start = end;
        previous = current;
    }
    return used;
}

static int face_hits(Hits *hits, Body *a, Body *b, int winner, Vec normal) {
    Vec points[64], scratch[32];
    int index = 0;
    double best = -1;
    for (int i = 0; i < 3; i++) {
        double score = fabs(dot(b->axes[i], normal));
        if (score > best) {
            best = score;
            index = i;
        }
    }
    face(b, index, scale(normal,-1), points);
    int count = 4;
    for (int i = 0; i < 3; i++) {
        if (i == winner) continue;
        double width = component(a->half, i);
        count = clip(points, count, scratch, a->position, a->axes[i], width);
        count = clip(scratch, count, points, a->position, scale(a->axes[i],-1), width);
    }
    for (int i = 0; i < count; i++) {
        Vec p = points[i];
        int duplicate = 0;
        for (int j = 0; j < i; j++) {
            Vec q = points[j];
            if (q.x == p.x && q.y == p.y && q.z == p.z) {
                duplicate = 1;
                break;
            }
        }
        if (duplicate) continue;
        double depth = component(a->half, winner) - dot(sub(p, a->position), normal);
        if (depth >= -1e-8 && !record_hit(hits, a, b, normal, advance(p, normal, depth*0.5),
                                         fmax(0., depth))) return 0;
    }
    return 1;
}

static double extent(Body *box, Vec axis) {
    return fabs(dot(box->axes[0], axis))*box->half.x
         + fabs(dot(box->axes[1], axis))*box->half.y
         + fabs(dot(box->axes[2], axis))*box->half.z;
}

static int box_hits(Hits *hits, Body *a, Body *b, PyObject *norm) {
    Vec delta = sub(b->position, a->position), normal;
    double best = INFINITY;
    int winner = -1;
    for (int k = 0; k < 15; k++) {
        Vec axis;
        if (k < 3) axis = a->axes[k];
        else if (k < 6) axis = b->axes[k-3];
        else {
            axis = cross(a->axes[k/3 - 2], b->axes[k%3]);
            double length = length_of(norm, axis);
            if (length < 0) return 0;
            if (length < 1e-8) continue;
            axis = scale(axis, 1/length);
        }
        double projection = dot(axis, delta);
        double depth = extent(a, axis) + extent(b, axis) - fabs(projection);
        if (depth < -1e-9) return 1;
        if (depth < best - 1e-8) {
            best = depth;
            winner = k;
            normal = projection >= 0 ? axis : scale(axis, -1);
        }
    }
    if (winner < 0) {
        PyErr_SetString(PyExc_ValueError, "sin eje de contacto finito");
        return 0;
    }
    if (winner < 3) return face_hits(hits, a, b, winner, normal);
    if (winner < 6) return face_hits(hits, b, a, winner-3, scale(normal,-1));
    int i = winner/3 - 2, j = winner%3;
    Vec u = a->axes[i], v = b->axes[j];
    Vec p = edge(a,i,normal), q = edge(b,j,scale(normal,-1));
    Vec d = sub(q, p);
    double cosine = dot(u,v);
    double t = (dot(d,u) - cosine*dot(d,v)) / fmax(1e-15, 1-cosine*cosine);
    t = clamp_extent(t, component(a->half, i));
    double s = clamp_extent(cosine*t-dot(d,v), component(b->half, j));
    t = clamp_extent(dot(d,u)+cosine*s, component(a->half, i));
    Vec point = scale(add(advance(p,u,t), advance(q,v,s)), 0.5);
    return record_hit(hits, a, b, normal, point, fmax(0., best));
}

typedef struct { Body *body; double left; } Entry;
typedef struct { Body *other; Py_ssize_t next; } Link;
typedef struct {
    Entry *order;
    Body **active, **planes;
    Link *links;
} Sweep;

static int compare_entries(const void *left, const void *right) {
    const Entry *a = left, *b = right;
    if (a->left < b->left) return -1;
    if (a->left > b->left) return 1;
    /* Un empate se resuelve por índice original en el mismo lote. */
    return (a->body > b->body) - (a->body < b->body);
}

static int linked(const Sweep *sweep, Body *a, Body *b) {
    for (Py_ssize_t i = a->link; i >= 0; i = sweep->links[i].next)
        if (sweep->links[i].other == b) return 1;
    return 0;
}

static int detect(Sweep *sweep, Hits *hits, Body *bodies, Py_ssize_t count, PyObject *norm) {
    Py_ssize_t planes = 0, solids = 0, active = 0;
    hits->count = 0;
    for (Py_ssize_t i = 0; i < count; i++) {
        Body *b = bodies + i;
        if (b->shape == PLANE) {
            sweep->planes[planes++] = b;
        } else {
            Entry entry = {b, b->position.x - b->radius};
            if (!isfinite(entry.left)) {
                PyErr_SetString(PyExc_ValueError, "posición o radio inválidos");
                return 0;
            }
            sweep->order[solids++] = entry;
        }
    }
    qsort(sweep->order, solids, sizeof(Entry), compare_entries);
    for (Py_ssize_t i = 0; i < solids; i++) {
        Entry entry = sweep->order[i];
        Body *b = entry.body;
        if (b->mass) {
            for (Py_ssize_t j = 0; j < planes; j++) {
                Body *plane = sweep->planes[j];
                if (!linked(sweep, b, plane) && !plane_hits(hits, plane, b)) return 0;
            }
        }
        Py_ssize_t kept = 0;
        for (Py_ssize_t j = 0; j < active; j++) {
            Body *a = sweep->active[j];
            if (a->position.x + a->radius < entry.left) continue;
            sweep->active[kept++] = a;
            if ((!a->mass && !b->mass) || linked(sweep, b, a)) continue;
            Vec delta = sub(a->position, b->position);
            double radii = a->radius + b->radius;
            /* El descarte estricto conserva los empates y admite que dos
               coordenadas finitas muy distantes desborden al restar. */
            if (fabs(delta.y) > radii || fabs(delta.z) > radii) continue;
            double distance = length_of(norm, delta);
            if (distance < 0) return 0;
            if (distance > radii) continue;
            if (b->shape == SPHERE) {
                if (!sphere_hit(hits, a, b, distance, norm)) return 0;
            } else if (a->shape == SPHERE) {
                if (!sphere_hit(hits, b, a, distance, norm)) return 0;
            } else if (!box_hits(hits, a, b, norm)) return 0;
        }
        sweep->active[kept++] = b;
        active = kept;
    }
    return 1;
}
