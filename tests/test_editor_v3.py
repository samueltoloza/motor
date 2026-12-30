"""Pruebas de `arco-editor` v0.3: nuevas primitivas, entidades, entorno y respawn."""

import pytest
from games.plataformas.jugar_escena import EscenaActiva

from engine.geometry import (
    EnvironmentConfig,
    GameplayConfig,
    GameplayEntity,
    SceneDocument,
    SceneObject,
    load_level,
)


def test_new_primitives_watertight_and_compile(tmp_path):
    doc = SceneDocument()
    doc.add(SceneObject("Suelo", "box", (0, -0.5, 0), (14, 1, 14), group="Terreno"))
    doc.add(SceneObject("Escalera", "stairs", (-3, 1.0, 0), (2.6, 2.0, 4.0), group="Arquitectura"))
    doc.add(SceneObject("Arco", "arch", (2.5, 2.4, -2.0), (5.0, 4.8, 1.2), group="Arquitectura"))
    doc.add(SceneObject("Anillo", "torus", (0, 3.0, 2.0), (2.2, 0.6, 2.2), group="Decoración"))

    for name in ("Escalera", "Arco", "Anillo"):
        report = doc.objects[name].solid().inspect()
        assert report.is_watertight is True, f"{name} no es estanco"
        assert report.degenerate_count == 0, f"{name} tiene triángulos degenerados"
        assert report.signed_volume > 0.0, f"{name} tiene volumen no positivo"

    path = tmp_path / "v3_prims.json"
    doc.save(path)
    back = SceneDocument.load(path)
    assert back.objects["Escalera"].group == "Arquitectura"
    assert back.objects["Arco"].kind == "arch"
    assert back.objects["Anillo"].kind == "torus"
    level = load_level(back.compile())
    assert len(level.parts) == 4


def test_entities_and_environment_roundtrip(tmp_path):
    env = EnvironmentConfig(
        sun_azimuth=-70.0,
        sun_elevation=18.0,
        sun_intensity=3.1,
        sky_color=(0.45, 0.22, 0.20),
        fog_density=0.55,
    )
    gp = GameplayConfig(
        spawn=(0.0, 1.4, 3.0),
        goal=(0.0, 1.0, -6.0),
        goal_radius=1.5,
        require_all_coins=True,
    )
    entities = (
        GameplayEntity("Moneda1", "coin", (0.0, 1.2, 0.0), radius=0.9),
        GameplayEntity("Check1", "checkpoint", (0.0, 1.2, -3.0), radius=1.2),
        GameplayEntity(
            "Portal1", "teleporter", (2.0, 1.2, 0.0), radius=1.0, target=(0.0, 1.4, -5.0)
        ),
    )
    doc = SceneDocument(gameplay=gp, entities=entities, environment=env)
    doc.add(SceneObject("Base", "box", (0, -0.5, -1.5), (10, 1, 14)))

    path = tmp_path / "v3_env.json"
    doc.save(path)
    back = SceneDocument.load(path)
    assert back.environment == env
    assert back.gameplay.require_all_coins is True
    assert len(back.entities) == 3
    assert back.entities[2].target == (0.0, 1.4, -5.0)

    with pytest.raises(ValueError, match="entidad"):
        SceneDocument(entities=(entities[0], entities[0]))


def test_jugar_escena_coins_checkpoint_and_teleporter():
    gp = GameplayConfig(
        spawn=(0.0, 1.4, 4.0),
        goal=(0.0, 1.0, -6.0),
        goal_radius=1.6,
        require_all_coins=True,
    )
    entities = (
        GameplayEntity("M1", "coin", (0.0, 1.2, -6.0), radius=1.2),
        GameplayEntity("CP1", "checkpoint", (0.0, 1.2, -2.0), radius=1.5),
        GameplayEntity("TP1", "teleporter", (0.0, 1.2, 1.5), radius=1.2, target=(0.0, 1.4, -5.8)),
    )
    doc = SceneDocument(gameplay=gp, entities=entities)
    doc.add(SceneObject("Pista", "box", (0, -0.5, -1.0), (8, 1, 14)))

    # Verificar que sin monedas no gana, y al pasar por TP1 cae en M1 y gana.
    escena = EscenaActiva(doc)
    for _ in range(180):
        escena.paso(lateral=0.0, avance=1.0, salto=False)
        if escena.victoria or escena.perdido:
            break
    assert "M1" in escena.collected_coins
    assert escena.victoria is True

    # Verificar que reiniciar(completo=False) reaparece en el checkpoint y conserva monedas.
    escena2 = EscenaActiva(doc)
    escena2.checkpoint_pos = (0.0, 1.4, -2.0)
    escena2.checkpoint_name = "CP1"
    escena2.collected_coins.add("M1")
    escena2.perdido = True
    escena2.reiniciar(completo=False)
    assert escena2.perdido is False
    assert escena2.pos == (0.0, 1.4, -2.0)
    assert "M1" in escena2.collected_coins
    escena2.reiniciar(completo=True)
    assert escena2.pos == (0.0, 1.4, 4.0)
    assert not escena2.collected_coins
