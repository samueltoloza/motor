# Fase 17 — revisión adversarial

**68 hallazgos · 9 corruptores · 14 pasados por refutador.** De los arbitrados,
**8 sobreviven** —tres de ellos **agravados**—, **4 bajan de severidad** y **2
caen**. Y por primera vez en el proyecto, los refutadores no solo tumbaron: dos
de ellos **trajeron el arreglo medido** de lo que confirmaron.

**La fase entregó un instrumento peor de lo que su implementador creía.** Los
tres defectos que más caros habrían salido no los vio nadie hasta ejecutarlos:

1. **Aflojé el presupuesto de la Constitución §4 un 40 %** mientras el comentario
   embarcado afirmaba que la nueva forma era «algebraicamente lo mismo».
2. **El criterio P6 midió un aliasing**, no el bloque que decía medir.
3. **El trinquete que declaré infalible ataba un producto**, y dos cambios que se
   cancelan mueven el suelo ×3,5 con la batería en verde.

---

## 1. Composición

Cinco áreas en la primera tanda, tres refutadores en la segunda.

| área | hallazgos | corruptores |
|---|---|---|
| Subsistema 61 — la puerta | 9 | 2 |
| Subsistema 62 — el suelo | 16 | 3 |
| U2 — el expediente | 12 | 2 |
| Regresión | 10 | 1 |
| Documentos y proceso | 21 | 1 |
| **total** | **68** | **9** |

Tres de los cinco revisores murieron a media corrida por límite de sesión y se
relanzaron con el mismo encargo. Queda dicho porque su acta no cubre lo que
llevaban andado antes de morir.

---

## 2. Los corruptores que sobreviven al arbitraje

### C1 — El §4 aflojado un 40 %, con la prosa afirmando lo contrario

`partida_ecs_3ms` pasó de `cociente ≤ K **y** K × suelo ≤ absoluto` a
`cociente ≤ K **y** deriva ≤ 1,40`, con un comentario que decía que era «lo mismo
algebraicamente». **No lo es**: el techo real del §4 sube a `absoluto × 1,40`, o
sea **4,2058 ms** donde la Constitución dice 3,0, y **8,3977** donde dice 6,0.

*Medido por el refutador sobre 40 corridas de `games.colonia 2000 --headless`:*
la regla nueva aprueba **16 de 40**, la vieja **0 de 40**, y las dieciséis son
volteos False→True. Ejemplo con los dos números al lado: suelo 1,2285 → deriva
1,2432 aprueba, mientras `3,04 × 1,2285 = 3,7346 > 3,0` suspende — con
`presupuesto_efectivo_ms = 3,7348` publicado en la misma línea del JSON.

**Y no era inevitable.** El refutador probó la formulación que el implementador no
buscó: mantener el brazo absoluto **y** añadir la deriva como *guarda de validez*
por encima. Sobre las mismas 40 corridas: **24 SIN VEREDICTO, 16 NO CUMPLE, 0
falsos CUMPLE**. La respuesta correcta a «el suelo se ha ido» no es ensanchar el
techo: es decir que no se puede medir.

**Arreglado así**, más un defecto de redondeo que el propio test destapó al
arreglarlo: `K = 3,0/0,9882 = 3,0358` redondeado **hacia arriba** a 3,04 hace que
`K × referencia = 3,0041 > 3,0`. Redondear hacia arriba un umbral derivado afloja
el presupuesto por el propio redondeo.

### C2 — P6 midió un aliasing de 8 frames

El criterio parea frames adyacentes: bloque en los pares, medida en los impares.
`gameplay` reconstruye la rejilla cada **8** frames con un pico de **+33 %**, y
como el periodo del etiquetado divide a 8, **75 de 76 rebuilds caen en el brazo
«tras el bloque»** y ninguno en el limpio — por aritmética: `clock = i+1` y
`clock % 8 == 0` implica `i` impar.

*Ablación entrelazada 8 contra 7, n=8 por brazo:* la asimetría pasa de **1,0378 a
0,9999**, sin solape (p = 7,8·10⁻⁵).

**Lo que le queda a P6 es lo contrario de lo publicado.** Con el aliasing roto, la
contaminación del bloque es **0,9999 [0,9858..1,0163] — cero**. Ni el 1,0599 del
brazo real, ni el 1,0458 del control, ni el 1,3 % que el informe dedujo de los
dos. El **1,0048** que la fase publicó salió de dos errores que se cancelaban.

