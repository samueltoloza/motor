"""La Constitución §5b, convertida en puerta: el motor se escribe en inglés.

Esta regla se escribió el 2026-08-07, la **Fase 11 entera** se implementó
incumpliéndola, se corrigió con un commit de 38 ficheros… y en el commit
siguiente volví a incumplirla en tres módulos nuevos (`listener.py`,
`gamepad.py`, `prefab.py`). Dos veces en dos días.

La conclusión no es «hay que acordarse». Una regla que se incumple dos veces
seguidas después de escribirla no tiene un problema de memoria: **no tiene
mecanismo**. Este test es el mecanismo.

## Cómo funciona: un trinquete, no un muro

`DEUDA` es la foto de los identificadores castellanos que había en
`src/engine` cuando se escribió esta puerta — Fases 3 y 7 a 10, declarados
pendientes en la Constitución. El test falla si un módulo gana uno que no esté
en su lista. **Quitarlos siempre está permitido**: la lista puede encoger sin
tocar el test, y encogerla es el trabajo pendiente.

Poner un muro entero —cero castellano ya— habría obligado a barrer 268
identificadores de código que funciona y está medido, mezclando ese barrido con
lo que se esté implementando. El trinquete deja que la deuda baje cuando toque y
prohíbe que suba mientras tanto.

## El emparejado es por PALABRA, no por subcadena

`confirmation` contiene «firma» y `prepares` contiene «pares». Buscar
subcadenas daría falsos positivos sobre inglés legítimo, que es exactamente lo
que haría que alguien desactivara este test. Se parte el identificador por `_` y
por camelCase y se compara palabra a palabra.

Se leen **tokens `NAME`**, nunca cadenas ni comentarios: los comentarios van en
español por la misma norma.
"""

import io
import pathlib
import re
import tokenize

import pytest

RAIZ = pathlib.Path(__file__).resolve().parent.parent

#: Raíces castellanas que delatan un identificador. No pretende ser el idioma
#: entero: son las que este proyecto usa de verdad, sacadas de auditar el árbol.
#:
#: **X4.** La limitación está declarada en el docstring de este módulo, y el
#: refutador la cuantificó: roto a propósito, `_masa_nueva = 1` en
#: `physics/motion.py` **pasaba** la puerta y `_semilla_nueva = 1` fallaba. De
#: los 35 identificadores castellanos no cazados en 19 ficheros, **15 ficheros
#: ya estaban en DEUDA** —`particles.py` con 5 entradas, `skinning.py`,
#: `formato.py`, `grid.py`—, así que el conjunto que la puerta daba por limpio
#: llevando castellano eran **4 identificadores en 4 ficheros**: `cargado`,
#: `masa`, `arriba` y `dibujar`. Están añadidos abajo.
#:
#: Sigue siendo una lista, y eso no se arregla añadiendo palabras: lo que hace
#: útil a esta puerta es el trinquete, que sí funciona (la deuda listada no
#: crece). Lo que se cierra aquí es el agujero medido, no la categoría.
RAICES = {
    # --- Las que la Fase 19 metió en `src/engine` sin que el trinquete las viera.
    #
    # Es el mismo agujero que la Fase 18 destapó con los TODO_EN_MAYÚSCULAS, otra
    # vez: **el trinquete solo caza lo que ya conocía**. Renombrar los
    # identificadores sin ampliar esta lista deja el mecanismo igual de ciego para
    # la siguiente fase, así que se hacen las dos cosas.
    "carril",
    "carriles",
    "comprobar",
    "desde",
    "dia",
    "discrepan",
    "espera",
    "marcado",
    "politica",
    "roto",
    "toca",
    "ultima",
    "verificacion",
    "accion",
    "activo",
    "altura",
    "alto",
    "ancho",
    "anillo",
    "azimut",
    "arriba",
    "bloque",
    "bloques",
    "boton",
    "botones",
    "cambios",
    "campo",
    "cargado",
    "campos",
    "canal",
    "canales",
    "capacidad",
    "carga",
    "dibujar",
    "celda",
    "celdas",
    "ciclo",
    "masa",
    "cocinado",
    "colocar",
    "columna",
    "columnas",
    "completa",
    "conectado",
    "conteo",
    "cota",
    "crudas",
    "crudo",
    "cuantos",
    "derecha",
    "dibujo",
    "difundir",
    "distancia",
    "distancias",
    "dueno",
    "dueño",
    "entrada",
    "escala",
    "fichero",
    "ficheros",
    "fila",
    "filas",
    "finales",
    "firma",
    "frente",
    "fuente",
    "ganancia",
    "ganancias",
    "grupo",
    "grupos",
    "hijos",
    "indice",
    "indices",
    "inicio",
    "leer",
    "ley",
    "luces",
    "luz",
    "malla",
    "mallas",
    "muerta",
    "muestra",
    "muestras",
    "mundo",
    "nodo",
    "nodos",
    "nombre",
    "nombres",
    "onda",
    "orden",
    "oyente",
    "padres",
    "pares",
    "pasadas",
    "peso",
    "pesos",
    "pendientes",
    "posicion",
    "pulsar",
    "punto",
    "puntos",
    "radio",
    "radios",
    "ranura",
    "razon",
    "reposo",
    "ruta",
    "salida",
    "semilla",
    "suma",
    "tabla",
    "tablas",
    "tamano",
    "tiempos",
    "umbral",
    "unitario",
    "valores",
    "vistas",
    "vistos",
    "vivos",
    "voces",
    "voz",
    "zona",
}

