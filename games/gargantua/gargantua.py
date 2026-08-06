"""Gargantua — lente gravitatoria de Schwarzschild (el demo, no el motor).

Solo usa API pública de `engine`. Las dos piezas reutilizables —el pase de
pantalla completa y el upscale— viven en `engine.render.fullscreen`; aquí está
la física.

**La configuración es un PAR, no un número de pasos.** El panel de diseño midió
que con φ_max fijo el número de pasos no mueve la geometría entre 64 y 4096
(tres cifras), mientras que con dφ congelado φ_max la mueve **cuatro órdenes de
magnitud**, y que a presupuesto fijo el error **no es monótono** en φ_max: el
óptimo depende de N. Por eso `PASOS` y `PHI_MAX` se declaran juntos y todo
informe que publique uno publica el otro.

La causa de que φ_max mande es física: los rayos casi críticos se enrollan del
orden de 10 rad cerca de la esfera de fotones antes de decidirse, y un
presupuesto de φ corto los declara «vivos» y los manda al fondo estelar.
"""

import math

import numpy as np

from engine.ecs import World
from engine.render import FullscreenPass, OffscreenTarget, RenderFeature, Upscale
from engine.rhi import (
    Binding,
    BindingType,
    BufferUsage,
    CompareFunction,
    DepthState,
    Frame,
    RenderPass,
    ShaderStage,
    TextureFormat,
)

# --- configuración normativa (el PAR, §4.1b del diseño) ----------------------

RS = 1.0
PASOS = 128
PHI_MAX = 4.8 * math.pi
R_IN = 3.0 * RS  # ISCO de Schwarzschild
R_OUT = 14.0 * RS
R_FAR = 200.0 * RS  # más allá, se considera escapado
DISTANCIA_CAMARA = 30.0 * RS  # criterio A: fijada, ver §5.2 del diseño
FOV_ESCALA = 0.30

# Sombra teórica: b_crit = (3√3/2)·r_s. Es el número contra el que mide el
# criterio A, y no es un ajuste: es geometría cerrada.
SOMBRA_TEORICA_RS = 3.0 * math.sqrt(3.0) / 2.0  # 2.598076211...

# --- modos de sabotaje (criterio G) ------------------------------------------
#
# Viven en el shader como uniforms y no en una copia del shader, porque un
# sabotaje que se siembra editando el código bajo prueba acaba probando el
# código editado. Son tres, y las tres son obligatorias:
SANO = 0
SIN_CURVATURA = 1  # (i)  quita el término (3/2)·r_s·u²: la sombra colapsa a 1,0 r_s
DOPPLER_INVERTIDO = 2  # (ii) voltea el sentido de rotación del disco
SOMBRA_PINTADA = 3  # (iii) sustituye el raymarch por un test de radio en pantalla

