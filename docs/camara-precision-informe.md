# Cámara de seguimiento · Precisión en coordenadas grandes

25 de diciembre de 2026 · Corrección local sobre `3a2f7ec`.
[Diseño](design/camara-precision-v1.md) · [Panel](design/camara-precision-panel.md) ·
[Revisión y refutación](camara-precision-revision.md) ·
[Pruebas de regresión](../tests/test_camera.py).

## Resultado

A 10.000 unidades del origen la diferencia horizontal entre la cámara
nativa y la ruta Python pasó de **0,501013 a 0 píxeles**. La distancia de
ambas al centro ideal fue de 0,000031 píxeles. Se calculó la proyección a
3840 × 2160, con el ojo en (s, y, s), y = 5 y 10, y la pieza a (2, −1, −3)
del ojo. Se usó esa dirección normalizada y almacenada en float32, como en
el juego. Son desplazamientos proyectados, sin requerir una pantalla 4K.

| s | Diferencia horizontal C/Python anterior (px) | Diferencia corregida (px) |
| ---: | ---: | ---: |
| 20 | 0,000948 | 0 |
| 1.000 | 0,000031 | 0 |
| 10.000 | 0,501013 | 0 |
| 1.000.000 | 62,950789–63,999969 | 0 |
| 10.000.000 | 0,000032 | 0 |

A diez millones, la abscisa por sí sola ocultaba un error de profundidad.
La pareja (z, w) de la pieza a y = 5 pasó de (4, 4,5) a (3,642386,
3,7416575). Además se probaron las 16 entradas con un oráculo en doble.
En 7.500 matrices de prueba fallaron 4.788 con el binario anterior y
ninguna con el corregido, con tolerancias relativa y absoluta de 10⁻⁶.

## Cambio y alcance

[La extensión](../src/engine/native/camera_ext.c) redondeaba la posición
del ojo, la orientación, los coeficientes y los orígenes antes de sumar
términos de gran magnitud y signo opuesto. Ahora resta primero el ojo a
cada origen en doble precisión. Proyecta esa diferencia y redondea una
vez al escribir los 16 float32 del llamador. La base usa como origen
el cero del mundo. Se comparten los doce coeficientes lineales del lote
y se conserva una llamada `METH_FASTCALL` por imagen.

[Python](../src/engine/render/camera.py) sigue el mismo orden y convierte
los escalares NumPy antes de operar. Ambas rutas calculan la derecha antes
de normalizar el avance para que el redondeo no separe vectores paralelos.
No cambian la API, los buffers preasignados, el formato de los uniformes
ni la simulación.

Los datos redondeados antes de llegar a la cámara conservan ese límite.
Los vértices globales del nivel que el shader transforma en float32
también siguen sujetos a la precisión de ese formato. El arreglo cubre la
construcción de matrices por lotes y las piezas con origen propio.

## Coste en el servidor

Windows x64, CPython 3.14.5 con GIL, NumPy 2.5.1, sin ventana ni GPU
compitiendo. Temperatura sin controlar. Cada llamada incluye el acceso a
la cámara y la escritura de las tres matrices. El mismo proceso cargó los
dos binarios con sus respectivas funciones Python. Se usaron las mismas
585 posturas del valle alternando AB y BA por pareja e invirtiendo el orden
al cambiar de ronda. Una ronda de calentamiento por serie y cinco medidas.
Se intercaló el bloque de referencia de `tests.suelo_fijo` cada 585 pares.

Los tiempos son microsegundos por lote. La columna de razón es la mediana
de los cocientes individuales del tiempo de C corregido sobre el anterior.

| Pares | Ronda | p50 antes / ahora | p99 antes / ahora | Razón | Suelo (ms) | p90/p10 suelo |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 5.850 | 1 | 5,3 / 5,2 | 7,100 / 7,251 | 0,9811 | 2,5760 | 1,046 |
| 5.850 | 2 | 5,3 / 5,2 | 8,051 / 7,800 | 0,9815 | 2,5683 | 1,464 |
| 5.850 | 3 | 5,3 / 5,2 | 7,551 / 8,500 | 0,9815 | 2,6223 | 1,053 |
| 5.850 | 4 | 5,3 / 5,2 | 7,300 / 7,200 | 0,9811 | 2,5738 | 1,042 |
| 5.850 | 5 | 5,3 / 5,2 | 7,200 / 7,951 | 0,9815 | 2,6094 | 1,072 |
| 58.500 | 1 | 5,2 / 5,3 | 11,100 / 11,300 | 1,0189 | 2,5469 | 1,047 |
| 58.500 | 2 | 5,3 / 5,3 | 7,300 / 7,400 | 1,0000 | 2,5590 | 1,048 |
| 58.500 | 3 | 5,2 / 5,3 | 11,000 / 11,200 | 1,0189 | 2,5516 | 1,038 |
| 58.500 | 4 | 5,2 / 5,3 | 10,900 / 11,100 | 1,0192 | 2,5557 | 1,051 |
| 58.500 | 5 | 5,3 / 5,3 | 7,300 / 7,301 | 1,0000 | 2,5548 | 1,039 |

