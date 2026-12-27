/* Impulsos secuenciales. Copiar las entradas al lote antes de liberar el GIL.
   Conservar el orden y la precisión double de la referencia en Python. */
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <math.h>

typedef struct { double x,y,z; } Vec;
enum Shape { PLANE, BOX, SPHERE };
typedef struct {
    Vec position, velocity, spin, axes[3], inverse;
    double mass, bounce, friction;  /* mass es la masa inversa. */
    Vec half;
    double radius;
    enum Shape shape;
    Py_ssize_t link;
} Body;
typedef struct {
    Body *a, *b;
    Vec axis, ra, rb, ia, ib, da, db;
    double mass, target, total;
    int limited;
} Row;
typedef struct { Row normal, first, second; double friction; } Contact;

static Vec add(Vec a, Vec b) {
    Vec v = {a.x+b.x, a.y+b.y, a.z+b.z};
    return v;
}
static Vec sub(Vec a, Vec b) {
    Vec v = {a.x-b.x,a.y-b.y,a.z-b.z};
    return v;
}
static Vec scale(Vec a, double s) {
    Vec v = {a.x*s,a.y*s,a.z*s};
    return v;
}
static Vec advance(Vec a, Vec b, double s) {
    Vec v = {a.x+b.x*s,a.y+b.y*s,a.z+b.z*s};
    return v;
}
static Vec cross(Vec a, Vec b) {
    Vec v = {a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x};
    return v;
}
static double dot(Vec a,Vec b) {
    return a.x*b.x+a.y*b.y+a.z*b.z;
}
static Vec transform(Body *body, Vec r, Vec diagonal) {
    Vec *axes=body->axes;
    Vec out=scale(axes[0],dot(axes[0],r)*diagonal.x);
    out=advance(out,axes[1],dot(axes[1],r)*diagonal.y);
    return advance(out,axes[2],dot(axes[2],r)*diagonal.z);
}
static Vec tensor(Body *body, Vec r) {
    return transform(body, r, body->inverse);
}
static void prepare(Row *row,Body *a,Body *b,Vec n,Vec p,Vec q,double target,int angular) {
    Vec zero={0,0,0};
    row->a=a;
    row->b=b;
    row->axis=angular?zero:n;
    row->ra=angular?n:cross(sub(p,a->position),n);
    row->rb=angular?n:cross(sub(q,b->position),n);
    row->ia=tensor(a,row->ra);
    row->ib=tensor(b,row->rb);
    row->da=scale(row->axis,-a->mass);
    row->db=scale(row->axis,b->mass);
    double inverse=angular?0:a->mass+b->mass;
    inverse+=dot(row->ra,row->ia)+dot(row->rb,row->ib);
    row->mass=inverse?1/inverse:0;
    row->target=target;
    row->total=0;
    row->limited=angular;
}
static double speed(Row *row) {
    Body *a=row->a, *b=row->b;
    return dot(b->velocity,row->axis)-dot(a->velocity,row->axis)
           +dot(b->spin,row->rb)-dot(a->spin,row->ra);
}
static void commit(Row *row,double value) {
    double change=value-row->total;
    row->total=value;
    if(fabs(change)<1e-14) return;
    Body *a=row->a, *b=row->b;
    if(a->mass) {
        a->velocity=advance(a->velocity,row->da,change);
        a->spin=advance(a->spin,row->ia,-change);
    }
    if(b->mass) {
        b->velocity=advance(b->velocity,row->db,change);
        b->spin=advance(b->spin,row->ib,change);
    }
}

static void impulse(Row *row,double low,double high) {
    double value=row->total+(row->target-speed(row))*row->mass;
    if(value<low) value=low;
    if(value>high) value=high;
    commit(row,value);
}
#define VEC(v) &(v).x,&(v).y,&(v).z
#include "rigid_motion.h"
#include "rigid_geometry.h"

static int pair_ok(Py_ssize_t i,Py_ssize_t j,Py_ssize_t count) {
    if(i<0 || j<0 || i>=count || j>=count || i==j) {
        PyErr_SetString(PyExc_ValueError,"índices de cuerpos inválidos");
        return 0;
    }
    return 1;
}

static int prepare_contact(Contact *c, Body *a, Body *b, Vec n, Vec p, double depth, double dt) {
    prepare(&c->normal,a,b,n,p,p,0,0);
    double velocity=speed(&c->normal);
    double bounce=velocity<-.5?-fmax(a->bounce,b->bounce)*velocity:0;
    c->normal.target=fmax(bounce,fmin(3.,.2*fmax(0.,depth-.0005)/dt));
    Vec x={1,0,0}, y={0,1,0};
    Vec u=cross(n,fabs(n.y)<.9?y:x);
    double length=sqrt(dot(u,u));
    if(!(length>0)) {
        PyErr_SetString(PyExc_ValueError,"normal de contacto inválida");
        return 0;
    }
    u=scale(u,1/length);
    prepare(&c->first,a,b,u,p,p,0,0);
    prepare(&c->second,a,b,cross(n,u),p,p,0,0);
    c->friction=sqrt(a->friction*b->friction);
    return 1;
}