WGSL_FS = """
struct P {
  cam:   vec4f,   // xyz = posicion de camara, w = r_s
  right: vec4f,   // xyz = eje derecho de imagen, w = aspecto
  up:    vec4f,   // xyz = eje arriba de imagen
  fwd:   vec4f,   // xyz = direccion de vista
  cfg:   vec4f,   // x = N, y = phi_max, z = r_in, w = r_out
  disco: vec4f,   // x = sentido, y = curvatura, z = exposicion, w = r_far
  extra: vec4f,   // x = pintada, y = radio pintado, z = tiempo, w = libre
};
@group(0) @binding(0) var<uniform> p: P;

const PI: f32 = 3.141592653589793;
// Aceleracion del reloj del disco. NO es fisica y por eso tiene nombre.
const VEL_DISCO: f32 = 9.0;

// Fondo estelar procedural. Determinista y sin assets.
//
// NOTA para el criterio H2: este hash usa `sin` de argumento grande, cuya
// precisión la especificación de WGSL no fija — es propiedad del compilador del
// driver. Por eso H2 se enuncia sobre el estadistico del criterio A y con
// tolerancia de 1 LSB, y NO bit a bit.
fn hash31(p: vec3f) -> f32 {
  return fract(sin(dot(p, vec3f(12.9898, 78.233, 37.719))) * 43758.5453);
}

// Una capa de estrellas: celdas de tamano `escala`, y solo las que pasan el
// umbral encienden. El color va por temperatura, que es lo que hace que un
// campo estelar no parezca sal sobre papel negro.
fn capa_estrellas(d: vec3f, escala: f32, umbral: f32, brillo: f32) -> vec3f {
  let celda = floor(d * escala);
  let h = hash31(celda);
  if (h < umbral) { return vec3f(0.0); }
  let t = (h - umbral) / max(1.0 - umbral, 1e-6);
  let i = pow(t, 14.0) * brillo;
  let calida = vec3f(1.0, 0.80, 0.58);
  let fria = vec3f(0.70, 0.82, 1.0);
  return mix(calida, fria, hash31(celda + vec3f(11.0, 3.0, 7.0))) * i;
}

fn estrellas(d: vec3f) -> vec3f {
  // Tres densidades: pocas brillantes, muchas debiles, y un polvo fino que
  // llena los huecos. Con una sola capa el cielo se ve regular y falso.
  var c = capa_estrellas(d, 90.0, 0.9955, 3.4);
  c += capa_estrellas(d, 260.0, 0.9930, 1.5);
  c += capa_estrellas(d, 700.0, 0.9970, 0.9);

  // Banda galactica con polvo. Cuatro octavas en vez de una: una sola onda se
  // lee como un degradado, y lo que hace que parezca polvo son los filamentos
  // de escalas distintas superpuestos.
  let eje = normalize(vec3f(0.33, 0.86, -0.39));
  let fuera = abs(dot(d, eje));
  let banda = exp(-fuera * fuera * 30.0);
  var neb = 0.55 * sin(d.x * 6.0 + d.z * 3.5) * sin(d.y * 5.0 - d.x * 2.5);
  neb += 0.28 * sin(d.z * 13.0 - d.y * 9.0) * sin(d.x * 11.0 + d.y * 7.0);
  neb += 0.12 * sin(d.y * 27.0 + d.x * 19.0) * sin(d.z * 23.0 - d.x * 17.0);
  neb += 0.05 * sin(d.x * 53.0 - d.z * 41.0);
  let nubes = clamp(0.5 + 0.5 * neb, 0.0, 1.0);
  // Las bandas oscuras de polvo son parte de lo que hace reconocible una via
  // lactea: se restan, no se suman.
  let polvo = smoothstep(0.25, 0.75, nubes);
  c += vec3f(0.019, 0.017, 0.026) * banda * polvo;
  c += vec3f(0.004, 0.005, 0.010) * banda * (1.0 - polvo) * 0.4;

  // SUELO DEL CIELO. El espacio tiene que verse NEGRO, no gris, pero no puede
  // ser cero: el criterio A distingue sombra de cielo por luminancia, y con el
  // cielo en negro puro la region «negra» se come la imagen (+419 % medido).
  // 0,0034 lineal son ~12/255 codificados, contra el umbral de 8 del estimador:
  // casi negro a la vista, y con margen suficiente para el aparato. El margen
  // es de 4/255 y por eso el guardian de borde sigue siendo obligatorio.
  return c + vec3f(0.0034, 0.0036, 0.0052);
}

// Rampa de color por temperatura. NO es un Planck espectral: §6 del diseño
// renuncia al renderer espectral, y el criterio B2 se define sobre g^4
// bolometrico, que es lo que el sabotaje necesita. Lo que esta rampa conserva
// es el orden: mas caliente, mas azul.
fn cuerpo_negro(t: f32) -> vec3f {
  let x = clamp(t, 0.0, 1.6);
  return vec3f(
    clamp(1.35 * x, 0.0, 1.0),
    clamp(1.05 * x * x, 0.0, 1.0),
    clamp(0.75 * x * x * x, 0.0, 1.0)
  );
}

// Brillo observado del disco en el punto de cruce.
//
// Emisividad de Shakura-Sunyaev CON la condicion de borde de par nulo:
//     I_em ∝ (1 − √(r_in/r)) / r³
// El maximo cae en (49/36)·r_in ≈ 4,08 r_s, NO pegado al borde interior. Usar
// (r_in/r)^0,75 como brillo —que es el perfil de TEMPERATURA elevado como si
// fuera flujo— sube el disco exterior 3,8x a r=14 r_s, y un disco exterior
// sobrebrillante recorta la region negra justo donde mide el criterio A.
//
// Corrimiento total, con beaming:
//     g = √(1 − 3M/r) / (1 − Ω·b)     Ω = ±√(M/r³)     I_obs = g⁴·I_em
// `b` es el momento angular del foton por unidad de energia PROYECTADO SOBRE EL
// EJE DEL DISCO, con signo. Sin el signo no hay beaming: el factor √(1−r_s/r)
// que parece un `g` incompleto es en realidad el `g` de un emisor EN REPOSO, y
// da contraste 1,00x donde la fisica da 81x en la ISCO.
fn disco_color(
  r: f32, rs: f32, b_eje: f32, sentido: f32, expo: f32, r_in: f32,
  psi: f32, tiempo: f32
) -> vec3f {
  let M = 0.5 * rs;
  let em = max(1.0 - sqrt(r_in / r), 0.0) / (r * r * r);
  let rp = (49.0 / 36.0) * r_in;
  let em_max = (1.0 / 7.0) / (rp * rp * rp);
  let i_em = em / em_max;

  let omega = sentido * sqrt(M / (r * r * r));

  // ROTACION DIFERENCIAL. El patron de brillo no gira rigido: viaja CON el
  // fluido, y el fluido orbita a la velocidad kepleriana local. Como
  // Omega ~ r^-3/2, el borde interior da vueltas mucho mas deprisa que el
  // exterior y el patron se cizalla en espiral solo. Eso es lo que hace que un
  // disco de acrecion parezca un disco de acrecion y no un anillo pintado.
  //
  // `VEL_DISCO` es una aceleracion NO FISICA del reloj, declarada: con el
  // tiempo real este disco tarda minutos en dar una vuelta y en pantalla
  // parece congelado.
  let psi_fluido = psi - omega * tiempo * VEL_DISCO;
  let filamentos =
      sin(3.0 * psi_fluido + 9.0 / sqrt(r))
    * sin(5.0 * psi_fluido - 13.0 / r + 1.7)
    + 0.6 * sin(11.0 * psi_fluido + 4.0 / sqrt(r) - 0.9);
  let turbulencia = 0.72 + 0.28 * clamp(filamentos, -1.0, 1.0);

  let g_num = sqrt(max(1.0 - 3.0 * M / r, 1e-6));
  let g = g_num / max(1.0 - omega * b_eje, 1e-3);
  let g2 = g * g;
  let i_obs = g2 * g2 * i_em * turbulencia;
  let t_obs = g * pow(max(i_em, 1e-8), 0.25);
  return cuerpo_negro(t_obs) * i_obs * expo;
}

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
  let rs = p.cam.w;
  let aspecto = p.right.w;
  let uv = vec2f(in.uv.x * aspecto, in.uv.y);

  // SABOTAJE (iii): sombra pintada. Ni raymarch ni curvatura: un test de radio.
  // El criterio A NO PUEDE cazarla por construccion —mide el radio de un disco
  // negro y aqui hay un disco negro del tamano correcto— y por eso existe B1.
  if (p.extra.x > 0.5) {
    if (length(uv) < p.extra.y) { return vec4f(0.0, 0.0, 0.0, 1.0); }
    let d = normalize(p.fwd.xyz + p.right.xyz * uv.x + p.up.xyz * uv.y);
    return vec4f(estrellas(d), 1.0);
  }

  let dir = normalize(p.fwd.xyz + p.right.xyz * uv.x + p.up.xyz * uv.y);
  let C = p.cam.xyz;
  let r0 = length(C);

  // El rayo vive en el plano que contienen C y dir: Schwarzschild es
  // esfericamente simetrico, asi que se integra una ODE de 2 variables en vez
  // de las cuatro coordenadas.
  let nv = cross(C, dir);
  let nl = length(nv);
  if (nl < 1e-7) {
    // Rayo radial: o cae recto o escapa recto. No hay plano que definir.
    let cae = dot(dir, C) < 0.0;
    if (cae) { return vec4f(0.0, 0.0, 0.0, 1.0); }
    return vec4f(estrellas(dir), 1.0);
  }
  let nhat = nv / nl;
  let b1 = C / r0;
  let b2 = normalize(cross(nhat, b1));

  let cr = dot(dir, b1);
  let ct = dot(dir, b2);
  var u = 1.0 / r0;
  // EL FACTOR DE LA TETRADA. `dir` se construye en una base cartesiana
  // euclidea, o sea que (cr, ct) son las componentes en el marco ORTONORMAL DEL
  // OBSERVADOR ESTATICO, no en la base de coordenadas. La base del observador
  // tiene e_r = sqrt(1 - rs/r) * d/dr, asi que la componente radial lleva ese
  // factor al pasar a coordenadas.
  //
  // Sin el, el shader conservaba b = D*sin(t)/sqrt(1 - (rs/D)*sin^2(t)) en vez
  // de b = D*sin(t)/sqrt(1 - rs/D): la sombra salia +1,70 % pequena a D=30 y
  // +5,17 % a D=10. La revision adversarial lo encontro porque el conversor de
  // pixeles COMPARTIA el error y publicaba -0,0000 % por construccion.
  var du = -cr * sqrt(max(1.0 - rs / r0, 1e-9)) / (r0 * ct);

  // Invariante de la ODE: b² = 1/(du² + u² − r_s·u³). Es constante a lo largo
  // del rayo, asi que se calcula UNA vez.
  let inv = du * du + u * u - rs * u * u * u;
  let b = inverseSqrt(max(inv, 1e-12));
  // Proyeccion sobre el eje del disco (+y): es lo que entra en el Doppler.
  let b_eje = b * nhat.y;

  let N = i32(p.cfg.x);
  let h = p.cfg.y / f32(N);
  let r_in = p.cfg.z;
  let r_out = p.cfg.w;
  let u_far = 1.0 / p.disco.w;
  let curv = p.disco.y;
  let sentido = p.disco.x;

  // CRUCE DEL DISCO EN FORMA CERRADA. El plano del disco es y=0 y en el plano
  // del rayo y(φ) = (cos φ·b1y + sin φ·b2y)/u con u>0 siempre, luego el cruce
  // es exactamente la raiz del numerador: φ_c = atan2(−b1y, b2y) + nπ.
  //
  // Un `atan2` por RAYO, fuera del bucle. Evaluar el radio en el extremo del
  // paso —lo natural— clasifica mal el 4,28 % de los pixeles a N=64 con |dr|/r
  // p90 = 140 %; interpolado, 4 pixeles de 57.600 con p90 = 0,001 %. El cruce
  // interpolado a 64 pasos bate al extremo de paso a 1.024.
  let denom = abs(b1.y) + abs(b2.y);
  let phi_c0 = atan2(-b1.y, b2.y);

  var phi = 0.0;
  var color = vec3f(0.0);
  var resuelto = false;

  for (var i = 0; i < N; i = i + 1) {
    // RK4 sobre u'' = curv·1.5·rs·u² − u. El factor `curv` ES la relatividad
    // general: a cero sale la linea recta de Newton, y ese es el sabotaje (i).
    let k1u = du;
    let k1d = curv * 1.5 * rs * u * u - u;
    let u2 = u + 0.5 * h * k1u;
    let k2u = du + 0.5 * h * k1d;
    let k2d = curv * 1.5 * rs * u2 * u2 - u2;
    let u3 = u + 0.5 * h * k2u;
    let k3u = du + 0.5 * h * k2d;
    let k3d = curv * 1.5 * rs * u3 * u3 - u3;
    let u4 = u + h * k3u;
    let k4u = du + h * k3d;
    let k4d = curv * 1.5 * rs * u4 * u4 - u4;

    let un = u + (h / 6.0) * (k1u + 2.0 * k2u + 2.0 * k3u + k4u);
    let dun = du + (h / 6.0) * (k1d + 2.0 * k2d + 2.0 * k3d + k4d);
    let phin = phi + h;

    // El disco PRIMERO: su cruce es exacto y el de captura no. Con dφ = 0,118
    // rad la ambiguedad es despreciable, y si el rayo se esta cayendo el propio
    // r_in descarta el cruce.
    if (denom > 1e-7) {
      let k = floor((phi - phi_c0) / PI) + 1.0;
      let phic = phi_c0 + k * PI;
      if (phic > phi && phic <= phin) {
        let t = (phic - phi) / h;
        let t2 = t * t;
        let t3 = t2 * t;
        // Hermite cubico de u, con u y du ya disponibles en los dos extremos.
        let uc = (2.0 * t3 - 3.0 * t2 + 1.0) * u
               + (t3 - 2.0 * t2 + t) * h * du
               + (-2.0 * t3 + 3.0 * t2) * un
               + (t3 - t2) * h * dun;
        if (uc > 0.0) {
          let rc = 1.0 / uc;
          if (rc > r_in && rc < r_out) {
            // Azimut del punto de cruce EN EL PLANO DEL DISCO, que es donde
            // vive el patron. No es phi: phi va en el plano del rayo.
            let pc = (cos(phic) * b1 + sin(phic) * b2) / uc;
            let psi = atan2(pc.z, pc.x);
            color = disco_color(rc, rs, b_eje, sentido, p.disco.z, r_in, psi, p.extra.z);
            resuelto = true;
            break;
          }
        }
      }
    }

    if (un >= 1.0 / rs) {
      color = vec3f(0.0, 0.0, 0.0);   // capturado: la sombra
      resuelto = true;
      break;
    }
    if (un <= u_far || un <= 0.0) {
      // Escapa. La direccion asintotica de un rayo que se va al infinito es la
      // RADIAL, no la diferencia finita entre dos pasos: a paso grueso esa
      // diferencia es ruido.
      let uu = select(un, u, un <= 0.0);
      let pos = (cos(phin) * b1 + sin(phin) * b2) / max(uu, 1e-9);
      color = estrellas(normalize(pos));
      resuelto = true;
      break;
    }

    u = un;
    du = dun;
    phi = phin;
  }

  if (!resuelto) {
    // Se agoto el presupuesto de φ cerca de la esfera de fotones. El signo de
    // du decide: u creciendo es r decreciendo, o sea cayendo.
    if (du > 0.0) {
      color = vec3f(0.0, 0.0, 0.0);
    } else {
      let pos = (cos(phi) * b1 + sin(phi) * b2) / max(u, 1e-9);
      color = estrellas(normalize(pos));
    }
  }
  // Gamma. No es cosmetica: el criterio A deriva su umbral de negro del suelo
  // del cielo CODIFICADO, y sin gamma ese suelo baja a 2-4/255 y la inundacion
  // del estimador se come la imagen entera (+419 % medido).
  // SIN gamma manual: el target es sRGB y la codifica el hardware.
  return vec4f(max(color, vec3f(0.0)), 1.0);
}
"""