#: La deuda declarada, por fichero. **Puede encoger, nunca crecer.**
DEUDA: dict[str, list[str]] = {
    # --- Lo que el arreglo del troceador destapó (Fase 18) -------------------
    #
    # `_palabras` desmenuzaba los identificadores TODO_EN_MAYÚSCULAS en letras
    # sueltas, así que el trinquete era **ciego a todas las constantes del
    # motor**. Lo destapó la propia Fase 18 metiendo `CARRILES` y
    # `POLITICA_DE_ESPERA` sin que saltara nada; al arreglarlo aparecieron
    # estas quince, que llevaban fases ahí.
    #
    # **No se renombran en esta fase**: son de otras, y tocar once módulos
    # ajenos al frente para renombrar constantes sería el recorte al revés.
    # Quedan declaradas como deuda, que es para lo que esta lista existe.
    "src/engine/native/__init__.py": ["_NOMBRES"],
    "src/engine/render/__init__.py": ["VERTICES_PANTALLA_COMPLETA"],
    "src/engine/render/fullscreen.py": ["VERTICES_PANTALLA_COMPLETA"],
    "src/engine/render/raymarch/__init__.py": ["DISTANCIA_CAMARA"],
    "src/engine/ai/slicing.py": ["vivos"],
    "src/engine/ai/utility.py": [
        "columna",
        "politica",
        "salida",
    ],
    "src/engine/assets/formats.py": ["indices", "n_indices"],
    "src/engine/assets/gltf.py": ["crudo", "filas", "indices"],
    "src/engine/assets/images.py": [
        "_rellenar_a_bloque",
        "alto",
        "ancho",
        "bloques",
        "bloques_x",
        "bloques_y",
        "canales",
        "fila",
        "indices",
        "inicio",
        "puntos",
        "salida",
        "suma",
        "tabla",
    ],
    "src/engine/assets/reload.py": ["nombre"],
    "src/engine/assets/server.py": [
        "_SUFIJO_COCINADO",
        "_descartar_cocinado",
        "cambios",
        "firma",
        "ruta",
        "vivos",
    ],
    "src/engine/assets/skeleton.py": ["malla", "nodos"],
    "src/engine/audio/__init__.py": [
        "AZIMUT_MAX",
        "AZIMUT_MIN",
        "BLOQUE",
        "azimut_de_bloque",
        "azimut_de_ganancias",
        "ganancias",
        "ganancias_lineales",
    ],
    "src/engine/audio/device.py": [
        "BLOQUE",
        "_anillo",
        "_bloque",
        "anillo",
        "bloque",
        "bloques_consumidos",
        "salida",
    ],
    "src/engine/audio/mixer.py": [
        "BLOQUE",
        "_bloque",
        "_bloques",
        "_ley",
        "_salida",
        "azimut",
        "bloque",
        "bloques_mezclados",
        "ganancia",
        "ganancias",
        "indice",
        "leer",
        "ley",
        "muestras",
        "onda",
        "pendientes",
        "posicion",
        "salida",
        "voces",
        "voces_activas",
        "voz",
    ],
    "src/engine/audio/panning.py": [
        "AZIMUT_MAX",
        "AZIMUT_MIN",
        "azimut_de_bloque",
        "azimut_de_ganancias",
        "azimut_grados",
        "bloque",
        "ganancias",
        "ganancias_lineales",
    ],
    "src/engine/compute/kernels.py": [
        "_wgsl_suma",
        "entrada",
        "grupo",
        "grupos",
        "leer",
        "radio",
        "salida",
    ],
    "src/engine/ecs/entity.py": ["indices"],
    "src/engine/ecs/world.py": [
        "_TablaSnapshot",
        "alive_indices",
        "campos",
        "columnas",
        "indices",
        "nombre",
        "tabla",
        "tablas",
    ],
    "src/engine/native/colision.py": ["columna_z", "n_celdas", "pasadas"],
    "src/engine/physics/collision.py": [
        "_aplicar_cota",
        "_cuantos",
        "_est_conteo",
        "_est_radio",
        "_pares_contra_estaticos",
        "capacidad",
        "celda",
        "celda_slot",
        "celdas",
        "conteo_dil",
        "cota_alcanzada",
        "cota_pares",
        "cuantos",
        "escala",
        "filas",
        "muestra",
        "pares_candidatos",
        "pares_coincidentes",
        "pares_evaluados",
        "pares_resueltos",
        "pasadas",
        "radio",
        "radio_estatico",
        "semilla",
        "suma",
        "suma_radios",
        "tras_cota",
    ],
    "src/engine/picking/feature.py": ["alto", "ancho", "crudo", "grupo", "indice", "leer", "radio"],
    "src/engine/platform/input.py": ["_muestra_nueva", "_vistas"],
    "src/engine/render/instanced.py": [
        "_Grupo",
        # `indices` es plural de `index` **en inglés** además de castellano: el
        # detector no puede distinguirlos y aquí el nombre es el correcto. Mismo
        # precedente que `alive_indices` en `ecs/entity.py`.
        "_cluster_indices",
        "_grupos",
        "_sincronizar_malla",
        "_subir_malla",
        "_validar_malla",
        "grupo",
        "grupo_tablas",
        "grupos",
        "indices",
        "nombre",
        "tablas",
        "vistas",
    ],
    "src/engine/geometry/preview.py": [
        # Mismo precedente que `render/level.py`: es el campo `MeshAsset.indices`
        # leído desde fuera; `indices` es además plural correcto en inglés.
        "indices",
    ],
    "src/engine/geometry/solid.py": [
        # Mismo precedente que `render/level.py`: es el campo `MeshAsset.indices`.
        "indices",
    ],
    "src/engine/geometry/validate.py": [
        # Mismo precedente que `render/level.py`: es el campo `MeshAsset.indices`.
        "indices",
    ],
    "src/engine/render/level.py": [
        # Igual que en `instanced.py`: `indices` es plural de `index` **en
        # inglés** además de castellano, el detector no puede distinguirlos, y
        # aquí ni siquiera es un nombre propio — es el campo `MeshAsset.indices`
        # leído desde fuera. Renombrarlo aquí no es posible sin renombrar el
        # formato cocinado, que es de otro paquete.
        "indices",
    ],
    "src/engine/render/materials.py": [
        "_capacidad_para",
        "_colocar",
        "_pendientes",
        "_por_colocar",
        "_tabla_buf",
        "_tabla_cpu",
        "_tabla_sucia",
        "alto",
        "alto_fisico",
        "ancho",
        "ancho_fisico",
        "bytes_por_fila",
        "entrada",
        "filas",
        "indice",
        "inicio",
        "pendientes_nuevas",
        "salida",
    ],
    "src/engine/render/particles.py": [
        "_bind_dibujo",
        "_capacidad",
        "_layout_dibujo",
        "_pipe_dibujo",
    ],
    "src/engine/render/post.py": ["salida"],
    "src/engine/render/raymarch/acumulador.py": ["indice", "muestras"],
    "src/engine/render/raymarch/schwarzschild.py": [
        "DISTANCIA_CAMARA",
        "FOV_ESCALA",
        "alto_px",
        "ancho_px",
        "arriba_mundo",
        "distancia",
    ],
    "src/engine/render/skinning.py": ["_pesos", "crudo"],
    "src/engine/render/texto.py": [
        "Fuente",
        "_celda",
        "_fuente",
        "alto",
        "ancho",
        "capacidad",
        "celda_atlas",
        "indices",
        "vivos",
    ],
    "src/engine/rhi/_wgpu.py": [
        "alto",
        "alto_copia",
        "alto_fisico",
        "ancho",
        "ancho_copia",
        "ancho_fisico",
        "bloque",
        "filas_bloque",
        "muestra",
        "muestras",
    ],
    "src/engine/rhi/descriptors.py": ["nombre"],
    "src/engine/runtime/engine.py": ["entrada", "nombre"],
    "src/engine/serial/formato.py": [
        "_escribir_bloque",
        "_indice_de",
        "_leer_bloque",
        "_leer_texto",
        "campo",
        "columnas",
        "entrada",
        "fila",
        "firma",
        "indice",
        "n_filas",
        "n_firma",
        "n_tablas",
        "nombre_comp",
        "por_nombre",
        "ruta",
        "salida",
        "tabla",
        "tablas",
    ],
    "src/engine/spatial/grid.py": [
        "_celda",
        "celdas",
        "distancias",
        "filas_ord",
        "indices",
        "n_celdas",
        "vivos",
    ],
    "src/engine/text/__init__.py": ["Fuente", "fuente"],
    "src/engine/text/fuente.py": [
        "ALTO_CAJA",
        "ANCHO_CAJA",
        "CELDA_Y0",
        "Fuente",
        "_INDICE",
        "_ORDEN",
        "_distancia_a_segmentos",
        "alto",
        "ancho",
        "celda_px",
        "celda_y0",
        "columnas",
        "filas",
        "indices",
        "muestras",
        "orden",
        "salida",
        "tabla",
    ],
    "src/engine/ui/feature.py": ["activo", "alto", "ancho", "orden"],
    "src/engine/ui/widgets.py": [
        "_alto",
        "_ancho",
        "activo",
        "alto",
        "ancho",
        "indice",
        "indices",
        "puntos",
    ],
}


