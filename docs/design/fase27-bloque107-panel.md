# Fase 27 · Panel previo del bloque 107

Tres jueces sobre `c89afcb`, seguidos de reproducciones independientes en
el servidor. CPython 3.14.5 con GIL, sin ventana, temperatura sin controlar.
Se aprueba el [diseño](fase27-bloque107-v1.md) con estos controles.

## Malla y trayectoria

El juez del valle encontró la oclusión en la cara z = −12 de la sala
derecha. En 24 giros, dar 54 pasos a la derecha después de avanzar entre
422 y 468 pasos reveló 16 cruces en las tres muestras interiores de
cuarto de paso y 20 al probar centésimas. Se intentó refutar el hallazgo
con el oráculo de fuerza bruta de S8 contra toda la malla. La repetición
de cinco maniobras desde el inicio, sin teletransporte, dio lo siguiente.
Los extremos de los cinco pares estaban despejados.

| Pasos hacia delante | Pasos a la derecha | Último paso | Centésimas bloqueadas | Total |
| ---: | ---: | ---: | ---: | ---: |
| 460 | 42 | 502 | 27–95 | 69 |
| 454 | 40 | 494 | 95–96 | 2 |
| 450 | 48 | 498 | 4–12 | 9 |
| 458 | 41 | 499 | 78–95 | 18 |
| 462 | 42 | 504 | 81–95 | 15 |

Se exigen el caso central del paso 502 y el breve del 494 en pruebas
permanentes. La medida utiliza el foco `target` y el ojo `eye` publicados
por la cámara, igual que S8.

## Geometría

El segundo juez desplazó los focos 0,08 m en horizontal frente a un
triángulo en z = 2. Con semianchos de 0,001, 0,002 y 0,004 m hubo 20,
41 y 81 impactos en 1.601 muestras. Al repetirlos en ambos sentidos de
cara se obtuvieron los mismos recuentos. Todos escaparon a las cinco
muestras de 0 a 1 en cuartos. El peso 0,375 sí los detectó.

Las esquinas pueden ser coplanares o diferir por el redondeo de la cámara.
El juez encontró 496 envolventes planas y 89 de rango tres. Comprobar
ejes de separación sin exigir volumen positivo. El filtrado inicial
no devolvió candidatos en los 585 pares del recorrido centrado, resultado
reproducido independientemente. El banco debe ejercer también obstáculos.

## Integración

Se confirmaron 292, 584 y 584 parejas aptas en 293, 585 y 1.404 ciclos
a 30, 60 y 144 Hz. A 144 Hz hubo 1.401 lecturas aptas. Resolver el par al
acabar el último paso ordinario evita 817 consultas repetidas. La llegada
anticipada, las caídas y la pérdida de tiempo se excluyen. En los pasos
50 a 75 el personaje dibujado y el físico distaron 0,006944–0,083333 m
a 144 Hz. El retraso visual se expresará también en tiempo de simulación.
La latencia física de pantalla y mando queda para la prueba del PC.
