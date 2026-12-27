"""Editor de niveles con vista 3D y grafo de acciones. Ejecutar como módulo."""

import argparse
from dataclasses import replace
from pathlib import Path

import numpy as np

from engine.assets import write_scene
from engine.geometry import SceneDocument, SceneObject, load_level
from engine.render import (
    LevelFeature,
    MaterialTable,
    RenderFeature,
    TextOverlayFeature,
    look_to,
    perspective,
    register_gltf_materials,
)
from engine.ui import Ui, Widget, draw


def example_scene():
    document = SceneDocument()
    document.add(SceneObject("Base", "box", (0, 0, 0), (6, 1, 5)))
    document.add(SceneObject("Pilar", "column", (1, 1.5, 0), (1, 2, 1)))
    first = document.action("move", "Pilar", (-1, 0, 0))
    second = document.action("resize", "Pilar", (1, 3, 1))
    document.connect(first, second)
    return document


def export_scene(document, path):
    path = Path(path)
    if path.suffix.lower() != ".json":
        raise ValueError("usa un documento .json")
    data = document.compile()
    path.with_suffix(".glb").write_bytes(data)
    path.with_suffix(".png").write_bytes(document.preview())
    write_scene(path.with_suffix(".zones"), (data,))


class _Preview(RenderFeature):
    def __init__(self, gfx, document):
        self.gfx = gfx
        self.document = document
        self.level = None
        self.table = None

    def build(self, world, destination):
        self.destination = destination
        self.refresh(self.document)

    def refresh(self, document):
        loaded = load_level(document.compile())
        table = MaterialTable(self.gfx)
        try:
            slots = register_gltf_materials(
                table, loaded.materials, used=loaded.visual.materials_used
            )
            level = LevelFeature(self.gfx, loaded.visual, table, slots)
            level.build(None, self.destination)
            self.close()
            self.level = level
            self.table = table
        except BaseException:
            table.close()
            raise
        self.resize(*self.gfx.surface_size)

    def resize(self, width, height):
        if self.level is None or not width or not height:
            return
        eye = np.array([7, 7, 10], dtype=np.float32)
        view = look_to(eye, np.array([0, 1, 0]) - eye, np.array([0, 1, 0]))
        self.level.set_camera(view @ perspective(1.04, width / height, 0.1, 100))

    def extract(self, frame):
        return self.level.extract(frame)

    def render(self, render_pass):
        self.level.render(render_pass)

    def close(self):
        if self.level is not None:
            self.level.close()
            self.table.close()
            self.level = self.table = None


