# Diseño — Fase 10: «el jugador entra en el slice»

Nueve subsistemas. Es, con diferencia, la fase más grande del proyecto, y se abre
sabiendo que **el historial de fases grandes aquí es de dos fracasos de dos**: la
Fase 5b tuvo que partirse por enmienda a mitad («la fase eran dos») y la Fase 6
sigue abierta — hubo que abrir una 6b para cerrar lo que ella no cerró.

Se abre igualmente, por decisión del director, y con **una regla estructural que
las dos anteriores no tenían** (§2).

## 1. Qué entra

| # | Subsistema | Capa | Módulo |
|---|---|---|---|
| 1 | **Compute pipelines** | L0/L1 | `engine.rhi` |
| 2 | **Picking** | L3 | `engine.picking` |
| 3 | **UI interactiva** | L3 | `engine.ui` |
| 4 | **Audio espacial** | L1/L2 | `engine.audio` |
| 5 | **Guardado/carga** | L2 | `engine.serial` |
| 6 | **Sombras** | L3 | `engine.render` |
| 7 | **PBR** | L3 | `engine.render` |
| 8 | **Post-proceso (tone mapping / HDR)** | L3 | `engine.render` |
| 9 | **Raymarcher del motor** | L3 | `engine.render` |

**Orden obligado por dependencias**: 1 antes que 6, 8 y 9. 9 depende de que
Gargantua se pueda promover sin tocar el juego. 3 depende de 2 (un widget es una
región que se puede señalar) y de `engine.text`, que ya existe.

**Audio no necesita enmienda constitucional**: la lista blanca §2 ya reserva
«backend de dispositivo de audio, se fijará en el ADR de audio con esta misma
disciplina». Ese ADR es parte de esta fase. **Ningún otro subsistema puede
ampliar la lista blanca**; si alguno lo necesita, se difiere.

## 2. La regla que hace sobrevivible una fase de nueve

**Cada subsistema tiene criterios de salida propios y se difiere SOLO.** Si el
subsistema 7 no cumple los suyos, se difiere el 7 y la fase cierra con ocho. No
se arrastra a la fase entera ni se relaja el criterio para que quepa.

Esto es exactamente lo que faltó en la 5b, donde el alcance se enmendó a mitad
porque no había forma declarada de soltar una parte.

**Corolario**: no hay criterios «de fase». Los diez de abajo son nueve más uno de
presupuesto, y el de presupuesto (§4) es el único que puede tumbar el conjunto.

## 3. Criterios de salida, uno por subsistema

Cada uno lleva **su sabotaje**: la corrupción que el instrumento tiene que cazar.
Regla de la Fase 7, vigente: *la que no separa por 2× en el estadístico que el
criterio usa no cuenta como cazada*.

### C1 — Compute pipelines

**Falla si** el resultado de un kernel de compute no coincide con una referencia
en numpy dentro de la tolerancia declarada del formato; **o** no se publica el
cociente compute/CPU sobre la misma carga; **o** el cociente es < 1 y aun así se
declara útil.

**Sabotaje**: un `workgroup_size` que deja una franja sin escribir. Tiene que
cazarlo la comparación contra numpy, no una inspección visual.

**Por qué así**: un compute que devuelve basura plausible es indistinguible de
uno correcto sin referencia externa. La referencia va en CPU y en otro lenguaje
de expresión (numpy), no en otro shader.

### C2 — Picking

**Falla si** sobre ≥500 clics en posiciones aleatorias, la entidad devuelta no es
la que ocupa ese píxel en el fotograma leído; **o** la tasa de desajuste es > 0;
**o** no se publica el coste ON/OFF del pase de identificadores.

**El referente es el fotograma leído, no el estado del ECS.** Comparar contra
«qué entidad debería estar ahí según la simulación» es la trampa de la Fase 8: el
picking puede estar leyendo un buffer desfasado un frame y coincidir igualmente.

**Sabotajes** (los tres, diciendo cuál caza cuál): (i) desplazamiento de un píxel
en la lectura; (ii) buffer de identificadores del frame anterior; (iii) el pase
se ejecuta y no escribe nada — `draws > 0` con el buffer entero a cero, que es la
lección literal del criterio B de la Fase 9.

### C3 — UI interactiva

**Falla si** un clic sobre un widget ejecuta un comando distinto del suyo, o
ninguno, en ≥200 interacciones sintéticas; **o** con dos widgets solapados no se
respeta el orden declarado; **o** el coste de la UI no se publica pareado.

**Sabotaje**: invertir el orden de resolución de solapes. Con widgets disjuntos
no se nota — por eso el banco **debe** incluir solapes, o el criterio no puede
fallar.

### C4 — Audio espacial

**Falla si** el azimut recuperado del búfer de salida se desvía del azimut real
de la entidad más de **(por medir)** grados; **o** no se publica el
*underrun/overrun* del dispositivo; **o** el hilo de audio bloquea el hilo de
simulación de forma medible.

**El referente es la señal, no la llamada.** «Se llamó a `play()`» lo satisface
un sistema mudo. Se decodifica el azimut de las muestras que salen, igual que la
Fase 9 decodifica el número del HUD en vez de creerse la cadena pintada.

**Sabotaje**: invertir el panorama (izquierda/derecha). Un instrumento que mide
magnitud y no signo no lo caza.

### C5 — Guardado/carga

**Falla si** el mundo cargado no es **bit-idéntico** al guardado por checksum;
**o** el ciclo guardar→cargar→guardar no converge en el primer paso; **o** el
formato no sobrevive a un cambio de orden de arquetipos.

