# Diseño: Assets, IO y hot reload (Fase 5a)

**Estado:** Aprobado con correcciones del panel y **recorte de alcance** (v1.1) · **Fecha:** 2026-07-26

> **v1.1 — el borrador fue rechazado por los 4 jueces, todos con mediciones o reproductores ejecutados.** El hallazgo que refunda el diseño: **en CPython, «cargar en un hilo de fondo» no funciona para formatos que exigen decodificación**, porque las funciones C que decodifican retienen el GIL de forma atómica. Medido: `json.loads` del chunk JSON de una escena glTF realista (2,4 MiB) retiene el hilo principal **68–71 ms de golpe**; `zlib.decompress` de un PNG 2048² cuesta 64 ms antes de desfiltrar nada. Ningún `poll(budget_ms)` puede mitigarlo: el daño ocurre *dentro* del IOThread, antes de que exista un resultado que integrar. Consecuencia: **el cocinado en tiempo de importación deja de ser un no-objetivo y pasa a ser el eje del diseño.**
>
> Además: la fase se **parte en 5a y 5b** (el juez de integración lo pidió y tiene razón); las texturas salen de 5a con sus números ya medidos; y se corrigen la máquina de estados de los handles, el cruce de hilos, la propiedad del handle, el arranque/apagado del IOThread y —lo más grave— el mecanismo de recarga de código, que **no existía** y habría producido recargas a medias en silencio.

---

## 0. Alcance: qué entra en 5a y qué se difiere

**Fase 5a (esta):** identidad y base de datos de assets, grafo de dependencias, **pipeline de cocinado**, carga en runtime sin decodificación, IOThread correcto, handles correctos, y **hot reload de assets y de código con transacción y rollback**.

**Diferido a 5b:** texturas (PNG → `.mtex`), streaming de escenas grandes, empaquetado para distribución, materiales.

**Por qué este corte.** 5a entrega la promesa del nicho —cargar un modelo real y **iterar sobre él en caliente**— y es valiosa por sí sola. Las texturas exigen además soporte de muestreo en el renderer, que hoy no existe (la feature instanciada no samplea nada): meterlas aquí sería arrastrar trabajo de render a una fase de assets. Los números del PNG ya están medidos y quedan registrados abajo para que 5b no tenga que redescubrirlos.

*Esto enmienda el roadmap, que preveía «primer importador de texturas con streaming básico» en esta fase.*

---

## 1. El eje: cocinar en importación, cargar sin decodificar

```
   FUENTE (lo que el humano edita)        COCINADO (lo que el runtime lee)
   ────────────────────────────────       ────────────────────────────────
   caza.glb  ──── importador ────▶        caza.mmesh   (crudo, memmapeable)
   (JSON + binario)   ▲                   caza.glb.meta (UUID + opciones)
                      │
              lento y sin presupuesto:
              es una herramienta, no el frame
```

| | Importación (dev / offline) | Runtime |
|---|---|---|
| Cuándo | Al detectar cambio, o a mano | Al cargar la escena |
| Coste | Sin presupuesto (herramienta) | **Debe caber en el frame** |
| Qué hace | Parsear JSON, reordenar, hacer contiguo | `mmap` + vistas numpy |
| GIL | Lo retiene, y da igual | No decodifica nada: no lo retiene |

**El formato cocinado `.mmesh`** es deliberadamente tonto: cabecera de tamaño fijo (`struct.Struct` precompilado) + arrays crudos ya en el layout exacto que la RHI espera (vértices `(v,6)` float32 C-contiguos, índices uint32). Cargarlo es `np.memmap` y rebanar. Medido por el panel: 16,6 ms con `fromfile` y **1,6 ms con memmap** para 16 MB.

**Nada de comprimir el cocinado.** Medido: zstd nivel 1 tarda 68,6 ms y zlib 132 ms para ahorrar ~20 % de disco; el crudo gana con 16,6 ms. El disco es barato; el GIL no.

Este es el mismo patrón que usan Unreal y Unity (assets *cooked*), y ahora sabemos **por qué** es obligatorio aquí y no una optimización: es la única forma de que cargar no congele el frame en CPython.

---

## 2. Identidad y base de datos

| Nombre | Qué es | Para qué |
|---|---|---|
| `AssetId` | UUID de 128 bits, generado al importar por primera vez | Referencia **estable**: sobrevive renombrados y movimientos |
| Ruta relativa | `assets/naves/caza.glb` | Identidad **de autoría**: lo que el humano edita |

El vínculo vive en un `.meta` junto al asset (JSON legible). `AssetDatabase` (L2) mantiene `AssetId → (ruta, tipo, hash del contenido, dependencias, ruta del cocinado)`, persistida en `.motor/assets.json`.

