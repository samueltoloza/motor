/* Extensión CPython para calcular `view_proj` y traslaciones derivadas en una sola llamada. */
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <math.h>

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

static void write_translated(float *dst, const float *m, float x, float y, float z) {
    dst[0] = m[0];  dst[1] = m[1];  dst[2] = m[2];  dst[3] = m[3];
    dst[4] = m[4];  dst[5] = m[5];  dst[6] = m[6];  dst[7] = m[7];
    dst[8] = m[8];  dst[9] = m[9];  dst[10] = m[10]; dst[11] = m[11];
    dst[12] = x * m[0] + y * m[4] + z * m[8] + m[12];
    dst[13] = x * m[1] + y * m[5] + z * m[9] + m[13];
    dst[14] = x * m[2] + y * m[6] + z * m[10] + m[14];
    dst[15] = x * m[3] + y * m[7] + z * m[11] + m[15];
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

    float fxf = (float)fx, fyf = (float)fy, fzf = (float)fz;
    float uxf = (float)ux, uyf = (float)uy, uzf = (float)uz;
    float exf = (float)ex, eyf = (float)ey, ezf = (float)ez;

    float fwd_norm = sqrtf(fxf * fxf + fyf * fyf + fzf * fzf);
    if (fwd_norm == 0.0f) {
        PyErr_SetString(PyExc_ValueError, "look_to: dirección de vista nula");
        return NULL;
    }
    float inv_fwd = 1.0f / fwd_norm;
    fxf *= inv_fwd;
    fyf *= inv_fwd;
    fzf *= inv_fwd;

    float rx = fyf * uzf - fzf * uyf;
    float ry = fzf * uxf - fxf * uzf;
    float rz = fxf * uyf - fyf * uxf;
    float right_norm = sqrtf(rx * rx + ry * ry + rz * rz);
    if (right_norm == 0.0f) {
        PyErr_SetString(
            PyExc_ValueError,
            "look_to: la dirección de vista es paralela al vector 'arriba'"
        );
        return NULL;
    }
    float inv_right = 1.0f / right_norm;
    rx *= inv_right;
    ry *= inv_right;
    rz *= inv_right;

    float tux = ry * fzf - rz * fyf;
    float tuy = rz * fxf - rx * fzf;
    float tuz = rx * fyf - ry * fxf;

    float f = 1.0f / tanf((float)(fov_y * 0.5));
    float px = f / (float)aspect;
    float py = f;
    float pz = (float)(far_z / (near_z - far_z));
    float pw = (float)((near_z * far_z) / (near_z - far_z));

    float tx = -(rx * exf + ry * eyf + rz * ezf);
    float ty = -(tux * exf + tuy * eyf + tuz * ezf);
    float tz = fxf * exf + fyf * eyf + fzf * ezf;

    float m[16];
    m[0] = rx * px;  m[1] = tux * py; m[2] = -fxf * pz;     m[3] = fxf;
    m[4] = ry * px;  m[5] = tuy * py; m[6] = -fyf * pz;     m[7] = fyf;
    m[8] = rz * px;  m[9] = tuz * py; m[10] = -fzf * pz;    m[11] = fzf;
    m[12] = tx * px; m[13] = ty * py; m[14] = tz * pz + pw; m[15] = -tz;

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
        write_translated(dst_ptr, m, (float)ox, (float)oy, (float)oz);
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
