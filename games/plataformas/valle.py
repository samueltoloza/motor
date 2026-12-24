"""Receta del Valle del Arco. Ejecutar con python -m games.plataformas.valle."""

import argparse
import math
import random
from pathlib import Path

import numpy as np

from engine.assets import GltfMaterial
from engine.geometry import (
    LevelGroup,
    LevelPart,
    Solid,
    compile_level,
    height_patch,
    load_level,
    path_strip,
    render_quad_preview,
)

DESTINO = Path(__file__).with_name("assets") / "valle.glb"
PASTO, PIEDRA, TEJA, PINO, TRONCO, RIO, HIELO, BARRO, ORO, LAVA, CAL, MUSGO = range(12)
PALETA = tuple(
    GltfMaterial(nombre, (*rgb, 1.0), 0.0, 0.85)
    for nombre, rgb in (
        ("pradera", (0.32, 0.54, 0.17)),
        ("granito", (0.38, 0.42, 0.52)),
        ("terracota", (0.74, 0.15, 0.05)),
        ("abeto", (0.035, 0.24, 0.14)),
        ("roble", (0.32, 0.15, 0.06)),
        ("agua", (0.035, 0.36, 0.68)),
        ("escarcha", (0.43, 0.86, 0.96)),
        ("arcilla", (0.46, 0.24, 0.12)),
        ("latón", (1.0, 0.63, 0.065)),
        ("brasas", (0.95, 0.065, 0.025)),
        ("caliza", (0.86, 0.77, 0.56)),
        ("musgo", (0.13, 0.35, 0.09)),
    )
)

# El tipo físico se elige aparte de la paleta, incluso en piezas con varios materiales.
NORMAL, HIERBA, RESBALADIZO, LODO, DANIO, IMPULSO = range(6)
INVENTARIO = {
    "valle/" + key
    for key in (
        "inicio",
        "puente",
        "hielo",
        "barro",
        "paso",
        "transporte/balsa",
        "patio",
        "portico/arco",
        "izquierda/torre",
        "derecha/torre",
        "brasas",
        "resorte",
    )
}


def _tramo(nombre, desde, hasta, color, tipo=NORMAL, *, centro=0.0, ancho=5.0, parametro=0):
    suelo = path_strip([(centro, 0, desde), (centro, 0, hasta)], ancho, material=color)
    return LevelPart(nombre, suelo, suelo, tipo, parametro, closed=False)


def _relieve(lado, detalle):
    """Misma triangulación base en ambos modos. Subdivisión visual de cada celda."""
    x = np.linspace(2.5, 22.5, 11)
    z = np.arange(-30.0, 27.0, 2.0)
    z = np.unique(np.append(z, [3.0, 11.0]))
    if lado < 0:
        x = -x[::-1]
    xx, zz = np.meshgrid(x, z)
    loma = np.clip((abs(xx) - 9.0) / 13.0, 0, 1)
    y = loma * (5.5 + 2.4 * np.cos(0.32 * zz + 0.7 * lado) + 1.8 * np.sin(0.6 * xx))
    y[(zz > 3) & (zz < 11)] = -3
    y[(zz > -18) & (zz < -12) & (abs(xx) < 7)] = -3
    # Los bordes de la pasarela y el embarcadero quedan a cota cero.
    cuerpo = height_patch(x, z, y, material=PASTO)
    v = cuerpo.positions
    caras = cuerpo.faces
    colores = cuerpo.face_materials
    for _ in range(detalle):
        a, b, c = v[caras].transpose(1, 0, 2)
        ab, bc, ca = (a + b) * 0.5, (b + c) * 0.5, (c + a) * 0.5
        v = np.stack((a, ab, ca, ab, b, bc, ca, bc, c, ab, bc, ca), axis=1).reshape(-1, 3)
        caras = np.arange(len(v), dtype=np.uint32).reshape(-1, 3)
        colores = np.repeat(colores, 4)
    centro = v[caras].mean(axis=1)
    colores = np.where(centro[:, 1] > 4.0, PIEDRA, np.where(centro[:, 1] > 2.0, MUSGO, colores))
    return LevelPart("ribera", Solid(v, caras, colores), cuerpo, HIERBA, closed=False)


def _torre():
    base = Solid.cylinder(2.0, 7.0, 32, (0, 3.5, 0), material=PIEDRA)
    cuerpo = Solid.cylinder(2.0, 7.0, 8, (0, 3.5, 0))
    friso = Solid.cylinder(2.18, 0.5, 24, (0, 6.75, 0), material=CAL)
    tejado = Solid.cone(2.45, 3.0, 24, (0, 8.5, 0), material=TEJA)
    almenas = Solid.box((0.6, 0.7, 0.55), (0, 7.2, 0), material=CAL).radial_array(12, 1.9)
    return (
        LevelPart("torre", base, cuerpo),
        LevelPart("corona", Solid.merge(friso, tejado, almenas), closed=False),
    )


def _portico():
    # Un arco de medio punto extruido con la bóveda orientada en Z.
    borde = [(-3.0, 0.0), (-2.5, 0.0)]
    borde.extend((2.5 * math.cos(t), 2.6 + 2.5 * math.sin(t)) for t in np.linspace(math.pi, 0, 21))
    borde.extend([(2.5, 0.0), (3.0, 0.0), (3.0, 5.6), (-3.0, 5.6)])
    arco = Solid.extrude(borde, 0.75, center_y=True, material=CAL).rotate_x(-math.pi / 2)
    return LevelGroup(
        "portico",
        (
            LevelPart("arco", arco, arco),
            LevelPart("clave", Solid.box((0.8, 1.0, 1.0), (0, 5.35, 0), material=ORO)),
        ),
        (0, 0, -7.5),
    )