La segunda ronda corta superó 1,30 de dispersión del suelo. Se conservó
y se repitió el ensayo con diez veces más muestras. En la serie ampliada,
la mediana de los cocientes fue 1,0189, dentro del margen previsto de 1,05.
La mediana de los p99 pasó de 10,9 a 11,1 µs. El signo de la diferencia
de p50 varió entre series. El coste típico se mantuvo entre 5,2 y 5,3 µs.

En una comparación pareada aparte con 5.850 pares por ronda, ambas
rutas ya corregidas, se obtuvo lo siguiente.

| Ronda | p50 Python / C | p99 Python / C | Mediana Python/C | Suelo (ms) | p90/p10 suelo |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 23,3 / 5,4 | 60,151 / 8,200 | 4,3704 | 2,6272 | 1,077 |
| 2 | 23,3 / 5,3 | 56,000 / 8,200 | 4,3704 | 2,5656 | 1,052 |
| 3 | 23,1 / 5,3 | 54,551 / 9,504 | 4,3962 | 2,5591 | 1,041 |
| 4 | 23,1 / 5,3 | 53,700 / 7,100 | 4,4151 | 2,5350 | 1,048 |
| 5 | 23,1 / 5,2 | 53,700 / 7,100 | 4,4231 | 2,5759 | 1,047 |

La mediana de las razones fue 4,40× a favor de C para el cálculo de
matrices. El perfil separado confirmó 585 llamadas nativas en 585 pasos.

## Integración y reproducción

Se compiló solo la extensión con `construir_camera_ext` de
[build_native.py](../scripts/build_native.py) y MSVC 14.51.36231 x64.
Dos compilaciones independientes fueron idénticas byte a byte. Se
verificó la importación desde el paquete local. El archivo de 158.720
bytes queda excluido de Git y la DLL del resto del motor quedó intacta.

SHA-256 de la extensión verificada en el servidor
`f965d29bb1d0ba04b52ef43b08b0aae2c2b2f18f19de4860e3a59a8f2f2d20cf`.

El valle llegó a los siete hitos en 585 pasos. Para 4:3, 16:9 y 21:9,
las 5.265 matrices de nivel, balsa y personaje coincidieron exactamente
entre C y Python. La diferencia máxima con la composición NumPy float32
del valle fue 3,815 × 10⁻⁶. Se mantuvo su tolerancia original de 10⁻⁵.

El servidor usó Microsoft Basic Render Driver por CPU con D3D12 a
1280 × 720. En los pasos 1, 120, 280, 480 y 585, los cinco pares de
capturas tuvieron cero píxeles distintos sobre 921.600 por par. Se
registraron 16 llamadas de dibujo y una sincronización de materiales por
imagen. El rendimiento en una tarjeta gráfica física queda sin medir.

Desde la raíz del proyecto con el entorno de desarrollo y las herramientas
de C++ de Visual Studio, se puede reconstruir el nivel nativo, verificar
la extensión y ejecutar las pruebas en PowerShell.

```powershell
.\.venv\Scripts\python.exe -m scripts.build_native
.\.venv\Scripts\python.exe -c "from engine.native import camera_ext as c; print(c.__file__)"
.\.venv\Scripts\python.exe -m pytest tests/test_camera.py -ra
.\scripts\check.ps1 -Hardware
```

Las 23 pruebas específicas pasaron con la extensión compilada. Al bloquear
su importación en un proceso aparte pasaron las 16 pruebas aplicables y se
omitieron las siete que requieren C. El reproductor de centrado se llama
`test_centro_optico_lejos_del_origen`.

El CI local con `-Hardware` terminó con código 0. Pasaron Ruff, el formato
de 355 archivos, el arranque del ECS y **2.477 pruebas en 1.249,51 s**.
Hubo una omisión y tres fallos esperados. La comprobación opcional sin
GIL quedó sin ejecutar porque falta el intérprete al que apunta `.venv-t`.
