# Fase 33 · PNG nativo y colisión por instancias

[Diseño](design/fase33-v1.md) · [Panel](design/fase33-panel.md) · [ADR-0017](adr/ADR-0017-png-instancias.md) · [Revisión](fase33-revision.md)

## PNG en disco

Base 458b4ba. Xeon Bronze 3106, CPython 3.14.5 con GIL, sin control térmico.
`python -m benchmarks.phase33_native --headless --perfil` genera residuos
Paeth RGBA deterministas de 2048², lee, decodifica, genera los mips y escribe
22.369.648 bytes. La comparación comprobó igualdad del archivo completo.
El cocinado no usa BC1, igual que la puerta histórica de recarga.

En cinco pares alternos contra Python, la primera implementación C escalar
dio 0,01251, 0,01338, 0,01510, 0,01197 y 0,01217. Medianas de 40.792 y
510 ms, p99 muestral 41.072 y 620 ms. El control C/C dio 0,845, 0,875,
1,906, 0,505 y 1,328. Suelo 2,313 y 2,358 ms, dispersión 1,178 en ambos.
La variabilidad importa. El antiguo dato de 6,7 s era una extrapolación con
otro filtro, sin comparación directa con este PNG aleatorio.

Tras especializar RGBA, en quince recargas completas se observaron 283,4,
523,4, 282,5, 253,6, 260,3, 337,2, 288,3, 280,0, 285,0, 278,7, 387,8,
294,6, 258,6, 269,2 y 254,2 ms. Mediana 282,5 ms, máximo 523,4 ms.
Se cumple menos de un segundo. La cadena entera todavía cuesta centenares
de ms. Para aislar el kernel final se usaron cinco rondas de tres pares con
256², residuos Paeth y comprobación exacta. Medianas y p99 de Python
640,07/673,42 ms y C 0,569/0,741 ms. Cocientes 0,00086, 0,00091,
0,00088, 0,00089 y 0,00086. Nulo 0,903, 1,061, 1,000, 1,060 y 0,946.
Suelo 2,556 y 2,506 ms, dispersión 1,083 y 1,067. No se extrapola el
cociente del kernel al tiempo de recarga.

## Colisión y evaluación de C

- Dos cuerpos y 64 instancias. Consulta individual 56,996/71,267 ms
  p50/p99 frente a 2,140/4,156 ms agrupada. B/A 0,03728, 0,03752,
  0,03713, 0,03685 y 0,03756. Control B/B 1,001, 1,000, 1,007, 0,977
  y 1,001. Dispersión de suelo 1,105 y 1,193. En la prueba de empate
  se conservaron los 256 contactos, con una llamada a la rejilla.
- Un cuerpo sobre plataforma. DynamicWorld 4,300/8,340 ms, ScalarDynamicWorld
  0,507/0,784 ms. B/A 0,114, 0,109, 0,105, 0,119 y 0,116. Control B/B
  0,974, 0,999, 0,995, 1,000 y 0,998. Dispersión 1,711 y 1,744.
  El camino escalar ya evita el despacho de vectores unitarios en el Valle.
  Se conserva sin crear un segundo solucionador C.
- SegmentSweep en un cruce de placa, 0,430/2,387 ms. El control del mismo
  camino tuvo cocientes entre 0,998 y 1,002, dispersión del suelo de hasta
  2,623. El Valle sigue una cámara y la ruta de F32 ya incluye el barrido.
  No se ha demostrado demanda de varias cámaras. No se toca el driver.

## Herramientas

Una esfera de 528 triángulos y un contorno de 64 puntos dan los siguientes
controles del mismo algoritmo. Son costes orientativos para evaluar C,
sin afirmar aceleración. Se midieron cinco rondas de dos pares.

| Operación | p50/p99 ms | Cocientes por ronda | Dispersión suelo |
|---|---|---|---|
| weld_vertices | 7,75/9,95 | 1,002 · 0,945 · 0,993 · 0,808 · 0,995 | 1,028 |
| ear_clip_2d | 29,63/32,55 | 0,992 · 0,897 · 1,006 · 1,002 · 0,996 | 1,054 |
| slice_plane | 94,66/108,45 | 0,991 · 0,938 · 1,018 · 1,034 · 0,998 | 1,093 |
| render_preview | 117,87/125,89 | 1,028 · 1,013 · 1,001 · 0,968 · 0,926 | 1,074 |

C sería útil si se exigieran vistas previas continuas, corte interactivo o
triangulación por frame. Se mantienen como operaciones de autoría puntuales.
No se cubrió una campaña de grandes mallas ni se comparó otro compilador.
El acierto del lote y el coste de la cámara no justifican trasladar
render_pass, draw_indexed ni la espera de envío a una extensión.

## Verificación local

CI con hardware, Ruff, formato y arranque ECS en verde. Pytest registró
`2795 passed, 1 skipped, 3 xfailed in 1337.75s`. La comprobación informativa sin GIL no arrancó
por la ausencia del intérprete configurado en el servidor.
