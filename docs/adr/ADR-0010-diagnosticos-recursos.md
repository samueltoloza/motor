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
   error. El hilo principal sólo integra los resultados en `poll`.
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

## Límites y alternativas

Compartir los trabajadores de carga con el registro puede agotarlos si
se acumulan errores. Una cola ilimitada retendría excepciones, trazas
y referencias a recursos. Se acepta perder diagnósticos bajo presión
y se expone su contador. Si el proceso termina con el escritor ocupado,
pueden quedar trazas sin completar. El contador tampoco constituye una
garantía de entrega al destino externo. La demora de una lectura real,
el GIL y el coste de un importador siguen pudiendo retrasar sus resultados.
