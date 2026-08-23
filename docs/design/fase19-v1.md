# Fase 19 — diseño: que el motor se pueda usar

**La fase de acabado.** Cuatro arreglos y una declaración. Ninguna capacidad
nueva: al terminar, lo único que faltará para tener un juego es **hacer el juego**.

**Por qué esta fase y no otra.** Las tres últimas fueron de instrumento —cómo se
mide el motor— y la lista de deuda creció más rápido de lo que se cerraba, porque
medir mejor descubre más cosas que medir. El director lo paró: el motor está
funcionalmente completo y lo que falta para publicar es corto. Esta fase lo cierra
y **corta el bucle**.

---

## 0. El alcance, y lo que queda fuera con nombre

| entra | por qué |
|---|---|
| **U1 — el ejecutable** | Es lo único que separa «biblioteca» de «aplicación»: hoy tu juego exige que el usuario tenga Python 3.14 instalado |
| **U2 — el esqueleto de app** | Hoy empezar un juego es copiar `games/colonia` y borrar |
| **U3 — la UI cuadrática** | 200 widgets, 35,084 ms; 1.000 widgets, 769 ms. Muerde en cuanto haya menús |
| **U4 — el corruptor silencioso de `modified`** | Si se desalinea por orden, **el 66,5 % del conjunto enviado sale erróneo sin excepción ni contador**, y el test que debería cazarlo no lo caza |
| **U5 — declarar cerrada la deuda de instrumento** | Documento, cero código. Es lo que impide que haya una Fase 20 «necesaria» |

**Fuera, y son capacidades nuevas, no acabados:** el precipicio de escala de 10k a
20k (×4,2), la física con rotación e impulsos, el subsistema 44 (terreno con
altura), los prefabs y morph targets, el escalado de luces (2,11–2,24× contra
1,3×) y la red (15–25× la simulación). **Cinco o seis fases**, y ninguna acerca el
motor a tener un juego.

**Capacidad estimada: 550–1.050 líneas netas**, contra las 1.492–3.430 de las tres
fases anteriores. Cabe con holgura, y esa holgura es deliberada: una fase de
acabado que se pase de presupuesto no es de acabado.

---

## 1. Sobre el panel: se salta, y se dice por qué

El proceso lo exige y aquí **no se hace**. El panel existe porque un diseño malo
detectado antes de escribir código cuesta una tarde y detectado después cuesta la
fase — y su historial lo justifica: atrapó el esquema de timestamps inimplementable
de la F2, los proxies a 3× presupuesto de la F3 y el GIL retenido por `json.loads`
que refundó la arquitectura en la F5.

**Los tres son riesgos de diseño, y aquí no hay diseño que juzgar.** U2, U3 y U4
son mecánicos. U5 es una decisión de dirección, ya tomada. Y el único con
incertidumbre real —U1, empaquetar wgpu y glfw con sus binarios nativos en un
`.exe` de Windows— es un riesgo **empírico**: no lo reduce un panel de lectores,
lo reduce intentarlo. Se ataca primero por eso.

**La revisión adversarial sí se hace.** Esa no protege del diseño, protege del
código, y en las tres últimas fases encontró entre 24 y 30 defectos cada vez.

---

## 2. Los criterios

`P1` — **Hay un ejecutable que arranca sin Python instalado.**
*Falla si*: el `.exe` no abre ventana, o si abre pero el camino de GPU no
inicializa —que es el modo de fallo típico de empaquetar dependencias nativas—.
*Se comprueba ejecutándolo*, no inspeccionando el bundle: un `.exe` que existe y no
arranca es peor que no tenerlo, porque parece entregado.
*Y publica su tamaño y su tiempo de arranque*, que es lo que decide si es usable.

`P2` — **`games/plantilla` arranca vacío y se puede jugar en cinco minutos.**
Ventana, bucle, una escena, un menú, guardado y carga.
*Falla si*: copiar la plantilla y añadir un sistema exige tocar más de un fichero,
o si la plantilla importa algo de `games/colonia`.

`P3` — **La UI deja de ser cuadrática.**
*Umbral, declarado antes de medir*: con 1.000 widgets el coste **no pasa de 5× el
de 200** — hoy es **21,9×** (769 contra 35,084 ms), que es la firma del n².
*Sabotaje*: volver a reconstruir los arrays en cada alta. Tiene que romperlo.
*Y se mide con el mismo aparato antes y después*, no con dos.

`P4` — **El desalineamiento de `modified` deja de pasar mudo.**
*Falla si*: el mutante que hace que `encode` ignore `modified` sigue pasando la
batería, **o** si un `modified` desalineado por orden no produce ni excepción ni
contador.
*El número que lo justifica*: 66,5 % del conjunto enviado erróneo, medido en la
Fase 14 y sin cazar desde entonces.

`P5` — **La deuda de instrumento queda declarada cerrada, con su motivo.**
No es un criterio de código y no se cuenta como frente entregado.
*Falla si*: alguna de las declaradas cerradas es en realidad un corruptor de
estado — hay que **revisarlas una a una antes de firmarlas**, no cerrarlas en
bloque por cansancio.

---

## 3. El orden

1. **U1, el ejecutable.** Primero porque es el único con incertidumbre empírica: si
   wgpu y glfw no se dejan empaquetar, esta fase cambia de forma y conviene saberlo
   el primer día y no el último.
2. **U3, la UI.** 230 líneas en total y el n² está a la vista.
3. **U4, el corruptor.** Barato y de los que muerden años después.
4. **U2, la plantilla.** Va después del ejecutable porque la plantilla tiene que
   ser lo que el ejecutable empaqueta.
5. **U5, la declaración.** Al final, revisada una a una.

---

## 4. Riesgos declarados

| riesgo | mitigación |
|---|---|
| **wgpu y glfw no se empaquetan limpio** | Es el riesgo real de la fase y por eso U1 va primero. Si no se puede, se publica **por qué** y la fase entrega las otras cuatro |
| **El `.exe` arranca en la máquina de desarrollo y en ninguna otra** | Se prueba con el `PATH` limpio y sin el `.venv` visible, que es lo más cerca de una máquina ajena sin tener otra |
| **U5 se convierte en barrer bajo la alfombra** | `P5` lo dice: una a una, y cualquiera que sea corruptor de estado **no se cierra** |
| **La fase se llena de «ya que estamos»** | El alcance está escrito arriba con lo que queda fuera **por nombre**. Lo que aparezca se anota, no se hace |
| **La máquina** | Reloj al 87 % tras trabajo sostenido, ×3,09 de sensibilidad a contención. `P3` se mide pareado, con control nulo y serializado |
