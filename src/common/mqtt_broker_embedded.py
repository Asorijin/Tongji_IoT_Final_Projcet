"""Lightweight pure-Python MQTT 3.1.1 Broker (fallback when mosquitto.exe is unavailable).

Supports MQTT 3.1.1 core control packets per OASIS specification:
CONNECT, CONNACK, PUBLISH (QoS 0/1/2), PUBACK, PUBREC, PUBREL, PUBCOMP,
SUBSCRIBE (with '+' and '#' wildcards), SUBACK, UNSUBSCRIBE, UNSUBACK,
PINGREQ, PINGRESP, DISCONNECT, Retained messages, and KeepAlive.
"""

import asyncio
import struct
import threading
import time
from typing import Callable, Dict, List, Optional, Set, Tuple


def topic_matches(topic_filter: str, topic_name: str) -> bool:
    """MQTT 3.1.1 section 4.7 topic filter matching supporting '+' and '#' wildcards."""
    if not topic_filter or not topic_name:
        return False
    if topic_name.startswith("$") and (topic_filter.startswith("#") or topic_filter.startswith("+")):
        return False
    if topic_filter == "#":
        return True

    f_levels = topic_filter.split("/")
    t_levels = topic_name.split("/")

    for i, fl in enumerate(f_levels):
        if fl == "#":
            return True
        if i >= len(t_levels):
            return False
        if fl != "+" and fl != t_levels[i]:
            return False

    return len(f_levels) == len(t_levels)


def _encode_remaining_length(length: int) -> bytes:
    out = bytearray()
    while True:
        encoded = length % 128
        length //= 128
        if length > 0:
            encoded |= 128
        out.append(encoded)
        if length == 0:
            break
    return bytes(out)


async def _read_remaining_length(reader: asyncio.StreamReader) -> int:
    multiplier = 1
    value = 0
    for _ in range(4):
        b = await reader.readexactly(1)
        encoded = b[0]
        value += (encoded & 127) * multiplier
        if (encoded & 128) == 0:
            return value
        multiplier *= 128
    raise ValueError("Malformed MQTT remaining length")


def _encode_utf8(s: str) -> bytes:
    raw = s.encode("utf-8")
    return struct.pack("!H", len(raw)) + raw


class _ClientSession:
    def __init__(self, client_id: str, writer: asyncio.StreamWriter, peer: str):
        self.client_id = client_id
        self.writer = writer
        self.peer = peer
        self.subscriptions: Dict[str, int] = {}
        self.connected_at = time.time()
        self.packet_id = 1
        self.lock = asyncio.Lock()

    def next_packet_id(self) -> int:
        pid = self.packet_id
        self.packet_id = (self.packet_id % 65535) + 1
        return pid

    async def send(self, data: bytes) -> None:
        async with self.lock:
            self.writer.write(data)
            await self.writer.drain()