**Invalidación por contenido, no por mtime.** El panel midió que **159 de 200 escrituras consecutivas comparten `st_mtime_ns`** en este sistema de ficheros: el mtime **pierde cambios**. La base de datos guarda un hash del contenido (`blake2b` de stdlib) y el cocinado se rehace cuando el hash difiere. El mtime solo sirve como *pista barata* para decidir a quién hashear.

**Ciclos** en el grafo de dependencias: error explícito al registrar, nunca tolerados. Se mantienen el grafo directo y el **inverso** (el inverso es el que permite invalidar en cascada).

**Escrituras concurrentes** a `.motor/assets.json`: escritura atómica (temporal + `os.replace`), y la base es reconstruible barriendo los `.meta` si se corrompe.

---

## 3. Handles

```python
handle = assets.load("naves/caza.glb")   # devuelve YA, jamás bloquea
handle.state   # NOT_LOADED | LOADING | READY | FAILED | CANCELLED | REJECTED
handle.get()   # (data, version) juntos, o None
```

**Correcciones del panel, todas normativas:**

- **`CANCELLED` y `REJECTED` existen.** Sin `CANCELLED`, una carga abortada dejaba el handle en `LOADING` **para siempre**. Toda transición fuera de `LOADING` ocurre en un `finally:` de la corrutina, único sitio que `CancelledError` ejecuta.
- **`load()` nunca bloquea** (invariante del hot path). Con la cola llena devuelve `REJECTED` y un contador en las stats; el llamante reintenta. La contradicción «no bloquea» vs «cola acotada» queda resuelta a favor de no bloquear.
- **`data` y `version` se publican JUNTOS**, en una sola lectura atómica. Si se publicaran por separado, un consumidor podía leer la versión nueva con el dato viejo, registrar que ya subió esa versión, y quedarse con la malla vieja **para siempre**.
- **El IOThread JAMÁS muta un handle.** Construye un `AssetData` nuevo y lo encola; solo `assets.poll()`, en el hilo principal, publica. Esto resuelve la contradicción entre §5 y §6.1 del borrador.

---

## 4. IOThread — el cruce de hilos, especificado

El borrador decía «cola con prioridades» y no decía cómo se despierta el loop. El panel midió las dos implementaciones que un lector escribiría: llamar a `asyncio.Queue.put_nowait()` desde el hilo principal **funciona pero con 580 ms de latencia mediana**.

**Normativo:**
- Peticiones: `queue.Queue` de stdlib (0,94 µs por `put`, 17× más barato) + **un solo** `loop.call_soon_threadsafe` por frame para avisar. Nunca métodos de `asyncio.Queue` desde otro hilo.
- Resultados: `queue.Queue` drenada por `assets.poll()` en el hilo principal.
- **Todo el trabajo pesado ocurre en el IOThread**, incluido `ascontiguousarray` y cualquier reempaquetado que exija el layout de la RHI. Lo que cruza la frontera está **listo para subir**. Así la integración es O(1) — medida en 0,267 µs por swap.
- **`TaskGroup` no envuelve cargas hermanas independientes.** Su semántica es «un hijo que lanza cancela a todos sus hermanos», y el panel reprodujo que **un solo `.glb` corrupto dejaba 5 de 5 handles colgados**, incluidas las 4 cargas sanas. Cada carga captura sus propias excepciones; el `TaskGroup` agrupa solo lo que debe cancelarse junto (las cargas de un mismo nivel).
- **Propiedad del IOThread: el `Engine`.** No daemon. Creado en `start()` antes de la escena; parado en `close()` **antes** de `features.close()` y `gfx.close()`, porque una feature puede tener handles vivos.

**Refutado por el panel (queda cerrado):** la hipótesis de que asyncio genera basura cíclica mientras el GC está desactivado. 1000 tareas —incluidas 200 con excepción y 200 canceladas— liberaron **0 objetos cíclicos**. Y medir el presupuesto en `poll()` es gratis: `perf_counter` cuesta 114,6 ns.

---

## 5. Hot reload de assets

Vigilante en el IOThread, **por hash con pista de mtime** (§2). Al detectar cambio: re-cocina en el IOThread → encola el resultado → `poll()` publica en el hilo principal. **La recarga no es un camino distinto: es una carga más.**

Detalle que el panel midió y que hay que respetar: **6 de 7 lecturas de un fichero de 8 MB durante su escritura fueron incompletas.** Guardar desde un exportador es el caso *común*, no el borde. Antirrebote: el fichero debe tener el mismo hash en dos sondeos consecutivos antes de re-cocinar.

Solo en `RunMode.DEV`.

---

## 6. Hot reload de código — reescrito de cero

