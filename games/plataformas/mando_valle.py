"""Mando opcional de la partida manual. Una muestra por ciclo visible."""

import math

from engine.platform import GamepadAxis as Eje
from engine.platform import GamepadButton as Boton


class MandoValle:
    """Filtra las órdenes del mando antes de combinarlas con el teclado."""

    __slots__ = (
        "avance",
        "botones",
        "cambiar_velocidad",
        "desconexion",
        "direccion_bloqueada",
        "dispositivo",
        "ejes",
        "flancos",
        "lateral",
        "listo",
        "marcar",
        "neutro",
        "paso_unico",
        "pausa",
        "reinicio",
        "salto",
        "volver",
    )

    def __init__(self, mando):
        self.dispositivo = mando
        self.botones = memoryview(mando.buttons)
        self.flancos = memoryview(mando.press)
        self.ejes = memoryview(mando.axes)
        self.listo = self.direccion_bloqueada = self.desconexion = False
        self.neutro = True
        self.lateral = self.avance = 0.0
        self.salto = self.pausa = self.reinicio = False
        self.cambiar_velocidad = self.paso_unico = False
        self.marcar = self.volver = False

    def leer(self, estado):
        self.marcar = self.volver = False
        self.salto = self.pausa = self.reinicio = self.desconexion = False
        self.cambiar_velocidad = self.paso_unico = False
        self.lateral = self.avance = 0.0
        if estado.interrupted or not estado.focused or estado.iconified:
            self.listo = False
            if not estado.focused or estado.iconified:
                return
        conectado = self.dispositivo.connected
        self.dispositivo.update()
        if not self.dispositivo.connected:
            self.desconexion = conectado
            self.listo = False
            return

        x = self.ejes[Eje.LEFT_X]
        y = -self.ejes[Eje.LEFT_Y]
        if not math.isfinite(x) or not math.isfinite(y):
            self.listo = False
            return
        # El borde radial de 0,18 puede dejar un residuo float32 de 8,72e-9.
        if x * x + y * y < 1e-14:
            x = y = 0.0
        botones = self.botones
        izquierda = botones[Boton.DPAD_LEFT]
        derecha = botones[Boton.DPAD_RIGHT]
        arriba = botones[Boton.DPAD_UP]
        abajo = botones[Boton.DPAD_DOWN]
        cruceta = izquierda or derecha or arriba or abajo
        self.neutro = not (cruceta or x or y)
        if not self.listo:
            # Reconectar con Start pulsado produce un flanco en el motor.
            # Ni ese flanco ni un eje retenido son órdenes nuevas del jugador.
            self.listo = self.neutro and not (
                botones[Boton.A]
                or botones[Boton.START]
                or botones[Boton.Y]
                or botones[Boton.B]
                or botones[Boton.X]
                or botones[Boton.LEFT_BUMPER]
                or botones[Boton.RIGHT_BUMPER]
            )
            self.direccion_bloqueada = False
            return

        self.salto = self.flancos[Boton.A]
        self.pausa = self.flancos[Boton.START]
        self.reinicio = self.flancos[Boton.Y]
        self.cambiar_velocidad = self.flancos[Boton.B]
        self.paso_unico = self.flancos[Boton.X]
        self.marcar = self.flancos[Boton.LEFT_BUMPER]
        self.volver = self.flancos[Boton.RIGHT_BUMPER]
        if self.direccion_bloqueada:
            self.direccion_bloqueada = not self.neutro
        elif cruceta:
            self.lateral = derecha - izquierda
            self.avance = arriba - abajo
        else:
            self.lateral = x
            self.avance = y

    def bloquear_direccion(self):
        """Esperar el centro tras reanudar aunque haya direcciones opuestas."""
        self.direccion_bloqueada = not self.neutro
