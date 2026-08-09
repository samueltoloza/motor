/* Raycast contra círculos, en lote (subsistema 22 revisado, Fase 11).
 *
 * El camino de Python cuesta **77,86 ms por cada 1.000 rayos** —4,7 veces el
 * frame entero— y no es culpa de una mala implementación: un DDA es un
 * recorrido escalar con salida temprana por rayo, y eso no se vectoriza sin
 * materializar candidatos, que es justo lo que hacía caro al `nearest` de numpy
 * antes del subsistema 20. Medido, no supuesto: `benchmarks/s23_raycast.py`
 * publica 39–65 µs por rayo.
 *
 * Es el mismo caso que autoriza la enmienda 1 del ADR-0002: el banco demuestra
 * que el cuello es el intérprete, y el camino de numpy se conserva como
 * referencia **y** como test.
 *
 * ═══ Lo que hay que clavar, no aproximar ═══
 *
 * El criterio C11 exige el **mismo índice** que la fuerza bruta, así que esta
 * traducción tiene que reproducir tres decisiones del camino de Python, y las
 * tres están ahí porque costaron un fallo medido:
 *
 * 1. **El anillo, no la celda suelta.** Un círculo cuyo centro está en la celda
 *    de al lado asoma dentro de la que cruza el rayo. Sin el anillo, 34 de
 *    1.000 rayos devolvían otro índice.
 * 2. **El rayo se recorta contra la caja antes de empezar.** Un rayo que nace
 *    fuera y arranca en una celda recortada cree que entra en ella a distancia
 *    0, y la cota de parada corta antes de tiempo.
 * 3. **El empate lo gana el índice menor.** La rejilla recorre por celda y la
 *    fuerza bruta por índice; «el primero que encuentro» daría resultados
 *    distintos en los dos caminos.
 *
 * Los arrays llegan con stride porque el llamante pasa vistas del ECS. Copiar
 * para «simplificar» costaría más que el kernel: ya pasó en el spike de
 * colisión, donde las copias eran 4,4 ms de los 7,81 medidos.
 */

#include <math.h>
#include <stdint.h>

#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API
#endif

/* Menor t >= 0 en que el rayo toca el círculo, o INFINITY. La dirección se
 * asume normalizada, así que t es distancia. Con el origen DENTRO del círculo
 * la raíz menor es negativa y la buena es la mayor: un rayo que nace dentro
 * toca al salir, no nunca. */
static float circle_hit(float ox, float oz, float dx, float dz,
                        float cx, float cz, float r)
{
    const float mx = ox - cx;
    const float mz = oz - cz;
    const float b = mx * dx + mz * dz;
    const float c = mx * mx + mz * mz - r * r;
    const float disc = b * b - c;
    if (disc < 0.0f) return INFINITY;
    const float root = sqrtf(disc);
    float t = -b - root;
    if (t >= 0.0f) return t;
    t = -b + root;
    return (t >= 0.0f) ? t : INFINITY;
}

