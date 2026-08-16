"""Configuración de pytest.

Los tests ``gpu``/``window`` requieren adaptador o escritorio reales; se
saltan salvo que se pida explícitamente con ``--hardware`` (CI headless los
omite, la máquina de desarrollo los ejecuta).
"""

import pytest


def entrar_en_sesion(link, srv, conexion, address, *, tick: int = 0):
    """El handshake del 58 entero: saludo, sesión emitida y retorno de ruta probado.

    Vive aquí y no copiado en veinte tests porque **es la secuencia del
    protocolo, no la del test**.

    Desde que el servidor exige probar el retorno de ruta antes de mandar estado
    —lo que separa 13.485,6× de amplificación de 1×— entrar cuesta una vuelta
    más que antes: el saludo va con `connection_id = 0`, el servidor contesta con
    la sesión **a la dirección que la pidió**, y hasta que algo vuelve con ese
    identificador la sesión no recibe nada. Un tercero que falsifique la
    dirección de una víctima recibe el saludo de vuelta y se queda ahí.

    Devuelve la sesión del servidor.
    """
    for d in conexion.send(b"hola"):
        link.send(address, srv.address, d, tick=tick)
    link.pump(tick)  # el servidor abre la sesión y contesta
    link.pump(tick)  # el saludo llega al otro extremo
    if not conexion.connection_id:
        # El extremo de este lado no es un `Client` y no adopta solo: se le da lo
        # que el saludo traía. Es atajo de arnés, y por eso los tests de N3 y N4
        # **no lo usan**: allí el identificador tiene que viajar por el cable.
        sesion = srv.session(address)
        if sesion is not None:
            conexion.connection_id = sesion.connection_id
    for d in conexion.send(b""):
        link.send(address, srv.address, d, tick=tick)
    link.pump(tick)  # el servidor da la ruta por probada
    return srv.session_by_id(conexion.connection_id)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--hardware",
        action="store_true",
        default=False,
        help="ejecuta también los tests marcados gpu/window (requieren GPU y escritorio)",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--hardware"):
        return
    skip = pytest.mark.skip(reason="requiere hardware; ejecutar con --hardware")
    for item in items:
        if "gpu" in item.keywords or "window" in item.keywords:
            item.add_marker(skip)
