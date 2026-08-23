# Fase 19 — diseño v1: Gargantua gira

**El frente que eligió el director**: pasar el raymarcher de **Schwarzschild** a
**Kerr**. Un agujero negro en rotación.

**El resultado que se busca es visual y se explica sin fórmulas:** hoy la sombra
es un círculo y el disco entra hasta 3 r_s. Con espín la sombra **deja de ser
circular** —se aplana por el lado que viene hacia nosotros—, el arrastre de marcos
tuerce el anillo de fotones, y la ISCO baja a **~1,237 M** con el límite de
Thorne (a = 0,998), o sea que el disco entra mucho más adentro y mucho más
caliente. Sin espín no estamos viendo Gargantua: estamos viendo otro objeto.

---

## 0. Lo que ya es real, y no se toca

Conviene decirlo primero porque el frente **no parte de cero** y porque lo que hay
es más de lo que la palabra «demo» sugiere. Medido y contrastado contra su valor
teórico:

- **Geodésicas nulas integradas como ODE** con RK4, no una deflexión aproximada.
- **La sombra contrastada contra `b_crit = 3√3/2·r_s`**, que es el criterio A.
- **La esfera de fotones tratada de verdad**: `PHI_MAX = 4,8π` da presupuesto a
  los rayos casi críticos, que se enrollan ~10 rad antes de decidirse.
- **El factor de la tétrada**, que la revisión de la Fase 8 encontró: `dir` viene
  en base cartesiana euclídea, así que la componente radial lleva `√(1−r_s/r)` al
  pasar a coordenadas. Sin él la sombra salía **+1,70 %** pequeña a D = 30.
- **Emisividad de Shakura-Sunyaev con condición de borde de par nulo**,
  `I ∝ (1−√(r_in/r))/r³`, con el máximo en 4,08 r_s y no pegado al borde.
- **`I_obs = g⁴·I_em` con beaming**, con `b` proyectado sobre el eje del disco **y
  con signo** — que es lo que da 81× de contraste en la ISCO en vez de 1,00×.
- **El cruce del disco en forma cerrada**, un `atan2` por rayo fuera del bucle.

Coste hoy: **3,79 ms el pase**, y cabe.

---

## 1. Lo que rompe Kerr, y es el eje de la fase

**El rayo deja de vivir en un plano.**

Schwarzschild es esféricamente simétrico, así que el rayo se queda en el plano que
contienen la cámara y la dirección, y todo el shader se apoya en eso: integra
**dos variables** (`u`, `du`) sobre una ODE de una línea, y calcula el cruce del
disco resolviendo una raíz analítica en ese plano.

**Kerr no es esféricamente simétrico: es axialmente simétrico.** El arrastre de
marcos saca al rayo de su plano inicial. Con eso se cae:

| lo que hay | por qué deja de valer |
|---|---|
| ODE de 2 variables `u'' = 1,5·r_s·u² − u` | Ya no hay reducción planar |
| El invariante `b² = 1/(du² + u² − r_s u³)` | El parámetro de impacto único se sustituye por **dos** constantes: `L_z` y la de **Carter** `Q` |
| `b_eje = b·nhat.y` para el Doppler | El eje del disco y el del rayo ya no comparten plano |
| El cruce del disco por `atan2` en forma cerrada | El cruce de θ = π/2 hay que detectarlo **durante** la integración |

**Esto no es un retoque del shader: es otra ODE.** Y ahí está la buena noticia de
arquitectura: **la feature del raymarcher ya soporta una segunda ODE con su propio
uniforme** — `tests/test_raymarch.py::test_otra_ode_y_otro_uniforme_sobre_la_misma_feature`
lo exige desde la Fase 8, precisamente para que esto no obligue a tocar la máquina.
Kerr entra como **paquete nuevo junto a `schwarzschild.py`**, no como una rama
dentro de él.

---

## 2. La formulación, y por qué esta y no otra

Dos caminos posibles, y el segundo es una trampa:

**(a) Ecuaciones de Hamilton en Boyer-Lindquist**, estado `(r, θ, φ, p_r, p_θ)`
con `E = 1`, `L_z` y `Q` conservadas, RK4 sobre el parámetro afín. **Cinco
variables** contra las dos de hoy.

**(b) Las ecuaciones radiales y polares desacopladas** con `Q`, que son de primer
orden y más baratas — pero llevan **raíces cuadradas con puntos de retorno**, y en
cada punto de retorno hay que voltear el signo a mano. Un rayo casi crítico pasa
cerca de varios, y ahí es donde el error se vuelve visible justo en el borde de la
sombra, que es lo que el criterio A mide.

**Se elige (a).** Es más cara y no tiene puntos de retorno que gestionar. La
alternativa se descarta **por escrito** para que el panel pueda atacarla.

---

