# Acta del panel de la Fase 22

**Cinco jueces y tres refutadores, todos ejecutando.** Cero líneas de producción
escritas. Repositorio intacto durante todo el panel: los ocho agentes trabajaron
en solo lectura, con sus experimentos en directorios temporales propios.

**Resultado:** el diseño [v1](fase22-v1.md) no se corrige, se sustituye. Su frase
organizadora era falsa, su alarma medía el régimen equivocado, **ninguno de sus
siete criterios arbitraba**, tres de sus cinco supuestos de reutilización eran
falsos y su orden de prioridades estaba invertido. El [v2](fase22-v2.md) es otro
documento.

---

## 0. La condición que decide la calidad, y que se cumplió

La norma del proyecto: *un hallazgo sin número ejecutado es una hipótesis*. Los
ocho agentes midieron. Y la ronda de refutación, con sesgo «refutado si hay
duda», **tumbó o corrigió siete afirmaciones de los jueces** — incluida la
hipótesis con la que yo mismo intenté explicar una contradicción.

Eso es lo que separa este panel de una lista de opiniones bien redactadas.

---

## 1. Lo que el panel derribó del v1

### 1.1 La frase que organizaba todos los cortes era falsa en las dos direcciones

> «El motor te da la normal de la superficie; que una pendiente empinada te tire
> es una regla del juego.»

- **El motor ya implementa esa regla, cableada**: `SUPPORT_NY = 0.5` (60°), sin
  parámetro para moverlo.
- **Y sin fricción toda pendiente ya tira**: una rampa de **5°** desplaza el
  cuerpo **3,4874 m en 2 s**, idéntico por los tres caminos.

**Refutación (B):** la física **no cambia** en los 60° — cruzar el umbral mueve
el desplazamiento de 4,2986 a 4,4122 m. `SUPPORT_NY` gobierna el **transporte**,
no la pendiente andable. **El motor no tiene ninguna regla de pendiente andable**,
que es justo lo que el v1 daba por hecho. Y la regla que sí existe es peor:
`find_floor` devuelve FLOOR **hasta 89,43°**.

**Y «inalcanzable» es falso por una vía que empeora el diagnóstico:**
`SUPPORT_NY` está exportado en `__all__` y **reasignarlo no hace nada** — el
nombre público es una copia. Un mando que promete y no está conectado.

**El deslizamiento cae como defecto:** está documentado, y el juego lo anula
desde fuera del bucle — medido, de 3,4874 m a **0,0434 m, ×80,3**, con un residuo
de 0,36 mm/frame que se parte al partir `dt`.

### 1.2 La alarma del §2 medía un régimen que el producto no visita

El v1 abría con «la consulta ya está ROJA», citando `consulta_1000` a 2,5549
suelos sobre 51.200 triángulos.

**Juez 4:** a M=1 sobre el nivel real, `find_floor` mide **0,1718 suelos** y pasa
por ×4,3. Diferencia ×13,9.

**Refutación (C), que separa los dos ejes que el juez mezcló:**

| eje | cociente |
|---|---|
| cuerpos (M=1000/M=1) sobre el nivel real | ×5,71 |
| **malla (n51200/n680) a M=1** | **×1,46** |

El conteo de triángulos casi no aporta: lo que manda son los **candidatos por
punto** (6,0 contra 18,0). **Y el rojo no desaparece:** `find_floor` a M=1.000
**sobre el nivel real** mide **0,92 suelos contra la puerta 0,7387 — rojo por
×1,25**, confirmado por el instrumento de `S28`. No es un rojo de banco: es un
rojo de M=1.000. A M=32 hay ×3,85 de margen; el cruce está en M≈850.

### 1.3 El orden de prioridades estaba invertido

El v1 hacía de la cápsula el plato fuerte. **Refutación (C)**, leyendo el bucle
real del producto —`DynamicWorld.step` con plataforma móvil y **las tres**
consultas cada frame—:

| | % del presupuesto |
|---|---|
| **frame del producto** | **153,1 % — ROJO** |
| `DynamicWorld.step` | 76,9 % del frame |
| las tres consultas | 20,4 % del frame |
| **frame con el move escalar** | **33,0 % — VERDE** |

La plataforma móvil multiplica `step` por **×3,77**. Quitar dos consultas deja el
frame rojo; poner el escalar lo pone verde. **El `ScalarCollider` dinámico no es
una optimización: es lo único medido que devuelve el frame al presupuesto.**

El Juez 4 había atribuido **46,5 %** a las consultas: es **el doble** de lo
medido, porque midió el camino estático y dos consultas.

---

## 2. Los criterios: cero de siete arbitran

