/* S19 — el kernel de colisión, fusionado, en C.
 *
 * La pregunta que responde: los 4,31 ms que numpy gasta materializando una
 * lista de pares de 0,27 MiB, ¿desaparecen si nadie la materializa?
 *
 * Es la MISMA física que `engine.physics.collision`, no una parecida, y esa
 * palabra hace todo el trabajo del spike:
 *
 *   - rejilla uniforme con celda = diámetro de contacto;
 *   - medio vecindario —(1,0), (-1,1), (0,1), (1,1)— más la celda propia en
 *     triangular, que es el mismo `_OFFSETS` del módulo de numpy: cada par se
 *     visita exactamente una vez;
 *   - **JACOBI, no Gauss-Seidel**: los empujes se acumulan en `acc` y se
 *     aplican al TERMINAR la pasada. Aplicarlos en el sitio converge más
 *     rápido y da otro resultado, así que sería comparar dos físicas en vez de
 *     dos implementaciones. La primera versión de este fichero lo hacía mal;
 *     queda escrito porque es el error que hace que un spike nativo "gane";
 *   - empuje simétrico, mitad para cada uno, proporcional a la penetración;
 *   - dos agentes exactamente coincidentes NO se separan (la normal no está
 *     definida) y se cuentan aparte, igual que en el camino de numpy.
 *
 * Lo único que cambia es que aquí no existe la lista de pares: el recorrido de
 * celdas y la resolución ocurren en el mismo bucle, sin asignar nada.
 *
 * `stride` está en FLOATS y existe para leer la columna de un `(n,3)` del ECS
 * sin copiarla. Sin él, el envoltorio hacía `ascontiguousarray` de las dos
 * columnas y las devolvía: **4,4 ms de los 7,81 medidos eran esas copias**, o
 * sea más que el kernel entero. Un spike que mide su propio andamiaje no mide
 * nada.
 *
 * La API es C plana a propósito: se carga con `ctypes` sobre el buffer protocol
 * de numpy, así que no hay extensión de CPython que compilar ni ABI de CPython
 * que seguir. El fichero se puede borrar y el motor sigue con numpy.
 */

#include <math.h>
#include <stdint.h>
#include <string.h>

#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API
#endif

typedef struct {
    double penetracion_max;
    double desplazamiento_max;
    int64_t resueltos;
    int64_t coincidentes;
    int64_t candidatos;
    int32_t pasadas;
} Stats;

/* Rejilla por conteo: conteo, prefijo y reordenación. No asigna: los cuatro
 * arrays los aporta el llamante y se reutilizan frame a frame. */
static void rejilla(
    const float *px, const float *pz, int32_t stride, int32_t n,
    float origin_x, float origin_z, float inv_celda,
    int32_t cells_x, int32_t cells_z,
    int32_t *cursor, int32_t *inicio, int32_t *orden, int32_t *celda_de)
{
    const int32_t n_celdas = cells_x * cells_z;
    memset(inicio, 0, (size_t)(n_celdas + 1) * sizeof(int32_t));

    for (int32_t i = 0; i < n; ++i) {
        int32_t cx = (int32_t)floorf((px[i * stride] - origin_x) * inv_celda);
        int32_t cz = (int32_t)floorf((pz[i * stride] - origin_z) * inv_celda);
        if (cx < 0) cx = 0; else if (cx >= cells_x) cx = cells_x - 1;
        if (cz < 0) cz = 0; else if (cz >= cells_z) cz = cells_z - 1;
        const int32_t c = cz * cells_x + cx;
        celda_de[i] = c;
        inicio[c + 1] += 1;
    }
    for (int32_t c = 0; c < n_celdas; ++c) inicio[c + 1] += inicio[c];
    memcpy(cursor, inicio, (size_t)n_celdas * sizeof(int32_t));
    for (int32_t i = 0; i < n; ++i) orden[cursor[celda_de[i]]++] = i;
}

