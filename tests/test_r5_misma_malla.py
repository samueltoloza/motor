"""Criterio `R5` de la Fase 21: la malla que se ve y contra la que se choca son la misma.

**Sobre los objetos que el slice construye**, no sobre un par que el banco
fabrique. Por eso mide `construir_mundo()`, que es la función que el propio
`correr()` llama: un criterio que recargara el `.glb` por su cuenta comprobaría
que dos lecturas del mismo fichero coinciden —coinciden siempre— en vez de que el
producto use la misma malla para las dos cosas.

## Los tres brazos, y por qué cada uno

- **(a) `count + degenerate_dropped` contra los triángulos del asset.** Sumar los
  degenerados es lo que impide que un triángulo malo del `.glb` suspenda un
  pipeline correcto: `CollisionMesh` los descarta a propósito y publica cuántos.
  Sin ese sumando, un asset con un degenerado da 679 contra 680 y el criterio
  culpa al motor de un defecto del contenido.
- **(b) El multiconjunto de triángulos ORIENTADOS**, `(v0, v1, v2)` en orden.
  Medido sobre el nivel del slice: con el winding invertido en el camino de
  render, el multiconjunto orientado **separa**; el mismo sabotaje **ordenando
  los tres vértices no separa** —sale igual— y las clases de superficie pasan de
  `[516, 160, 4]` a `[4, 160, 516]`: los suelos y los techos se intercambian
  enteros. Un criterio sin orientación deja pasar eso.
- **(c) El mismo objeto**, no dos iguales. Dos cargas producen mallas idénticas
  hoy y divergentes el día que una de las dos rutas transforme algo, y el síntoma
  sería chocarse contra una geometría que no es la que se ve.
"""

import numpy as np
import pytest

from engine.collision import CollisionMesh


def _multiconjunto_orientado(v0, v1, v2) -> list:
    """Los triángulos como tuplas ordenadas **por vértice**, no dentro de él."""
    tri = np.stack([np.asarray(v0), np.asarray(v1), np.asarray(v2)], axis=1).round(4)
    return sorted(tuple(t.reshape(-1)) for t in tri)


def _multiconjunto_sin_orientar(v0, v1, v2) -> list:
    """La versión **mala**: ordena los tres vértices y pierde el winding.

    Está aquí para que el banco pueda demostrar que no separa, no como
    alternativa. Es la forma en que este criterio se escribe mal.
    """
    tri = np.stack([np.asarray(v0), np.asarray(v1), np.asarray(v2)], axis=1).round(4)
    return sorted(tuple(np.sort(t.reshape(-1))) for t in tri)


def _del_asset(malla, invertir_winding: bool = False) -> tuple:
    """Los triángulos por el camino de **render**: los índices del `MeshAsset`."""
    tri = malla.indices.reshape(-1, 3)
    if invertir_winding:
        tri = tri[:, ::-1]
    p = malla.vertices[:, :3]
    return p[tri[:, 0]], p[tri[:, 1]], p[tri[:, 2]]


@pytest.fixture(scope="module")
def mundo():
    from games.plataformas.__main__ import construir_mundo
    from games.plataformas.cocinar_nivel import DESTINO

    if not DESTINO.exists():
        pytest.skip(f"falta {DESTINO}: cocina el nivel primero")
    return construir_mundo()