static void solve_rows(Row *rows, Py_ssize_t nr, Contact *contacts, Py_ssize_t nc, long iterations) {
    Py_BEGIN_ALLOW_THREADS
    for(long pass=0;pass<iterations;pass++) {
        for(Py_ssize_t k=0;k<nr;k++)
            impulse(rows+k,rows[k].limited?0:-INFINITY,INFINITY);
        for(Py_ssize_t k=0;k<nc;k++) {
            Contact *c=contacts+k;
            impulse(&c->normal,0,INFINITY);
            double limit=c->normal.total*c->friction;
            double x=c->first.total-speed(&c->first)*c->first.mass;
            double y=c->second.total-speed(&c->second)*c->second.mass;
            double squared=x*x+y*y;
            if(squared>limit*limit) {
                double factor=limit/sqrt(squared);
                x*=factor;
                y*=factor;
            }
            commit(&c->first,x);
            commit(&c->second,y);
        }
    }
    Py_END_ALLOW_THREADS
}

/* API de resolución aislada de la fase 37. */
static PyObject *solve(PyObject *self,PyObject *const *args,Py_ssize_t nargs) {
    if(nargs!=5 || !PyTuple_CheckExact(args[0]) || !PyTuple_CheckExact(args[1])
         || !PyTuple_CheckExact(args[2])) {
        PyErr_SetString(PyExc_TypeError,"se requieren tres tuplas, iteraciones y paso");
        return NULL;
    }
    Py_ssize_t nb=PyTuple_GET_SIZE(args[0]), nr=PyTuple_GET_SIZE(args[1]);
    Py_ssize_t nc=PyTuple_GET_SIZE(args[2]);
    long iterations=PyLong_AsLong(args[3]);
    double dt=PyFloat_AsDouble(args[4]);
    if(PyErr_Occurred()) return NULL;
    if(iterations<1 || iterations>128 || !(dt>0 && dt<=1)) {
        PyErr_SetString(PyExc_ValueError,"paso o iteraciones inválidos");
        return NULL;
    }
    Body *bodies=PyMem_Calloc(nb,sizeof(Body));
    Row *rows=PyMem_Calloc(nr,sizeof(Row));
    Contact *contacts=PyMem_Calloc(nc,sizeof(Contact));
    PyObject *result=NULL;
    if(!bodies || !rows || !contacts) {
        PyErr_NoMemory();
        goto done;
    }
    for(Py_ssize_t k=0;k<nb;k++) {
        Body *b=bodies+k;
        if (!PyTuple_Check(PyTuple_GET_ITEM(args[0],k))) {
            PyErr_SetString(PyExc_TypeError,"se esperaba una tupla por elemento");
            goto done;
        }
        if(!PyArg_ParseTuple(PyTuple_GET_ITEM(args[0],k),"(ddd)(ddd)(ddd)((ddd)(ddd)(ddd))(ddd)ddd",
            VEC(b->position),VEC(b->velocity),VEC(b->spin),VEC(b->axes[0]),
            VEC(b->axes[1]),VEC(b->axes[2]),VEC(b->inverse),&b->mass,&b->bounce,&b->friction)) goto done;
    }
    for(Py_ssize_t k=0;k<nr;k++) {
        Py_ssize_t i,j;
        Vec n,p,q;
        double target;
        int angular;
        if (!PyTuple_Check(PyTuple_GET_ITEM(args[1],k))) {
            PyErr_SetString(PyExc_TypeError,"se esperaba una tupla por elemento");
            goto done;
        }
        if(!PyArg_ParseTuple(PyTuple_GET_ITEM(args[1],k),"nn(ddd)(ddd)(ddd)dp",
            &i,&j,VEC(n),VEC(p),VEC(q),&target,&angular) || !pair_ok(i,j,nb)) goto done;
        prepare(rows+k,bodies+i,bodies+j,n,p,q,target,angular);
    }
    for(Py_ssize_t k=0;k<nc;k++) {
        Py_ssize_t i,j;
        Vec n,p;
        double depth;
        if (!PyTuple_Check(PyTuple_GET_ITEM(args[2],k))) {
            PyErr_SetString(PyExc_TypeError,"se esperaba una tupla por elemento");
            goto done;
        }
        if(!PyArg_ParseTuple(PyTuple_GET_ITEM(args[2],k),"nn(ddd)(ddd)d",
            &i,&j,VEC(n),VEC(p),&depth) || !pair_ok(i,j,nb)) goto done;
        Body *a=bodies+i, *b=bodies+j;
        Contact *c=contacts+k;
        if (!prepare_contact(c, a, b, n, p, depth, dt)) goto done;
    }
    solve_rows(rows, nr, contacts, nc, iterations);
    result=PyTuple_New(nb);
    if(!result) goto done;
    for(Py_ssize_t k=0;k<nb;k++) {
        Vec v=bodies[k].velocity,w=bodies[k].spin;
        PyObject *item=Py_BuildValue("((ddd)(ddd))",v.x,v.y,v.z,w.x,w.y,w.z);
        if(!item) {Py_CLEAR(result);goto done;}
        PyTuple_SET_ITEM(result,k,item);
    }
done:
    PyMem_Free(contacts);
    PyMem_Free(rows);
    PyMem_Free(bodies);
    return result;
}

