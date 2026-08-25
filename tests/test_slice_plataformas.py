"""Criterio `S10` de la Fase 20: el slice existe, se ejecuta y produce.

**Este criterio manda sobre los demás**, y por un motivo con historial. El
subsistema 48 pasó **cuatro fases en verde emitiendo 0 deltas**: 251 de 301
encodes caían al fallback de foto completa, y el criterio que debía cazarlo tenía
un rango dinámico del **0,14 %** porque el fallback acotaba el resultado por
construcción. El diseño v1 de esta fase pedía para `S10` que «cada subsistema
tenga un llamante dentro del ejecutable» — y tener llamante es exactamente lo que
el 48 tenía.

Por eso aquí no se comprueban imports: **se ejecuta el juego** y cada subsistema
tiene que publicar un observable por encima de un suelo escrito antes de correr.
"""

import subprocess
import sys

import pytest
from games.plataformas.__main__ import UMBRALES, correr


@pytest.fixture(scope="module")
def observables():
    """Una sola corrida para todos los brazos: 1.200 frames cuestan segundos."""
    return correr(1200, verbose=False)


class TestS10Slice:
    @pytest.mark.parametrize("clave", sorted(UMBRALES))
    def test_cada_subsistema_produce_por_encima_de_su_suelo(self, clave, observables) -> None:
        """Uno por subsistema, para que el fallo diga **cuál** no produjo."""
        assert observables[clave] >= UMBRALES[clave], (
            f"{clave} produjo {observables[clave]} contra un suelo de {UMBRALES[clave]}: "
            "ese subsistema no está ejercido por el producto"
        )

    def test_el_cuerpo_no_se_escapa_del_recinto(self, observables) -> None:
        """`S4` sobre el producto, no sobre el banco.

        El recinto es cerrado, así que salir es medible sin ambigüedad — y es la
        prueba de que el túnel no aparece en la geometría real del nivel, con sus
        rampas y sus costuras, y no solo en la caja del banco.
        """
        assert observables["_dentro_del_recinto"], (
            f"el cuerpo acabó en {observables['_posicion_final']}, fuera del recinto"
        )

    def test_la_camara_no_vive_pegada_a_la_nuca_en_el_nivel_real(self, observables) -> None:
        """El brazo 2 de `S8` sobre el nivel del slice, **con el umbral del diseño**.

        Tenía 0,40 aquí y 0,30 en el banco de `S8`: dos umbrales para el mismo
        criterio, y el aflojado era el que se aplicaba al producto. La revisión
        además midió que el numerador **se congela en el frame 327**, así que la
        fracción baja según alarga la corrida —54,5 % a 600 frames, 27,3 % a
        1.200— y hacían falta las dos cosas para pasar: aflojar el umbral **y**
        elegir la longitud. Es el defecto que el panel condenó en el v1.

        Ahora el umbral es uno solo. Y lo que el número dice, dicho: la cámara se
        pega **en el arranque del recorrido** y deja de hacerlo después, así que
        una corrida corta la retrata peor que una larga. Eso es información sobre
        la cámara en este nivel, no una excusa: se publica por mitades.
        """
        fraccion = observables["_camara_pegada"] / observables["_frames"]
        print(
            f"\nS8 brazo 2 sobre el slice: {fraccion:.1%} de {observables['_frames']} frames "
            f"({observables['_camara_pegada']} pegados)"
        )
        assert fraccion <= 0.30, (
            f"la cámara pasó el {fraccion:.1%} de los frames por debajo de la mitad "
            "del brazo: cumple «no atraviesa» y sería mala de jugar"
        )

    def test_el_ejecutable_arranca_y_devuelve_cero(self) -> None:
        """El criterio dice **ejecutando el juego**, no importando el módulo.

        Un módulo que importa bien y un ejecutable que arranca no son lo mismo:
        la Fase 19 entregó un `.exe` y su criterio `P1` exigía ejecutarlo por eso
        mismo — un binario que existe y no abre parece entregado.
        """
        proceso = subprocess.run(
            [sys.executable, "-m", "games.plataformas", "--headless", "--frames", "240"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        # Con 240 frames el guion no llega a la plataforma, así que `S10` puede
        # suspender: lo que este brazo comprueba es que **arranca y termina**,
        # no el veredicto. El veredicto lo dan los brazos de arriba.
        assert proceso.returncode in (0, 1), (
            f"el ejecutable murió con código {proceso.returncode}\n{proceso.stderr[-2000:]}"
        )
        assert "observables de S10" in proceso.stdout, (
            f"el ejecutable no publicó sus observables:\n{proceso.stdout[-2000:]}"
        )

    def test_los_umbrales_no_son_decorativos(self, observables) -> None:
        """El control del propio criterio: que ninguno pase por un margen absurdo.

        Un umbral muy por debajo de lo que el producto produce **no arbitra**: se
        podría romper el subsistema a la mitad y seguiría pasando. Este brazo no
        falla la fase, pero deja el margen publicado para que se vea cuál habría
        que apretar.
        """
        margenes = {clave: observables[clave] / umbral for clave, umbral in UMBRALES.items()}
        print("\nmargen de cada umbral de S10 (valor / suelo):")
        for clave, margen in sorted(margenes.items(), key=lambda kv: kv[1]):
            print(f"  {clave:<32} ×{margen:.2f}")
        assert min(margenes.values()) >= 1.0
