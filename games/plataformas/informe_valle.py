"""Comprobación opcional del cambio de ventana en una partida real del valle."""

import json
import time
from pathlib import Path

from engine.core import MAX_STEPS
from engine.platform import GamepadButton, Key


def foto(sesion):
    """Tomar valores, nunca vistas mutables, para cotejar la partida suspendida."""
    return (*foto_fisica(sesion.partida), sesion.reloj.sim_frame, sesion.reloj.dropped_steps)


def foto_fisica(p):
    return (
        p.pasos,
        p.pos,
        p.vel,
        p.vida,
        p.hitos,
        p.metros,
        p.transporte,
        p.apoyo,
        p.mundo.source_origin(1),
        tuple(p.mundo.support or ()),
        p.mundo.support_contacts,
        tuple(p.estadisticas.items()),
        p.camara.focus,
        p.camara.distance,
        p.camara.frames,
        p.camara.shortened_frames,
        p.camara.close_frames,
        tuple(p.camara.eye),
        tuple(p.camara.target),
        tuple(p.camara.forward),
        tuple(p.camara.up),
    )


class InformeManual:
    """Cuenta recorridos completos de ida y vuelta sin conservar eventos de teclado."""

    def __init__(self):
        self.ciclos = self.dibujos = self.ocultos = self.dibujos_ocultos = 0
        self.pasos = self.reinicios = self.interrupciones = 0
        self.pasos_lentos = self.pasos_sueltos = self.cambios_velocidad = 0
        self.marcas = self.retornos = 0
        self.referencia_marca = None
        self.con_referencia = self.reanudaciones = self.completadas = 0
        self.oculta = self.progreso_visible = self.por_ver = False
        self.avance_por_dibujar = self.ciclo_abierto = False
        self.inicio_inactivo = False
        self.congelada = None
        self.fallo = False
        self.con_mando = self.foco_pendiente = self.vuelta_start = False
        self.muestras_conectado = self.desconexiones = self.completadas_start = 0

    def registrar_ventana(self, sesion, estado):
        """Observar también el bombeo de cierre, sin contarlo como ciclo de juego."""
        oculta = not estado.focused or estado.iconified
        self.transicion = self.oculta or oculta or estado.interrupted
        if not self.oculta and (oculta or estado.interrupted):
            self.foco_pendiente = True
            self.interrupciones += 1
            if self.ciclos == 0:
                self.inicio_inactivo = True
            self.candidata = self.progreso_visible
            self.con_referencia += self.candidata
            if self.congelada is None:
                self.congelada = foto(sesion)
                self.escala_congelada = sesion.reloj.scale
            self.pausa_visible = self.por_ver = False
            self.progreso_visible = False
        self.oculta = oculta

    def antes(self, sesion, estado, mando=None):
        """Se observa la intención antes de que el juego pueda consumirla."""
        if self.ciclo_abierto:
            self.fallo = True
        self.ciclo_abierto = True
        self.registrar_ventana(sesion, estado)
        self.ciclos += 1
        self.anterior = sesion.partida
        self.inicio = self.anterior.pasos
        self.ciclo_previo = sesion.reloj.wall_frame
        self.ocultos += self.oculta
        tecla = estado.just_pressed(Key.P)
        paso = estado.just_pressed(Key.X)
        cambio = estado.just_pressed(Key.B)
        reiniciar = estado.just_pressed(Key.R)
        marcar = estado.just_pressed(Key.C)
        volver = estado.just_pressed(Key.Z)
        self.start = False
        if mando is not None:
            self.con_mando = True
            conectado = not self.oculta and mando.dispositivo.connected
            self.muestras_conectado += conectado
            # Cotejar las órdenes observadas con el dispositivo. Confiar en
            # las acciones ya filtradas ocultaría un fallo de asignación.
            if conectado and mando.listo:
                paso = paso or mando.flancos[GamepadButton.X]
                cambio = cambio or mando.flancos[GamepadButton.B]
                reiniciar = reiniciar or mando.flancos[GamepadButton.Y]
                marcar = marcar or mando.flancos[GamepadButton.LEFT_BUMPER]
                volver = volver or mando.flancos[GamepadButton.RIGHT_BUMPER]
                self.start = mando.flancos[GamepadButton.START] and not tecla
            if mando.desconexion:
                # Una desconexión también suspende. Nunca acredita un cambio de ventana.
                self.desconexiones += 1
                self.transicion = True
                self.por_ver = self.progreso_visible = False
                if self.congelada is None:
                    self.congelada = foto(sesion)
                    self.escala_congelada = sesion.reloj.scale
        self.orden = (tecla or self.start) and not self.transicion
        self.escala = sesion.reloj.scale
        self.pausada = sesion.reloj.paused
        self.descartes = sesion.reloj.dropped_steps
        self.marca_previa = sesion.marca
        self.borrar = self.congelada is None and reiniciar
        habilitado = self.congelada is None and not self.orden and not self.borrar
        self.espera_volver = habilitado and volver and self.marca_previa is not None
        self.espera_reinicio = self.borrar or (
            self.congelada is None
            and self.anterior.perdido
            and not self.pausada
            and not self.espera_volver
        )
        habilitado = habilitado and not self.espera_volver and not self.anterior.perdido
        self.espera_marcar = habilitado and marcar
        if self.espera_marcar:
            self.referencia_marca = foto_fisica(self.anterior), self.escala
        habilitado = habilitado and not self.espera_marcar
        self.espera_paso = habilitado and self.pausada and paso
        self.espera_cambio = habilitado and not self.pausada and cambio

    def comprobar_dibujo(self, sesion, pintor):
        """El último dibujo puede seguir en memoria aunque no haya uno nuevo."""
        nuevos = pintor.frames_dibujados - self.dibujos
        datos = pintor.ultimo_frame
        if nuevos not in (0, 1) or (
            nuevos and (datos is None or datos.draws <= 0 or datos.instances <= 0)
        ):
            self.fallo = True
        self.despues(sesion, nuevos == 1)

    def despues(self, sesion, dibujado):
        if not self.ciclo_abierto:
            self.fallo = True
        self.ciclo_abierto = False
        p = sesion.partida
        distinta = p is not self.anterior
        reinicio = distinta and not self.espera_volver
        if reinicio != self.espera_reinicio:
            self.fallo = True
        self.reinicios += reinicio
        # Cambiar de punto en la trayectoria no ejecuta pasos adicionales.
        pasos = 0 if distinta else p.pasos - self.inicio
        if not 0 <= pasos <= MAX_STEPS:
            self.fallo = True
            pasos = 0
        self.pasos += pasos
        self.dibujos += dibujado
        if self.espera_marcar or self.espera_volver:
            self.progreso_visible = self.por_ver = False
            self.marcas += self.espera_marcar
            self.retornos += self.espera_volver
            if (
                distinta != self.espera_volver
                or (sesion.marca is not self.marca_previa) != self.espera_marcar
                or sesion.marca is None
                or sesion.marca.paso != p.pasos
                or sesion.marca.escala != sesion.reloj.scale
                or not sesion.marca.cotejar(p, foto_fisica)
                or (foto_fisica(p), sesion.reloj.scale) != self.referencia_marca
                or not sesion.reloj.paused
                or sesion.salto_pendiente
                or sesion.reloj.dropped_steps != self.descartes
            ):
                self.fallo = True
        elif reinicio:
            self.progreso_visible = self.por_ver = False
            if self.borrar:
                self.referencia_marca = None
            if (
                p.pasos
                or sesion.reloj.scale != 1.0
                or sesion.reloj.paused
                or sesion.salto_pendiente
                or sesion.reloj.dropped_steps != self.descartes
                or self.espera_paso
                or self.espera_cambio
                or sesion.marca is not (None if self.borrar else self.marca_previa)
            ):
                self.fallo = True
        else:
            if self.borrar or sesion.marca is not self.marca_previa:
                self.fallo = True
            if self.congelada is None and (
                sesion.reloj.paused != (not self.pausada if self.orden else self.pausada)
                or (
                    self.orden
                    and (
                        pasos
                        or sesion.salto_pendiente
                        or sesion.reloj.dropped_steps != self.descartes
                    )
                )
            ):
                self.fallo = True
            if self.pausada:
                if pasos != int(self.espera_paso) or sesion.reloj.dropped_steps != self.descartes:
                    self.fallo = True
                if pasos:
                    self.pasos_sueltos += pasos
                    self.progreso_visible = False
                    if not sesion.reloj.paused or sesion.salto_pendiente:
                        self.fallo = True
            elif self.escala == 0.25:
                # B modifica el intervalo siguiente, nunca el que se acaba de medir.
                self.pasos_lentos += pasos
            cambio = sesion.reloj.scale != self.escala
            self.cambios_velocidad += cambio
            if cambio != self.espera_cambio or sesion.reloj.scale not in (0.25, 1.0):
                self.fallo = True
        if p.pasos != sesion.reloj.sim_frame or sesion.reloj.wall_frame != self.ciclo_previo + 1:
            self.fallo = True
        if self.oculta and dibujado:
            self.dibujos_ocultos += 1
            self.fallo = True

        if self.congelada is not None:
            self.avance_por_dibujar = False
            if (
                reinicio
                or sesion.salto_pendiente
                or foto(sesion) != self.congelada
                or sesion.reloj.scale != self.escala_congelada
            ):
                self.fallo = True
            if sesion.reloj.paused:
                if self.orden:
                    self.fallo = True
                if dibujado and not self.oculta:
                    self.pausa_visible = True
                return
            if not self.orden:
                self.fallo = True
            if self.foco_pendiente:
                self.reanudaciones += 1
                self.por_ver = self.pausa_visible and self.candidata
                self.vuelta_start = self.start
                self.foco_pendiente = False
            self.congelada = None
            return

        if sesion.reloj.paused or distinta:
            # Una segunda pausa antes de dibujar el progreso rompe la vuelta.
            self.avance_por_dibujar = self.por_ver = False
        elif pasos:
            # La superficie puede volver en un ciclo sin paso físico. La
            # postura que se muestra entonces sí contiene el avance anterior.
            self.avance_por_dibujar = True
        if dibujado and self.avance_por_dibujar:
            self.avance_por_dibujar = False
            self.progreso_visible = True
            if self.por_ver:
                self.completadas += 1
                self.completadas_start += self.vuelta_start
                self.por_ver = False

    @property
    def resultado(self):
        if self.fallo or self.ciclo_abierto:
            return "fallo"
        if (
            self.congelada is None
            and self.completadas
            == self.con_referencia
            == self.interrupciones - self.inicio_inactivo
            > 0
            and self.reanudaciones == self.interrupciones
            and (not self.con_mando or self.completadas_start > 0)
        ):
            return "comprobado"
        return "incompleto"

    def resumen(self, sesion, adaptador, salida):
        return {
            "prueba": "fase26_interrupciones",
            "resultado": self.resultado,
            "salida": salida,
            "adaptador": adaptador.name,
            "tipo": adaptador.adapter_type,
            "backend": adaptador.backend,
            "ciclos": self.ciclos,
            "dibujos": self.dibujos,
            "ciclos_en_segundo_plano": self.ocultos,
            "dibujos_en_segundo_plano": self.dibujos_ocultos,
            "pasos_totales": self.pasos,
            "pasos_en_camara_lenta": self.pasos_lentos,
            "pasos_en_pausa": self.pasos_sueltos,
            "cambios_de_velocidad": self.cambios_velocidad,
            "escala_final": sesion.reloj.scale,
            "pasos_descartados": sesion.reloj.dropped_steps,
            "reinicios": self.reinicios,
            "marcas_creadas": self.marcas,
            "vueltas_a_marca": self.retornos,
            "paso_marcado": None if sesion.marca is None else sesion.marca.paso,
            "interrupciones": self.interrupciones,
            "inicio_inactivo": self.inicio_inactivo,
            "con_progreso_previo": self.con_referencia,
            "reanudaciones": self.reanudaciones,
            "comprobaciones_completas": self.completadas,
            "mando_habilitado": self.con_mando,
            "muestras_con_mando_conectado": self.muestras_conectado,
            "desconexiones_de_mando": self.desconexiones,
            "vueltas_con_start": self.completadas_start,
        }

    def guardar(self, sesion, adaptador, salida):
        datos = self.resumen(sesion, adaptador, salida)
        destino = Path("build") / f"fase26-manual-{time.time_ns()}.json"
        destino.parent.mkdir(parents=True, exist_ok=True)
        with destino.open("x", encoding="utf-8") as archivo:
            json.dump(datos, archivo, indent=2, ensure_ascii=False)
        print(f"Cambio de ventana {datos['resultado']}. Informe en {destino.resolve()}")
        if self.con_mando:
            print(
                f"Mando conectado en {self.muestras_conectado} muestras, "
                f"{self.desconexiones} desconexiones, "
                f"{self.completadas_start} vueltas reanudadas con Start"
            )
