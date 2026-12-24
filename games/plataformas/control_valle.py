"""Controles de la partida manual del valle al cambiar de ventana."""

import math

from engine.platform import Key

DIRECCIONES = (Key.W, Key.A, Key.S, Key.D)
PRIORITARIAS = (Key.ESCAPE, Key.P, *DIRECCIONES)


class ControlManual:
    """Mantiene la pausa de seguridad hasta recibir un nuevo P en primer plano."""

    __slots__ = ("bloqueadas", "espera", "oculta", "sesion")

    def __init__(self, sesion):
        self.sesion = sesion
        self.oculta = False
        self.espera = False
        self.bloqueadas = set()

    def avanzar(self, estado, intervalo):
        if not math.isfinite(intervalo) or intervalo < 0:
            raise ValueError("el intervalo de la sesión debe ser finito y no negativo")
        sesion = self.sesion
        reloj = sesion.reloj
        antes_oculta = self.oculta
        self.oculta = not estado.focused or estado.iconified
        if self.oculta or antes_oculta or estado.interrupted:
            # Prioridad sobre P, R y el reinicio automático tras una caída.
            # También cubre una salida y vuelta dentro del mismo bombeo.
            self.espera = True
            sesion.salto_pendiente = False
            reloj.pause()
            reloj.advance(0.0)
            return 0
        if self.espera:
            if estado.just_pressed(Key.P):
                self.espera = False
                reloj.resume()
                self.bloqueadas.clear()
                for tecla in DIRECCIONES:
                    if estado.pressed(tecla):
                        self.bloqueadas.add(tecla)
            reloj.advance(0.0)
            return 0

        if self.bloqueadas:
            # Sólo se inhiben las direcciones que ya estaban pulsadas al
            # reanudar. Otra dirección nueva puede usarse inmediatamente.
            for tecla in DIRECCIONES:
                if not estado.pressed(tecla) or estado.just_released(tecla):
                    self.bloqueadas.discard(tecla)
            lateral = self.eje(estado, Key.A, Key.D)
            avance = self.eje(estado, Key.S, Key.W)
        else:
            lateral = estado.axis(Key.A, Key.D)
            avance = estado.axis(Key.S, Key.W)
        return sesion.avanzar(
            intervalo,
            lateral,
            avance,
            estado.just_pressed(Key.SPACE),
            pausa=estado.just_pressed(Key.P),
            reinicio=estado.just_pressed(Key.R),
        )

    def eje(self, estado, negativa, positiva):
        return float(positiva not in self.bloqueadas and estado.pressed(positiva)) - float(
            negativa not in self.bloqueadas and estado.pressed(negativa)
        )