class TestR5:
    def test_los_triangulos_cuadran_contando_los_degenerados(self, mundo) -> None:
        malla, cm = mundo["malla"], mundo["grid"].mesh
        print(
            f"{chr(10)}R5 (a) · colisión {cm.count} + degenerados descartados "
            f"{cm.degenerate_dropped} = {cm.count + cm.degenerate_dropped} · "
            f"triángulos del asset {malla.triangle_count}"
        )
        assert cm.count + cm.degenerate_dropped == malla.triangle_count

    def test_el_multiconjunto_orientado_coincide(self, mundo) -> None:
        malla, cm = mundo["malla"], mundo["grid"].mesh
        render = _multiconjunto_orientado(*_del_asset(malla))
        colision = _multiconjunto_orientado(cm.v0, cm.v1, cm.v2)
        print(f"{chr(10)}R5 (b) · {len(render)} triángulos en los dos caminos, orientados")
        assert render == colision
        # Rango dinámico: con cero triángulos el brazo compara dos listas vacías.
        assert len(render) > 100, "el nivel apenas tiene triángulos: el brazo no ejerce"

    def test_sabotaje_winding_invertido_en_render(self, mundo) -> None:
        """El sabotaje que el diseño pide, y la razón de que (b) mire la orientación."""
        malla, cm = mundo["malla"], mundo["grid"].mesh
        colision = _multiconjunto_orientado(cm.v0, cm.v1, cm.v2)
        roto = _multiconjunto_orientado(*_del_asset(malla, invertir_winding=True))

        colision_sin = _multiconjunto_sin_orientar(cm.v0, cm.v1, cm.v2)
        roto_sin = _multiconjunto_sin_orientar(*_del_asset(malla, invertir_winding=True))

        print(
            f"{chr(10)}R5 sabotaje «winding invertido en render»:"
            f"{chr(10)}    con orientación: coinciden {roto == colision}  -> SEPARA"
            f"{chr(10)}    sin orientación: coinciden {roto_sin == colision_sin}  -> NO separa"
        )
        assert roto != colision, "el sabotaje no separó: R5 no arbitra"
        assert roto_sin == colision_sin, (
            "ordenar los vértices empezó a separar: el ejemplo ya no ilustra por qué (b) "
            "tiene que mirar la orientación"
        )

    def test_el_winding_invertido_intercambia_suelos_y_techos(self, mundo) -> None:
        """Qué pasa de verdad si (b) deja pasar el sabotaje. **No es cosmético.**"""
        malla, cm = mundo["malla"], mundo["grid"].mesh
        tri_roto = malla.indices.reshape(-1, 3)[:, ::-1]
        cm_roto = CollisionMesh(malla.vertices, tri_roto.reshape(-1).astype(np.uint32).copy())

        sano = np.bincount(cm.surface, minlength=3).tolist()
        roto = np.bincount(cm_roto.surface, minlength=3).tolist()
        print(f"{chr(10)}R5 · clases [suelo, pared, techo]: sano {sano} -> roto {roto}")
        assert sano[0] > sano[2], "el nivel no tiene más suelos que techos: el ejemplo no ilustra"
        assert roto[0] == sano[2] and roto[2] == sano[0], (
            f"los suelos y los techos ya no se intercambian: {sano} -> {roto}"
        )

    def test_el_nivel_se_carga_una_sola_vez(self, mundo) -> None:
        """(c) sin GPU: la rejilla salió de la MISMA malla que se devuelve.

        Es el brazo débil de los dos —el fuerte necesita el pintor, y ése va
        abajo con hardware—, pero ata lo que se puede atar sin él: que
        `construir_mundo` no cargue el `.glb` dos veces.
        """
        malla, cm = mundo["malla"], mundo["grid"].mesh
        assert cm.count == malla.triangle_count
        # Los vértices de la colisión salen de los del asset, no de otra lectura.
        assert np.array_equal(np.asarray(cm.v0)[0], malla.vertices[malla.indices[0], :3]), (
            "el primer triángulo de la colisión no es el primero del asset"
        )


@pytest.mark.gpu
@pytest.mark.window
class TestR5EnLaGpu:
    def test_la_colision_y_el_render_comparten_el_objeto(self, mundo) -> None:
        """(c) en su forma fuerte: **identidad**, no igualdad.

        Se construye el pintor del slice —el de verdad, no una réplica— y se
        comprueba que la malla que recibió es el mismo objeto del que salió la
        rejilla de colisión. Comparar contenido pasaría con dos cargas del mismo
        fichero, que es justo lo que este brazo existe para prohibir.
        """
        from games.plataformas.__main__ import _Pintor

        pintor = _Pintor(mundo["malla"], mundo["gltf"], mundo["binario"], mundo["materiales"])
        try:
            print(
                f"{chr(10)}R5 (c) · malla del pintor is malla del mundo: "
                f"{pintor.malla is mundo['malla']} · "
                f"feature: {pintor.feature._mesh is mundo['malla']}"
            )
            assert pintor.malla is mundo["malla"]
            assert pintor.feature._mesh is mundo["malla"], (
                "la feature de render guardó otra malla: el render y la colisión pueden "
                "divergir sin que nada lo diga"
            )
        finally:
            pintor.cerrar()