class GargantuaFeature(RenderFeature):
    """Raymarch offscreen en `extract()`, upscale en el pase de escena.

    El raymarch abre **su propio pase** por dos razones medidas: el escalado de
    resolución lo exige (`RenderPass` no expone `set_viewport`) y así lleva
    timestamp propio, que es lo que el criterio C necesita para publicar el
    tiempo de GPU **por pase**.
    """

    __slots__ = (
        "_alto",
        "_ancho",
        "_color_format",
        "_datos",
        "_gfx",
        "_pase",
        "_target",
        "_ub",
        "_upscale",
        "exposicion",
        "fraccion",
        "modo",
        "pasos",
        "phi_max",
        "sentido",
        "tiempo",
        "vel_orbita",
    )

    def __init__(
        self,
        gfx,
        *,
        ancho: int,
        alto: int,
        fraccion: float = 1.0,
        pasos: int = PASOS,
        phi_max: float = PHI_MAX,
        exposicion: float = 1.0,
        modo: int = SANO,
        sentido: float = 1.0,
    ) -> None:
        self._gfx = gfx
        self._ancho = ancho
        self._alto = alto
        self.fraccion = fraccion
        self.pasos = pasos
        self.phi_max = phi_max
        self.exposicion = exposicion
        self.modo = modo
        self.sentido = sentido
        self.tiempo = 0.0
        # Una vuelta de camara cada ~55 s. Lenta a proposito: el sujeto es el
        # agujero, no el viaje.
        self.vel_orbita = 0.115
        self._datos = np.zeros(28, dtype=np.float32)  # 7 vec4
        self._target: OffscreenTarget | None = None
        self._pase: FullscreenPass | None = None
        self._upscale: Upscale | None = None
        self._ub = None
        self._color_format = None

    # -- construcción --------------------------------------------------------

    def build(self, world: World, color_format: TextureFormat) -> None:
        gfx = self._gfx
        self._color_format = color_format
        self._ub = gfx.create_buffer(
            size=self._datos.nbytes,
            usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
            label="gargantua-ub",
        )
        self._target = OffscreenTarget(
            gfx,
            ancho=max(int(self._ancho * self.fraccion), 1),
            alto=max(int(self._alto * self.fraccion), 1),
            # sRGB, NO lineal. La cadena de color estaba aplicando gamma DOS
            # veces: el shader la aplicaba a mano sobre un target lineal y luego
            # el hardware la volvia a aplicar al escribir en el backbuffer
            # BGRA8_UNORM_SRGB. El suelo del cielo salia a 25/255 en la textura
            # y a ~90/255 en pantalla, y eso es el gris que se comia los negros.
            # Con el target en sRGB el hardware codifica UNA vez al escribir y
            # decodifica al muestrear en el upscale: el viaje cierra.
            formato=TextureFormat.RGBA8_UNORM_SRGB,
            label="gargantua",
        )
        self._pase = FullscreenPass(
            gfx,
            fragment_wgsl=WGSL_FS,
            bindings=(
                Binding(slot=0, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.FRAGMENT),
            ),
            entries=(self._ub,),
            color_format=TextureFormat.RGBA8_UNORM_SRGB,
            label="gargantua",
        )
        self._upscale = Upscale(
            gfx,
            self._target,
            color_format=color_format,
            # El pase de escena trae DepthAttachment y el upscale lo comparte,
            # así que el pipeline tiene que declarar profundidad aunque no la
            # use. ALWAYS + write=False: pasa siempre y no escribe.
            depth=DepthState(compare=CompareFunction.ALWAYS, write=False),
            label="gargantua-upscale",
        )

    @property
    def target(self) -> OffscreenTarget:
        """El fotograma nativo, ANTES del upscale. Es donde mide el criterio A."""
        return self._target

    def avanzar(self, dt: float) -> None:
        """Adelanta el reloj de la escena. Lo llama el arnés, no `extract`.

        `extract` no recibe `dt` —el contrato de `RenderFeature` no lo pasa— así
        que el tiempo entra por aquí. La primera versión no tenía reloj **de
        ninguna clase**: ni la cámara ni el disco se movían y la imagen era
        completamente estática.
        """
        self.tiempo += dt

    def set_camara(self, distancia: float = DISTANCIA_CAMARA, inclinacion: float = 0.055) -> None:
        """Cámara en órbita alrededor del agujero, mirando siempre al centro.

        La inclinación es pequeña pero **no cero**: de canto no habría imagen
        secundaria del disco que juzgar, y esa imagen es medio criterio B.

        El radio de la órbita es constante, así que **el criterio A no depende
        del azimut**: la sombra subtiende lo mismo desde cualquier punto de la
        órbita. Si la cámara se acercara, el criterio dejaría de ser comparable
        entre frames (§5.2 del diseño fija D = 30 r_s por eso).
        """
        aspecto = self._target.ancho / max(self._target.alto, 1)
        az = self.tiempo * self.vel_orbita
        ci, si = math.cos(inclinacion), math.sin(inclinacion)
        pos = np.array(
            [distancia * ci * math.sin(az), distancia * si, -distancia * ci * math.cos(az)],
            dtype=np.float64,
        )
        fwd = -pos / np.linalg.norm(pos)
        arriba_mundo = np.array([0.0, 1.0, 0.0])
        derecha = np.cross(arriba_mundo, fwd)
        derecha /= np.linalg.norm(derecha)
        arriba = np.cross(fwd, derecha)

        d = self._datos
        d[0:3] = pos
        d[3] = RS
        d[4:7] = derecha * FOV_ESCALA
        d[7] = aspecto
        d[8:11] = arriba * FOV_ESCALA
        d[12:15] = fwd
        d[16] = float(self.pasos)
        d[17] = float(self.phi_max)
        d[18] = R_IN
        d[19] = R_OUT
        sentido = self.sentido * (-1.0 if self.modo == DOPPLER_INVERTIDO else 1.0)
        d[20] = sentido
        d[21] = 0.0 if self.modo == SIN_CURVATURA else 1.0
        d[22] = self.exposicion
        d[23] = R_FAR
        d[24] = 1.0 if self.modo == SOMBRA_PINTADA else 0.0
        # El radio pintado se elige para que el saboteador (iii) sea CREÍBLE:
        # exactamente el tamaño angular de la sombra teórica en coordenadas de
        # imagen. Un saboteador con el radio equivocado lo cazaría el criterio A
        # por accidente, y entonces no demostraría nada.
        # Derivado de la MISMA tetrada que el shader y el conversor, no de la
        # convencion de coordenada: un saboteador con el radio equivocado lo
        # cazaria el criterio A por accidente y no demostraria nada. Con la de
        # coordenada leia +1,9 % en vez de clavar el teorico.
        _sin_psi = SOMBRA_TEORICA_RS * RS * math.sqrt(1.0 - RS / distancia) / distancia
        d[25] = math.tan(math.asin(_sin_psi)) / FOV_ESCALA
        d[26] = self.tiempo

    # -- frame ---------------------------------------------------------------

    def extract(self, frame: Frame) -> int:
        """Sube el uniform y **abre su propio pase** para el raymarch offscreen.

        El contrato documentado de `extract()` decía «sube al GPU lo que este
        frame necesita»; con el pase propio hace más que eso, y se declara aquí
        en vez de dejar el docstring del ABC mintiendo.
        """
        self.set_camara()
        gfx = self._gfx
        gfx.write_buffer(self._ub, self._datos)
        rp = frame.render_pass(colors=(self._target.attachment(),), label="gargantua")
        self._pase.draw(rp)
        rp.end()
        return self._datos.nbytes

    def render(self, render_pass: RenderPass) -> None:
        self._upscale.draw(render_pass)