/* Un par: acumula en `acc` y NO toca las posiciones. */
static inline void par(
    int32_t i, int32_t j, int32_t stride,
    const float *px, const float *pz,
    float *acc_x, float *acc_z,
    float diametro, float d2_limite,
    Stats *out, int32_t contar, int32_t *hubo)
{
    const float dx = px[j * stride] - px[i * stride];
    const float dz = pz[j * stride] - pz[i * stride];
    const float d2 = dx * dx + dz * dz;
    /* Solo en la primera pasada: numpy expande la lista UNA vez y publica ese
     * número, así que contarlo por pasada haría que los dos recuentos no se
     * pudieran comparar (671 contra 2.013 en el validador). */
    if (contar) out->candidatos += 1;
    if (d2 >= d2_limite) return;
    *hubo = 1;
    const float dist = sqrtf(d2);
    const float pen = diametro - dist;
    if (pen > out->penetracion_max) out->penetracion_max = pen;
    if (dist <= 1e-6f) { out->coincidentes += 1; return; }
    const float k = pen * 0.5f / dist;
    const float ex = dx * k, ez = dz * k;
    acc_x[i] -= ex; acc_z[i] -= ez;
    acc_x[j] += ex; acc_z[j] += ez;
    out->resueltos += 1;
}

API void colision_resolver(
    float *px, float *pz, int32_t stride, int32_t n,
    float origin_x, float origin_z, float celda,
    int32_t cells_x, int32_t cells_z,
    float diametro, int32_t pasadas,
    int32_t *cursor, int32_t *inicio, int32_t *orden, int32_t *celda_de,
    float *acc_x, float *acc_z,
    Stats *out)
{
    const float inv_celda = 1.0f / celda;
    const float d2_limite = diametro * diametro;
    static const int32_t DX[4] = { 1, -1, 0, 1 };
    static const int32_t DZ[4] = { 0,  1, 1, 1 };

    out->penetracion_max = 0.0;
    out->desplazamiento_max = 0.0;
    out->resueltos = 0;
    out->coincidentes = 0;
    out->candidatos = 0;
    out->pasadas = 0;

    /* La rejilla se construye UNA vez por llamada, **fuera** del bucle de
     * pasadas. No es una optimización: es lo que hace el camino de numpy, que
     * expande la lista de pares una vez y hace las tres pasadas sobre ella.
     *
     * La primera versión la reconstruía en cada pasada, y el validador lo cazó
     * antes de compilar nada: 1.989 candidatos contra 671, y una penetración
     * residual de 0,266 contra 0,588 — o sea el kernel «nativo» haciendo 3× el
     * trabajo de broadphase y resolviendo MEJOR. Habría medido dos algoritmos
     * distintos y llamado a la diferencia «C contra numpy». */
    rejilla(px, pz, stride, n, origin_x, origin_z, inv_celda,
            cells_x, cells_z, cursor, inicio, orden, celda_de);

    for (int32_t paso = 0; paso < pasadas; ++paso) {
        out->pasadas += 1;
        memset(acc_x, 0, (size_t)n * sizeof(float));
        memset(acc_z, 0, (size_t)n * sizeof(float));
        int32_t hubo = 0;

        for (int32_t cz = 0; cz < cells_z; ++cz) {
            for (int32_t cx = 0; cx < cells_x; ++cx) {
                const int32_t c = cz * cells_x + cx;
                const int32_t desde = inicio[c];
                const int32_t hasta = inicio[c + 1];
                if (desde == hasta) continue;

                for (int32_t a = desde; a < hasta; ++a) {
                    const int32_t i = orden[a];
                    /* Celda propia, en triangular. */
                    for (int32_t b = a + 1; b < hasta; ++b)
                        par(i, orden[b], stride, px, pz, acc_x, acc_z,
                            diametro, d2_limite, out, paso == 0, &hubo);
                    /* Medio vecindario. */
                    for (int32_t k = 0; k < 4; ++k) {
                        const int32_t vx = cx + DX[k], vz = cz + DZ[k];
                        if (vx < 0 || vx >= cells_x || vz < 0 || vz >= cells_z) continue;
                        const int32_t vc = vz * cells_x + vx;
                        for (int32_t b = inicio[vc]; b < inicio[vc + 1]; ++b)
                            par(i, orden[b], stride, px, pz, acc_x, acc_z,
                                diametro, d2_limite, out, paso == 0, &hubo);
                    }
                }
            }
        }

        /* Aplicación al final de la pasada: esto es lo que lo hace Jacobi. */
        double peor = 0.0;
        for (int32_t i = 0; i < n; ++i) {
            const double ax = fabs((double)acc_x[i]);
            const double az = fabs((double)acc_z[i]);
            if (ax > peor) peor = ax;
            if (az > peor) peor = az;
            px[i * stride] += acc_x[i];
            pz[i * stride] += acc_z[i];
        }
        if (peor > out->desplazamiento_max) out->desplazamiento_max = peor;

        /* Corte temprano: el mismo criterio que el camino de numpy —ninguna
         * pareja en contacto—, ni uno más agresivo. */
        if (!hubo) break;
    }
}