def receta(semilla=25, detalle=2):
    """La semilla distribuye el bosque. El detalle sólo subdivide las lomas visibles."""
    if detalle not in (0, 1, 2):
        raise ValueError("detalle fuera del rango 0..2")
    azar = random.Random(semilla)
    puente = Solid.box((5, 0.45, 8), (0, -0.225, 7), material=TRONCO)
    balsa = Solid.box((4.0, 0.4, 6.0), (0, -0.2, 0), material=ORO)
    piezas = [
        _tramo("inicio", 11, 26, PASTO, HIERBA),
        LevelPart("puente", puente, puente),
        _tramo("hielo", -2, 3, HIELO, RESBALADIZO),
        _tramo("barro", -7, -2, BARRO, LODO),
        _tramo("paso", -12, -7, CAL),
        LevelGroup("transporte", (LevelPart("balsa", balsa, balsa, source=1),), (0, 0, -15)),
        _tramo("patio", -30, -18, PIEDRA),
        LevelPart("meta", Solid.box((4.8, 0.01, 0.4), (0, 0.006, -24), material=ORO)),
        _portico(),
        LevelPart("rio", Solid.box((45, 0.1, 7.4), (0, -1.35, 7), material=RIO)),
        LevelPart("foso", Solid.box((10, 0.1, 5.4), (0, -1.45, -15), material=RIO)),
    ]
    for nombre, x, color, tipo, parametro in (
        ("brasas", -3.8, LAVA, DANIO, 10),
        ("resorte", 3.8, ORO, IMPULSO, 9),
    ):
        placa = Solid.box((2, 0.12, 2), (x, 0.06, 15), material=color)
        piezas.append(LevelPart(nombre, placa, placa, tipo, parametro))
    for nombre, lado in (("izquierda", -1), ("derecha", 1)):
        piezas.append(LevelGroup("monte_" + nombre, (_relieve(lado, detalle),)))
        piezas.append(LevelGroup(nombre, _torre(), (lado * 5, 0, -8)))
        piezas.append(LevelGroup("fondo_" + nombre, _torre(), (lado * 5, 0, -27)))
        muro = Solid.box((0.8, 4.0, 18.0), (lado * 7, 2.0, -17), material=PIEDRA)
        piezas.append(LevelPart("muro_" + nombre, muro, muro))
        pared = Solid.box((0.6, 5.0, 4.0), (lado * 2.8, 2.5, -10), material=PIEDRA)
        piezas.append(LevelPart("sala_" + nombre, pared, pared))
        pretil = Solid.box((0.25, 0.85, 8.0), (lado * 2.35, 0.425, 7), material=CAL)
        piezas.append(LevelPart("pretil_" + nombre, pretil, pretil))
        for k in range(6):
            alto = 0.15 * (k + 1)
            peldaño = Solid.box(
                (2.0, alto, 0.6), (lado * 3.65, alto / 2, -20 - 0.6 * k), material=CAL
            )
            piezas.append(LevelPart(f"grada_{nombre}_{k}", peldaño, peldaño))
        for k in range(12):
            x = lado * azar.uniform(7.6, 9.4)
            z = azar.choice((azar.uniform(12.0, 24.0), azar.uniform(-27.0, 1.0)))
            h = azar.uniform(2.0, 4.2)
            tronco = Solid.cylinder(0.2, h * 0.55, 8, (0, h * 0.275, 0), material=TRONCO)
            copa = Solid.cone(0.95, h, 10, (0, h * 0.86, 0), material=PINO)
            piezas.append(
                LevelGroup(
                    f"arbol_{nombre}_{k}",
                    (
                        LevelPart("tronco", tronco, tronco),
                        LevelPart("copa", copa),
                    ),
                    (x, 0, z),
                )
            )
    techo = Solid.box((6.0, 0.5, 4.0), (0, 5.25, -10), material=TEJA)
    fondo = Solid.box((14.0, 4.0, 0.8), (0, 2.0, -29), material=PIEDRA)
    piezas.extend([LevelPart("techo", techo, techo), LevelPart("muralla", fondo, fondo)])
    piezas.extend(
        LevelPart(
            f"almena_{k}", Solid.box((0.7, 0.9, 0.8), (-6.0 + k * 1.1, 4.45, -29), material=CAL)
        )
        for k in range(12)
    )
    piezas.extend(
        LevelPart(
            f"tabla_{k}",
            Solid.box((4.4, 0.03, 0.44), (0, 0.015, 3.25 + 0.5 * k), material=BARRO),
        )
        for k in range(16)
    )
    return LevelGroup("valle", tuple(piezas))


def cocinar(semilla=25, detalle=2):
    return compile_level(receta(semilla, detalle), PALETA)


def cargar(datos=None):
    cuerpos = {key: (1 if key == "valle/transporte/balsa" else None) for key in INVENTARIO}
    nivel = load_level(DESTINO.read_bytes() if datos is None else datos, required_bodies=cuerpos)
    if len(nivel.movers) != 1 or nivel.movers[0].source != 1:
        raise ValueError("falta la balsa del valle")
    return nivel


def main():
    parser = argparse.ArgumentParser(description="Cocina el Valle del Arco")
    parser.add_argument("--png", type=Path)
    parser.add_argument("--salida", type=Path, default=DESTINO)
    args = parser.parse_args()
    datos = cocinar()
    nivel = cargar(datos)
    args.salida.write_bytes(datos)
    if args.png:
        args.png.write_bytes(
            render_quad_preview(nivel.preview_mesh(), size=960, materials=nivel.materials)
        )
    print(
        f"{len(datos)} B, {len(nivel.parts)} piezas, "
        f"{nivel.visual.triangle_count} triángulos visibles estáticos, "
        f"{nivel.collision.count} de colisión"
    )


if __name__ == "__main__":
    main()