def _palabras(identificador: str):
    """Parte por `_` y por camelCase. `worldPos` → `world`, `pos`.

    **Un identificador TODO_EN_MAYUSCULAS no lleva camelCase**, y aplicarle la
    regla lo desmenuza en letras sueltas: `PASADAS` salía `['p','a','s',…]` y no
    casaba con ninguna raíz. Con eso el trinquete era **ciego a todas las
    constantes del motor**, que son la mitad de los identificadores que la §5b
    vigila. Lo destapó la Fase 18 metiendo `CARRILES` y `POLITICA_DE_ESPERA` en
    `src/engine` sin que saltara nada.
    """
    if identificador.isupper():
        return [t.lower() for t in re.split(r"[^A-Za-z]+", identificador) if t]
    con_guiones = re.sub(r"(?<!^)(?=[A-Z])", "_", identificador)
    return [t.lower() for t in re.split(r"[^A-Za-z]+", con_guiones) if t]


def _castellanos(fuente: pathlib.Path) -> set[str]:
    encontrados: set[str] = set()
    texto = fuente.read_text(encoding="utf-8")
    for tok in tokenize.generate_tokens(io.StringIO(texto).readline):
        if tok.type != tokenize.NAME:
            continue
        if any(p in RAICES for p in _palabras(tok.string)):
            encontrados.add(tok.string)
    return encontrados