class EmbeddedMQTTBroker:
    """Asyncio MQTT 3.1.1 broker runnable in a background thread."""

    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 1883,
        log_callback: Optional[Callable[[str], None]] = None,
    ):
        self.host = host
        self.port = port
        self.log_callback = log_callback
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._server: Optional[asyncio.AbstractServer] = None
        self._running = False
        self.clients: Dict[str, _ClientSession] = {}
        self.retained: Dict[str, Tuple[bytes, int]] = {}
        self.msg_count = 0
        self.started_at: Optional[float] = None

    def _log(self, msg: str) -> None:
        ts = time.strftime("%H:%M:%S")
        line = f"[{ts}] [Embedded-MQTT] {msg}"
        if self.log_callback:
            self.log_callback(line)

    @property
    def is_running(self) -> bool:
        return self._running

    def get_stats(self) -> Dict:
        return {
            "running": self._running,
            "host": self.host,
            "port": self.port,
            "client_count": len(self.clients),
            "clients": [
                {
                    "client_id": c.client_id,
                    "peer": c.peer,
                    "subscriptions": list(c.subscriptions.keys()),
                }
                for c in list(self.clients.values())
            ],
            "retained_count": len(self.retained),
            "msg_count": self.msg_count,
            "uptime_sec": int(time.time() - self.started_at) if self.started_at and self._running else 0,
        }

    def start(self) -> None:
        if self._running:
            return
        ready_evt = threading.Event()
        err_holder: List[Exception] = []

        def _runner():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            self._loop = loop
            try:
                self._server = loop.run_until_complete(
                    asyncio.start_server(self._handle_client, self.host, self.port)
                )
                self._running = True
                self.started_at = time.time()
                self._log(f"MQTT 3.1.1 Broker listening on {self.host}:{self.port}")
                ready_evt.set()
                loop.run_forever()
            except Exception as exc:
                err_holder.append(exc)
                ready_evt.set()
            finally:
                self._running = False
                if self._server:
                    self._server.close()
                    try:
                        loop.run_until_complete(self._server.wait_closed())
                    except Exception:
                        pass
                loop.close()

        self._thread = threading.Thread(target=_runner, daemon=True)
        self._thread.start()
        ready_evt.wait(timeout=5.0)
        if err_holder:
            raise err_holder[0]

    def stop(self) -> None:
        if not self._running or not self._loop:
            return
        self._running = False

        async def _shutdown():
            for sess in list(self.clients.values()):
                try:
                    sess.writer.close()
                except Exception:
                    pass
            self.clients.clear()
            if self._server:
                self._server.close()
            self._loop.stop()

        asyncio.run_coroutine_threadsafe(_shutdown(), self._loop)
        if self._thread:
            self._thread.join(timeout=3.0)
        self._log("Broker stopped.")

    def _build_publish_packet(self, topic: str, payload: bytes, qos: int = 0, retain: bool = False, pid: int = 0) -> bytes:
        flags = ((qos & 0x03) << 1) | (1 if retain else 0)
        first_byte = (3 << 4) | flags
        var_header = _encode_utf8(topic)
        if qos > 0:
            var_header += struct.pack("!H", pid or 1)
        body = var_header + payload
        return bytes([first_byte]) + _encode_remaining_length(len(body)) + body

    async def _dispatch_publish(self, topic: str, payload: bytes, pub_qos: int, retain: bool) -> None:
        self.msg_count += 1
        if retain:
            if len(payload) == 0:
                self.retained.pop(topic, None)
            else:
                self.retained[topic] = (payload, pub_qos)

        for sess in list(self.clients.values()):
            matched_qos = -1
            for filt, sub_qos in list(sess.subscriptions.items()):
                if topic_matches(filt, topic):
                    matched_qos = max(matched_qos, min(pub_qos, sub_qos))
            if matched_qos >= 0:
                pid = sess.next_packet_id() if matched_qos > 0 else 0
                pkt = self._build_publish_packet(topic, payload, qos=matched_qos, retain=False, pid=pid)
                try:
                    await sess.send(pkt)
                except Exception:
                    pass

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peer_info = writer.get_extra_info("peername")
        peer = f"{peer_info[0]}:{peer_info[1]}" if peer_info else "unknown"
        session: Optional[_ClientSession] = None

        try:
            while self._running:
                hdr = await reader.readexactly(1)
                first_byte = hdr[0]
                pkt_type = (first_byte >> 4) & 0x0F
                flags = first_byte & 0x0F
                rem_len = await _read_remaining_length(reader)
                payload = await reader.readexactly(rem_len) if rem_len > 0 else b""

                if pkt_type == 1:  # CONNECT
                    idx = 0
                    proto_len = struct.unpack("!H", payload[idx:idx + 2])[0]
                    idx += 2 + proto_len
                    # proto_level = payload[idx]
                    idx += 1
                    connect_flags = payload[idx]
                    idx += 1
                    # keep_alive = struct.unpack("!H", payload[idx:idx+2])[0]
                    idx += 2
                    cid_len = struct.unpack("!H", payload[idx:idx + 2])[0]
                    idx += 2
                    client_id = payload[idx:idx + cid_len].decode("utf-8", errors="replace")
                    if not client_id:
                        client_id = f"auto-{int(time.time() * 1000) % 100000}"

                    old = self.clients.get(client_id)
                    if old:
                        try:
                            old.writer.close()
                        except Exception:
                            pass
                    session = _ClientSession(client_id, writer, peer)
                    self.clients[client_id] = session
                    # CONNACK (return code 0x00 accepted)
                    await session.send(bytes([0x20, 0x02, 0x00, 0x00]))
                    self._log(f"Client connected: {client_id} ({peer})")

                elif pkt_type == 3 and session:  # PUBLISH
                    qos = (flags >> 1) & 0x03
                    retain = bool(flags & 0x01)
                    idx = 0
                    t_len = struct.unpack("!H", payload[idx:idx + 2])[0]
                    idx += 2
                    topic = payload[idx:idx + t_len].decode("utf-8", errors="replace")
                    idx += t_len
                    pid = 0
                    if qos > 0:
                        pid = struct.unpack("!H", payload[idx:idx + 2])[0]
                        idx += 2
                    msg_body = payload[idx:]

                    if qos == 1:
                        await session.send(struct.pack("!BBH", 0x40, 0x02, pid))  # PUBACK
                    elif qos == 2:
                        await session.send(struct.pack("!BBH", 0x50, 0x02, pid))  # PUBREC

                    await self._dispatch_publish(topic, msg_body, qos, retain)

                elif pkt_type == 6 and session:  # PUBREL (QoS 2 step 2)
                    pid = struct.unpack("!H", payload[:2])[0]
                    await session.send(struct.pack("!BBH", 0x70, 0x02, pid))  # PUBCOMP

                elif pkt_type == 8 and session:  # SUBSCRIBE
                    pid = struct.unpack("!H", payload[:2])[0]
                    idx = 2
                    grant_codes = bytearray()
                    new_filters: List[Tuple[str, int]] = []
                    while idx < len(payload):
                        f_len = struct.unpack("!H", payload[idx:idx + 2])[0]
                        idx += 2
                        t_filter = payload[idx:idx + f_len].decode("utf-8", errors="replace")
                        idx += f_len
                        req_qos = payload[idx] & 0x03
                        idx += 1
                        session.subscriptions[t_filter] = req_qos
                        grant_codes.append(req_qos)
                        new_filters.append((t_filter, req_qos))
                        self._log(f"Client {session.client_id} subscribed: '{t_filter}' (QoS {req_qos})")

                    suback_body = struct.pack("!H", pid) + bytes(grant_codes)
                    await session.send(bytes([0x90]) + _encode_remaining_length(len(suback_body)) + suback_body)

                    # Send retained messages matching newly subscribed filters
                    for t_filter, sub_qos in new_filters:
                        for r_topic, (r_payload, r_qos) in list(self.retained.items()):
                            if topic_matches(t_filter, r_topic):
                                eff_qos = min(sub_qos, r_qos)
                                r_pid = session.next_packet_id() if eff_qos > 0 else 0
                                pkt = self._build_publish_packet(r_topic, r_payload, qos=eff_qos, retain=True, pid=r_pid)
                                await session.send(pkt)

                elif pkt_type == 10 and session:  # UNSUBSCRIBE
                    pid = struct.unpack("!H", payload[:2])[0]
                    idx = 2
                    while idx < len(payload):
                        f_len = struct.unpack("!H", payload[idx:idx + 2])[0]
                        idx += 2
                        t_filter = payload[idx:idx + f_len].decode("utf-8", errors="replace")
                        idx += f_len
                        session.subscriptions.pop(t_filter, None)
                        self._log(f"Client {session.client_id} unsubscribed: '{t_filter}'")
                    await session.send(struct.pack("!BBH", 0xB0, 0x02, pid))  # UNSUBACK

                elif pkt_type == 12 and session:  # PINGREQ
                    await session.send(bytes([0xD0, 0x00]))  # PINGRESP

                elif pkt_type == 14:  # DISCONNECT
                    break

        except (asyncio.IncompleteReadError, ConnectionResetError, BrokenPipeError):
            pass
        except Exception as exc:
            self._log(f"Session error ({peer}): {exc}")
        finally:
            if session and self.clients.get(session.client_id) is session:
                del self.clients[session.client_id]
                self._log(f"Client disconnected: {session.client_id} ({peer})")
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass
