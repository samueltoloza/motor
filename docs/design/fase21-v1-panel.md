# Fase 21 — panel de jueces sobre el diseño v1

**Fecha:** 2026-08-25 · **Sobre:** [`fase21-v1.md`](fase21-v1.md) · **Resultado:** el diseño **no pasa**; se reescribe en [`fase21-v2.md`](fase21-v2.md)

Tres jueces en paralelo —solo uno medía tiempo—, **cero líneas de producción
escritas**.

**El resultado en una línea:** el diseño escribió cuatro reglas correctas en su
§8, heredadas de la Fase 20, y **las incumplió las cuatro en su §4**. Seis de sus
ocho criterios no arbitran, cuatro de sus cinco sabotajes no separan, y **los tres
supuestos de reutilización que declaraba como «sin verificar» eran falsos**.

Además el alcance está corto en los tres subsistemas, y el 72 arrastra una
**enmienda a `engine.rhi` (L0)** que el v1 no contemplaba en ningún sitio.

---

## 1. Los supuestos, resueltos

| supuesto del v1 | veredicto | evidencia |
|---|---|---|
| `InstancedMeshFeature` sirve para una malla grande con una instancia | **CIERTO** | 2,1 M triángulos, 1 draw, 21 llamadas RHI, sin techo encontrado |
| Su tabla de materiales opera por submalla | **FALSO** | El slot es un stream `per_instance=True` (`vertex.py:86-93`); `draw_indexed` emite la malla entera sin rango. Medido: 3 bandas → **1 color** |
| `MeshAsset.submeshes` llega al renderer | **FALSO** | **Cero consumidores** fuera de `engine.assets` y su test. Encontrado por los tres jueces por separado |
| `MaterialTable` puede no admitir material sin textura | **MAL FORMULADO** | Lo admite: `add(None)` → `SIN_RESOLVER` → **blanco**. No lanza; pinta. El fallo es mudo |
| Una `RenderFeature` puede dibujar sin instanciar | **CIERTO, y hay precedente** | `TerrainFeature` (`terrain.py:255-259`) ya lo hace, un draw por chunk. El v1 no lo mencionaba |
| El presupuesto de render CPU da para un nivel | **NO por el camino propuesto** | K=16 submallas → **1,421 ms** de p50 contra 1,5 de presupuesto |

---

## 2. El importador (subsistemas 70 y 71)

### 2.1 El desastre de hoy, medido

Escena de 4 niveles de anidamiento, 7 nodos, 4 mallas, 3 materiales:

```
desviación por vértice: max 16,166 · media 13,357 · min 7,918
vértices con desviación > 1e-4: 96 de 96 (100 %)
caja importada: volumen    32,00
caja de la escena: volumen 4.036,56      cociente 126,1×
```

Las cuatro mallas **colapsan exactamente al origen**. No es «apiladas»: es
apiladas **y sin escala ni rotación**.

Con 40 nodos que reusan mallas, **hoy se pierde el 97,5 % de la geometría**.

### 2.2 El hallazgo que decide los criterios: la escala negativa

`CollisionMesh` clasifica por la orientación de los índices —`cross(v1−v0, v2−v0)`,
`mesh.py:175`—, **no por la normal que trae el asset**. Un nodo con determinante
negativo invierte el winding:

| nodo | det | clase sin arreglo | correcta |
|---|---|---|---|
| `scale=(−1,1,1)` | −1 | CEILING | **FLOOR** |
| `scale=(1,−1,1)` | −1 | FLOOR | **CEILING** |
| `scale=(−1,−1,−1)` | −1 | FLOOR | **CEILING** |

**4 de 4 mal.** Un suelo autorado con espejo se convierte en techo, `find_floor`
deja de verlo y el cuerpo cae a través del nivel.

Y lo que lo hace invisible, sobre el nivel completo con **un solo** nodo espejo:

```
clases CON el arreglo : {FLOOR: 24, WALL: 48, CEILING: 24}
clases SIN el arreglo : {FLOOR: 24, WALL: 48, CEILING: 24}
*** 4 de 96 triángulos cambian de clase ***
```

**Los recuentos por clase son idénticos.** Y `R1` tampoco lo veía: las posiciones
son correctas; lo que está mal es el orden de los índices.

El observable que **sí** arbitra —coherencia entre la normal geométrica y la del
vértice— separa **12 de 96 (12,5 %)**. De esos doce, **ocho son paredes** que
siguen clasificando como pared con la normal hacia dentro: el cuerpo se empujaría
hacia el interior del muro.

### 2.3 Las demás trampas del grafo, todas ejecutadas

| # | trampa | número |
|---|---|---|
| T2 | Normales por `M` en vez de `M⁻ᵀ` | hasta **86,72°** de separación; **22,04 %** de 20.000 normales cambian de clase |
| T3 | Escala 0 en un eje → matriz singular | `LinAlgError`, mata la importación del nivel entero |
| T5 | Mallas declaradas y no referenciadas | entran como geometría fantasma en la colisión |
| T6 | Recorrido recursivo | **revienta a 1.000 nodos**; con pila explícita, 50.000 sin despeinarse |
| T7 | `matrix` frente a TRS | **1.004 unidades** de diferencia si se lee TRS primero |
| T9 | Los dos `.glb` del repositorio **no tienen `nodes` ni `scenes`** | un 70 que los exija rompe el visor, un test y un banco |

### 2.4 Los nodos dinámicos no se conservan sin más

`DynamicMesh` exige transformada rígida, y una plataforma autorada lleva escala:

| escala del nodo | `_require_rigid` |
|---|---|
| rotación + traslación | OK |
| `(2,2,2)` uniforme | **NotRigid**, residuo 3,000 |
| `(1, 1.5, 1)` | **NotRigid**, residuo 1,250 |
| **`(−1, 1, 1)` espejo puro** | **pasa como rígida** (ortogonal impropia, det = −1) |

Hay que **descomponer** en rígida × escala y hornear la escala en los vértices. Y
la última fila es un defecto latente del subsistema 66: un espejo entra en
`DynamicMesh` como si fuera rígido.

### 2.5 El aplanado multiplica la geometría

| nodos | mallas | MiB únicos | MiB aplanado | × |
|---|---|---|---|---|
| 300 | 12 | 0,40 | 10,07 | 25,0 |
| 2.000 | 20 | 1,01 | 100,71 | 100,0 |
| 8.000 | 30 | 1,89 | 503,54 | 266,7 |

Sigue siendo la decisión correcta para esta fase, pero **con número**, y con la
salida de emergencia nombrada: agrupar los nodos que reusan malla como instancias
del subsistema 66.

### 2.6 El 71 está corto: 3 de 11 campos caben

`baseColorFactor` —el que un nivel sin textura necesita— **no tiene hueco**: el
buffer PBR es `(n,4)` con `x=metallic, y=roughness, z=enabled, w=pad`, y hacen
falta cuatro floats. **Toca el WGSL.**

Más: el techo de **4 clases de tamaño** de textura, que un nivel de asset store
revienta con `MaterialError`; y **JPEG al 0 %** —que glTF 2.0 exige— cayendo en la
rama de TGA con un mensaje que culpa al TGA.

Lo que sí es barato: **bufferView** (3 líneas) y **`data:` URI** (~6). La URI
externa queda fuera, y no por coste sino por seguridad: un `../..` en un `.glb`
descargado lee cualquier fichero.

### 2.7 El `.glb` de prueba

**250–350 líneas, sin dependencias nuevas** —`json`, `struct`, `zlib` y numpy—, y
el repositorio ya trae la mitad en `examples/visor_glb.py:_glb`. El PNG sólido son
20 líneas. Es la parte de la fase con **menos** riesgo.

---

## 3. El renderer (subsistema 72)

### 3.1 El presupuesto no cabe por el camino del v1

Nivel de 131.072 triángulos, render CPU (`extract` + emisión), p50 en ms:

| submallas | **camino del v1** | instancia escrita una vez | cociente |
|---|---|---|---|
| 5 | **0,881** | 0,446 | 1,98× |
| **16** | **1,421** | 0,486 | 2,93× |
| 32 | **2,555** | 0,882 | 2,90× |
| 64 | **6,015** | 1,544 | 3,90× |

Contra los **1,5 ms** del §4: con **cinco materiales** ya se va el 59 % del
presupuesto de render entero. Control en las cuatro: framebuffer **idéntico bit a
bit** entre las dos vías.

### 3.2 De dónde sale el coste

```
write_buffer(12 B)  p50 = 10,572 us
write_buffer(4  B)  p50 = 10,078 us      <- el tamaño no importa: es la llamada
```

`extract` emite **dos `write_buffer` por grupo y por frame** para datos que en un
nivel **no cambian nunca**.

Y el multiplicador que el v1 no contaba: `draw_geometry` se llama **una vez por
cascada de sombra** y **una por cara** de sombra de punto. Con escena más cuatro
cascadas, K=16 son **1,354 ms solo de emisión**.

### 3.3 La salida, medida y probada en este adaptador

`wgpu-py` expone `first_index`, `base_vertex` y `first_instance`; la RHI del motor
**solo los dos primeros** (`rhi/api.py:224`). Con los cinco:

| submallas | K grupos | `first_index` | cociente |
|---|---|---|---|
| 16 | 253,10 µs | **35,05** | 7,22× |
| 32 | 504,20 | **65,05** | 7,75× |
| 128 | 2.107,95 | **249,00** | 8,47× |

**1,9 µs por submalla contra 15**, cero `write_buffer` por frame, un solo buffer
de vértices y uno de índices. Probado de punta a punta con el `.glb` real: los
tres colores correctos.

**Esto mete una enmienda a L0 en el alcance del 72**, y no es cosmética: el camino
indirecto ya tiene validación porque un offset mal puesto cuelga el driver, y el
directo necesita la suya.

### 3.4 Un aviso sobre `R6`

Con K=64 son **462 llamadas RHI** —«centenares», cumple el ADR-0003— y **6 ms**.
Un criterio que publique solo llamadas **pasa en verde con el presupuesto
reventado**.

---

## 4. Los criterios: seis de ocho no arbitran

| | veredicto | por qué, con número |
|---|---|---|
| `R1` | **arbitra con huecos** | Umbral **absoluto** sobre float32: margen ×14 a 40 m, **×1,01 a 1.000 m**, y una implementación **correcta suspende a 5.000 m** (5,707e-04). Y no toca las normales: el defecto `M` vs `M⁻ᵀ` es invisible, y el asset que pedía —rotación y traslación— es **justo el régimen donde ese defecto no existe** |
| `R2` | **NO ARBITRA** | El mapeo identidad `slot = índice de submalla`, que **no lee un solo material**, da `[0,1,2]` y pasa igual que la implementación honesta. Falta la dirección «iguales comparten» |
| `R3` | **NO ARBITRA** | **Un solo triángulo gigante** da 100 % de cobertura con la cámara de juego y 0 % al cielo: pasa los dos brazos y el control. Y con `clear_value` de alpha 1,0 —todos los del repositorio— «píxeles no nulos» vale 100 % dibuje lo que dibuje. El segundo brazo lo satisface **la iluminación**: con los tres materiales en blanco salen **5 colores distintos** |
| `R4` | **INFALSABLE** | Proyectar `camera.target` es una identidad. Peor caso con la cámara correcta: **3,31e-04 px**; con el acortado desactivado, 1,59e-04 (**pasa**); con la órbita congelada, 1,00e-04 (**pasa**) |
| `R5` | **NO ARBITRA + FALSO POSITIVO** | `md.vertices is asset.vertices` → True, identidad de numpy. Y **suspende con el pipeline correcto**: un degenerado da 19 contra 20. Ciego al winding invertido, porque compara conjuntos |
| `R6` | **NO ARBITRA** | Hereda de `S6` la deriva acotada **solo por arriba** —una medida de 0,90 ms sale ROJA con el suelo a 0,70— y el suelo caracterizado headless para juzgar render con la GPU dibujando |
| `R7` | **NO ARBITRA** | **No escribe ni un observable ni un umbral.** `S10` traía siete en el código |
| `R8` | **ARBITRA** | El único sano. Dos correcciones: son **9** paquetes sin entrada, no diez, y `engine.assets` —donde viven el 70 y el 71— es uno de ellos |