| criterio | veredicto | el número |
|---|---|---|
| `T1` | **NO ARBITRA** | 2 de 3 sabotajes separan **0,000e+00**; esfera y cápsula idénticas en **11 de 11** alturas de escalón; el brazo (a) pasa sobre un muro liso |
| `T2` | **NO ARBITRA** | «publicar un número» no puede fallar. Escrito literalmente en el criterio |
| `T4` | **NO ARBITRA** | ruido 72 %; el cociente de la fuga **[0,890 · 2,011]** cruza 1,0; el umbral heredado suspende al código sano por ×1,19 |
| `T6(c)` | **NO ARBITRA** | roto `scene_instances` de tres formas, **0 de 4** sabotajes dejan de separar |
| `T3` | **DUDOSO** | el suelo de tolerancia crece **×200** entre el frame 1 y el 600, sin horizonte declarado |
| `T5` | **DUDOSO** | **1 de 11** escenas tiene `extras`: 1 nodo, 1 tipo, 0 hijos → dos sabotajes no pueden separar |
| `T7` | **DUDOSO** | ningún banco separa los dos sabotajes; el que `T7` nombra deja pasar «quedarse con el primero» |

Dos defectos propios que merecen nombre:

- **`T1` traía un sabotaje imposible**: «invertir el orden de los casquetes»
  separa 0,000e+00 **por construcción** — la distancia a un segmento es invariante
  al orden de sus extremos.
- **`T1(b)` incumplía la regla 3 dentro del criterio escrito para cumplirla**: su
  oráculo compartía el filtro `surface == WALL` con lo que juzgaba.

**Y `T4` tiene sustituto medido:** un **brazo de mecanismo, no de reloj** —
sustituir `numpy` por una trampa que lance. Ejecutado: el código de hoy pasa, la
versión con fuga queda **cazada**. Discriminación binaria, cero dependencia del
cronómetro.

---

## 3. Las reutilizaciones

| supuesto del v1 | veredicto | evidencia |
|---|---|---|
| «`ScalarCollider` habla con `DynamicWorld` con las listas que ya usa» | **FALSO** | solo el álgebra de matrices cuesta **273,6 %** del coste escalar entero con 4 plataformas, **1041 %** con 16 |
| «tocar `scene_instances` es el riesgo del 79» | **FALSO — riesgo mal apuntado** | `scene_instances` sale intacto: ya devuelve el índice de nodo. Lo que se rompe es **el oráculo de `R1`** (motor 20 contra referencia 24) |
| «no hay nada público de solape con volúmenes» | **FALSO** | `SpatialGrid.within_radius` devuelve **el conjunto** en CSR, y las capas lo permiten |
| «`parse_glb` conserva los `extras`» | **CIERTO** | verificado antes del panel |
| «`DynamicMesh`/`DynamicWorld` ya transporta» | **CIERTO** | 3,966664 m contra control quieto 0,000000; sabotaje: el cuerpo se cae. Correcto también en rotación fuera de eje |

**Dos piezas que el v1 no nombraba y hacen falta:** `export_glb` está **cableado a
un solo nodo** y no sabe emitir transformadas ni `extras`; e `import_glb`
**funde** los nodos — medido, dos nodos con la misma malla dan **1.360 triángulos
en un solo `MeshAsset`**.

**Y el muro del 78 no era el que el v1 creía:** la instancia **no cambia de
forma**; cambiarla rompería **6 sitios de desempaquetado**. El muro es
`import_glb → MeshAsset`, con **~30 llamantes enumerados**: hace falta una
**función nueva**, no un retorno cambiado.

**Y un contrato que hay que reproducir:** `DynamicWorld.step` transporta con el
soporte del **frame anterior**. Un escalar ingenuo diverge **3,3 cm — un frame de
delta exacto**, estructural, que ninguna tolerancia honesta cubre.

---

## 4. El coste de la cápsula: la contradicción y su resolución

Dos jueces midieron «lo mismo» y dieron **×2,02** y **×3,832**.

**Mi hipótesis** —que la versión barata lo era por carecer de la prueba de
cruce— quedó **REFUTADA (A)**: el cruce cuesta **×1,07–1,12**, no ×1,90.

**La causa real es el emplazamiento**, y **ningún juez publicó esa covariable**:

| régimen | pruebas finas / llamada | cápsula/esfera |
|---|---|---|
| campo abierto | 0 | ×1,015 |
| **ponderado por el nivel** | mediana 37 | **×4,20 [3,74 · 5,08]** |
| techo, núcleo aislado | — | ×5,05 |

Los dos números caben dentro de la misma banda. **No se contradecían.**

**Y el hallazgo que invalida el banco heredado (C):** con el conjunto de cuerpos
de `S28`, el test fino de `find_walls` corre sobre **cero triángulos de clase
pared** — 12/0 a M=1, 320/0 a M=16, 26/0 con el cuerpo del juego. **El código de
la cápsula nunca se ejecuta ahí.** Es el mismo defecto que el §2.1 del v1
confesaba, repetido en el banco de otro juez. Consecuencia normativa: el criterio
de coste **falla si `pruebas_finas_por_llamada` vale cero**.

**Las dos salidas, decididas con número:**

- **(a) dos esferas — descartada.** El hueco con h=1,8 es **0,200 m = 40 % del
  radio** (el 0,143 publicado corresponde a h=1,70), y su coste en el camino del
  producto es ×1,27, no ×1,031 — ese número mide el camino de numpy, cuya llamada
  cuesta 0,348 ms.
