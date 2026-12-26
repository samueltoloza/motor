# ADR-0010 · Aislar los diagnósticos de las cargas de recursos

Decisión local del bloque 104 de la fase 26, 25 de diciembre de 2026.
Complementa el [diseño de recursos](../design/assets-v1.md) y conserva
la propiedad del servidor y de los manejadores de recursos.

## Problema

El bucle de E/S registraba la excepción de un archivo dañado después
de encolar su fallo. Un manejador de registro del anfitrión retenido
puede impedir al bucle publicar otra malla ya leída. El mismo bloqueo
puede afectar al hilo principal si intenta escribir avisos de arranque o
cierre. Las [pruebas de revisión](../fase26-revision.md) reproducen ambos
casos mediante señales.

## Decisión

1. El trabajador que ejecuta la carga convierte su error en texto. Si la
   conversión lanza otra excepción, conserva el tipo del error original
   y declara que el mensaje no está disponible. Se conserva la excepción
   con su traza para el diagnóstico.
2. El bucle de E/S publica el resultado antes de pedir el registro del
   error. El hilo principal integra los resultados en `poll` y al cerrar.
   Las cargas mantienen sus estados y su cola con prioridades.
3. El primer error activa un único escritor de diagnósticos por instancia.
   La cola admite como máximo 32 entradas pendientes y respeta los límites
   de carga menores, con mínimo de una. Además puede haber una entrada en
   escritura. Si la cola está llena o cerrada o falla el manejador, se
   cuenta la pérdida en `AssetServer.stats().diagnostics_dropped`.
   El resultado y el error del recurso siguen disponibles.
4. Se retiran los avisos informativos síncronos de arranque y parada.
   El hilo de E/S mantiene su cierre explícito y sigue siendo no daemon.
   Se cierra la cola de diagnósticos y se espera al escritor con el tiempo
   restante de `stop`. Únicamente el escritor auxiliar es daemon. Un
   manejador externo que no regrese puede conservarlo vivo tras ese plazo.
   Al reiniciar no se abre otro escritor mientras el anterior siga activo.

## Enmienda del bloque 105

El cierre puede adelantarse al primer ciclo de una tarea o al aviso
de un lote. El bucle registra las cargas por número de secuencia y
publica una cancelación para cada petición que quedó sin resolver.
El propietario integra las respuestas al parar sin programar nuevas
recargas. Si se canceló una recarga vigilada, se invalida el hash
aceptado para volver a examinar el fichero al reiniciar.

La [revisión](../fase26-revision.md) mostró que un manejador compartido
puede bloquear también el hilo principal. Se retiran los avisos síncronos
de poda, recarga, rechazo y plazo agotado. Se consultan las recargas y
rechazos en `AssetStats`. El nuevo contador `stop_timeouts` registra
esperas agotadas del hilo de E/S. Se permite volver a esperar con
`stop`. Si no se puede iniciar el escritor, se cuenta el diagnóstico
perdido y se conserva el resultado de carga.

## Límites y alternativas

Compartir los trabajadores de carga con el registro puede agotarlos si
se acumulan errores. Una cola ilimitada retendría excepciones, trazas
y referencias a recursos. Se acepta perder diagnósticos bajo presión
y se expone su contador. Si el proceso termina con el escritor ocupado,
pueden quedar trazas sin completar. El contador tampoco constituye una
garantía de entrega al destino externo. La demora de una lectura real,
el GIL y el coste de un importador siguen pudiendo retrasar sus resultados.
El plazo de espera está sujeto al planificador del sistema. Cancelar una
tarea que espera a un trabajador no interrumpe una operación de fichero
ya iniciada por ese trabajador.
