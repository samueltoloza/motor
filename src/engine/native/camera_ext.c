/* Extensión CPython para calcular `view_proj` y traslaciones derivadas en una sola llamada. */
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <math.h>
#include <string.h>

static int extract_f32_buf(PyObject *obj, Py_buffer *view, float **ptr_out) {
    if (PyObject_GetBuffer(obj, view, PyBUF_WRITABLE | PyBUF_C_CONTIGUOUS) < 0) {
        return -1;
    }
    if (view->len < (Py_ssize_t)(16 * sizeof(float))) {
        PyBuffer_Release(view);
        PyErr_SetString(PyExc_ValueError, "el buffer de matriz debe tener al menos 16 float32");
        return -1;
    }
    *ptr_out = (float *)view->buf;
    return 0;
}

typedef struct {
    double rx, ry, rz;
    double ux, uy, uz;
    double fx, fy, fz;
    double px, py, pz, pw;
} FollowProjection;

/* La última fila proyecta el origen de la pieza relativo al ojo. Calcularla
 * desde la matriz float32 ya redondeada pierde el desplazamiento local. */
static void write_translation(float *dst, const FollowProjection *p,
                              double x, double y, double z) {
    double depth = x * p->fx + y * p->fy + z * p->fz;
    dst[12] = (float)((x * p->rx + y * p->ry + z * p->rz) * p->px);
    dst[13] = (float)((x * p->ux + y * p->uy + z * p->uz) * p->py);
    dst[14] = (float)(-depth * p->pz + p->pw);
    dst[15] = (float)depth;
}