MODULOS = sorted((RAIZ / "src" / "engine").rglob("*.py"))


@pytest.mark.parametrize("modulo", MODULOS, ids=lambda p: p.name)
def test_ningun_identificador_castellano_nuevo(modulo: pathlib.Path) -> None:
    """La puerta. Un identificador castellano nuevo en `src/engine` falla aquí.

    El mensaje dice qué hacer, porque un test que solo dice «no» se acaba
    marcando como `xfail`: o se renombra al inglés —que es lo que manda la
    Constitución §5b— o, si de verdad hace falta, se añade a `DEUDA` con su
    razón en el commit.
    """
    relativo = modulo.relative_to(RAIZ).as_posix()
    permitidos = set(DEUDA.get(relativo, ()))
    nuevos = sorted(_castellanos(modulo) - permitidos)
    assert not nuevos, (
        f"{relativo} añade identificadores en castellano: {nuevos}. "
        "El motor se escribe en INGLÉS (Constitución §5b); los comentarios y los "
        "mensajes, en español. Renómbralos con el TOKENIZADOR de Python y no con "
        "expresiones regulares: un `re.sub` reescribe también la palabra dentro "
        "de un comentario."
    )


def test_la_deuda_no_lista_ficheros_que_ya_no_existen() -> None:
    """Una entrada de `DEUDA` sin fichero es deuda que ya no se puede pagar.

    Sin esto, la lista sobrevive a los borrados y deja de ser un inventario
    para volverse decoración — y una lista de excepciones que nadie mantiene
    acaba tapando lo que debía delatar.
    """
    huerfanos = [ruta for ruta in DEUDA if not (RAIZ / ruta).is_file()]
    assert not huerfanos, f"DEUDA lista ficheros inexistentes: {huerfanos}"


def test_la_deuda_no_permite_lo_que_ya_esta_pagado() -> None:
    """Un identificador ya renombrado no puede seguir permitido.

    Es lo que convierte esto en un TRINQUETE: al limpiar un módulo hay que
    quitar su entrada, y así la lista solo puede encoger.
    """
    sobrantes = {}
    for ruta, nombres in DEUDA.items():
        fichero = RAIZ / ruta
        if not fichero.is_file():
            continue
        reales = _castellanos(fichero)
        muertos = sorted(set(nombres) - reales)
        if muertos:
            sobrantes[ruta] = muertos
    assert not sobrantes, (
        f"DEUDA permite identificadores que ya no existen: {sobrantes}. "
        "Quítalos: la lista solo puede encoger."
    )
