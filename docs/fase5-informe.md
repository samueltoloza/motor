# Informe de Fase 5a — Assets, cocinado y hot reload

**Fecha:** 2026-07-26 · **Estado:** cerrada (revisión adversarial incluida)

Máquina de referencia: la de siempre (i7-1065G7, Windows 10, CPython 3.14.6).

## 1. La fase que cobra la promesa del nicho

La Constitución §1 declara que este motor compite siendo «el de iteración más rápida del mundo». Hasta ahora era una promesa. Aquí se cobra: **editar un `.glb` o un `.py` de gameplay y ver el efecto en el juego corriendo, sin reiniciar.**

Entregado: identidad de assets con UUID y `.meta`, base de datos con invalidación por hash de contenido, grafo de dependencias con inverso, **pipeline de cocinado**, importador de glTF binario en Python puro, IOThread con asyncio, handles con máquina de estados completa, y **recarga en caliente de assets y de código con transacción, rollback y cuarentena**.

## 2. El hallazgo que refundó la arquitectura

El panel de diseño midió algo que no estaba en mi radar y que cambia el planteamiento entero:

> **En CPython, «cargar en un hilo de fondo» no funciona para formatos que exigen decodificación.** `json.loads` del chunk JSON de una escena glTF realista (2,4 MiB) retiene el GIL **68–71 ms de golpe**; `zlib.decompress` de un PNG 2048² cuesta 64 ms antes de desfiltrar nada. El hilo principal se congela y **ningún `poll(budget_ms)` puede mitigarlo**, porque el daño ocurre *dentro* del hilo de IO, antes de que exista un resultado que integrar.

Consecuencia: **el cocinado en tiempo de importación deja de ser un no-objetivo y pasa a ser el eje del diseño.** Es lo que hacen Unreal y Unity con sus *cooked assets*, y ahora sabemos que aquí no es una optimización sino un requisito de la plataforma.

Medido en esta fase, con un `.glb` de 13,7 MiB y 240.000 triángulos:

| Operación | Coste | Cuándo |
|---|---|---|
| Cocinar (parsear glTF + compactar) | 27,5 ms | Una vez, al importar |
| Escribir el `.mmesh` | 21,7 ms | Una vez |
| **Cargar el cocinado (memmap)** | **0,73 ms** | Cada arranque |

**37,7× de ventaja**, y sin decodificar un solo byte en runtime.

## 3. Criterios de salida

| Criterio | Resultado |
|---|---|
| Recarga de asset: p50 ≤ 1 s | ✅ **p50 259 ms, máximo 265 ms** (13,7 MiB, incluye re-cocinado completo y antirrebote de dos sondeos) |
| Recarga de código con estado intacto | ✅ verificado entidad a entidad, incluido el caso adverso del panel |
| `poll()` dentro del presupuesto | ⚠️ p50 **0,053 ms**, máximo 2,02 ms; **15 de 200 sondeos** superan los 0,5 ms — deuda declarada abajo |

**El caso que el panel reprodujo y que era un falso positivo del nicho:** cambiar a la vez el *cuerpo* de un sistema y una *constante* del módulo. El mecanismo del borrador daba «cuerpo viejo con constante nueva» — ni la versión antigua ni la nueva, en silencio. Con la re-resolución por nombre implementada, el resultado medido es **delta 20.0 (v2 puro)**, no el 10.0 de la mezcla. Es test de regresión.

## 4. Recorte de alcance, con los números delante

Las **texturas se difieren a la Fase 5b**. El panel midió que un PNG 2048² con filtro Paeth cuesta **1.733 ms** en Python puro; la mejor vectorización que encontró (por antidiagonales, correcta bit a bit) tiene un suelo de 391 ms, y solo `zlib.decompress` ya rompe cualquier presupuesto con 64 ms. Además exigirían soporte de muestreo en el renderer, que no existe. Los números quedan heredados en [el diseño §8](design/assets-v1.md) para que 5b no los redescubra.

Conclusión que el panel dejó por escrito y suscribo: **PNG jamás será un formato de runtime.** Si alguien propusiera decodificarlo en el frame, la dependencia necesaria sería un códec nativo que **no encaja en ninguno de los tres niveles** de Constitución §2 y exigiría enmienda constitucional.

