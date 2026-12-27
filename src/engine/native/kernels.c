/* Desfiltrado PNG. Entrada inmutable y salida privada mientras el GIL está libre. */
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <stdlib.h>
#include <string.h>

#if defined(__x86_64__) || defined(_M_X64)
#include <emmintrin.h>

/* RGBA: cuatro predictores independientes. Las cargas de 4 bytes no leen
   fuera de fila ni requieren alineación. Los empates priorizan izquierda. */
static inline __m128i pixel(const unsigned char *bytes) {
    int value;
    memcpy(&value, bytes, sizeof(value));
    return _mm_unpacklo_epi8(_mm_cvtsi32_si128(value), _mm_setzero_si128());
}

static inline __m128i magnitude(__m128i v) {
    return _mm_max_epi16(v, _mm_sub_epi16(_mm_setzero_si128(), v));
}

static inline __m128i choose(__m128i mask, __m128i yes, __m128i no) {
    return _mm_or_si128(_mm_and_si128(mask, yes), _mm_andnot_si128(mask, no));
}

static void rgba_paeth(unsigned char *row, const unsigned char *src,
                       const unsigned char *prev, Py_ssize_t stride) {
    __m128i left = _mm_setzero_si128();
    __m128i corner = left;
    __m128i mask = _mm_set1_epi16(255);
    for (Py_ssize_t x = 0; x < stride; x += 4) {
        __m128i up = pixel(prev + x);
        __m128i ac = _mm_sub_epi16(up, corner);
        __m128i bc = _mm_sub_epi16(left, corner);
        __m128i a = magnitude(ac), b = magnitude(bc);
        __m128i c = magnitude(_mm_add_epi16(ac, bc));
        __m128i best = _mm_min_epi16(_mm_min_epi16(a,b),c);
        __m128i pred = choose(_mm_cmpeq_epi16(a,best), left,
                         choose(_mm_cmpeq_epi16(b,best), up, corner));
        left = _mm_and_si128(mask, _mm_add_epi16(pred, pixel(src + x)));
        int value = _mm_cvtsi128_si32(_mm_packus_epi16(left,left));
        memcpy(row + x, &value, sizeof(value));
        corner = up;
    }
}
#endif

static inline int paeth(int left, int up, int corner) {
    int a = abs(up - corner);
    int b = abs(left - corner);
    int c = abs(left + up - 2 * corner);
    return a <= b && a <= c ? left : (b <= c ? up : corner);
}

static PyObject *unfilter(PyObject *self, PyObject *const *args, Py_ssize_t nargs) {
    if (nargs != 4 || !PyBytes_CheckExact(args[0])) {
        PyErr_SetString(PyExc_TypeError, "se requieren bytes, alto, ancho y canales");
        return NULL;
    }
    Py_ssize_t height = PyLong_AsSsize_t(args[1]);
    if (PyErr_Occurred()) return NULL;
    Py_ssize_t width = PyLong_AsSsize_t(args[2]);
    if (PyErr_Occurred()) return NULL;
    Py_ssize_t channels = PyLong_AsSsize_t(args[3]);
    if (PyErr_Occurred()) return NULL;
    if (channels < 1 || channels > 4 || height < 1 || width < 1 ||
        width > (PY_SSIZE_T_MAX - 1) / channels) {
        PyErr_SetString(PyExc_ValueError, "dimensiones PNG fuera de rango");
        return NULL;
    }
    Py_ssize_t stride = width * channels;
    if (height > PyBytes_GET_SIZE(args[0]) / (stride + 1)) {
        PyErr_SetString(PyExc_ValueError, "PNG truncado");
        return NULL;
    }
    PyObject *result = PyBytes_FromStringAndSize(NULL, height * stride);
    if (!result) return NULL;
    const unsigned char *src = (const unsigned char *)PyBytes_AS_STRING(args[0]);
    unsigned char *row = (unsigned char *)PyBytes_AS_STRING(result);
    Py_ssize_t bad = -1;
    int filter = 0;
    Py_BEGIN_ALLOW_THREADS
    for (Py_ssize_t y = 0; y < height; ++y, row += stride, src += stride) {
        filter = *src++;
        if (filter > 4) {
            bad = y;
            break;
        }
        const unsigned char *prev = y ? row - stride : NULL;
        if (filter == 0 || (!prev && filter == 2)) {
            memcpy(row, src, stride);
#if defined(__x86_64__) || defined(_M_X64)
        } else if (filter == 4 && channels == 4 && prev) {
            rgba_paeth(row, src, prev, stride);
#endif
        } else if (filter == 2) {
            for (Py_ssize_t x = 0; x < stride; ++x)
                row[x] = (unsigned char)(src[x] + prev[x]);
        } else {
            for (Py_ssize_t x = 0; x < stride; ++x) {
                int left = x >= channels ? row[x - channels] : 0;
                int up = prev ? prev[x] : 0;
                int pred = left;
                if (filter == 3) pred = (left + up) >> 1;
                if (filter == 4) {
                    int corner = prev && x >= channels ? prev[x - channels] : 0;
                    pred = paeth(left, up, corner);
                }
                row[x] = (unsigned char)(src[x] + pred);
            }
        }
    }
    Py_END_ALLOW_THREADS
    if (bad >= 0) {
        Py_DECREF(result);
        PyErr_Format(PyExc_ValueError, "PNG: tipo de filtro %d desconocido en la fila %zd", filter, bad);
        return NULL;
    }
    return result;
}

static PyMethodDef methods[] = {
    {"unfilter", (PyCFunction)(void (*)(void))unfilter, METH_FASTCALL, "Reconstruir las filas PNG."},
    {NULL, NULL, 0, NULL}
};
static struct PyModuleDef module = {
    PyModuleDef_HEAD_INIT, "kernels", NULL, -1, methods
};
PyMODINIT_FUNC PyInit_kernels(void) { return PyModule_Create(&module); }
