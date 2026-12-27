/* Impulsos secuenciales. Copiar las entradas al lote antes de liberar el GIL.
   Conservar el orden y la precisión double de la referencia en Python. */
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <math.h>

typedef struct { double x,y,z; } Vec;
typedef struct {
    Vec position, velocity, spin, axes[3], inverse;
    double mass, bounce, friction;
} Body;
typedef struct {
    Body *a, *b;
    Vec axis, ra, rb, ia, ib, da, db;
    double mass, target, total;
    int limited;
} Row;
typedef struct { Row normal, first, second; double friction; } Contact;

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
static Vec tensor(Body *body, Vec r) {
    Vec *axes=body->axes;
    Vec out=scale(axes[0],dot(axes[0],r)*body->inverse.x);
    out=advance(out,axes[1],dot(axes[1],r)*body->inverse.y);
    return advance(out,axes[2],dot(axes[2],r)*body->inverse.z);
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
static int pair_ok(Py_ssize_t i,Py_ssize_t j,Py_ssize_t count) {
    if(i<0 || j<0 || i>=count || j>=count || i==j) {
        PyErr_SetString(PyExc_ValueError,"índices de cuerpos inválidos");
        return 0;
    }
    return 1;
}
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
        if(!PyArg_ParseTuple(PyTuple_GET_ITEM(args[0],k),"(ddd)(ddd)(ddd)((ddd)(ddd)(ddd))(ddd)ddd",
            VEC(b->position),VEC(b->velocity),VEC(b->spin),VEC(b->axes[0]),
            VEC(b->axes[1]),VEC(b->axes[2]),VEC(b->inverse),&b->mass,&b->bounce,&b->friction)) goto done;
    }
    for(Py_ssize_t k=0;k<nr;k++) {
        Py_ssize_t i,j;
        Vec n,p,q;
        double target;
        int angular;
        if(!PyArg_ParseTuple(PyTuple_GET_ITEM(args[1],k),"nn(ddd)(ddd)(ddd)dp",
            &i,&j,VEC(n),VEC(p),VEC(q),&target,&angular) || !pair_ok(i,j,nb)) goto done;
        prepare(rows+k,bodies+i,bodies+j,n,p,q,target,angular);
    }
    for(Py_ssize_t k=0;k<nc;k++) {
        Py_ssize_t i,j;
        Vec n,p;
        double depth;
        if(!PyArg_ParseTuple(PyTuple_GET_ITEM(args[2],k),"nn(ddd)(ddd)d",
            &i,&j,VEC(n),VEC(p),&depth) || !pair_ok(i,j,nb)) goto done;
        Body *a=bodies+i, *b=bodies+j;
        Contact *c=contacts+k;
        prepare(&c->normal,a,b,n,p,p,0,0);
        double velocity=speed(&c->normal);
        double bounce=velocity<-.5?-fmax(a->bounce,b->bounce)*velocity:0;
        c->normal.target=fmax(bounce,fmin(3.,.2*fmax(0.,depth-.0005)/dt));
        Vec x={1,0,0}, y={0,1,0};
        Vec u=cross(n,fabs(n.y)<.9?y:x);
        double length=sqrt(dot(u,u));
        if(!(length>0)) {
            PyErr_SetString(PyExc_ValueError,"normal de contacto inválida");
            goto done;
        }
        u=scale(u,1/length);
        prepare(&c->first,a,b,u,p,p,0,0);
        prepare(&c->second,a,b,cross(n,u),p,p,0,0);
        c->friction=sqrt(a->friction*b->friction);
    }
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
static PyMethodDef methods[]={
    {"solve",(PyCFunction)(void (*)(void))solve,METH_FASTCALL,"Resolver impulsos por lote."},
    {NULL,NULL,0,NULL}
};
static struct PyModuleDef module={PyModuleDef_HEAD_INIT,"rigid_ext",NULL,-1,methods};
PyMODINIT_FUNC PyInit_rigid_ext(void) { return PyModule_Create(&module); }
