# Campaña de mutación sobre `tests/test_slice_completo.py`

Última pieza de la deuda #5 de la [Fase 10](fase10-informe.md), después de
[PBR](fase10-mutacion-pbr.md) y [sombras](fase10-mutacion-shadow.md).

Las dos anteriores mutaban un **subsistema**. Esta muta la **composición**:
`games/gargantua/completo.py` no tiene una línea de WGSL ni de pipeline, solo el
cableado de los once subsistemas entre sí. Los defectos plausibles aquí son de
otra clase —un orden invertido, un uniforme que no se sube, una fuente
equivocada— y son justo los que **ningún criterio aislado puede ver**, porque
cada subsistema sigue pasando el suyo con la mutación puesta.

Arnés: [`benchmarks/mutacion_slice.py`](../benchmarks/mutacion_slice.py).
Artefacto: [`fase10-mutacion-slice.json`](fase10-mutacion-slice.json).

## Resultado

| | Cazadas | Sobreviven |
|---|---|---|
| **Banco de partida** | **10 / 20** | 10 |
| **Banco de hoy** | **17 / 20** | 3, las tres justificadas con medición |

## Lo que sobrevivía

### La enmienda E2 estaba sin verificar

`test_el_clic_en_un_boton_no_llega_al_mundo` comprueba que tras pulsar un botón
`escena.seleccion is None`. **Resolver el picking ANTES que la interfaz pasa ese
test igual**: encima de los botones no hay ningún cuerpo, así que `pick()`
devuelve `None` de todas formas y la selección sigue vacía.

E2 no dice «no habrá selección»: dice que **el mundo no se entera**. Eso es lo
que hay que medir, y ahora se mide con un espía sobre `pick()`.

### El picking se estaba verificando a sí mismo

`test_seleccionar_un_cuerpo_mueve_el_azimut_del_audio` saca las coordenadas del
clic **del propio buffer de identificadores**. Todo lo que sea coherente consigo
mismo lo pasa:

- **A media resolución** el buffer y las coordenadas encajan entre ellos, y el
  clic del usuario cae en otro sitio.
- **Sin anotar entidades** (`pick_entities=False`), `resolve()` devuelve **0**,
  que está en la lista de cuerpos porque la primera entidad del mundo es la 0. El
  azimut se mueve, el test pasa, y el picking selecciona siempre lo mismo.

El segundo es el hallazgo de esta campaña. El cierre estaba escrito en el propio
`completo.py` desde el principio: la paleta es «el referente visual contra el
que el picking se puede contrastar sin preguntarle al propio picking». Nadie lo
hacía. Ahora el test hace clic, mira **de qué color es ese píxel** en la escena y
comprueba que el material del cuerpo devuelto es el de ese color: el camino de
ida (identificadores) y el de vuelta (paleta) son independientes.

### Nadie miraba el contenido de la mitad de los pases

- **El mapa de sombra se dibujaba y la escena no lo consumía**: `sombra.draws`
  sigue valiendo 2. Cerrado exigiendo que el botón de SOMBRAS **cambie píxeles**.
- **El raymarcher congelado**: el uniforme sin avanzar deja el agujero negro
  quieto y ningún test miraba su imagen. Cerrado comparando el fotograma nativo
  a 1 y a 21 frames.
- **La cámara sin el ojo**: el especular y el PBR miran desde el origen. El test
  del botón de PBR no lo veía porque la imagen cambia igual —hay difuso y
  compensación—. Cerrado con el módulo del ojo, que es 27,5 por construcción.
- **El HUD sin limpiar**: `instances > 0` no distingue «dibuja» de «acumula sin
  parar». Cerrado con una cota, **no con una igualdad**: las etiquetas llevan
  contadores y el día que BLOQUES pase de 9 a 10 sube un glifo con todo el
  derecho. Ese matiz salió de la propia campaña: la primera versión del test
  cazaba de rebote una mutación de audio, porque el texto del HUD cambiaba de
  dígitos.

## Los tres supervivientes, medidos

**C04 — el anillo de audio sin cebar antes de abrir el flujo. No es medible.**
Cuatro corridas de 60 frames, alternando:

| Cebado | Underruns | Consumidos | % |
|---|---|---|---|
| sí | 11 | 197 | **5,58** |
| no | 0 | 176 | **0,00** |
| sí | 0 | 179 | 0,00 |
| no | 1 | 176 | 0,57 |

El brazo **con** cebado tiene el peor número de los cuatro. La dispersión de la
plataforma se come el efecto —el suelo de plazo de esta máquina no es
estacionario, y el propio test lo dice— así que el cebado se queda por
argumento, no por medida, y así se declara. Lo que sí está medido de esta zona
es lo otro: abrir el flujo **antes** de `engine.start()` daba 7,77 % de
*underruns* que eran el arranque.

**C09 — los ejes X y Z de la órbita intercambiados. No es un defecto.**
`x = r·cos, z = r·sin` contra `x = r·sin, z = r·cos` recorren **la misma
circunferencia**: verificado numéricamente, los radios coinciden bit a bit. Es
un cambio de fase y una reflexión, no otra órbita. Una mutación que no cambia el
comportamiento no puede exigirse a ningún banco.

**C17 — el tone mapping leyendo la fuente equivocada. El instrumento no llega.**
La salida de POST va al **backbuffer**, y la RHI no tiene camino de lectura del
swapchain: `read_texture` pide una `Texture` y `BackbufferTarget` es un
sentinela tipado. O sea que **ninguna prueba de este proyecto puede mirar la
imagen final** — solo el target HDR de escena, que es anterior a la curva. Queda
como deuda del instrumento, no del banco: cerrarlo pide una lectura de
backbuffer en L0.

## Lo que la campaña deja escrito

Las tres campañas dan la misma forma con tres caras:

| Banco | Lo que el criterio no puede ver |
|---|---|
| C7 PBR | lo que **la integral** cancela (la D, el exponente de Fresnel) |
| C6 sombras | lo que **la simetría de la escena** cancela (el eje del mapa, el signo del sesgo) |
| Slice | lo que **la propia salida** confirma (el picking leído con coordenadas del picking) |

La tercera es la más difícil de ver desde dentro, porque el test parece
completísimo: hace clic, selecciona, panea el audio y compara. Solo que las
coordenadas del clic salían del buffer que se quería verificar. **Un banco que se
alimenta de su propia salida mide coherencia, no corrección**, y la única salida
es un referente independiente — aquí, el color del píxel.
