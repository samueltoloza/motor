# Fase 36 · Revisión adversarial

## Refutaciones ejecutadas

- Antes del ajuste, una cinta de intervalos 0, 0,25 y 0,01 s llegaba a
  la presentación con los tiempos reales del anfitrión. Cero de tres
  coincidencias con y sin GameClock. Se propaga el intervalo efectivo tras
  before_frame y se preserva el paso fijo. Las dos variantes entregaron
  los tres valores correctos. Sin reloj fijo también los recibió update.
- Con ambos ejes del mando simulado en 1 la zona muerta radial de 0,18
  produjo 1,0642936 y −1,0642936. El corte en 1 rechazaba la grabación.
  El margen hasta 1,1 conserva la dirección original y deja la normalización
  a la simulación. Se prueba la diagonal completa y la vuelta de foco.
- Repetí el caso de la balsa en el paso 444. Sustituir 1 por −2 en el
  soporte interno pasaba inadvertido. En el paso siguiente el panel midió
  0,020486859 m de diferencia. La prueba también mostró que cambiar el
  vector vertical de cámara, el rozamiento de 0,3 a 0,53 o la escala
  guardada de 1 a 0,25 dejaba intacto el testigo. Ahora se detectan
  las cuatro alteraciones en el mismo ciclo. Se añadieron además foco,
  orientación, normal, punto, distancia y parámetros de superficie.
- Se provocaron un estado incorrecto en el segundo ciclo y un cierre tras
  el primero. Ambos detuvieron la verificación y señalaron el ciclo.
  También se rechazaron cintas vacías, truncadas, alteradas, con datos
  sobrantes, de otro nivel y con intervalos inválidos. Se comprobó que
  el guardado exclusivo conserva una cinta ya existente.

## Fallo de integración en Linux

Al ejecutar las pruebas del editor, repetición y RHI en un proceso,
las 47 pruebas imprimían el punto final y el proceso salía con código 1.
Subir el límite de memoria de 1 a 2 GiB no lo resolvió. La captura de salida
nativa mostró un error BadRequest de X11, operación 138, suboperación 5.
Mantener Xvfb sin reiniciar resultó insuficiente. Al posponer la terminación
de GLFW hasta el cierre del proceso, las 47 pasaron. La integración final
conserva la conexión de pantalla en Linux y destruye cada ventana en su
momento. Se añadió la reapertura de dos ventanas y pasaron tres suites
consecutivas de 48 casos bajo 1 GiB.

En la [ejecución de F35](https://github.com/samueltoloza/motor/actions/runs/52096429974)
GitHub completó Ubuntu y Windows y canceló macOS 15 antes de asignarle
un ejecutor. La anotación registró falta de capacidad de ARM64. F36 usa
[macOS 26 Intel](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)
y da preferencia a wheels compatibles dentro del rango declarado.