class LevelEditor:
    """La misma superficie de comandos admite teclado, ratón y pruebas sin GPU."""

    def __init__(self, path):
        self.path = Path(path)
        if self.path.suffix.lower() != ".json":
            raise ValueError("usa un documento .json")
        self.document = SceneDocument.load(path) if self.path.exists() else example_scene()
        self.selected = 0
        self.origin = None
        self.node = 0
        self.ui = Ui()
        self.status = "LISTO"
        self.refresh_controls()

    def refresh_controls(self):
        ui = self.ui
        ui.clear()

        def button(x, y, title, command, width=220):
            ui.add(Widget.create(x=x, y=y, width=width, height=32, label=title, command=command))

        names = list(self.document.objects)
        self.selected %= max(1, len(names))
        self.name = names[self.selected] if names else ""
        button(18, 50, "OBJ " + self.name, "select")
        button(18, 88, "CAJA", "box", 104)
        button(130, 88, "PILAR", "column", 108)
        values = self.document.objects[self.name].center if names else (0, 0, 0)
        self.fields = []
        for index, value in enumerate(values):
            self.fields.append(
                ui.add(
                    Widget.create(
                        x=18 + index * 75,
                        y=158,
                        width=70,
                        height=32,
                        editable=True,
                        label=str(value),
                        max_length=32,
                    )
                )
            )
        for index, (label, command) in enumerate(
            (
                ("POSICION", "place"),
                ("DIMENSIONES", "size"),
                ("BORRAR OBJ", "remove"),
                ("NODO MOVER", "move"),
                ("NODO ESCALA", "resize"),
                ("GUARDAR", "save"),
                ("ABRIR", "open"),
                ("EXPORTAR", "export"),
            )
        ):
            button(18, 202 + index * 39, label, command)

        nodes = self.document.nodes
        self.node %= max(1, len(nodes))
        offset = max(0, min(self.node - 3, len(nodes) - 7))
        for index, node in enumerate(nodes[offset : offset + 7], start=offset):
            selected = "|" if index == self.node else " "
            action = "M" if node.operation == "move" else "E"
            target = node.next_node if node.next_node is not None else "FIN"
            button(
                738,
                50 + (index - offset) * 48,
                f"{selected}{index} {action} {node.target} A {target}",
                f"node{index}",
                262,
            )
        for index, (label, command) in enumerate(
            (
                ("SIGUIENTE", "next"),
                ("CONECTAR", "connect"),
                ("DESCONECTAR", "unlink"),
                ("LIMPIAR GRAFO", "clear"),
                ("EJECUTAR DESDE 0", "run"),
            )
        ):
            button(738, 401 + index * 39, label, command, 262)
        ui.move_focus()

    def execute(self, command):
        doc = self.document
        if not command:
            return False
        changed = False
        if command == "select":
            self.selected += 1
        elif command in ("box", "column"):
            number = 1
            while f"Obj{number}" in doc.objects:
                number += 1
            doc.add(SceneObject(f"Obj{number}", command, (0, 1, 0), (1, 1, 1)))
            self.selected = len(doc.objects) - 1
            changed = True
        elif command in ("place", "size", "move", "resize"):
            vector = tuple(float(self.ui.text(index)) for index in self.fields)
            if command in ("move", "resize"):
                self.node = doc.action(command, self.name, vector)
            else:
                item = doc.objects[self.name]
                doc.objects[self.name] = (
                    replace(item, center=vector)
                    if command == "place"
                    else replace(item, size=vector)
                )
                changed = True
        elif command == "remove":
            if len(doc.objects) <= 1:
                raise ValueError("conserva al menos un objeto")
            doc.remove(self.name)
            changed = True
        elif command.startswith("node"):
            self.node = int(command[4:])
            if self.origin is not None:
                doc.connect(self.origin, self.node)
                self.origin = None
        elif command == "next":
            self.node += 1
        elif command == "connect":
            if not doc.nodes:
                raise ValueError("añade un nodo")
            if self.origin is None:
                self.origin = self.node
            else:
                doc.connect(self.origin, self.node)
                self.origin = None
        elif command == "unlink":
            doc.connect(self.node, None)
            self.origin = None
        elif command == "clear":
            doc.nodes.clear()
            self.origin = None
        elif command == "run":
            doc.run()
            changed = True
        elif command == "save":
            doc.save(self.path)
        elif command == "open":
            self.document = SceneDocument.load(self.path)
            self.origin = None
            changed = True
        elif command == "export":
            export_scene(doc, self.path)
        else:
            raise ValueError("comando desconocido")
        self.refresh_controls()
        self.status = "ELIGE DESTINO" if self.origin is not None else "LISTO"
        return changed


def run_window(editor, frames=None):
    from engine.platform import Gamepad, Key, MouseButton, WindowConfig
    from engine.runtime import Engine

    engine = Engine(
        window_config=WindowConfig(title="Arco | Editor", width=1024, height=680, resizable=False)
    )
    try:
        preview = _Preview(engine.gfx, editor.document)
        overlay = TextOverlayFeature.for_surface(engine.gfx, width=1024, height=680, px_em=15)
        engine.add_feature(preview)
        engine.add_feature(overlay)
        pad = Gamepad()

        def update(context, dt):
            state = context.input_state
            if state.just_pressed(Key.ESCAPE):
                context.app.request_stop()
                return
            pad.update()
            command = editor.ui.update(state, pad)
            if (
                state.focused
                and not state.interrupted
                and state.button_just_pressed(MouseButton.LEFT)
            ):
                command = editor.ui.click(*state.mouse)
            if command:
                try:
                    if editor.execute(command):
                        preview.refresh(editor.document)
                except (OSError, ValueError, TypeError, KeyError) as error:
                    editor.origin = None
                    editor.status = "ERROR " + str(error)[:55]
            overlay.clear()
            draw(editor.ui, overlay, margin=13)
            overlay.label(18, 18, "NIVEL")
            overlay.label(18, 131, "X      Y      Z")
            overlay.label(738, 18, "GRAFO   M MOVER  E ESCALA")
            overlay.label(18, 622, editor.status)
            overlay.label(18, 650, "TAB FOCO   ENTER ACEPTAR   ESC SALIR")

        engine.run(frames, update=update)
    finally:
        engine.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archivo", dest="path", type=Path, default=Path("scene.json"))
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--frames", type=int)
    args = parser.parse_args()
    editor = LevelEditor(args.path)
    if args.headless:
        if not args.path.exists():
            editor.execute("save")
        editor.execute("open")
        editor.execute("run")
        editor.execute("export")
        print(f"Escena exportada con {len(editor.document.objects)} objetos en {args.path.parent}")
    else:
        run_window(editor, args.frames)


if __name__ == "__main__":
    main()
