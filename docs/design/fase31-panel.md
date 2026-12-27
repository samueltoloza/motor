# Fase 31 · Panel previo y refutación

Tres revisores ejecutaron casos locales sobre la [propuesta](fase31-v1.md)
y la base `842775a`. Se repitieron los casos de decisión antes de
implementar. Los recuentos proceden de ejecuciones sin ventana. Esta
etapa no mide rendimiento.

## Tiempo y control

En un segundo a 30, 60, 120 y 144 Hz el motor ejecutó 30, 60, 120 y
144 sistemas de simulación y otras tantas presentaciones. El reloj
separado dio 60 pasos en los cuatro casos. Al llamar 60 veces al plan
completo con intervalo cero cambió la huella del mundo. Filtrar a
presentación de solo lectura la mantuvo idéntica.

Al planificar cuatro pasos con `advance`, leer el índice dentro del bucle
dio 4, 4, 4, 4. Una excepción en el segundo paso de ocho dejaba el
contador adelantado. Separar planificación y confirmación. Mantener
`advance` para consumidores externos. El reloj admitía índices −1,
3,5 y True como −1, 3 y 1. Un segundo de bloqueo medido se limitaba a
0,25 s. En el modo integrado usar el intervalo real y la cota del reloj
de simulación para publicar los 52 pasos perdidos. Mantener el límite
anterior en el modo tradicional.

## Etapas

Se retuvieron los objetos entregados al ejecutor en 60 parejas de
simulación y presentación. Se observaron 120 listas distintas. Preparar
las dos selecciones al construir el plan y conservar las barreras y el
orden originales. Una selección mediante generador de ambas fases solo
ejecutó P frente a PS con la tupla correspondiente. Un sistema con una
cadena en lugar del enumerado se ejecutó una vez en el plan general y
desapareció en las dos selecciones. Rechazar fases desconocidas.

En una etapa de dos sistemas independientes, uno marcado para hilo
principal, el secuencial respetó el hilo en 8 de 8 llamadas y el
ejecutor paralelo en 0 de 8. Cumplir el aislamiento ya exigido en
[el diseño del frame](frame-v1.md). Medir contra el mismo trabajo y
comprobar el estado resultante fuera del cronómetro.

## Continuidad

Al guardar después de 120 medios intervalos se registró 120 en lugar
de 60. Cargar sobre una sesión con índice 5 lo sustituyó por 120.
Restaurar el índice 40 con media fracción antigua y avanzar otra mitad
dio 41. Un índice negativo en un W03 se rechazó una vez instalado el
mundo. Validarlo durante la lectura y antes de instalar entidades.

Un fallo en cuarentena produjo dos muestras pero solo una simulación
válida, con índice 2. El revisor probó dos recargas reales y se repitió
la secuencia con planes de prueba. Descontar la cuarentena en cada
pasada perdió la alternativa en 2 de 2 casos, tanto al presentar dos
veces en pausa como al simular dos veces antes de presentar. Contar
iteraciones completas que hayan probado la simulación y la presentación.
No repetir automáticamente una escritura fallida ni prometer rollback
de los datos del mundo.