## 5. Revisión adversarial

Cuatro lentes, cada hallazgo verificado por un refutador que ejecutó código. **15 verificados: 14 confirmados, 1 refutado.** Todos corregidos, con regresión:

| Hallazgo | Corrección |
|---|---|
| **[crítica]** `poll()` drenaba **todos** los resultados y luego cortaba por presupuesto: los no procesados **se perdían** y sus handles quedaban en LOADING para siempre | se consume de uno en uno; lo que no cabe se queda en la cola |
| **[crítica]** `reload_gameplay` ignoraba la propiedad `reloadable`: un método ligado se habría re-resuelto al objeto equivocado en silencio | la recarga se rechaza antes de tocar nada, nombrando los sistemas culpables |
| **[crítica]** **El vigilante hasheaba el fichero entero en el hilo del frame** — hasta 101 ms de peor sondeo con un asset de 32 MiB. Yo mismo escribí la regla «vigilante en el IOThread» y la violé | el hash se hace en el IOThread; el frame solo hace `stat()`. Peor sondeo: **101 ms → 2,02 ms** |
| **[alta]** Dos `.meta` con el mismo UUID se interpretaban como «se movió»: el segundo asset se aliasaba sobre el primero y devolvía la malla equivocada | se distingue movido de duplicado comprobando si el original sigue existiendo |
| **[alta]** No existía la **cuarentena** que el diseño declara normativa: el schedule anterior se destruía antes de que nadie ejecutase un frame con el nuevo | el anterior sobrevive 2 frames; si el nuevo revienta, se vuelve atrás |
| **[alta]** El rollback solo cubría `module.__dict__`: un componente registrado durante una recarga fallida quedaba en el registro **global** para siempre | `snapshot_registry`/`restore_registry` en el ECS |
| **[mayor]** El contador del re-hash forzado iba **dentro** del bucle por asset: la red de seguridad solo alcanzaba siempre al mismo | contador por sondeo, con desfase por asset |
| **[mayor]** El parser de glTF ignoraba `bufferView['buffer']`: un `.glb` multi-buffer daba **geometría equivocada sin error** | se rechaza con mensaje accionable |
| **[mayor]** Los índices no se validaban: enteros con signo envolvían a uint32 y los fuera de rango llegaban a la GPU | validación de `componentType` y de rango |
| **[mayor]** `importlib.reload` en orden de llegada reintroducía la mezcla de versiones | orden topológico derivado de las referencias entre los módulos del conjunto |
| **[mayor]** **El `Engine` no integraba el sistema de assets en absoluto** | `AssetServer` creado en `start()`, `poll()` como fase cronometrada del frame, parado en `close()` antes que features y GPU |
| **[mayor]** `FramePhaseStats` no tenía línea de assets y `poll_ms` colisionaba con el bombeo de eventos | `events_ms` y `assets_ms` separados, ambos en el total |
| **[media]** `_started` nunca se limpiaba: un segundo `start()` dejaba el hilo huérfano y **el proceso no podía terminar** (reproducido 5/5) | se limpia el evento y se comprueba el arranque |

Dos bugs los encontró mi propio smoke antes que el panel: el `memmap` mantiene el fichero cocinado abierto en Windows y re-cocinar fallaba con acceso denegado (resuelto versionando el nombre por hash, lo que da caché por contenido gratis), y el atajo del vigilante se actualizaba antes de completar el antirrebote, así que la recarga nunca se disparaba.

## 6. Deuda declarada

- **15 de 200 `poll()` superan los 0,5 ms** (máximo 2,02 ms). Es 50× mejor que antes de mover el vigilante, pero sigue fuera de presupuesto en el 7,5 % de los sondeos; hay que localizar si es la publicación de recargas o el `stat()` por asset.
- **El build free-threaded del CI corre 3.14.3**, versión que Constitución §3 prohíbe. No existe todavía un 3.14.5t disponible; el smoke declara ahora explícitamente que solo valida compatibilidad de ecosistema, no comportamiento de GC.
- Demo con `.glb` real cargado y renderizado: el pipeline está entregado y probado, pero la feature de render aún no consume handles de asset (consume una malla generada). Es lo primero de 5b.
- Streaming de escenas grandes y empaquetado: fuera de 5a por diseño.