typedef struct {
    Body *a, *b;
    Vec p, q;
    double length, swing;
} Joint;

static int read_body(PyObject *item, Body *body, Motion *motion) {
    const char *shape;
    Quaternion *q = &motion->rotation;
    if (!PyTuple_Check(item)) {
        PyErr_SetString(PyExc_TypeError, "se esperaba una tupla por cuerpo");
        return 0;
    }
    if (!PyArg_ParseTuple(item, "(ddd)(ddd)(ddd)((ddd)(ddd)(ddd))(ddd)ddd"
                               "(ddd)(dddd)(ddd)(ddd)s(ddd)d",
                          VEC(body->position), VEC(body->velocity), VEC(body->spin),
                          VEC(body->axes[0]), VEC(body->axes[1]), VEC(body->axes[2]),
                          VEC(body->inverse), &body->mass, &body->bounce, &body->friction,
                          VEC(motion->inertia), &q->x, &q->y, &q->z, &q->w,
                          VEC(motion->force), VEC(motion->torque),
                          &shape, VEC(body->half), &body->radius)) return 0;
    body->link = -1;
    if (!strcmp(shape, "box")) body->shape = BOX;
    else if (!strcmp(shape, "sphere")) body->shape = SPHERE;
    else if (!strcmp(shape, "plane") && !body->mass) body->shape = PLANE;
    else {
        PyErr_SetString(PyExc_ValueError, "forma inválida");
        return 0;
    }
    return 1;
}

static PyObject *snapshot(Body *bodies, Motion *motions, Py_ssize_t nb, Hits *hits) {
    PyObject *states = PyTuple_New(nb);
    if (!states) return NULL;
    PyObject *points = PyTuple_New(hits->count);
    if (!points) {
        Py_DECREF(states);
        return NULL;
    }
    for (Py_ssize_t i = 0; i < nb; i++) {
        PyObject *item = bodies[i].mass ? state_of(bodies+i, motions+i) : Py_NewRef(Py_None);
        if (!item) goto error;
        PyTuple_SET_ITEM(states, i, item);
    }
    for (Py_ssize_t i = 0; i < hits->count; i++) {
        Hit *hit = hits->data+i;
        PyObject *item = Py_BuildValue("(nn(ddd)(ddd)d)", (Py_ssize_t)(hit->a-bodies),
                                       (Py_ssize_t)(hit->b-bodies), XYZ(hit->point),
                                       XYZ(hit->normal), hit->depth);
        if (!item) goto error;
        PyTuple_SET_ITEM(points, i, item);
    }
    return Py_BuildValue("NN", states, points);
error:
    Py_DECREF(points);
    Py_DECREF(states);
    return NULL;
}

/* Lote privado durante el paso. Solo publicar el estado si se pudieron
   completar todos los subpasos y reservar la salida entera. */