**Sabotaje**: omitir un componente del volcado. El checksum tiene que cazarlo;
si el checksum se calcula **desde lo volcado** en vez de desde el mundo, no puede.
Ese es el error de la Fase 6b reproducido, y va escrito aquí para no repetirlo.

### C6 — Sombras

**Falla si** la sombra de un oclusor de geometría conocida se desvía del tamaño
predicho analíticamente más de **(por medir)** %; **o** no se publica el coste
del pase; **o** el *peter-panning* y el acné no se miden, solo se miran.

**Sabotaje**: sesgo de profundidad a cero (acné) y sesgo excesivo (sombra
despegada). Los dos, y con el número que los separa.

### C7 — PBR

**Falla si** el **test del horno blanco** no conserva energía dentro del
**(por medir)** %: una esfera de albedo 1 bajo iluminación uniforme de intensidad
1 tiene que devolver 1, para toda rugosidad. Es la única prueba de PBR que es
falsable sin comparar contra una captura de pantalla de otro motor.

**Sabotaje**: quitar el término de compensación de energía multi-scattering. A
rugosidad alta el horno se oscurece de forma medible; a rugosidad baja no. Por
eso el criterio **barre la rugosidad** y no mide un solo punto.

### C8 — Post-proceso (tone mapping / HDR)

**Falla si** la curva aplicada no coincide con la curva analítica declarada
dentro del **(por medir)** %; **o** hay doble gamma.

**Sabotaje**: aplicar el tone mapping dos veces. La Fase 8 ya pagó por una doble
gamma real —cielo a ~90/255— y el instrumento de entonces no la vio hasta que se
comparó contra el valor esperado del formato. Aquí se compara desde el principio.

### C9 — Raymarcher del motor

**Falla si** Gargantua no corre **sin modificar el juego** sobre la feature del
motor; **o** el radio de sombra medido se desvía del que la Fase 8 publicó
—**2,5968 r_s**, −0,048 % del teórico— más de la dispersión declarada allí.

Es el mejor ancla de regresión que tiene el proyecto: un número físico, medido,
con su instrumento ya escrito y ya auditado.

## 4. El criterio que sí puede tumbar la fase

### C10 — El presupuesto, con la GPU en juego

Hasta hoy **manda la CPU** por ~16× y seis fases presupuestaron solo CPU. Sombras,
PBR, post-proceso y raymarching son trabajo de GPU sobre una Iris Plus.

**Falla si** no se publica, para el slice con los nueve subsistemas activos, el
cociente **GPU/CPU sobre medianas** y el veredicto `manda`; **o** el frame
mediano cruza el presupuesto de la Constitución §4.1; **o** el veredicto cambia
de lado y no se dice.

**Este criterio no se difiere.** Si se cumple, la fase cierra con lo que haya
pasado sus criterios. Si no, la fase no cierra.

## 5. Reglas de medición, aprendidas y obligatorias

Tres cosas que costaron tres fases descubrir y que aquí son requisito, no
consejo:

1. **Número PAR de rondas** en todo pareado con inversión de orden. Con impar la
   inversión no compensa y queda sesgo posicional. Medido: el criterio C de la
   Fase 9 pasó de nulo 1,0659 a 0,9823 solo al ir de 9 a 10 rondas, y el criterio
   E de la Fase 8 publicaba 0,9682 de sesgo por lo mismo más un nulo que nunca se
   invertía.
2. **Nada de sondas de frontera.** Dos disparos en los extremos caen en
   transitorios distintos y no arbitran: en el criterio H fallaron 3 de 3 veces y
   **en sentidos opuestos** (1,1492 / 0,8725 / 0,8604) mientras el micro-reloj
   interleavado daba 0,9939 / 1,0719 / 0,9646. Toda puerta se mide **dentro** de
   la ventana.
3. **Mutación obligatoria.** Ningún test cuenta como cobertura hasta que se ha
   roto a propósito lo que dice controlar y se ha comprobado que falla. Siete
   tests de la Fase 9 pasaban con la magnitud puesta a −1; uno de ellos con
   `ANCHURA_TRAZO = −1,0`.

Y las que ya estaban: dispersión siempre publicada, estado térmico declarado,
CPU medida en `--headless`, valores crudos en el artefacto, y **un hallazgo sin
número ejecutado es una hipótesis**.

## 6. Lo que esta fase NO hace

Animación, partículas, networking, terrain, editor, visual scripting, jerarquía
de transformadas, culling y LOD. Ninguno lo pide el slice todavía.

**Tampoco amplía la lista blanca** más allá del hueco de audio que la
Constitución ya reserva.

## 7. Riesgos declarados antes de empezar

- **El tamaño.** Nueve subsistemas contra un historial de 2 fracasos de 2 en
  fases grandes. Mitigado por §2, no eliminado.
- **La GPU pasa a mandar.** Cuatro de los nueve son trabajo de GPU sobre una
  iGPU. Si el veredicto se invierte, seis fases de presupuesto CPU quedan
  descontextualizadas — no invalidadas, pero sí insuficientes.
- **El hilo de audio.** Es el primer subsistema del motor con un hilo de tiempo
  real que no controla el bucle de frame. La Constitución §3 prohíbe la
  free-threaded para comportamiento de GC; el ADR de audio tiene que decir cómo
  se cruza el GIL sin *underruns*.
- **Nueve sabotajes.** Cada criterio trae el suyo. Es el doble de instrumento que
  la Fase 9, que ya tuvo 54 hallazgos de revisión, casi todos en instrumentos.