/* ---------------------------------------------------------------------------
 * S19b — la misma física, multihilo.
 *
 * El reparto de trabajo va por BANDAS DE FILAS de celdas, con `schedule(static)`
 * para que el reparto sea el mismo en toda corrida: sin eso el resultado
 * dependería de cómo planifique el sistema y el determinismo se perdería, que
 * es justo lo que este proyecto le exige a la vía GPU.
 *
 * Las carreras se evitan con **un acumulador por hilo**, no con candados ni
 * atómicos: un par de la banda `b` empuja a un agente que puede vivir en la
 * banda `b+1`, así que las escrituras cruzan fronteras por construcción. Cada
 * hilo suma en su copia y al final se reducen. Cuesta n × hilos × 8 B —640 KB
 * con 20.000 agentes y cuatro hilos— y mantiene la semántica de Jacobi exacta.
 * ------------------------------------------------------------------------- */

#include <omp.h>

/* Hilos maximos del kernel multihilo. Es el tamano de los dos arrays de
 * estadisticas por hilo, que viven en la PILA para no asignar por frame. El
 * envoltorio de Python valida contra este mismo numero (`MAX_THREADS`), y el
 * kernel recorta ademas por su cuenta: ver N3 mas abajo. */
#define MAX_HILOS 64

API void colision_resolver_mt(
    float *px, float *pz, int32_t stride, int32_t n,
    float origin_x, float origin_z, float celda,
    int32_t cells_x, int32_t cells_z,
    float diametro, int32_t pasadas, int32_t hilos,
    int32_t *cursor, int32_t *inicio, int32_t *orden, int32_t *celda_de,
    float *acc_pool,          /* n * hilos * 2 floats */
    Stats *out)
{
    const float inv_celda = 1.0f / celda;
    const float d2_limite = diametro * diametro;
    static const int32_t DX[4] = { 1, -1, 0, 1 };
    static const int32_t DZ[4] = { 0,  1, 1, 1 };

    out->penetracion_max = 0.0;
    out->desplazamiento_max = 0.0;
    out->resueltos = 0;
    out->coincidentes = 0;
    out->candidatos = 0;
    out->pasadas = 0;

    /* N3: los dos arrays de estadisticas de abajo son de MAX_HILOS entradas en
     * la PILA, y `hilos` solo se validaba con `hilos < 1`. Con 65 se escribia
     * fuera: medido, n=400 y hilos=65 daba `resueltos=-4545820873877094008`
     * —basura de pila leida como contador—, 80 daba 458384229924211, y 256
     * reventaba con violacion de acceso. Las POSICIONES salian bit a bit
     * identicas (max|delta| = 0), asi que el dano se quedaba en los contadores
     * y no habia forma de verlo mirando la escena.
     *
     * Se recorta aqui ademas de validar en el envoltorio: quien llame a este
     * simbolo por ctypes desde fuera del motor no pasa por esa validacion, y un
     * kernel que corrompe la pila del llamante no es aceptable con ninguna
     * entrada. Recortar y no abortar porque `hilos` es una sugerencia de
     * rendimiento: 64 hilos resuelven lo mismo que 65. */
    if (hilos > MAX_HILOS) hilos = MAX_HILOS;
    if (hilos < 1) hilos = 1;

    omp_set_num_threads(hilos);
    rejilla(px, pz, stride, n, origin_x, origin_z, inv_celda,
            cells_x, cells_z, cursor, inicio, orden, celda_de);

    for (int32_t paso = 0; paso < pasadas; ++paso) {
        out->pasadas += 1;
        memset(acc_pool, 0, (size_t)n * (size_t)hilos * 2 * sizeof(float));

        /* Estadísticas POR HILO y reducidas después, en orden fijo. MSVC trae
         * OpenMP 2.0, que no admite `reduction(max:)` ni `reduction(|:)`; y aun
         * pudiendo, sumar en el orden en que terminen los hilos haría que el
         * resultado dependiera de la planificación. */
        Stats por_hilo[MAX_HILOS];
        memset(por_hilo, 0, sizeof(por_hilo));
        int32_t hubo_hilo[MAX_HILOS];
        memset(hubo_hilo, 0, sizeof(hubo_hilo));

        #pragma omp parallel
        {
            const int t = omp_get_thread_num();
            float *ax = acc_pool + (size_t)t * n * 2;
            float *az = ax + n;
            Stats *st = &por_hilo[t];
            int32_t *h = &hubo_hilo[t];

            /* La variable del bucle va DECLARADA FUERA: la forma canónica de
             * OpenMP 2.0, que es la que trae MSVC. Declararla en el `for` da
             * «la forma de la inicialización no es adecuada». */
            int32_t cz;
            #pragma omp for schedule(static)
            for (cz = 0; cz < cells_z; ++cz) {
                for (int32_t cx = 0; cx < cells_x; ++cx) {
                    const int32_t c = cz * cells_x + cx;
                    const int32_t desde = inicio[c], hasta = inicio[c + 1];
                    if (desde == hasta) continue;
                    for (int32_t a = desde; a < hasta; ++a) {
                        const int32_t i = orden[a];
                        for (int32_t b = a + 1; b < hasta; ++b)
                            par(i, orden[b], stride, px, pz, ax, az,
                                diametro, d2_limite, st, paso == 0, h);
                        for (int32_t k = 0; k < 4; ++k) {
                            const int32_t vx = cx + DX[k], vz = cz + DZ[k];
                            if (vx < 0 || vx >= cells_x || vz < 0 || vz >= cells_z) continue;
                            const int32_t vc = vz * cells_x + vx;
                            for (int32_t b = inicio[vc]; b < inicio[vc + 1]; ++b)
                                par(i, orden[b], stride, px, pz, ax, az,
                                    diametro, d2_limite, st, paso == 0, h);
                        }
                    }
                }
            }
        }

        int32_t hubo = 0;
        for (int32_t t = 0; t < hilos; ++t) {
            out->resueltos += por_hilo[t].resueltos;
            out->coincidentes += por_hilo[t].coincidentes;
            out->candidatos += por_hilo[t].candidatos;
            if (por_hilo[t].penetracion_max > out->penetracion_max)
                out->penetracion_max = por_hilo[t].penetracion_max;
            hubo |= hubo_hilo[t];
        }

        /* Reducción de los acumuladores y aplicación. El orden de suma es
         * SIEMPRE el mismo (hilo 0, 1, 2…), así que el resultado no depende de
         * quién termine antes. */
        double peor = 0.0;
        for (int32_t i = 0; i < n; ++i) {
            float sx = 0.0f, sz = 0.0f;
            for (int32_t t = 0; t < hilos; ++t) {
                const float *ax = acc_pool + (size_t)t * n * 2;
                sx += ax[i];
                sz += ax[n + i];
            }
            const double mx = fabs((double)sx), mz = fabs((double)sz);
            if (mx > peor) peor = mx;
            if (mz > peor) peor = mz;
            px[i * stride] += sx;
            pz[i * stride] += sz;
        }
        if (peor > out->desplazamiento_max) out->desplazamiento_max = peor;
        if (!hubo) break;
    }
}