El borrador decía «`@system` vuelve a registrarse con su nueva función». **Ese mecanismo no existe.** El decorador solo cuelga un atributo; el `Schedule` retiene la función **vieja**. Y lo peor que midió el panel: `fn.__globals__` **es** `module.__dict__`, así que tras recargar corre el **cuerpo viejo con las constantes nuevas** — una recarga a medias, en silencio. Reproducido: cambiando cuerpo y constante a la vez, el resultado medido fue «v1 con constante v2»: ni una cosa ni la otra.

**Mecanismo correcto (normativo):**

```
1. Comprobar punto seguro: world._iter_depth == 0 y ningún sistema en curso; si no, rechazar.
2. snapshot = {mod: dict(mod.__dict__) for mod in modulos}     ← para el rollback
3. importlib.reload(mod) en orden topológico de imports
4. Re-resolver cada sistema por (módulo, qualname) desde sys.modules  ← la pieza que faltaba
5. Construir un Schedule NUEVO y hacer build()                  ← si falla, nada se ha tocado aún
6. Swap del Schedule: lo ÚLTIMO, y solo si build() devolvió stats
7. Cuarentena: N frames dentro de try; si lanza → restaurar snapshot y volver al Schedule viejo
```

**Todo ocurre en el hilo principal**, en el punto seguro de fin de frame. El IOThread solo entrega el aviso «este `.py` cambió».

**Límites declarados y verificables:**
- Solo funciones de nivel de módulo son recargables. Métodos ligados y closures **no** (medido: tras recargar, la instancia sigue ligada a la clase vieja). El `Schedule` avisa **al registrar**, no al recargar.
- Cambio de *schema* de un componente: el ECS lo rechaza, y el rollback deja el módulo exactamente como estaba, con un mensaje accionable («reinicia para aplicarlo»).
- **Renombrar o borrar un componente pierde datos en silencio** (medido: las entidades quedan en el arquetipo viejo, huérfanas). Diagnóstico en dev: tras recargar, reportar componentes con tablas pobladas que ya nadie define.
- `reload_gameplay` recibe **una secuencia de módulos**, no uno: `importlib.reload` no es transitivo.

**Presupuesto:** la recarga es la **única operación autorizada a exceder el presupuesto de frame**, y se declara como tal. Medido por el panel con 12 módulos y 36 sistemas: p50 17 ms, máximo 252 ms. Es una herramienta de desarrollo, no un camino de producción.

---

## 7. Criterios de salida — falsables

El panel demostró que los tres criterios del borrador no eran medibles. Reescritos:

1. **Recarga de asset.** Con la demo corriendo, sobrescribir el `.glb` cocinado y medir desde el instante del `os.replace` hasta que el frame renderizado usa la malla nueva. **p50 ≤ 1 s, con la cadencia del vigilante declarada** (el sondeo a 4 Hz más el antirrebote ya gastan ~500 ms del presupuesto: el número es honesto solo si se dice).
2. **Recarga de código.** Editar un sistema → el comportamiento cambia y **el estado del mundo es idéntico** entidad a entidad (comparación explícita, no «parece que sigue ahí»). Incluye el test del caso que el panel reprodujo: cambiar cuerpo **y** constante a la vez debe dar el resultado v2 puro.
3. **Carga sin bloquear.** Medición **pareada** (Constitución §4.2): la misma escena headless con y sin carga en curso, alternando muestra a muestra, con dispersión publicada. Criterio: **el p50 no sube más de 0,5 ms y ningún frame supera el doble del presupuesto.** Se abandona el «ningún frame supera X» absoluto: es el estadístico que las Fases 3 y 4 demostraron dominado por el ruido de plataforma.

---

## 8. Números heredados para la Fase 5b (texturas)

Medidos por el panel; que 5b no los redescubra:

| Operación | Coste |
|---|---|
| PNG 2048² RGBA con filtro Paeth, plan «Python puro» completo | **1.733 ms** |
| — solo `zlib.decompress` de los 16,8 MB | 64 ms |
| — desfiltrado Paeth, mejor vectorización hallada (antidiagonal sesgada) | 1.050 ms (suelo de 391 ms) |
| Filtro Up mal vectorizado (`cumsum` uint8) vs bien (bucle de filas con `out=`) | 495 ms vs **26,8 ms** |
| Cargar el mismo tamaño ya crudo | 16,6 ms (`fromfile`) / **1,6 ms** (memmap) |

**Conclusión heredada:** PNG jamás será un formato de runtime. El importador en Python puro es correcto y sirve para cocinar; el runtime solo abre crudo. Si alguien propusiera decodificar PNG en runtime, la dependencia necesaria sería un códec nativo que **no encaja en ninguno de los tres niveles** de Constitución §2 y exigiría enmienda constitucional. La recomendación del panel —que suscribo— es no hacerlo.