API void raycast_batch(
    /* Rayos: origen y dirección, con stride de fila y columna EN FLOATS. */
    const float *origins, int32_t o_row, int32_t o_col,
    const float *dirs, int32_t d_row, int32_t d_col,
    int32_t n,
    /* Círculos: centros con stride, y radios (o NULL con `r_uniform`). */
    const float *centers, int32_t c_row, int32_t c_col, int32_t m,
    const float *radii, float r_uniform,
    /* Rejilla. */
    float grid_x, float grid_z, float cell,
    int32_t cells_x, int32_t cells_z, int32_t ring,
    const int32_t *start, const int32_t *order,
    float max_distance,
    /* Salidas, (n,) cada una. `out_cells` es el instrumento que distingue
     * «acertó» de «acertó recorriendo la rejilla entera». */
    int32_t *out_index, float *out_t, int32_t *out_cells)
{
    (void)m; /* el rango lo garantiza la rejilla; se recibe para documentarlo */

    const float end_x = grid_x + (float)cells_x * cell;
    const float end_z = grid_z + (float)cells_z * cell;
    const float r_max = r_uniform;

    for (int32_t i = 0; i < n; ++i) {
        const float ox = origins[(int64_t)i * o_row];
        const float oz = origins[(int64_t)i * o_row + o_col];
        float dx = dirs[(int64_t)i * d_row];
        float dz = dirs[(int64_t)i * d_row + d_col];

        out_index[i] = -1;
        out_t[i] = INFINITY;
        out_cells[i] = 0;

        const float norm = sqrtf(dx * dx + dz * dz);
        if (!(norm > 1e-12f)) continue;  /* dirección nula: el llamante ya la rechaza */
        dx /= norm;
        dz /= norm;

        /* (2) Recorte contra la caja de la rejilla, test de losas. */
        float t_in = 0.0f, t_out = max_distance;
        int fuera = 0;
        for (int eje = 0; eje < 2; ++eje) {
            const float o = eje ? oz : ox;
            const float d = eje ? dz : dx;
            const float lo = eje ? grid_z : grid_x;
            const float hi = eje ? end_z : end_x;
            if (fabsf(d) < 1e-12f) {
                if (o < lo || o > hi) { fuera = 1; break; }
                continue;
            }
            float t1 = (lo - o) / d;
            float t2 = (hi - o) / d;
            if (t1 > t2) { const float tmp = t1; t1 = t2; t2 = tmp; }
            if (t1 > t_in) t_in = t1;
            if (t2 < t_out) t_out = t2;
        }
        if (fuera || t_in > t_out) continue;

        const float ex = ox + dx * t_in;
        const float ez = oz + dz * t_in;
        int32_t cx = (int32_t)((ex - grid_x) / cell);
        int32_t cz = (int32_t)((ez - grid_z) / cell);
        if (cx < 0) cx = 0; else if (cx >= cells_x) cx = cells_x - 1;
        if (cz < 0) cz = 0; else if (cz >= cells_z) cz = cells_z - 1;

        const int32_t step_x = (dx > 0.0f) ? 1 : ((dx < 0.0f) ? -1 : 0);
        const int32_t step_z = (dz > 0.0f) ? 1 : ((dz < 0.0f) ? -1 : 0);
        float t_max_x = INFINITY, t_delta_x = INFINITY;
        float t_max_z = INFINITY, t_delta_z = INFINITY;
        if (step_x != 0) {
            const float border = grid_x + (float)(cx + (step_x > 0 ? 1 : 0)) * cell;
            t_max_x = (border - ox) / dx;
            t_delta_x = cell / fabsf(dx);
        }
        if (step_z != 0) {
            const float border = grid_z + (float)(cz + (step_z > 0 ? 1 : 0)) * cell;
            t_max_z = (border - oz) / dz;
            t_delta_z = cell / fabsf(dz);
        }

        float best_t = INFINITY;
        int32_t best_i = -1;
        int32_t visited = 0;
        float t_enter = t_in;

        for (;;) {
            /* Con el anillo puesto, parar aquí es correcto sin margen: el punto
             * de contacto de cualquier impacto mejor cae en una celda que el
             * DDA entra antes, y el centro de ese círculo está en su anillo. */
            if (t_enter > best_t || t_enter > max_distance) break;
            ++visited;

            /* (1) El ANILLO, no la celda suelta. */
            for (int32_t az = cz - ring; az <= cz + ring; ++az) {
                if (az < 0 || az >= cells_z) continue;
                const int32_t row = az * cells_x;
                for (int32_t ax = cx - ring; ax <= cx + ring; ++ax) {
                    if (ax < 0 || ax >= cells_x) continue;
                    const int32_t c = row + ax;
                    const int32_t from = start[c];
                    const int32_t to = start[c + 1];
                    for (int32_t k = from; k < to; ++k) {
                        const int32_t j = order[k];
                        const float r = (radii != NULL) ? radii[j] : r_max;
                        const float t = circle_hit(
                            ox, oz, dx, dz,
                            centers[(int64_t)j * c_row],
                            centers[(int64_t)j * c_row + c_col], r);
                        if (t > max_distance) continue;
                        /* (3) El empate lo gana el ÍNDICE MENOR. */
                        if (t < best_t || (t == best_t && j < best_i)) {
                            best_t = t;
                            best_i = j;
                        }
                    }
                }
            }

            if (t_max_x < t_max_z) {
                cx += step_x;
                if (cx < 0 || cx >= cells_x) break;
                t_enter = t_max_x;
                t_max_x += t_delta_x;
            } else {
                cz += step_z;
                if (cz < 0 || cz >= cells_z) break;
                t_enter = t_max_z;
                t_max_z += t_delta_z;
            }
        }

        out_index[i] = best_i;
        out_t[i] = (best_i >= 0) ? best_t : INFINITY;
        out_cells[i] = visited;
    }
}