**Arreglado** con periodo de etiquetado **3, coprimo con 8**. Medido tras el
arreglo: real 1,0527, control 1,0573, **corregido 0,9956**.

### C3 — El trinquete ataba un producto, no el trabajo

`SUELO_FLOPS` es `iteraciones × muestra × 2`, o sea una **hipérbola**. Con
`SUELO_ITERACIONES` 96→960 y `SUELO_MUESTRA` 30.000→3.000 la cadena entera queda
intacta —el producto, el ms/Mflop, el suelo de referencia y los dos umbrales— y
**el suelo real se va ×3,538** con la batería verde y el presupuesto efectivo en
**10,52 ms**. El JSON publica además **57.600.000 flops** contra los 5.760.000
declarados y nadie se entera.

Por la misma puerta entra un cambio de un token: **`float32` → `float64`**
multiplica el suelo **×2,234** y lleva el efectivo a **6,48 ms**, con **0
detectores** en 1.590 tests.

**Arreglado atando los factores** —`SUELO_LLAMADAS`, `SUELO_BYTES_MOVIDOS` y
`SUELO_DTYPE`—, que es la solución que el refutador midió: cada mutante muere por
su propio aserto y sin cronómetro.

### C4 — La ablación de U2 medía el tamaño de la base

El expediente publicó que **el 91,2 %** del coste es por llamada, y con eso
declaró que «el trabajo por par cliente-entidad» —el nombre del frente desde la
Fase 14— describe el 9 %.

La ablación fijaba **una base de 20.000 entidades** que `_diff` barre entera en
cada llamada, cuando en el producto la base del cliente son **607,5**: inflación
**32,9×**. Y k=50 y k=5 **no hacían el mismo trabajo**: 980.000 bajas contra
80.000.

*Arbitrado por el refutador, con base coherente y el camino del producto, 5
procesos × 12 repeticiones:* **por llamada 69,6 % [65,6..70,7], por par 30,4 %
[29,3..34,4]**, razón 50/5 = **2,68 [2,48..2,80]**, control nulo 1,053.

Ni el 9 % del implementador ni el 23–41 % del revisor. **19,8 puntos del 91 eran
el arnés.**

### C5 — El expediente salía SUPERADO ignorando a sus hijos

`s18_escalada.py` salía con **rc = 0 y estado SUPERADO** en cuanto `m60` emitía un
número, con los bancos hijos en `NO SUPERADO`/`SIN VEREDICTO` y, en algunas
corridas, con su propio JSON diciendo `p8_ninguno_paga: false`. Es la regla que
esta misma fase arregló en `s13_cierre`, `m60` y `m56_diff` — incumplida en el
banco que la fase escribió.

Y el titular **«de los cuatro caminos, pagan su peldaño: cero» era n = 1**. El
número que lo decide **cruza la puerta en 3 de 12 medidas** (0,6153
[0,5693..0,6536] contra 0,60): ni «cero» ni «uno» es publicable, lo publicable es
la frecuencia.

---

## 3. Lo que el refutador tumbó o rebajó

Va aparte porque es la mitad que da valor, y porque **cuatro de los seis eran
cargos contra el implementador que no se sostienen**.

| hallazgo | veredicto | el número que lo arbitra |
|---|---|---|
| «Hoy `s18` imprime *pagan: 1*, invirtiendo el titular» | **REFUTADO** | Tres corridas (`4`, `40`, `40`) dan las tres `p8_ninguno_paga: true`. Lo que sobrevive es el mecanismo, no la instancia |
| «La tolerancia 0,15 es la mitad del ruido real» | **REFUTADO** | Dispersión de `m60` en 10 corridas: **0,0869 = 0,58×** la tolerancia. El 0,3116 del revisor mezclaba una corrida de 4 rondas con las de 40 |
| «El lote no se podía reejecutar / no reproduce» | **REFUTADO** | Corre en segundos y da **0,8766** contra 0,8798 publicado: reproduce |
| «El segundo brazo suspende 14 de 14 sobre código idéntico» | **REBAJADO** a «no robusto bajo carga» | Con la máquina tranquila: **24 de 40** a 2.000 y **1 de 8** a 20.000. Dieciséis corridas sí producen `True` |
| «`m52b` mide 80 % de diff sobre pares» | **REBAJADO** | Son **76,8 %** y **no mide lo mismo**: es el codificador por lotes, repartido por etapas |
| «El impacto del mutante del cociente es 7 de 8 veredictos» | **REBAJADO** | **2 de 8** con la máquina tranquila; el 7/8 era carga. Pero el mecanismo **empeora**: sobrevive la batería entera, 1.607 tests, no los 114 del acta |