### Los sabotajes

| sabotaje | ¿separa? | número |
|---|---|---|
| `R1` ignorar la transformada del padre | **sí, limpio** | 29,955 m contra un suelo de 7,1e-06 |
| `R2` todo al slot 0 | separa, **no aísla** | separa igual de la honesta y de una que no lee nada |
| `R3` solo la primera submalla | separa **×1,495** | 70,40 % → 47,08 %. Un umbral natural del 30 % lo deja pasar |
| `R4` «`up` mundial» | **NO SEPARA** | **0,000331 px en las dos.** `FollowCamera.up` **es** el `up` mundial, bit a bit |
| `R4` invertir `look_to` | **por accidente** | separa porque `w` sale ≈0; con `w` exacto da NaN, y `NaN > umbral` es `False` → pasa |

Y `R5`, `R6`, `R7` y `R8` **no traen sabotaje**, cuando el §4 abría prometiéndolo
a todos.

---

## 5. Lo que el panel no pudo comprobar

1. **El presupuesto sin GPU compitiendo.** Imposible con esta feature: solo emite
   dentro de un frame abierto. Todos los absolutos llevan la iGPU rasterizando.
   El precedente de la casa dice que la cota es **pesimista**, no optimista.
2. **Máquina fría: nunca.** La sonda de coste constante falló su puerta en **4 de
   7** corridas. Por eso el veredicto va sobre cocientes pareados.
3. **p99.** Se publica p50 con p10/p90. Con dispersión p90/p50 de hasta 2,6× un
   p99 diría más de la plataforma que del motor.
4. **`MaterialTable.sync()` con texturas reales**: los bancos usan `add(None)`. La
   subida troceada tiene su propio presupuesto y no entra en los números.
5. **El nivel de `R3` es inventado.** No existe el `.glb` del que habla la fase. La
   banda 47,1 %–70,4 % es *un* nivel plausible, **no EL nivel**: el umbral hay que
   medirlo sobre el asset real cuando exista.
6. **`INDIRECT_FIRST_INSTANCE`** no se consultó; la ruta indirecta queda como
   hipótesis. La directa **sí** está probada en este adaptador.
7. **`extras` en la exportación de Blender**: no hay Blender en la máquina. Que las
   Custom Properties lleguen a `node.extras` es lo que dice el exportador oficial,
   no algo visto.
8. **El `.glb` construido** está validado contra el parser del propio repositorio y
   un oráculo propio, **no** contra el validador de Khronos ni un visor externo.

---

## 6. Prototipos

En el scratchpad de la sesión, ninguno tocó el repositorio:
`f21_importador/gen.py`, `p1_desastre.py`, `p2_escala_negativa.py`,
`p3_trampas_70.py`, `p4_recursion_y_coste.py`, `p5_materiales_71.py`,
`p6_aplanador_ref.py`, `p7_coherencia_normales.py` (importador) ·
`p1_malla_grande.py` … `p9_coste_first_index.py` (renderer) ·
`glbgen.py`, `r1_umbral.py`, `r1_normales.py`, `r2_identidad.py`,
`r3_cobertura.py`, `r4_camara.py`, `r5_tautologia.py`, `r6_puerta.py` (criterios).
