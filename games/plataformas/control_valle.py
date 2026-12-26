"""Controles de la partida manual del valle al cambiar de ventana."""

import math

from engine.platform import Key

DIRECCIONES = (Key.W, Key.A, Key.S, Key.D)
PRIORITARIAS = (Key.ESCAPE, Key.P, Key.R, Key.SPACE, Key.B, Key.X, Key.C, Key.Z, *DIRECCIONES)


class ControlManual:
    """Mantiene la pausa de seguridad hasta una nueva orden en primer plano."""

    __slots__ = ("bloqueadas", "espera", "mando", "oculta", "sesion")

    def __init__(self, sesion, *, mando=None):
        self.sesion = sesion
        self.mando = mando
        self.oculta = False
        self.espera = False
        self.bloqueadas = set()

    def avanzar(self, estado, intervalo, *, informe=None):
        if not math.isfinite(intervalo) or intervalo < 0:
            raise ValueError("el intervalo de la sesión debe ser finito y no negativo")
        sesion = self.sesion
        reloj = sesion.reloj
        mando = self.mando
        if mando is not None:
            mando.leer(estado)
        if informe is not None:
            informe.antes(sesion, estado, mando)
        pausa = estado.just_pressed(Key.P) or (mando is not None and mando.pausa)
        antes_oculta = self.oculta
        self.oculta = not estado.focused or estado.iconified
        if (
            self.oculta
            or antes_oculta
            or estado.interrupted
            or (mando is not None and mando.desconexion)
        ):
            # Prioridad sobre P, R y el reinicio automático tras una caída.
            # También cubre una salida y vuelta dentro del mismo bombeo.
            self.espera = True
            sesion.salto_pendiente = False
            sesion.reset_view_history()
            reloj.pause()
            reloj.advance(0.0)
            return 0
        if self.espera:
            if pausa:
                self.espera = False
                reloj.resume()
                if mando is not None:
                    mando.bloquear_direccion()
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
        salto = estado.just_pressed(Key.SPACE)
        reinicio = estado.just_pressed(Key.R)
        velocidad = estado.just_pressed(Key.B)
        paso = estado.just_pressed(Key.X)
        marcar = estado.just_pressed(Key.C)
        volver = estado.just_pressed(Key.Z)
        if mando is not None:
            if not lateral and not avance and not self.direccion_teclado(estado):
                lateral = mando.lateral
                avance = mando.avance
            salto = salto or mando.salto
            reinicio = reinicio or mando.reinicio
            velocidad = velocidad or mando.cambiar_velocidad
            paso = paso or mando.paso_unico
            marcar = marcar or mando.marcar
            volver = volver or mando.volver
        return sesion.avanzar(
            intervalo,
            lateral,
            avance,
            salto,
            pausa=pausa,
            reinicio=reinicio,
            cambiar_velocidad=velocidad,
            paso_unico=paso,
            marcar=marcar,
            volver=volver,
        )

    def direccion_teclado(self, estado):
        # Dos teclas opuestas también tienen prioridad sobre la palanca.
        for tecla in DIRECCIONES:  # noqa: SIM110 - sin generador por dibujo
            if tecla not in self.bloqueadas and estado.pressed(tecla):
                return True
        return False

    def eje(self, estado, negativa, positiva):
        return float(positiva not in self.bloqueadas and estado.pressed(positiva)) - float(
            negativa not in self.bloqueadas and estado.pressed(negativa)
        )