**Y la contribución que ninguna acta pedía:** dos refutadores trajeron el arreglo
medido de lo que confirmaron —la guarda de validez de C1 y los tres factores de
C3—, ejecutados y con sus mutantes muertos antes de proponerlos.

---

## 4. Los graves que no son corruptores pero cuestan

- **El brazo del cociente nunca decidió: 48 de 48 corridas** (1,29–2,61 contra un
  umbral de 3,04). La conjunción la resuelve **solo el termómetro**, así que la
  puerta que la fase venía a arreglar sigue midiendo la máquina.
- **La verificación por AST que P1 declara no existe** en el repositorio. Estaba
  en el diseño y en el docstring; nunca se escribió.
- **P3 solo tenía detector para NO SUPERADO**: el mutante que saca `rc = 0` en SIN
  VEREDICTO sobrevivía.
- **`ratificada` se satisfacía con 26 caracteres de texto.** `partida_ecs_3ms`
  podía indultarse a sí misma con `denominador: None` y una frase.
- **5 de 10 criterios no tenían mutante** (P4, P7, P8, P9, P10) mientras los
  commits publicaban «5 muertos» sin decir que faltaban cinco.
- **El test que la fase reformuló *para dejar de ser flaky* seguía siéndolo**: 3 de
  8 corridas en rojo, y **dos de los tres fallos eran del aserto nuevo**.
- **`p99_publicable` pasó de True 5/5 a 0/5** a 2.000 agentes: daño colateral de
  hacer el suelo 8× más caro, en un criterio ajeno a la fase.
- **La tolerancia de deriva no describía nada**: la dispersión intrínseca de la
  máquina es **1,041** y su sensibilidad a contención **×3,09**. Los tres números
  que circularon —1,370 del implementador, 1,824 y 2,500 de dos revisores— eran
  todos **carga**.
- **El `p99/p50` que el v2 prometía «informativo con su IC90»** es en realidad
  `max/p50`, mal etiquetado y sin IC90.
- **La regla 5 la cumplen 11 de 18 bancos**, y los dos que peor la cumplen son los
  que P7 acaba de ratificar.

---

## 5. Lo que la revisión confirmó que está bien

Se dice porque una revisión que solo publica lo roto no permite saber qué se
puede usar:

- **El juego no cambió.** `recolecciones`, `almacenado`, física y conservación
  salen **idénticos** entre `HEAD` y el commit anterior a la fase, en 18 corridas.
- **El coste del suelo nuevo es menor del declarado**: **+33,8 %** de wall a 2.000
  agentes y **+12,6 %** a 20.000, contra el +59,4 % que el implementador publicó.
- **El campo `esperado` de la campaña no esconde nada hoy**: 5 muertes reales, 2
  controles, y la campaña reproduce exactamente lo publicado.
- **El suelo no depende de la escala** del frame que acompaña, y eso es lo que
  justifica dividir por él.
- **La no linealidad del bloque quedó refutada**: entrelazado, de 12 a 192
  iteraciones se desvía **≤ 8 %** de lineal.

---

## 6. Estado térmico, y por qué importa más que de costumbre

Portátil pasivo, **no controlado**, y la primera tanda corrió con **cinco
revisores sobre la misma máquina**. Eso contaminó varias medidas y el arbitraje lo
separó: la fracción de suspensiones del segundo brazo pasó de 14/14 a 24/40 con la
máquina tranquila, y el impacto de un mutante de 7/8 a 2/8.

El número que lo resume: **la sensibilidad del suelo a contención ajena es ×3,09**
—cinco lazos de CPU llevan el suelo de 0,8438 a 2,6058 ms—. En esta máquina,
cualquier medida de tiempo tomada con otro proceso encima no describe el motor.

---

## 7. Lo que no se cubrió

- **El CI completo no lo ejecutó ningún revisor**: los «1.616 passed» del
  implementador siguen sin verificación independiente.
- **Tres áreas se relanzaron** tras morir por límite de sesión; lo que hubieran
  encontrado antes de morir no está.
- **El panel del v1 no se auditó** contra lo implementado.
- **De los 68 hallazgos, 54 no pasaron por refutador.** Su gravedad no está
  arbitrada, y el historial de esta misma revisión dice que 4 de 14 bajaron o
  cayeron: es razonable esperar que varios de esos 54 estén sobrevalorados.
