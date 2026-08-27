"""El `.glb` del repositorio es **el que su receta produce hoy**.

La revisión adversarial de la Fase 22 lo levantó así: *nada ata el asset
versionado a su cocinado*. Y no es una preocupación abstracta — es el punto
ciego más grande que le queda a la batería, porque **todos** los criterios que
tocan el nivel leen el `.glb` y ninguno lo recocina:

    R3, R5, U9, las puertas del importador, el slice entero
      -> todos leen `games/plataformas/assets/nivel.glb`
      -> ninguno comprueba que ese fichero siga siendo el que
         `cocinar_escena()` escribe

Con eso, editar `nivel.py` o `cocinar_nivel.py` y **olvidar recocinar** deja la
batería entera en verde midiendo un asset viejo. El producto corre contra una
geometría que ya no es la que el repositorio describe, y no hay un solo mensaje.
Es el mismo modo de fallo que la fase lleva persiguiendo —algo que parece
cubierto y no lo está—, aplicado al dato en vez de al código.

## Por qué se puede comparar por bytes

Porque el cocinado es **determinista**, y eso está medido y no supuesto: tres
procesos distintos, dos cocinados por proceso, **el mismo sha256** las seis
veces. Sin esa propiedad este criterio sería un flapeo, así que se comprueba
abajo antes de comparar nada — si el cocinado dejara de ser determinista, este
fichero tiene que decir *eso* y no «el asset está viejo».

## Lo que este criterio NO hace

No comprueba que el asset sea **bueno**. De eso se ocupan `R3` —que se ve—, `R5`
—que colisiona y dibuja la misma malla— y `U9` —que el nodo dinámico salga
vivo—. Éste sólo ata el fichero a su receta, que es la pieza que faltaba.
"""

import hashlib

import pytest
from games.plataformas.cocinar_nivel import DESTINO, MATERIALES, cocinar_escena

from engine.assets import export_scene_glb


def _recocinar() -> bytes:
    return export_scene_glb(cocinar_escena(), materials=MATERIALES)


@pytest.fixture(scope="module")
def recien_cocinado() -> bytes:
    return _recocinar()


class TestElAssetEsElQueSuRecetaProduce:
    def test_el_cocinado_es_determinista(self, recien_cocinado, capsys) -> None:
        """**Precondición, y corre antes que la comparación.**

        Sin esto, un cocinado que metiera una marca de tiempo o recorriera un
        `set` haría fallar el brazo de abajo con el mensaje equivocado: diría
        «el asset está viejo» cuando lo que pasa es que no hay dos cocinados
        iguales. Son dos noticias distintas y hay que poder distinguirlas.
        """
        otro = _recocinar()
        with capsys.disabled():
            print(
                f"\nasset/determinismo - dos cocinados en el mismo proceso: "
                f"{len(recien_cocinado)} B, sha "
                f"{hashlib.sha256(recien_cocinado).hexdigest()[:16]} · "
                f"iguales: {recien_cocinado == otro}"
            )
        assert recien_cocinado == otro, (
            "dos cocinados seguidos dan ficheros distintos: el cocinado no es "
            "determinista y el asset no se puede atar a su receta por bytes. "
            "Arregla eso ANTES de mirar si el asset está al día"
        )

    def test_el_glb_del_repositorio_esta_al_dia(self, recien_cocinado, capsys) -> None:
        assert DESTINO.exists(), (
            f"falta {DESTINO}: el repositorio versiona el asset cocinado, así que "
            f"su ausencia no es «cocínalo primero», es un fichero perdido"
        )
        en_disco = DESTINO.read_bytes()
        with capsys.disabled():
            print(
                f"asset/al-dia - {DESTINO.name}\n"
                f"  en disco   {len(en_disco):7d} B  sha "
                f"{hashlib.sha256(en_disco).hexdigest()[:16]}\n"
                f"  recocinado {len(recien_cocinado):7d} B  sha "
                f"{hashlib.sha256(recien_cocinado).hexdigest()[:16]}"
            )
        assert en_disco == recien_cocinado, (
            f"`{DESTINO.name}` no es lo que `cocinar_escena()` produce hoy: el "
            f"asset versionado ({len(en_disco)} B) y la receta "
            f"({len(recien_cocinado)} B) han divergido. Toda la batería que toca "
            f"el nivel lee ESE fichero, así que sigue en verde midiendo geometría "
            f"vieja. Recocina con:\n"
            f"    uv run python -m games.plataformas.cocinar_nivel"
        )

    def test_el_sabotaje_es_tocar_la_receta_y_no_recocinar(self, capsys) -> None:
        """**El saboteador, ejecutado.**

        Se mueve un vértice del nivel —lo mínimo que un autor puede tocar— y se
        comprueba que el fichero de disco **deja de coincidir**. Si no separase,
        este criterio estaría comparando el asset consigo mismo por otra ruta y
        no ataría nada.

        No se escribe nada en disco: se recocina en memoria con la receta
        modificada y se compara contra el fichero que ya está versionado.

        **El saboteador va por `cocinar_nivel.build_platform`**, que es el nombre
        que la receta resuelve. La primera versión lo sembró en
        `games.plataformas.nivel` y **no separaba**: `cocinar_nivel` hace
        `from ... import build_platform`, así que tiene su propio enlace y el del
        módulo de origen no lo ve. Es exactamente el mismo error que costó la
        primera versión del saboteador de `U2` —la fuga de numpy sembrada en el
        `np` del banco en vez del de `resolve.py`— y hay que escribirlo aquí para
        que no cueste una tercera.
        """
        import games.plataformas.cocinar_nivel as receta

        original = receta.build_platform

        def movida():
            vertices, indices = original()
            vertices = vertices.copy()
            vertices[0, 1] += 0.01  # un centímetro en un vértice
            return vertices, indices

        receta.build_platform = movida
        try:
            con_sabotaje = _recocinar()
        finally:
            receta.build_platform = original

        en_disco = DESTINO.read_bytes()
        with capsys.disabled():
            print(
                f"asset/sabotaje - un vertice movido 1 cm en `build_platform`:\n"
                f"  sha del disco    {hashlib.sha256(en_disco).hexdigest()[:16]}\n"
                f"  sha con sabotaje {hashlib.sha256(con_sabotaje).hexdigest()[:16]}"
                f" -> {'SEPARA' if con_sabotaje != en_disco else 'NO SEPARA'}"
            )
        assert con_sabotaje != en_disco, (
            "mover un vértice de la plataforma no cambia el `.glb` cocinado: o la "
            "receta no usa `build_platform`, o el criterio de arriba no está "
            "comparando lo que dice comparar"
        )
        # Y el cocinado sano sigue coincidiendo: el saboteador se ha deshecho.
        assert _recocinar() == en_disco, (
            "el saboteador no se ha deshecho y ha dejado la receta tocada para el "
            "resto de la batería"
        )
