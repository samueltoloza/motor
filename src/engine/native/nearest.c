/* Consulta «el objetivo libre más cercano», fusionada (subsistema 20, Fase 11).
 *
 * Es el 72,9–83,8 % de `asignar_objetivos`, que a su vez es el 56 % del
 * presupuesto del frame. Medido en el subsistema 19, no supuesto.
 *
 * Gana por lo mismo que el kernel de colisión: **no materializa candidatos**. El
 * camino de numpy expande, por cada una de las (2r+1)² celdas del anillo, un
 * array de todos los pares (consulta, candidato) con `repeat`, los filtra por
 * `libre`, calcula distancias, hace un `lexsort` y se queda con el primero de
 * cada fila. Son seis llamadas de numpy por celda y varios arrays temporales.
 * Aquí es un bucle que compara y descarta.
 *
 * ═══ La semántica hay que clavarla, no aproximarla ═══
 *
 * El criterio C9 exige **índices idénticos** a los de numpy, no parecidos. Tres
 * detalles lo deciden, y los tres están verificados ejecutando:
 *
 * 1. **La celda se trunca hacia CERO, no con `floor`.** numpy hace
 *    `.astype(np.int32)`, que trunca; el kernel de colisión de este mismo
 *    proyecto usa `floorf` y habría dado otra celda para coordenadas negativas.
 * 2. **El cálculo de la celda va en float32.** Con NEP 50, `array_f32 - escalar
 *    de Python` se queda en float32; con las reglas viejas habría promovido a
 *    float64 y el borde de celda caería en otro sitio.
 * 3. **Los empates los gana el primero.** numpy compara `distancias < mejor`
 *    —estricto— celda a celda en orden `dz`, `dx`; y dentro de una celda el
 *    `lexsort` es estable, así que gana el primero en el orden de la rejilla.
 *    Un `<=` aquí devolvería otro índice en cada empate y C9 lo cazaría.
 *
 * Los arrays llegan con stride porque el llamante pasa vistas del ECS
 * (`pos.xyz[:, ::2]`): un `(n,3)` recortado a dos columnas no es contiguo ni
 * tiene stride uniforme. Copiarlo para «simplificar» costaría más que el
 * kernel — ya pasó en el spike de colisión, donde las copias eran 4,4 ms de los
 * 7,81 medidos.
 */

#include <stdint.h>

#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API
#endif

API void nearest_libre(
    /* Consultas: base, stride de fila y de columna, ambos en FLOATS. */
    const float *consultas, int32_t cons_fila, int32_t cons_col, int32_t n,
    /* Objetivos: igual. */
    const float *objetivos, int32_t obj_fila, int32_t obj_col, int32_t m,
    /* Máscara de objetivos disponibles, o NULL si todos lo están. */
    const uint8_t *libre,
    float origin_x, float origin_z, float celda,
    int32_t cells_x, int32_t cells_z, int32_t rings,
    const int32_t *inicio, const int32_t *orden,
    int32_t *salida)
{
    (void)m; /* el rango lo garantiza la rejilla; se recibe para documentarlo */

    for (int32_t i = 0; i < n; ++i) {
        const float qx = consultas[(int64_t)i * cons_fila];
        const float qz = consultas[(int64_t)i * cons_fila + cons_col];

        /* Truncado hacia cero y en float32: los dos detalles de §1 y §2. */
        int32_t cx = (int32_t)((qx - origin_x) / celda);
        int32_t cz = (int32_t)((qz - origin_z) / celda);
        if (cx < 0) cx = 0; else if (cx >= cells_x) cx = cells_x - 1;
        if (cz < 0) cz = 0; else if (cz >= cells_z) cz = cells_z - 1;

        int32_t mejor_idx = -1;
        float mejor_d2 = 0.0f;
        int32_t tiene = 0;

        /* El anillo, en el MISMO orden que el bucle de numpy: dz por fuera. */
        for (int32_t dz = -rings; dz <= rings; ++dz) {
            const int32_t vz = cz + dz;
            if (vz < 0 || vz >= cells_z) continue;
            for (int32_t dx = -rings; dx <= rings; ++dx) {
                const int32_t vx = cx + dx;
                if (vx < 0 || vx >= cells_x) continue;

                const int32_t c = vz * cells_x + vx;
                const int32_t desde = inicio[c];
                const int32_t hasta = inicio[c + 1];
                for (int32_t k = desde; k < hasta; ++k) {
                    const int32_t j = orden[k];
                    if (libre != NULL && !libre[j]) continue;
                    const float tx = objetivos[(int64_t)j * obj_fila];
                    const float tz = objetivos[(int64_t)j * obj_fila + obj_col];
                    const float ddx = tx - qx;
                    const float ddz = tz - qz;
                    const float d2 = ddx * ddx + ddz * ddz;
                    /* ESTRICTO: el empate lo gana el primero (§3). */
                    if (!tiene || d2 < mejor_d2) {
                        tiene = 1;
                        mejor_d2 = d2;
                        mejor_idx = j;
                    }
                }
            }
        }
        salida[i] = mejor_idx;
    }
}
