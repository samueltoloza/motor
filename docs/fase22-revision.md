# Fase 22 — acta de la revisión adversarial

Paso 4 del proceso. Cinco revisores sobre los seis subsistemas de la fase (75–80)
y sus nueve criterios (`U1`–`U9`). Este documento es el acta de **la primera
consolidación**: qué se midió, qué se arregló, con qué números antes y después, y
qué queda abierto con nombre.

No es el informe de fase. La fase sigue abierta.

## Lo que la revisión estableció, y que no era un detalle

Tres cosas, y las tres del mismo tipo — **criterios verdes sobre defectos
reales**:

1. **La equivalencia entre los dos caminos de colisión era falsa en contrato**,
   no en margen de flotante. `U3` la declaraba con una tolerancia de 2,5e-05 m y
   el descalce real sobre el nivel llegaba a **0,5391 m**: ×21.500.
2. **`U1`, el criterio que gobierna la fase, estaba verde sin que el producto
   hubiera cambiado.** `games/plataformas/__main__.py` seguía usando
   `DynamicWorld` y las consultas vectorizadas; el brazo escalar de `U1` era una
   réplica escrita en el banco. El criterio medía su propia réplica.
3. **7 de 15 mutantes sembrados en el camino escalar sobrevivían a la batería
   completa.**

Los tres son la misma familia: un banco que se cree lo que el código dice en vez
de ejercer lo que el producto hace.

## Los siete arreglos, con su medida

Cada uno se verificó por separado antes de tocar el siguiente.

### 1. `closest_contact` — desempate sin distancia

El desempate entre contactos candidatos no miraba la distancia, así que sobre
geometría con aristas compartidas elegía el triángulo equivocado.

    cuerpos «apoyados» mal clasificados, 2.025 posiciones : 72 -> 0

### 2. `_extreme` — contención XZ primero

La consulta de suelo/techo resolvía la altura antes de comprobar si el cuerpo
caía dentro de la huella del triángulo.

    alturas equivocadas, 2.025 posiciones : 1.951 -> 0
    peor error                            : 0,3368 m -> 0

### 3. `_capsule_triangle` — `is` en vez de `==`

Comparación de identidad sobre valores. Sin efecto observable medido en el nivel
actual; se arregla porque el que lo tenga delante la próxima vez no tendrá esa
suerte.

### 4. `_pick_support` — sobre TODOS los contactos

Elegía el apoyo sobre un subconjunto. Ahora recorre `contacts_within`, que es el
conjunto entero al alcance.

### 5. El bucle de subpasos — **el grave, y el que explicaba el medio metro**

Los dos caminos hacían el mismo trabajo en orden distinto, y ambos docstrings
afirmaban «mismo orden, y el orden es el contrato»:

| | `DynamicWorld` (vectorizado) | `ScalarDynamicWorld` (antes) |
|---|---|---|
| Dentro de cada subpaso | mueve **sólo posición** | movía posición **y restaba la velocidad entrante** |
| Después del bucle | desliza contra el contacto más profundo, luego contra el de apoyo | nada |

No es margen de flotante. Al restar velocidad dentro del subpaso, el escalar
entra al subpaso siguiente **con otra velocidad**, y desde ahí las dos
trayectorias son físicas distintas — por eso el descalce crecía con los frames en
vez de quedarse acotado: los tres peores cuerpos «despegaban» en los frames 18–20
y ya no volvían.

Medido sobre el nivel real, **2.025 cuerpos × 45 frames**:

| | antes | después |
|---|---:|---:|
| divergencia > 2,5e-05 m | 200 (9,9 %) | **23 (1,1 %)** |
| > 1e-03 m | 179 (8,8 %) | **0** |
| > 1e-02 m | 87 (4,3 %) | **0** |
| > 1e-01 m | 3 (0,1 %) | **0** |
| peor divergencia | **5,391e-01 m** | **5,000e-05 m** |
| discrepancias de `grounded` | 0 | 0 |
| `slope_deg` por política | 2 (peor 38,66°) | **0** |
| `slope_deg` por ruido | 14 (peor 0,0195°) | **0** |
| `contacts_resolved` escalar/vectorizado | 0,62 | **0,9980** |

Factor **10.782** sobre el peor caso. Y las dos discrepancias de `slope_deg` que
se habían clasificado como «genuinas de política» **no lo eran**: eran de
posición. El cuerpo escalar estaba en otro sitio y apoyaba en otro triángulo.

### 6. `find_walls` escalar — alcance de más

**Lo destapó migrar el producto, no un test.** El slice publicaba 270 pares de
pared por el camino vectorizado y **333** por el escalar, un +23 %.

La consulta usaba `reach = radius + SUPPORT_SKIN` cuando el contrato que numpy
documenta y `S2b` valida contra la fuerza bruta es `distancia ≤ radius`.

    barrido de 8.100 posiciones sobre el nivel real, radio 0,5
      antes : inventaba 3 triangulos, perdia 0
      ahora : inventa 0, pierde 0   (bruta 112 = escalar 112)
    el slice vuelve a publicar 270

Nadie arbitraba esta consulta: entró tarde en el subsistema 76 y `U1` sólo
comprobaba que existiera y devolviera una lista.

### 7. El producto corre por el camino escalar

`games/plataformas/__main__.py` usa `ScalarDynamicWorld` y `ScalarCollider`. Es
lo que hace que `U1` deje de medir una réplica.

    frame del producto, M=1, medido por U1 sobre el suelo fijo intercalado
      camino de numpy (hasta ayer)  3,03 - 4,66 suelos = 199 % - 307 % del presupuesto
      camino ESCALAR (ahora)        0,23 - 0,32 suelos =  15 % -  21 %

**El producto estaba entre dos y tres veces el presupuesto de gameplay del §4.**