static PyObject *step(PyObject *self, PyObject *const *args, Py_ssize_t nargs) {
    if (nargs != 7 || !PyTuple_CheckExact(args[0]) || !PyTuple_CheckExact(args[1])
        || !PyTuple_Check(args[2]) || !PyCallable_Check(args[6])) {
        PyErr_SetString(PyExc_TypeError, "lote de cuerpos, uniones o parámetros inválidos");
        return NULL;
    }
    Vec gravity;
    if (!PyArg_ParseTuple(args[2], "ddd", VEC(gravity))) return NULL;
    long iterations = PyLong_AsLong(args[3]);
    long substeps = PyLong_AsLong(args[4]);
    double dt = PyFloat_AsDouble(args[5]);
    if (PyErr_Occurred()) return NULL;
    if (iterations < 1 || iterations > 128 || substeps < 1 || substeps > 128 ||
        !(dt >= 1e-9 && dt <= 1)) {
        PyErr_SetString(PyExc_ValueError, "paso o iteraciones inválidos");
        return NULL;
    }
    dt /= substeps;
    PyObject *norm = args[6], *result = NULL;
    Py_ssize_t nb = PyTuple_GET_SIZE(args[0]), nj = PyTuple_GET_SIZE(args[1]);
    Body *bodies = PyMem_Calloc(nb, sizeof(Body));
    Motion *motions = PyMem_Calloc(nb, sizeof(Motion));
    Joint *joints = PyMem_Calloc(nj, sizeof(Joint));
    Row *rows = PyMem_Calloc(nj, 4*sizeof(Row));
    Contact *contacts = NULL;
    Py_ssize_t capacity = 0;
    Hits hits = {0};
    Sweep sweep = {PyMem_Calloc(nb, sizeof(Entry)), PyMem_Calloc(nb, sizeof(Body *)),
                   PyMem_Calloc(nb, sizeof(Body *)), PyMem_Calloc(nj, 2*sizeof(Link))};
    if (!bodies || !motions || !joints || !rows || !sweep.order || !sweep.active ||
        !sweep.planes || !sweep.links) {
        PyErr_NoMemory();
        goto done;
    }
    for (Py_ssize_t k = 0; k < nb; k++) {
        if (!read_body(PyTuple_GET_ITEM(args[0],k), bodies+k, motions+k)) goto done;
    }
    for (Py_ssize_t k = 0; k < nj; k++) {
        PyObject *item = PyTuple_GET_ITEM(args[1],k);
        if (!PyTuple_Check(item)) {
            PyErr_SetString(PyExc_TypeError, "se esperaba una tupla por articulación");
            goto done;
        }
        Joint *joint = joints+k;
        Py_ssize_t i, j;
        if (!PyArg_ParseTuple(item, "nn(ddd)(ddd)dd", &i, &j, VEC(joint->p), VEC(joint->q),
                              &joint->length, &joint->swing) || !pair_ok(i,j,nb)) goto done;
        joint->a = bodies+i;
        joint->b = bodies+j;
        Link first = {joint->b, joint->a->link}, second = {joint->a, joint->b->link};
        sweep.links[2*k] = first;
        sweep.links[2*k+1] = second;
        joint->a->link = 2*k;
        joint->b->link = 2*k+1;
    }
    for (long pass = 0; pass < substeps; pass++) {
        for (Py_ssize_t k = 0; k < nb; k++) {
            Body *b = bodies+k;
            if (!b->mass) continue;
            Vec acceleration = advance(gravity, motions[k].force, b->mass);
            b->velocity = advance(b->velocity, acceleration, dt);
            b->spin = advance(b->spin, tensor(b, motions[k].torque), dt);
        }
        if (!detect(&sweep, &hits, bodies, nb, norm)) goto done;
        Py_ssize_t nr = 0;
        for (Py_ssize_t k = 0; k < nj; k++) {
            Joint *j = joints+k;
            int count = joint_rows(rows+nr, j->a, j->b, j->p, j->q, j->length, j->swing, dt, norm);
            if (count < 0) goto done;
            nr += count;
        }
        if (capacity < hits.count) {
            PyMem_Free(contacts);
            contacts = PyMem_Calloc(hits.capacity, sizeof(Contact));
            if (!contacts) {
                PyErr_NoMemory();
                goto done;
            }
            capacity = hits.capacity;
        }
        for (Py_ssize_t k = 0; k < hits.count; k++) {
            Hit *h = hits.data+k;
            if (!prepare_contact(contacts+k,h->a,h->b,h->normal,h->point,h->depth,dt)) goto done;
        }
        if (nr || hits.count) solve_rows(rows, nr, contacts, hits.count, iterations);
        for (Py_ssize_t k = 0; k < nb; k++) {
            if (bodies[k].mass && !integrate(bodies+k, motions+k, dt, norm)) goto done;
        }
    }
    result = snapshot(bodies, motions, nb, &hits);
done:
    PyMem_Free(sweep.links);
    PyMem_Free(sweep.planes);
    PyMem_Free(sweep.active);
    PyMem_Free(sweep.order);
    PyMem_Free(hits.data);
    PyMem_Free(contacts);
    PyMem_Free(rows);
    PyMem_Free(joints);
    PyMem_Free(motions);
    PyMem_Free(bodies);
    return result;
}

static PyMethodDef methods[]={
    {"step",(PyCFunction)(void (*)(void))step,METH_FASTCALL,"Avanzar el lote de cuerpos."},
    {"solve",(PyCFunction)(void (*)(void))solve,METH_FASTCALL,"Resolver impulsos por lote."},
    {NULL,NULL,0,NULL}
};
static struct PyModuleDef module={PyModuleDef_HEAD_INIT,"rigid_ext",NULL,-1,methods};
PyMODINIT_FUNC PyInit_rigid_ext(void) { return PyModule_Create(&module); }
