# Fase 26 · Bloque 104 · Estabilidad y rendimiento

Propuesta al panel sobre `373d769`. Investigar los dos fallos intermitentes
de la [integración anterior](../fase26-revision.md). Una ejecución aislada
en verde no demuestra la causa de un incidente pasado. Conservar los
umbrales, el tamaño de la escena, los fallos visibles y la independencia
entre el trabajo del servidor y la medición física en PC.

## Criterios propuestos

- T26. Reproducir y perfilar el muestreo de terreno de C14. Mantener el
  cociente pareado mayor que 2 en 20 pares y comprobar que realmente se
  distinguen la caché y el muestreo completo. Separar esa prueba del
  presupuesto de 0,506 suelos para los 32.000 agentes en movimiento.
  Probar la precisión frente a la bilineal directa en movimiento, cambios
  de celda, bordes, escalas y orígenes. Optimizar trabajo demostrado sin
  reducir precisión, alterar la entrada ni omitir la interpolación.
- T27. Reproducir la coexistencia de archivos GLB sanos y corruptos en
  ambos órdenes. Distinguir la demora de una operación del bloqueo de
  cargas independientes. Inyectar una demora controlada y verificar con
  señales que un error no paraliza al resto. Conservar estados, información
  de diagnóstico, límite de cola, plazo de las pruebas y apagado.
- T28. Medir en serie sin GPU, en el mismo proceso y con orden alternado,
  referencias, control negativo, suelo intercalado, dispersión, p99 y
  perfil. Hacer repetibles los controles en el PC. Informar expresamente
  de cualquier incertidumbre histórica. Sólo retirar una expectativa de
  fallo si pasa su prueba original, sin suavizarla, de forma repetida.
- T29. Conservar T1–T25, volver a medir el coste del observador del valle,
  ejecutar la integración completa con hardware y comprobar el paquete
  local. No modificar la escena, los controles o la frecuencia de física.
  La auditoría de cierre de la fase corresponde a otro bloque.

Diseño y panel antes de implementar. Revisión adversarial y refutación
con datos, informe de fase y commit exclusivamente local. Sin publicación.