static PyObject *py_fill_follow_vp_batch(PyObject *self, PyObject *const *args, Py_ssize_t nargs) {
    /* Firma:
     * (ex, ey, ez, fx, fy, fz, ux, uy, uz, fov_y, aspect, near_z, far_z,
     *  base_out, offsets, translated_outs)
     */
    (void)self;
    if (nargs != 16) {
        PyErr_SetString(PyExc_TypeError, "fill_follow_vp_batch requiere exactamente 16 argumentos");
        return NULL;
    }

    double ex = PyFloat_AsDouble(args[0]);
    double ey = PyFloat_AsDouble(args[1]);
    double ez = PyFloat_AsDouble(args[2]);
    double fx = PyFloat_AsDouble(args[3]);
    double fy = PyFloat_AsDouble(args[4]);
    double fz = PyFloat_AsDouble(args[5]);
    double ux = PyFloat_AsDouble(args[6]);
    double uy = PyFloat_AsDouble(args[7]);
    double uz = PyFloat_AsDouble(args[8]);
    double fov_y = PyFloat_AsDouble(args[9]);
    double aspect = PyFloat_AsDouble(args[10]);
    double near_z = PyFloat_AsDouble(args[11]);
    double far_z = PyFloat_AsDouble(args[12]);
    if (PyErr_Occurred()) {
        return NULL;
    }
    if (aspect <= 0.0) {
        PyErr_SetString(
            PyExc_ValueError,
            "una relación de aspecto no positiva da una matriz sin inversa"
        );
        return NULL;
    }

    double fwd_norm = sqrt(fx * fx + fy * fy + fz * fz);
    if (fwd_norm == 0.0) {
        PyErr_SetString(PyExc_ValueError, "look_to: dirección de vista nula");
        return NULL;
    }
    /* Normalizar antes del cruce puede separar dos vectores paralelos por redondeo. */
    double rx = fy * uz - fz * uy;
    double ry = fz * ux - fx * uz;
    double rz = fx * uy - fy * ux;
    double right_norm = sqrt(rx * rx + ry * ry + rz * rz);
    if (right_norm == 0.0) {
        PyErr_SetString(
            PyExc_ValueError,
            "look_to: la dirección de vista es paralela al vector 'arriba'"
        );
        return NULL;
    }
    double inv_fwd = 1.0 / fwd_norm;
    fx *= inv_fwd;
    fy *= inv_fwd;
    fz *= inv_fwd;
    double inv_right = 1.0 / right_norm;
    rx *= inv_right;
    ry *= inv_right;
    rz *= inv_right;

    double tux = ry * fz - rz * fy;
    double tuy = rz * fx - rx * fz;
    double tuz = rx * fy - ry * fx;
    double py = 1.0 / tan(fov_y * 0.5);
    double px = py / aspect;
    double pz = far_z / (near_z - far_z);
    double pw = near_z * far_z / (near_z - far_z);
    const FollowProjection projection = {
        rx, ry, rz, tux, tuy, tuz, fx, fy, fz, px, py, pz, pw
    };

    float m[16] = {
        (float)(rx * px), (float)(tux * py), (float)(-fx * pz), (float)fx,
        (float)(ry * px), (float)(tuy * py), (float)(-fy * pz), (float)fy,
        (float)(rz * px), (float)(tuz * py), (float)(-fz * pz), (float)fz
    };
    write_translation(m, &projection, -ex, -ey, -ez);

    Py_buffer base_view;
    float *base_ptr = NULL;
    if (extract_f32_buf(args[13], &base_view, &base_ptr) < 0) {
        return NULL;
    }
    memcpy(base_ptr, m, 16 * sizeof(float));
    PyBuffer_Release(&base_view);

    PyObject *offsets = PySequence_Fast(args[14], "offsets debe ser una secuencia");
    if (offsets == NULL) {
        return NULL;
    }
    PyObject *outs = PySequence_Fast(args[15], "translated_outs debe ser una secuencia");
    if (outs == NULL) {
        Py_DECREF(offsets);
        return NULL;
    }
    Py_ssize_t count = PySequence_Fast_GET_SIZE(offsets);
    if (count != PySequence_Fast_GET_SIZE(outs)) {
        Py_DECREF(offsets);
        Py_DECREF(outs);
        PyErr_SetString(PyExc_ValueError, "offsets y translated_outs deben tener la misma longitud");
        return NULL;
    }

    PyObject **off_items = PySequence_Fast_ITEMS(offsets);
    PyObject **out_items = PySequence_Fast_ITEMS(outs);
    for (Py_ssize_t i = 0; i < count; i++) {
        PyObject *off = PySequence_Fast(off_items[i], "cada offset debe tener 3 coordenadas");
        if (off == NULL || PySequence_Fast_GET_SIZE(off) != 3) {
            Py_XDECREF(off);
            Py_DECREF(offsets);
            Py_DECREF(outs);
            if (!PyErr_Occurred()) {
                PyErr_SetString(PyExc_ValueError, "cada offset debe tener 3 coordenadas");
            }
            return NULL;
        }
        PyObject **xyz = PySequence_Fast_ITEMS(off);
        double ox = PyFloat_AsDouble(xyz[0]);
        double oy = PyFloat_AsDouble(xyz[1]);
        double oz = PyFloat_AsDouble(xyz[2]);
        Py_DECREF(off);
        if (PyErr_Occurred()) {
            Py_DECREF(offsets);
            Py_DECREF(outs);
            return NULL;
        }

        Py_buffer dst_view;
        float *dst_ptr = NULL;
        if (extract_f32_buf(out_items[i], &dst_view, &dst_ptr) < 0) {
            Py_DECREF(offsets);
            Py_DECREF(outs);
            return NULL;
        }
        memcpy(dst_ptr, m, 12 * sizeof(float));
        write_translation(dst_ptr, &projection, ox - ex, oy - ey, oz - ez);
        PyBuffer_Release(&dst_view);
    }

    Py_DECREF(offsets);
    Py_DECREF(outs);
    Py_RETURN_NONE;
}

static PyMethodDef camera_methods[] = {
    {
        "fill_follow_vp_batch",
        (PyCFunction)py_fill_follow_vp_batch,
        METH_FASTCALL,
        "Calcula view_proj y sus copias trasladadas en float32.",
    },
    {NULL, NULL, 0, NULL},
};

static struct PyModuleDef camera_module = {
    PyModuleDef_HEAD_INIT,
    "camera_ext",
    "Kernels nativos de proyección y traslación de cámara (METH_FASTCALL).",
    -1,
    camera_methods,
};

PyMODINIT_FUNC PyInit_camera_ext(void) {
    return PyModule_Create(&camera_module);
}