## 3. Los criterios de salida

`P1` — **El oráculo que hace verificable todo lo demás: con `a = 0`, Kerr tiene
que reproducir Schwarzschild.** No «parecerse»: la métrica de Kerr con espín nulo
**es** Schwarzschild, así que el integrador nuevo tiene que dar el mismo radio de
sombra que el actual dentro de la tolerancia que el criterio A ya declara.
*Falla si*: la desviación con `a = 0` supera la del criterio A de hoy.
*Y es el sabotaje más barato del proyecto*: si esto no pasa, el integrador está
mal y no hace falta mirar nada más.

`P2` — **La sombra deja de ser un círculo, y coincide con la curva analítica de
Bardeen.** El borde de la sombra de Kerr tiene forma cerrada conocida en función
de `a` y de la inclinación. Se muestrea el borde medido y se compara contra ella.
*Umbral, declarado antes de medir*: la desviación radial p95 del borde contra la
curva analítica **no pasa del doble** de la que el criterio A tolera hoy para el
círculo — más margen que Schwarzschild porque el borde ya no es un radio único, y
se dice por qué.
*Falla si*: la pasa, **o si la asimetría medida es cero** — un integrador que
ignore el espín daría un círculo perfecto y P2 tiene que cazarlo.

`P3` — **La ISCO sigue la fórmula, no una constante.** `r_isco(a)` tiene forma
cerrada (Bardeen-Press-Teukolsky): 6 M en a = 0 y **1,237 M** en a = 0,998.
*Falla si*: el borde interior del disco no sigue esa curva en al menos cuatro
valores de `a`, o si sigue clavado en 3 r_s.

`P4` — **El arrastre de marcos tiene signo.** Voltear el signo de `a` tiene que
producir la imagen especular, no la misma imagen.
*Falla si*: las dos imágenes coinciden — sería un espín que entra en la fórmula
pero no en el resultado.

`P5` — **El coste, publicado con su control nulo.** El pase pasa de 3,79 ms a lo
que sea, medido pareado y con la máquina declarada.
*Predicción escrita antes de medir*: **8–15 ms**, o sea que **deja de caber en un
frame de juego y se queda como pieza cinematográfica**. Si sale por debajo de 8,
la predicción estaba mal y se dice.
*Y esto no es criterio de aprobación*: es un número que se publica. Un frente que
se declarase fallido por costar lo que la física cuesta sería un frente mal
escrito.

---

## 4. Lo que NO entra, y por qué

- **El color espectral.** Sigue siendo la rampa de temperatura, y el §6 del diseño
  de la Fase 8 ya declara esa renuncia. Kerr cambia la geometría; el color es otro
  frente y mezclarlos haría imposible saber cuál de los dos movió una imagen.
- **El reloj real del disco.** Está declarado en el código como «NO es física»: en
  tiempo real ese disco tarda **minutos** por vuelta. Hacerlo real lo deja
  visualmente muerto. **Es una decisión de dirección, no de física**, y se sube
  aquí para que se tome mirándola en vez de heredarla.
- **El fondo estelar real.** Hoy es procedural. Un catálogo lentejado es bonito y
  no cambia nada de lo que esta fase mide.

---

## 5. Riesgos declarados

| riesgo | mitigación |
|---|---|
| **El integrador de 5 variables no cabe en el presupuesto de la iGPU** | P5 lo publica en vez de esconderlo, y el acumulador progresivo que ya existe permite converger en varias muestras si un frame no basta |
| **P1 pasa y aun así el Kerr está mal** | Con `a = 0` la mitad de los términos se anulan: P1 no cubre el espín, y por eso existen P2, P3 y P4 |
| **La curva de Bardeen se implementa con el mismo error que el shader** | Es el defecto que la Fase 8 ya sufrió —el conversor de píxeles compartía el error del shader y publicaba −0,0000 % **por construcción**—. La curva se escribe **desde el paper y en Python**, no reutilizando código del shader |
| **La sombra de Kerr no la sabe medir el criterio A** | Cierto, y es la razón de P2: el aparato actual mide el radio de un círculo. Hay que escribir el que mide un borde |
| **La máquina** | Reloj al 87 % tras trabajo sostenido y ×3,09 de sensibilidad a contención. Todo lo temporal, pareado, con control nulo y serializado |

---

## 6. Metodología

Las quince heredadas de la Fase 18. Y una advertencia que esta fase se aplica a sí
misma desde el principio, porque es donde más fácil sería caer: **la regla 14** —un
criterio hay que ejecutarlo contra el estado de hoy antes de aceptarlo—. `P1` es
el caso obvio: **hoy ya se cumple**, porque hoy el motor *es* Schwarzschild. No es
un criterio de salida sino un **oráculo de no-regresión**, y está escrito como tal
en vez de contarse como frente entregado.
