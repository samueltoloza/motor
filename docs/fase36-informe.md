# Fase 36 · Repetición de partidas del Valle

[Diseño](design/fase36-v1.md) · [Panel](design/fase36-panel.md) · [ADR-0020](adr/ADR-0020-repeticion.md) · [Revisión](fase36-revision.md)

## Decisión por juego

| Juego | Necesidad observada | Decisión |
|---|---|---|
| Valle del Arco | Dos recorridos de diez ciclos con los mismos 29 campos de informe terminaron separados 0,5734 m. Una marca permite repetir un índice físico dentro de una sesión. | Implementar captura y repetición verificable de órdenes por ciclo de pared. |
| Colonia | Los recolectores eligen recursos libres y viajan directamente al recurso y al almacén en un campo abierto. | No se identificó una barrera que obligue a rodear obstáculos con A* o NavMesh. |
| Gargantua | El modo cine ya acumula muestras con cámara quieta y mide la calidad del disco y el anillo. | No hay un criterio adicional que justifique otro pase de postproceso. |
| Plantilla | Demuestra sistemas y el ciclo del motor. | Mantener una demostración mínima. |

Ninguna mecánica revisada exige articulaciones de cuerpos rígidos, audio
comprimido en flujo, reverberación por geometría o un lenguaje de mods.
No hay requisitos definidos para nuevas traducciones, opciones de
accesibilidad ni recopilación de analítica de partidas. Se conservan los
controles existentes. Abrir esas líneas requerirá una necesidad concreta
y su propio ADR, banco pareado y pruebas.

## Uso

Con el entorno del proyecto activado o con el wheel instalado, usar
rutas nuevas para guardar cada prueba. PowerShell desde la raíz del motor.

```powershell
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --grabar ruta.rpl
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --reproducir ruta.rpl
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --mando --interpolar --grabar manual.rpl
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --reproducir manual.rpl
```

En manual, jugar y salir con Escape después de al menos un ciclo. Se puede
omitir `--mando` y usar teclado. La reproducción se ejecuta sin ventana
ni acceso al dispositivo. Una partida incompleta también es verificable.
Un error de archivo o de estado termina con código distinto de cero.
La [prueba física de F32](fase32-pc.md) ya incluye la captura manual y
la repetición. La cinta permanece local e ignorada por Git. Para contrastar
en otra máquina hay que usar la misma versión y nivel y copiar la cinta.

## Resultados observados

- Con la biblioteca nativa cargada en Windows se grabaron 585 ciclos,
  7/7 hitos, 44,922 m recorridos, 1,035 m de transporte y 100 de vida.
  La cinta de 17.584 bytes se verificó también con el wheel portable
  en Windows y en Linux. Cada registro ocupa 30 bytes.
- Ensayo con ventana real de servidor y entrada de mando simulada,
  escalado al 75 %, interpolación, cadencia e informe. Siete ciclos, cinco
  dibujos, dos ciclos en segundo plano, tres pasos y una reanudación
  con Start. Se verificaron los siete ciclos sin ventana. No acredita la
  prueba física del usuario.
- La secuencia manual de 17 ciclos cubre entrada analógica, salto entre
  pasos, pérdida y vuelta de foco, reanudación, descarte de cinco pasos,
  cámara lenta, marca, paso único, retorno y reinicio. Otra de 449 ciclos
  repite el paso 445 dos veces sobre la balsa. Coinciden las fotos finales.
- Tras la revisión pasaron 196 pruebas dirigidas en Windows y 48 en
  cada una de tres ejecuciones en Linux con Xvfb y Mesa. Se verificaron
  el paquete, el editor, la red, la repetición y el renderizado.

## Coste de CPU

`python -m benchmarks.phase36_replay --headless --perfil`. Xeon Bronze 3106,
Windows Server y CPython 3.14.5 con GIL. Estado térmico no controlado.
Cinco rondas de cuatro pares alternados. Cada brazo crea la sesión y ejecuta
los 585 pasos completos. A sin captura y B con captura en memoria. La
escritura del archivo queda fuera del intervalo.

| Caso | p50 A/B ms | p99 A/B ms | B/A por ronda | Dispersión suelo |
|---|---|---|---|---|
| Ruta | 310,686 / 357,585 | 354,293 / 403,664 | 1,123 · 1,144 · 1,196 · 1,103 · 1,150 | 1,122 |
| Control B/B | 358,417 / 359,855 | 432,221 / 491,355 | 0,958 · 1,016 · 0,986 · 1,018 · 1,052 | 1,662 |

La mediana de las diferencias pareadas fue 43,112 ms por ruta y 2,465 ms
en el control. La primera equivale a unos 74 µs por ciclo o 0,44 % de
16,67 ms a 60 Hz. Es una media por ciclo de la diferencia de cada ruta.
Con veinte muestras por brazo, p99 es prácticamente el máximo. El perfil
de cuatro rutas atribuyó 0,314 s acumulados a 2.340 llamadas a snapshot
en 2,460 s instrumentados. El generador de cuantización consumió 0,119 s
propios. Se evaluó una rutina C o Rust de empaquetado. La captura es
optativa, el coste por ciclo es reducido y el resto de la simulación
domina el perfil. Se conserva la implementación portable.

## Verificación local

CI con hardware, Ruff, formato y arranque ECS en verde. Pytest registró
`2828 passed, 1 skipped, 3 xfailed in 1441.31s`. La comprobación informativa sin GIL no arrancó
por la ausencia del intérprete configurado en el servidor. El wheel final instalado en limpio verificó las grabaciones de 585 y 7 ciclos y exportó una escena de dos objetos.