`ScalarDynamicWorld` se exporta ahora desde `engine.collision`. Lo exigió el
criterio de frontera `test_el_juego_no_rompe_la_frontera`, que cazó el import del
submódulo: un subsistema que el producto necesita y que no está en la API pública
es un subsistema a medio entregar.

### Los ocho observables de `S10`, antes y después de migrar

| observable | numpy | escalar |
|---|---:|---:|
| `63_64_frames_con_suelo` | 1191 | 1191 |
| `64_pares_de_pared` | 270 | 270 |
| `64_frames_con_techo` | 193 | 193 |
| `65_contactos_resueltos` | 2200 | 2202 |
| `66_metros_transportados` | 4,941763 | 4,941756 |
| `67_frames_camara_acortada` | 392 | 392 |
| `68_bloques_con_audio` | 1200 | 1200 |
| `74_triangulos_del_nivel_del_glb` | 680 | 680 |
| posición final | (22,706146 · 3,112499 · 29,999994) | (22,706041 · 3,112500 · 30,000000) |
| relieve recorrido | 2,00 m | 2,00 m |
| metros recorridos | 98,7 | 98,7 |

Las dos diferencias que quedan son las esperadas: `contacts_resolved` +0,09 % y
1,05e-04 m de posición a 1.200 frames, ambas dentro de la anchura de `float32`
acumulada.

## Los dos criterios que faltaban

Un arreglo sin criterio es un arreglo que vuelve.

- **`U3` gana el barrido del nivel real.** Su única escena era un cuadrilátero
  plano donde la divergencia sana es 2,35e-06 m — el régimen correcto para aislar
  un defecto de contrato y el equivocado para saber si los dos caminos son el
  mismo motor. El defecto del bucle de subpasos **no puede manifestarse ahí**:
  hace falta una superficie inclinada de la que deslizar. El brazo nuevo suelta
  225 cuerpos sobre el nivel entero (submuestreo declarado de los 2.025 de la
  medida de referencia) y su saboteador es desalinear la integración,
  `substeps=1`, que separa a **×1.125**.

  Se declara lo que **no** separa: `passes=1` da exactamente la misma divergencia
  que el motor sano (4,447e-05 m), porque en este nivel la resolución converge en
  una pasada. Callarlo dejaría creer que el brazo cubre también esa familia.

- **`U4` gana el árbitro de `find_walls` contra la fuerza bruta**, 8.100
  posiciones en cuatro alturas —cuatro y no una porque una pared es vertical y un
  solo plano de altura la visita por una sola franja—. Su saboteador es devolverle
  la piel al alcance, que es literalmente el defecto que tenía.

## La tolerancia de `U3`: 2,5e-05 → 5,0e-05 m

**No es aflojar el criterio.** El brazo que se añade no existía, y es el que
habría cazado los 0,5391 m con `U3` en verde.

El número es la anchura de `float32` acumulada, derivada y no elegida. El
vectorizado guarda posiciones en `float32` y el escalar en dobles de Python: uno
**redondea la posición a una rejilla en cada subpaso** y el otro no.

    ulp de float32 a  1,0 m : 1,1921e-07 m
    ulp de float32 a  8,0 m : 9,5367e-07 m
    ulp de float32 a 30,0 m : 1,9073e-06 m
    ulp de float32 a 45,0 m : 3,8147e-06 m

El doble tiene ulp ≈ 4e-15 m a esa distancia, **×5e8 más fino**: el redondeo es
del vectorizado y no compartido. Sobre el nivel real el motor da **2 subpasos por
frame**, así que a 45 frames hay 90 redondeos por coordenada. Un paseo aleatorio
de 90 pasos de medio ulp en tres coordenadas sale **1,57e-05 m**; la peor
divergencia medida sobre 2.025 cuerpos es **5,0e-05 m**, ×3,2 sobre esa RMS — que
es lo que se espera del **peor de 2.025 muestras** y no un exceso.

Y la cifra lleva el horizonte pegado, que aquí no es retórica: a **120 frames**
sobre el mismo nivel la peor divergencia sana sube a **1,804e-04 m**. Aplicar
5,0e-05 a 120 frames suspendería al motor correcto. Por eso el barrido de nivel
declara su propio horizonte de 45 y no reutiliza el de la escena mínima.

## Lo que queda abierto

Con nombre, porque un pendiente sin nombre es un pendiente que no existe.

- `_check_extensions` no se llama desde `import_scene` ni `import_instances`.
- Índices de malla y de nodo sin validar en el importador de escena.
- `import_scene` pierde un `.glb` que no traiga `scenes`.
- `EXTRAS_MAX_DEPTH` no protege de la recursión de `json.loads`.
- Dos de las cuatro guardas de `extras` son inalcanzables.
- El slice consume sólo `moviles[0]`.
- Nada ata el asset versionado a su cocinado.
- `SUPPORT_NY` sigue exportado y muerto, y
  `test_reasignar_la_constante_del_modulo_sigue_sin_funcionar` **consagra** el
  defecto en vez de arbitrarlo.
- Los criterios `U5`, `U6` y `U9` no arbitran. `U6` publica un ×1,59 que
  subestima el coste real por ×6: su brazo «esfera» es la misma función.
- La posición del nodo dinámico en el `.glb` es dato muerto: cambiarla 24 m no
  mueve ningún observable.
- **La brecha del §4 sigue abierta y es decisión del director**: 1,0 + 0,73 =
  1,73 ms contra el presupuesto de 1,5 ms de gameplay.

## Estado

    CI local: todo verde
    1.966 tests pasan - 1 saltado - 4 xfailed - 408 s
    ruff check y ruff format limpios sobre src, tests, games y benchmarks
    estado termico: no controlado, portatil pasivo
