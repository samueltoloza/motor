# ADR-0025 · Módulos de juego Lua y WebAssembly

## Contexto y decisión

La API común Script carga código local de confianza y expone funciones
numéricas con nombres, hasta 32 argumentos y un valor de retorno. El
anfitrión entrega valores y decide cómo aplicar los resultados en la
simulación. Cada módulo mantiene su propio estado y pertenece a su hilo.

- [Lupa](https://pypi.org/project/lupa/) usa Lua 5.4. Se carga texto en
  un entorno acotado con operaciones numéricas y primitivas de control.
  [Los hooks de Lua](https://www.lua.org/manual/5.4/manual.html#pdf-debug.sethook)
  limitan instrucciones y LuaRuntime recibe un límite de memoria.
  Se admiten funciones globales o una tabla devuelta por el archivo.
- [Wasmtime](https://bytecodealliance.github.io/wasmtime-py/) admite
  módulos independientes en formato binario y WAT. Se limitan memoria
  lineal, tablas e instrucciones con el Store. No se enlazan importaciones
  ni WASI. Se conservan las firmas de exportaciones resueltas.

## Alternativas y límites

Se descartó ejecutar expresiones del anfitrión o entregar el mundo de
juego por referencia. El formato numérico reduce el acoplamiento. Las
cuotas de instrucciones de ambas máquinas virtuales tienen significado
distinto. No cubren la compilación, la totalidad de memoria del proceso,
el tiempo de pared ni todas las operaciones internas de bibliotecas.
Esta integración no proporciona aislamiento frente a terceros hostiles.
El error de una función no revierte cambios de estado previos. Cerrar la
instancia y recargar si es preciso. Reunir cálculos en una función por
sistema. Las invocaciones WASM individuales por entidad son costosas.
