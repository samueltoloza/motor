# Campaña de mutación sobre `tests/test_pbr.py`

La deuda #5 de la [Fase 10](fase10-informe.md): el criterio C7 pasaba con un
0,5366 % contra una puerta del 1,5 %, pero **nadie había comprobado que su banco
supiera fallar**. Un criterio verde sobre un banco ciego es un criterio que no
existe.

Arnés: [`benchmarks/mutacion_pbr.py`](../benchmarks/mutacion_pbr.py). Artefacto
crudo: [`fase10-mutacion-pbr.json`](fase10-mutacion-pbr.json). Veinte mutaciones,
cada una un defecto **plausible** —el error que alguien cometería tocando ese
código—, no ruido sintáctico. Cada corrida: aplicar, ejecutar `tests/test_pbr.py
--hardware`, restaurar. 6,4 s por corrida.

## Resultado

| | Cazadas | Sobreviven |
|---|---|---|
| **Banco de partida** | **10 / 20** | 10 |
| **Banco de hoy** | **19 / 20** | 1, justificada con número |

**La mitad de los defectos plausibles pasaban el criterio C7 sin despeinarse.**

## Lo que sobrevivía, y por qué

Los diez supervivientes no eran diez agujeros sueltos: eran **tres agujeros
estructurales** y dos invisibilidades por construcción.

### 1. El horno blanco no puede ver la mitad del BRDF

El horno mide **energía integrada** con muestreo por importancia, y ese muestreo
**cancela la D analíticamente**: el peso es `4·Vis·NdotL·VdotH/NdotH`, sin NDF.
Consecuencia medida: `ndf_ggx` **no se ejecuta nunca** por el camino del
criterio. Sobrevivían:

- **M01** — la NDF con el denominador sin elevar al cuadrado.
- **M05** — `alpha = rugosidad` en vez de rugosidad² (la convención de glTF
  perdida, que cambia el ancho del lóbulo por r²).

Y el horno es **blanco por definición**, o sea F0 = 1, y con F0 = 1 Schlick
devuelve 1 sea cual sea el exponente:

- **M04** — Fresnel con exponente 4 en vez de 5.

### 2. La escena de prueba era toda blanca y toda metálica

`cube_mesh()` se dibuja con `base = vec4f(1,1,1,1)` y el test usa
`metallic = 1.0`. En ese punto del dominio, `kd = (1−F0)·(1−metalicidad)` vale
cero **por los dos factores a la vez**, así que borrar cualquiera de ellos no
cambia un píxel:

- **M12** — el difuso que no se apaga en un metal.
- **M11** — el `mix(0.04, albedo, metallic)` con los argumentos cambiados.
- **M10** — el coseno aplicado dos veces (el clásico que el propio docstring del
  módulo advierte, y que el banco no comprobaba).

Es el patrón de la fase otra vez: **el caso cómodo elegido sin darse cuenta**.
Un albedo blanco y un metal puro son justo los dos valores que degeneran las
fórmulas que había que probar.

### 3. La frontera CPU↔shader no la miraba nadie

- **M19** — `PbrParams.pack()` con metalicidad y rugosidad intercambiadas. El
  motor dibuja algo **plausible** —más liso o más rugoso— sin un solo error.
- **M20** — la validación de rango borrada.

## Lo que se añadió

Cinco sondas que evalúan las funciones **de una en una contra su valor
analítico**, que es precisamente lo que un criterio de energía integrada no
puede hacer:

| Test | Ancla analítica | Mata |
|---|---|---|
| `test_fresnel_sigue_la_ley_de_schlick` | `F = F0 + (1−F0)(1−VdotH)⁵` con F0 = 0,04 | M04 |
| `test_el_especular_en_el_espejo_vale_lo_que_dice_la_analitica` | con `n = v = l`: **0,25/(π·α²)** exacto | M01, M05, M02 |
| `test_un_metal_no_tiene_difuso` | `kd = 0` a metalicidad 1, **con albedo 0,2** | M12, M18 |
| `test_un_metal_refleja_mucho_mas_que_un_dielectrico` | F0 = 1 contra F0 = 0,04 | M11, M01, M05 |
| `test_el_coseno_no_se_aplica_dos_veces` | misma irradiancia ⇒ mismo difuso | M10 |
| `test_el_reparto_A_B_de_la_split_sum_es_real` | B crece hacia el rasante | M07 |
| `TestParamsDeMaterial` (2 tests, sin GPU) | `pack()` contra el `struct` del shader | M19, M20 |

El cierre analítico del especular en el espejo sale de sustituir NdotH = VdotH =
1: D = 1/(π·α²), la visibilidad correlacionada vale 0,25 y Fresnel con F0 = 1
vale 1. No es una referencia grabada de una corrida buena: es la fórmula.

## Los dos supervivientes, medidos

**M07 — el reparto A/B sin el término de Fresnel. Cerrado.** La hipótesis era
que `A + B` es invariante porque `a = (1−fc)·g` y `b = fc·g` suman `g` valga lo
que valga `fc`. Ejecutado:

| Medida | Diferencia máxima |
|---|---|
| Canal A | **0,948807** |
| Canal B | **0,948730** |
| **Suma A + B** | **0,000488** (un ulp de F16) |

O sea: **el reparto se puede destruir del todo y el criterio C7 no se mueve**,
porque hoy solo se consume la suma. No es un falso positivo del banco: es que el
motor todavía no usa la split-sum separada. El día que llegue IBL con F0 ≠ 1
aparecería lejos de aquí, así que se ancla ahora con un test propio.

**M15 — la tabla muestreada sin filtrado bilineal. Sobrevive, y con razón.**

| Muestreo | Error máximo del horno |
|---|---|
| LINEAR (el de hoy) | **0,5366 %** |
| NEAREST (la mutación) | **0,6311 %** |
| Puerta del criterio | 1,5 % |

Quitar el filtrado cuesta **+0,0945 puntos** y se queda a menos de la mitad de
la puerta. A 256² el eje de rugosidad tiene paso 1/256 y la interpolación casi no
trabaja; **a 64² esto no sobreviviría** —el barrido de la fase midió 2,83 % de
error solo por el tamaño de la tabla—. Se declara superviviente justificado con
su número, no se persigue con un test que compruebe la configuración: eso sería
afirmar la implementación, no medirla.

## Lo que la campaña deja escrito

**Un criterio bueno puede tener un banco ciego, y el criterio no lo dice.** C7
estaba bien elegido —el horno blanco es implacable con lo que mide— y aun así
diez de veinte defectos plausibles lo cruzaban, porque la energía integrada es
invariante ante media docena de errores que un jugador sí vería.

La regla que añade, hermana de la de los bancos que esconden su mutación: **un
criterio integral necesita sondas puntuales que lo acompañen**. Lo que se
cancela en la integral hay que evaluarlo aparte, o no se está probando.