- **(b) recorte por caja XZ — adoptada.** Exacta, **cero pares perdidos**, corta
  el sobrecoste a la mitad.

**La barata está rota pero no se nota con h < 4r:** da distancia errónea en
**4.592 de 4.592** cruces, pero nunca pierde el contacto mientras `h < 2,0 m`. **El
v1 no fijaba `h` en ninguna parte.**

---

## 5. La banda ciega del suelo

**Juez 2:** franja de `r = 0,5 m` alrededor de cada borde donde hay contacto real
y `find_floor` dice «sin suelo».

**Refutación (B): el hecho sobrevive, la conclusión cae.** `find_floor` **no es**
la noción de apoyo del motor; `DynamicWorld.support` cubre 0,4330 de los 0,5000,
así que la banda donde **nadie** sostiene mide **0,0670 m**. Y el cuerpo no está
apoyado: soltado ahí, se cae — resbala por el casquete, que es correcto.

**Lo que sobrevive es peor que lo que el juez encontró:**

- Caminando hacia el filo a 1 m/s, **22 frames consecutivos (0,367 s)** con
  `find_floor` ciego.
- Con `max_drop = inf` **no** dice «sin suelo»: dice **h = −0,000**, el suelo
  **4,5 m por debajo** del triángulo en contacto. Una respuesta **equivocada**, no
  una ausencia.
- Y el heurístico del slice (`abs(v[1]) < 0.6`) dice «apoyado» durante **9 frames
  de caída** — permitiría saltar en el aire.

**Y el arreglo que el v1 proponía no arregla nada, medido:** consultar desde el
casquete inferior devuelve **exactamente el mismo `h`** que desde el centro.

**La losa invisible queda REFUTADA:** `find_ceiling` **sí la ve** (0,9000). Solo
sobrevive cuando el centro cae fuera de la huella XZ, que es la banda ciega otra
vez. El refutador avisa: registrar «invisible a las tres consultas» sin esa
condición haría que la fase escribiera un criterio **contra un fenómeno que no
existe**.

---

## 6. Números heredados, refutados

**El ×32,6 del cruce escalar/vectorizado** no reproduce en ningún régimen:

| régimen | cociente |
|---|---|
| ráfaga con caché caliente | ×23,96 [15,91 · 29,46] |
| una llamada por muestra | ×13,78 [7,89 · 20,08] |
| 1 MiB ensuciado entre llamadas | ×3,46 |
| **frame del producto** | **×1,70 [1,38 · 2,22]** |

La variable está aislada: **cuánta memoria toca el resto del frame entre dos
llamadas**. Las listas del `ScalarCollider` ocupan 343 KiB, en la frontera de L2,
y el cociente va monótono de ×24,8 a ×4,2. **El ×32,6 es un número de bucle
apretado con caché caliente**, y escribir una puerta desde él suspendería al
código sano.

**Y el «a M=16 la cápsula pone roja la puerta» queda REFUTADO** por tres vías:
son absolutos en ms con la máquina derivando; el propio `movimiento_16` con
esfera da **[0,6334 · 1,8497]**, banda que **cruza su puerta**; y la cápsula da
**×1,006 [0,711 · 1,565]**, banda que contiene 1,0 — no separa.

---

## 7. El estado de la máquina, y una lección de protocolo

Sonda del suelo fijo con la máquina «a solas»: **dispersión 2,04**, contra el
1,041 caracterizado en la Fase 17 y el 1,30 que `S28` declara como frontera. El
suelo p50 recorrió **0,89 a 2,05 ms** entre once corridas.

**Causa identificada por el propio refutador:** los tres refutadores estaban
midiendo **a la vez, en 8 hilos**. Es un defecto de cómo lancé el panel, no de la
máquina.

**Consecuencia normativa, y vale para todo el acta:** en esta ventana **ningún
absoluto en milisegundos es publicable, de ningún agente**. Todo lo que este acta
publica como veredicto es cociente pareado e intercalado con su dispersión.

**Y la lección de protocolo, para el próximo panel:** los agentes que miden
tiempos **no se lanzan en paralelo**. Los que leen código, sí.

---

## 8. Lo que el panel recortó, declarado

- Ningún agente consiguió una **ventana térmica quieta**; `benchmarks/frio.py`
  exige 10 minutos de máquina parada.
- El camino **vectorizado con cápsula** solo tiene el ×3,35 del test fino aislado
  medido antes del panel; nadie lo midió punta a punta.
- El escalado con el tamaño de malla está medido **solo para `find_floor`**.
- Los cruces M≈850 y M≈420 son **interpolaciones** entre medidas reales.
- El prototipo escalar dinámico corrió contra **una** plataforma y sin mundo
  estático simultáneo: su ×1,27 es **cota inferior**.
- La versión especializada de segmento-triángulo para cápsula **vertical** podría
  ser más barata que el genérico medido. **Hipótesis, sin número.**
