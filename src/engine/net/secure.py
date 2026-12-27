"""Transporte autenticado para los datagramas del motor.

Usar una clave aleatoria de sesión distinta por par de extremos, entregada
por un canal independiente antes de jugar. No persistir ni reutilizar claves
al reiniciar. Una instancia por extremo, en el hilo de E/S del enlace.
"""

import hmac
import json
import secrets
import struct
import time
from collections import deque

from engine.net.protocol import MTU

_PROBE = b"AR1?"
_CHALLENGE = b"AR1!"
_DATA = b"AR1D"
_HEADER = struct.Struct("!4sI12s24s")
_WINDOW = 128
_EMPTY = bytes(24)


class RouteCookies:
    """La emisión y comprobación no almacenan direcciones ni retos."""

    __slots__ = ("_clock", "_secret")

    def __init__(self, *, clock=time.monotonic):
        self._secret = secrets.token_bytes(32)
        self._clock = clock

    def issue(self, source):
        return self._token(source, int(self._clock() // 30))

    def _token(self, source, epoch):
        stamp = struct.pack("!Q", epoch)
        address = json.dumps(source, ensure_ascii=True, separators=(",", ":")).encode("ascii")
        return stamp + hmac.digest(self._secret, b"arco/route/v1" + stamp + address, "sha256")[:16]

    def valid(self, source, token):
        if len(token) != 24:
            return False
        epoch = int.from_bytes(token[:8], "big")
        age = int(self._clock() // 30) - epoch
        return age in (0, 1) and hmac.compare_digest(self._token(source, epoch), token)


class _Peer:
    __slots__ = (
        "challenge",
        "challenge_key",
        "cookie",
        "counter",
        "expires",
        "highest",
        "pending",
        "receive_cipher",
        "seen",
        "send_cipher",
    )

    def __init__(self, key, server):
        from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
        from cryptography.hazmat.primitives.hashes import SHA256
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF

        if type(key) is not bytes or len(key) != 32:
            raise ValueError("se requiere una clave de sesión aleatoria de 32 bytes")
        material = HKDF(algorithm=SHA256(), length=96, salt=None, info=b"arco/udp/v1").derive(key)
        up = ChaCha20Poly1305(material[:32])
        down = ChaCha20Poly1305(material[32:64])
        self.send_cipher = down if server else up
        self.receive_cipher = up if server else down
        self.challenge_key = material[64:]
        self.counter = 0
        self.highest = -1
        self.seen = 0
        self.cookie = _EMPTY
        self.expires = 0.0
        self.challenge = None
        self.pending = deque(maxlen=32)

    def accept(self, number):
        if number > self.highest:
            distance = min(number - self.highest, _WINDOW)
            self.seen = ((self.seen << distance) | 1) & ((1 << _WINDOW) - 1)
            self.highest = number
            return True
        distance = self.highest - number
        if distance >= _WINDOW or self.seen & (1 << distance):
            return False
        self.seen |= 1 << distance
        return True


class SecureLink:
    """Adaptador de LocalLink o UdpLink. Una clave efímera por interlocutor.

    Las claves se provisionan por dirección. Los saludos no crean pares,
    sesiones ni entradas de reensamblado. No hay retorno al modo en claro.
    """

    __slots__ = (
        "_address",
        "_clock",
        "_handler",
        "_peers",
        "_routes",
        "_server",
        "_tick",
        "_transport",
        "rejected",
    )

    @staticmethod
    def new_key():
        return secrets.token_bytes(32)

    def __init__(self, transport, keys, *, server, clock=time.monotonic):
        if type(server) is not bool or not keys:
            raise ValueError("indica rol y al menos un interlocutor")
        self._transport = transport
        self._server = server
        self._clock = clock
        self._routes = RouteCookies(clock=clock) if server else None
        self._peers = {address: _Peer(key, server) for address, key in keys.items()}
        if len(set(keys.values())) != len(keys):
            raise ValueError("usa una clave distinta por interlocutor")
        self._handler = None
        self._address = None
        self._tick = 0
        self.rejected = 0

    def bind(self, address, on_datagram):
        if self._handler is not None:
            raise RuntimeError("el enlace ya tiene un receptor")
        self._address = address
        self._handler = on_datagram
        self._transport.bind(address, self._receive)

    def pump(self, tick=0):
        self._tick = tick
        return self._transport.pump(tick)

    def send(self, source, target, datagram, *, tick=0):
        if self._handler is None or source != self._address:
            raise ValueError("origen no vinculado al enlace seguro")
        if len(datagram) > MTU:
            raise ValueError("datagrama mayor que la MTU del protocolo")
        peer = self._peers[target]
        if not self._server and (peer.cookie == _EMPTY or self._clock() >= peer.expires):
            if peer.challenge is None:
                peer.challenge = secrets.token_bytes(16)
            if len(peer.pending) == peer.pending.maxlen:
                self.rejected += 1
                peer.pending.popleft()
            peer.pending.append(bytes(datagram))
            # Reto y petición de igual tamaño. Solo el cliente retiene las esperas.
            return self._transport.send(
                source, target, _PROBE + peer.challenge + bytes(40), tick=tick
            )
        return self._send_data(peer, target, bytes(datagram), tick)

    def _send_data(self, peer, target, plain, tick):
        if peer.counter >= 2**32:
            raise OverflowError("renueva la clave de sesión")
        nonce = peer.counter.to_bytes(12, "big")
        header = _HEADER.pack(_DATA, peer.counter, nonce, peer.cookie)
        peer.counter += 1
        packet = header + peer.send_cipher.encrypt(nonce, plain, header)
        return self._transport.send(self._address, target, packet, tick=tick)

    def _receive(self, source, packet):
        from cryptography.exceptions import InvalidTag

        # LocalLink compartido puede entregar a ambos extremos en el mismo pump.
        tick = getattr(self._transport, "current_tick", self._tick)
        peer = self._peers.get(source)
        if peer is None:
            self.rejected += 1
            return
        if self._server and len(packet) == 60 and packet.startswith(_PROBE):
            body = _CHALLENGE + packet[4:20] + self._routes.issue(source)
            tag = hmac.digest(peer.challenge_key, body, "sha256")[:16]
            self._transport.send(self._address, source, body + tag, tick=tick)
            return
        if not self._server and len(packet) == 60 and packet.startswith(_CHALLENGE):
            tag = hmac.digest(peer.challenge_key, packet[:-16], "sha256")[:16]
            if peer.challenge != packet[4:20] or not hmac.compare_digest(tag, packet[-16:]):
                self.rejected += 1
                return
            peer.cookie = packet[20:44]
            peer.expires = self._clock() + 20.0
            peer.challenge = None
            while peer.pending:
                self._send_data(peer, source, peer.pending.popleft(), tick)
            return
        if not _HEADER.size + 16 <= len(packet) <= _HEADER.size + 16 + MTU or not packet.startswith(
            _DATA
        ):
            self.rejected += 1
            return
        _, number, nonce, cookie = _HEADER.unpack_from(packet)
        if self._server and not self._routes.valid(source, cookie):
            self.rejected += 1
            return
        try:
            plain = peer.receive_cipher.decrypt(
                nonce, packet[_HEADER.size :], packet[: _HEADER.size]
            )
        except InvalidTag:
            self.rejected += 1
            return
        if not peer.accept(number):
            self.rejected += 1
            return
        self._handler(source, plain)
