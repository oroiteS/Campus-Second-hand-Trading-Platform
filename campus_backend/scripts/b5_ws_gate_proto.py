# -*- coding: utf-8 -*-
"""E1 outbound-gate prototype, round 3: review reservations R2/R3 filled.

Round 1 (negative, kept in docs/review/b5-门控原型.md) proved that a naive
blocking gate around Socket.IO emit deadlocks: engine.io Socket.send()
checks the ping timeout, closes the socket and synchronously runs the user
disconnect handler, which would re-acquire the gate.

Round 2 candidate model (production would reuse this same module):
  G1. One non-reentrant gate lock serializes: epoch snapshot, final
      revalidation and the physical transport commit point, which is
      engineio/socket.py:77 ``self.queue.put(pkt)`` (threading mode:
      unbounded Queue.put, non-blocking; a dedicated writer thread drains
      it; line number corrected from :78 in round 3, review N-5).
  G2. Every disconnect-kind callback (Engine.IO close, Server.disconnect,
      client close) only writes an unlocked one-way mark and enqueues a reaper
      job; a reaper thread converts marks into generation bumps under the
      gate. No callback ever re-enters the gate lock. Round 3 adds the
      missing cleanup-failure conversion (review R2/N-2): the tail thread
      that called a disconnect and caught a failing manager cleanup marks
      the SID quarantined through the controlled gate API (mark_quarantined,
      O(1) under the gate); the reaper still owns the generation bump; the
      revalidation treats quarantine BEFORE a plain close (a cleanup-failed
      SID must not be laundered into a normal disconnect by the generation
      bump), so the terminal state stays REJECTED_QUARANTINED (S9).
  G3. Delivery = snapshot under lock -> release -> out-of-lock authoritative
      read (simulated authority; production must use an independent DB
      current read) -> re-lock: revalidate (generation, alive, quarantine,
      dead marks, epoch, still-connected) -> emit under the gate -> post-emit
      socket closing/closed check (fail-closed; Socket.send has no return
      value, so success cannot be trusted without this check).
  G4. Application-level emit guard: direct Socket.IO emits outside the gate
      raise GateBypassError (bypass prevention for business threads).
  G5. Thresholds pinned: T_CS=500ms critical-section watchdog budget,
      T_LOCKWAIT=200ms bounded lock wait (fail-closed on timeout),
      T_DB=1000ms authoritative-read budget, T_WAIT=3000ms caller wait;
      injected slow-commit delay 600ms >= T_CS.

Round 3 additions (this file keeps all round-2 checks passing):
  S9: real end-to-end cleanup-failure -> quarantine: the failure is
      injected on the REAL disconnect cleanup path (Server.disconnect ->
      manager.disconnect -> per-room leave_room), the exception surfaces to
      the tail thread, the conversion runs through mark_quarantined + the
      reaper's locked generation bump (not a pre-seeded flag, unlike the
      round-2 S3 setup), later delivery is rejected REJECTED_QUARANTINED
      with zero downstream and another SID still delivers.
  S10: join_room injected inside the gate's in-lock emit path (review
      R3/N-1; task-card scenario ① literal element): the injected
      Server.enter_room cannot re-enter or release the gate lock (probe),
      does not deadlock, and causes zero mis-delivery; the room side
      effect is observable and is cleaned out-of-lock afterwards.

This script is an experiment instrument. It wraps library methods only to
observe timestamps (send/close) or to inject controlled delays/exceptions
(scenarios ③⑤⑥ and the round-3 failure path); production must not wrap
library internals. The authority is a simulated in-process store: SQL
semantics are NOT validated here.

Run from campus_backend with the existing venv:
  PYTHONPATH=. ../../../campus_backend/.venv/bin/python -u scripts/b5_ws_gate_proto.py
"""

import dataclasses
import logging
import queue
import threading
import time
from importlib.metadata import version
from typing import Dict, Optional

import pymysql
import redis
import socketio as socketio_client
from flask import Flask
from flask_socketio import SocketIO
from werkzeug.serving import make_server

from src.config import Config

# ---------------------------------------------------------------------------
# pinned thresholds (scenario ⑤; rationale in the report)
# ---------------------------------------------------------------------------
T_CS = 0.5          # critical-section watchdog budget (normal <2ms expected)
T_LOCKWAIT = 0.2    # bounded gate-lock wait; timeout = fail-closed rejection
T_DB = 1.0          # authoritative read budget (out-of-lock)
T_WAIT = 3.0        # caller wait for terminal result
INJECT_SLOW_CS = 0.6   # >= T_CS: injected slow pre-commit window (scenario ⑤)
INJECT_SLOW_DB = 1.5   # > T_DB: injected slow authoritative read (scenario ⑤)
EVENT = "e1-msg"       # business event under test

main_start = time.time()
logging.getLogger("werkzeug").setLevel(logging.CRITICAL)


def tnow() -> float:
    return time.time() - main_start


def log(tag: str, msg: str) -> None:
    print(f"[{tnow():8.3f}s][{tag}] {msg}", flush=True)


# ---------------------------------------------------------------------------
# experiment instruments (observation + controlled injection)
# ---------------------------------------------------------------------------
class GateDiscarded(Exception):
    """Raised by the instrumented queue when a commit was discarded."""


class GateBypassError(Exception):
    """Raised by the emit guard for out-of-gate direct emits."""


class SendLedger:
    """Records observed transport commits (queue.put) and socket closes.

    real_put events come from the instrumented Engine.IO queue itself (the
    physical commit point); send_enter/send_return only bracket Socket.send,
    whose ping-timeout branch returns silently without any commit.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self.entries = []          # (kind, tag, packet_name, ts)

    def record(self, kind, tag, name):
        with self._lock:
            self.entries.append((kind, tag, name, tnow()))

    def marker(self) -> int:
        with self._lock:
            return len(self.entries)

    def message_puts_between(self, start_marker, end_marker=None):
        with self._lock:
            end = len(self.entries) if end_marker is None else end_marker
            return [(tag, ts) for kind, tag, name, ts
                    in self.entries[start_marker:end]
                    if kind == "real_put" and name == "MESSAGE"]


LEDGER = SendLedger()
_ORIG_SOCKET_SEND = None
_ORIG_SOCKET_CLOSE = None
PACKET_NAMES = None


class CountingQueue:
    """Delegating Queue recording every physical put (the commit point).

    Instrument only. Wraps the per-socket Engine.IO queue created via
    eio.create_queue; put() is the transport commit (engineio/socket.py:77;
    line number corrected from :78 in round 3, review N-5).
    """

    def __init__(self, inner):
        self._inner = inner
        self.qid = id(inner)

    def put(self, item, block=True, timeout=None):
        name = (PACKET_NAMES[item.packet_type]
                if hasattr(item, "packet_type") else "close-sentinel")
        LEDGER.record("real_put", self.qid, name)
        return self._inner.put(item, block=block, timeout=timeout)

    def put_nowait(self, item):
        return self.put(item, block=False)

    def __getattr__(self, name):
        return getattr(self._inner, name)


def install_send_observers(sio):
    """Wrap engineio Socket.send/close and eio.create_queue. Instrument only."""
    global _ORIG_SOCKET_SEND, _ORIG_SOCKET_CLOSE, PACKET_NAMES
    from engineio import packet as eio_packet_mod
    from engineio import socket as eio_socket_mod

    PACKET_NAMES = eio_packet_mod.packet_names
    _ORIG_SOCKET_SEND = eio_socket_mod.Socket.send
    _ORIG_SOCKET_CLOSE = eio_socket_mod.Socket.close

    def observed_send(self, pkt):
        name = PACKET_NAMES[pkt.packet_type]
        LEDGER.record("send_enter", self.sid, name)
        result = _ORIG_SOCKET_SEND(self, pkt)   # queue.put happens inside
        LEDGER.record("send_return", self.sid, name)
        return result

    def observed_close(self, wait=True, abort=False, reason=None):
        LEDGER.record("close_enter", self.sid, str(reason))
        result = _ORIG_SOCKET_CLOSE(self, wait=wait, abort=abort, reason=reason)
        LEDGER.record("close_done", self.sid, str(reason))
        return result

    eio_socket_mod.Socket.send = observed_send
    eio_socket_mod.Socket.close = observed_close
    # every new socket's queue becomes a CountingQueue
    eio_server = sio.server.eio
    orig_create_queue = eio_server.create_queue
    eio_server.create_queue = lambda: CountingQueue(orig_create_queue())


def remove_send_observers():
    from engineio import socket as eio_socket_mod
    if _ORIG_SOCKET_SEND is not None:
        eio_socket_mod.Socket.send = _ORIG_SOCKET_SEND
        eio_socket_mod.Socket.close = _ORIG_SOCKET_CLOSE


class ProxyQueue:
    """Delegating Queue injecting a controlled pre-commit delay/discard.

    Injection instrument only. The delay simulates a long window before the
    physical commit; the discard checkpoint models the watchdog dropping an
    over-budget commit before it reaches the transport.
    """

    def __init__(self, inner, delay=0.0, discard_fn=None):
        self._inner = inner
        self._delay = delay
        self._discard_fn = discard_fn

    def put(self, item, block=True, timeout=None):
        if self._delay:
            time.sleep(self._delay)
        if self._discard_fn is not None and self._discard_fn():
            raise GateDiscarded("watchdog discarded over-budget commit")
        return self._inner.put(item, block=block, timeout=timeout)

    def put_nowait(self, item):
        return self.put(item, block=False)

    def __getattr__(self, name):
        return getattr(self._inner, name)


def eio_socket_of(sio, sid):
    eio_sid = sio.server.manager.eio_sid_from_sid(sid, "/")
    return sio.server.eio.sockets.get(eio_sid), eio_sid


def inject_proxy_queue(sio, sid, delay=0.0, discard_fn=None):
    sock, _ = eio_socket_of(sio, sid)
    original = sock.queue._inner if isinstance(sock.queue, ProxyQueue) \
        else sock.queue
    sock.queue = ProxyQueue(original, delay=delay, discard_fn=discard_fn)
    return original


def restore_queue(sio, sid, original):
    sock, _ = eio_socket_of(sio, sid)
    sock.queue = original


class ClientCollector:
    """Per-client business-frame ledger."""

    def __init__(self, name, client):
        self.name = name
        self._lock = threading.Lock()
        self.events = []          # (ts, payload)
        client.on(EVENT, self._on_event)

    def _on_event(self, *data):
        with self._lock:
            self.events.append((tnow(), data))

    def count(self) -> int:
        with self._lock:
            return len(self.events)


def wait_for(cond, timeout=3.0, step=0.02):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if cond():
            return True
        time.sleep(step)
    return False


def ensure_live_connection(fixture, gate, clients, user):
    """Guarantee a registered, live SID for `user`; returns the entry tuple.

    Keeps scenario boundaries deterministic even when earlier scenarios left
    the connection closed server-side while the client object still thinks
    it is connected.
    """
    entry = clients.get(user)
    if entry is not None:
        sid = entry[2]
        rec = gate.sessions.get(sid)
        live = (rec is not None and rec.alive and sid not in gate.dead_marks
                and gate.sio.server.manager.is_connected(sid, "/"))
        if live:
            return entry
        try:
            if entry[0].connected:
                entry[0].disconnect()
        except Exception:
            pass
    new_entry = fixture.connect_client(user)
    clients[user] = new_entry
    return new_entry


# ---------------------------------------------------------------------------
# the candidate gate module (what production would reuse)
# ---------------------------------------------------------------------------
@dataclasses.dataclass
class Rec:
    sid: str
    generation: int
    user_id: str
    alive: bool = True
    quarantined: bool = False


@dataclasses.dataclass
class Delivery:
    sid: str
    generation: int
    user_id: str
    payload: dict
    result: Optional[str] = None
    detail: str = ""
    t_snap: float = 0.0
    t_auth: float = 0.0
    t_commit: float = 0.0
    t_snap_epoch: Optional[int] = None
    discarded: bool = False     # set by the watchdog only


class Authority:
    """Simulated out-of-lock authority store (production: DB current read).

    NOT a claim about SQL semantics; it only feeds the concurrency protocol.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self.users = {"uA": "active", "uB": "active", "uX": "active"}
        # stale snapshot used by scenario ⑥a (RR old-read simulation)
        self.stale_snapshot = dict(self.users)

    def read(self, user_id, budget=T_DB, delay=0.0) -> str:
        if delay:
            time.sleep(delay)
        if delay > budget:
            raise TimeoutError(f"authoritative read exceeded {budget}s budget")
        with self._lock:
            return self.users.get(user_id, "unknown")

    def read_stale(self, user_id) -> str:
        with self._lock:
            return self.stale_snapshot.get(user_id, "unknown")

    def mark_banned(self, user_id):
        with self._lock:
            self.users[user_id] = "banned"

    def refresh_stale(self):
        with self._lock:
            self.stale_snapshot = dict(self.users)


class EmitGuard:
    """Blocks direct Socket.IO emits from outside the gate (business threads).

    Application-level wrapper of the model, not a library patch. Known
    boundary (documented in the report): a naked emit issued from the same
    thread inside the gate's emit call stack shares the internal token and
    cannot be distinguished at runtime; that path is excluded by the
    controlled disconnect-handler discipline (allow/deny list).
    """

    def __init__(self):
        self._tls = threading.local()

    def enter_internal(self):
        self._tls.internal = True

    def exit_internal(self):
        self._tls.internal = False

    def wrap(self, sio):
        # Single choke point: both SocketIO.emit and Server.emit funnel into
        # Server.emit, so guarding that one layer covers both entries.
        guard = self
        orig_server_emit = sio.server.emit

        def guarded_server_emit(event, data=None, to=None, room=None,
                                skip_sid=None, namespace=None, callback=None,
                                ignore_queue=False):
            if not getattr(guard._tls, "internal", False):
                raise GateBypassError("direct Server.emit outside the gate")
            return orig_server_emit(event, data, to=to, room=room,
                                    skip_sid=skip_sid, namespace=namespace,
                                    callback=callback,
                                    ignore_queue=ignore_queue)

        sio.server.emit = guarded_server_emit
        return orig_server_emit


class Gate:
    """Single-domain outbound gate. Production reuses this module as-is.

    Allow list inside the gate critical section (see report for the full
    list): in-memory gate structures (sessions/epoch/dead_marks/cs book),
    manager.is_connected (pure dict read), eio sockets dict lookup, and
    SocketIO.emit via the guard (real library call; may synchronously run
    Engine.IO close -> our controlled disconnect handler -> unlocked marks).
    Deny list inside the gate critical section: gate-lock re-entry and any
    other lock wait; DB/Redis/network IO; Server.disconnect; manager
    enter_room/leave_room/disconnect; flask_socketio module-level
    emit/join_room/leave_room/disconnect; time.sleep; user-code callbacks
    (handlers must only mark).
    """

    def __init__(self, sio, authority: Authority, guard: EmitGuard):
        self.sio = sio
        self.authority = authority
        self.guard = guard
        self.lock = threading.Lock()
        self.epoch = 0
        self.sessions: Dict[str, Rec] = {}
        self.dead_marks: Dict[str, str] = {}       # unlocked one-way marks
        self.closed_users = set()
        self.holder = None                          # tid holding the gate
        self.cs = None                              # (delivery, since) in CS
        self.reap_queue = queue.Queue()
        self.reaper_stop = threading.Event()
        self._reaper = threading.Thread(
            target=self._reaper_loop, name="gate-reaper", daemon=True)
        self._reaper.start()
        self._wd_stop = threading.Event()
        self._watchdog = threading.Thread(
            target=self._watchdog_loop, name="gate-watchdog", daemon=True)
        self._watchdog.start()

    # -- registration / lifecycle ------------------------------------------
    def register(self, sid, user_id) -> int:
        with self.lock:
            prev = self.sessions.get(sid)
            gen = (prev.generation + 1) if prev else 1
            self.sessions[sid] = Rec(sid=sid, generation=gen, user_id=user_id)
            self.epoch += 1     # any registry change bumps (never rewind)
            return self.sessions[sid].generation

    def unregister_generation(self, sid) -> Optional[Rec]:
        with self.lock:
            rec = self.sessions.get(sid)
            if rec and rec.alive:
                rec.alive = False
                rec.generation += 1
                self.epoch += 1
            return self.sessions.get(sid)

    def close_gate(self, user_ids) -> float:
        """Door-close: record banned users and bump epoch under the gate."""
        with self.lock:
            self.closed_users.update(user_ids)
            self.epoch += 1
            return tnow()

    def open_gate(self, user_ids) -> float:
        """Door-reopen: after commit/rollback the epoch bumps again (R7)."""
        with self.lock:
            self.closed_users -= set(user_ids)
            self.epoch += 1
            return tnow()

    # -- disconnect callbacks: never take the gate lock --------------------
    def on_disconnected(self, sid, reason):
        """Runs inside Engine.IO close / Server.disconnect. O(1), no gate."""
        self.dead_marks[sid] = str(reason)      # unlocked write, one-way
        self.reap_queue.put(sid)

    def mark_quarantined(self, sid) -> bool:
        """Controlled conversion for a FAILED cleanup (round 3, R2).

        The tail thread that called a disconnect and caught the cleanup
        failure marks the SID quarantined under the gate: O(1) short
        critical section, one-way (never revoked), no emit, no room
        operations. The reaper still owns the generation bump.
        """
        with self.lock:
            rec = self.sessions.get(sid)
            if rec is None:
                return False
            rec.quarantined = True
            return True

    def _reaper_loop(self):
        while not self.reaper_stop.is_set():
            try:
                sid = self.reap_queue.get(timeout=0.1)
            except queue.Empty:
                continue
            self.unregister_generation(sid)

    # -- watchdog -----------------------------------------------------------
    def _watchdog_loop(self):
        while not self._wd_stop.is_set():
            cs = self.cs
            if cs is not None:
                delivery, since = cs
                if not delivery.discarded and time.time() - since > T_CS:
                    delivery.discarded = True
                    log("watchdog",
                        f"critical section over budget (> {T_CS}s); commit "
                        f"of sid={delivery.sid} marked for discard")
            self._wd_stop.wait(0.01)

    # -- checks --------------------------------------------------------------
    def _target_socket(self, sid):
        sock, _ = eio_socket_of(self.sio, sid)
        return sock

    def _recheck(self, delivery, snap_epoch):
        rec = self.sessions.get(delivery.sid)
        if rec is None:
            return "REJECTED_GENERATION", "sid not registered"
        if rec.generation != delivery.generation:
            return "REJECTED_GENERATION", (
                f"gen {rec.generation} != snapshot {delivery.generation}")
        # quarantine BEFORE the plain-close check (round 3, R2): a
        # cleanup-failed SID must not be laundered into a normal disconnect
        # by the reaper's generation bump, so the terminal state stays
        # REJECTED_QUARANTINED even after the bump (S9). The round-2 S3
        # setup (quarantined, still alive) hits the same branch.
        if rec.quarantined:
            return "REJECTED_QUARANTINED", "quarantined"
        if not rec.alive:
            return "REJECTED_CLOSED", "record not alive"
        if delivery.sid in self.dead_marks:
            return "REJECTED_CLOSED", (
                f"dead mark: {self.dead_marks[delivery.sid]}")
        if delivery.user_id in self.closed_users:
            return "REJECTED_GATE_CLOSED", "user gate closed"
        if self.epoch != snap_epoch:
            return "REJECTED_EPOCH", (
                f"epoch {self.epoch} != snapshot {snap_epoch}")
        if not self.sio.server.manager.is_connected(delivery.sid, "/"):
            return "REJECTED_NOT_CONNECTED", "manager lost the sid"
        return None, ""

    # -- delivery phases -----------------------------------------------------
    def phase1_snapshot(self, delivery: Delivery) -> bool:
        tid = threading.get_ident()
        if self.holder == tid:
            delivery.result = "REJECTED_RECURSIVE"
            delivery.detail = "re-entrant deliver from inside the gate"
            return False
        if not self.lock.acquire(timeout=T_LOCKWAIT):
            delivery.result = "REJECTED_LOCK_TIMEOUT"
            delivery.detail = f"snapshot acquire exceeded {T_LOCKWAIT}s"
            return False
        self.holder = tid
        self.cs = (delivery, time.time())
        try:
            delivery.t_snap_epoch = self.epoch
            err, detail = self._recheck(delivery, snap_epoch=self.epoch)
            delivery.result = err
            delivery.detail = detail
            delivery.t_snap = tnow()
            return err is None
        finally:
            self.cs = None
            self.holder = None
            self.lock.release()

    def phase23_commit(self, delivery: Delivery, auth_fn=None,
                       on_lock_acquired=None) -> Delivery:
        # phase ② authoritative read out of lock (production: independent DB)
        reader = auth_fn if auth_fn is not None else (
            lambda user: self.authority.read(user, budget=T_DB))
        try:
            state = reader(delivery.user_id)
            delivery.t_auth = tnow()
        except TimeoutError as exc:
            delivery.result = "REJECTED_DB_TIMEOUT"
            delivery.detail = str(exc)
            return delivery
        except Exception as exc:
            delivery.result = "REJECTED_AUTH_FAILED"
            delivery.detail = f"{type(exc).__name__}: {exc}"
            return delivery
        if state != "active":
            delivery.result = "REJECTED_STATE"
            delivery.detail = f"authority state={state}"
            return delivery
        # phase ③ re-validate and commit under the gate; commit = queue.put
        if not self.lock.acquire(timeout=T_LOCKWAIT):
            delivery.result = "REJECTED_LOCK_TIMEOUT"
            delivery.detail = f"commit acquire exceeded {T_LOCKWAIT}s"
            return delivery
        self.holder = threading.get_ident()
        self.cs = (delivery, time.time())
        try:
            err, detail = self._recheck(delivery, snap_epoch=delivery.t_snap_epoch)
            if err is not None:
                delivery.result = err
                delivery.detail = detail
                return delivery
            if on_lock_acquired is not None:
                on_lock_acquired()
            self.guard.enter_internal()
            try:
                self.sio.emit(EVENT, delivery.payload, to=delivery.sid)
            finally:
                self.guard.exit_internal()
            delivery.t_commit = tnow()
            # post-emit liveness check: Socket.send has no return value, and
            # the ping-timeout branch returns silently without a commit, so a
            # bare "emit returned" must NOT be read as committed. Fail-closed.
            sock = self._target_socket(delivery.sid)
            if sock is None or sock.closing or sock.closed:
                delivery.result = "REJECTED_CLOSED_UNCERTAIN"
                delivery.detail = (
                    "socket closing/closed at post-emit check; commit state "
                    "uncertain, treated as rejected (fail-closed)")
            else:
                delivery.result = "DELIVERED"
        except GateDiscarded:
            delivery.result = "REJECTED_TIMEOUT_DISCARDED"
            delivery.detail = "watchdog discard before transport commit"
        except Exception as exc:
            delivery.result = "REJECTED_CLOSED"
            delivery.detail = f"library failure: {type(exc).__name__}: {exc}"
        finally:
            self.cs = None
            self.holder = None
            self.lock.release()
        return delivery

    def deliver_with_snapshot(self, delivery: Delivery, auth_fn=None,
                              on_lock_acquired=None) -> Delivery:
        if self.phase1_snapshot(delivery):
            return self.phase23_commit(delivery, auth_fn=auth_fn,
                                       on_lock_acquired=on_lock_acquired)
        return delivery

    def stop(self):
        self._wd_stop.set()
        self.reaper_stop.set()
        self._watchdog.join(timeout=1)
        self._reaper.join(timeout=1)


# ---------------------------------------------------------------------------
# server/client fixture
# ---------------------------------------------------------------------------
class Fixture:
    def __init__(self, authority: Authority, guard: EmitGuard):
        self.app = Flask(__name__)
        self.sio = SocketIO(self.app, async_mode="threading",
                            logger=False, engineio_logger=False)
        self.server = make_server("127.0.0.1", 5010, self.app, threaded=True)
        self.thread = threading.Thread(
            target=self.server.serve_forever, name="e1-http", daemon=True)
        self.authority = authority
        self._guard = guard
        self.gate: Optional[Gate] = None
        self.raw_emit = None
        self.raw_server_emit = None
        self._disconnect_handler = None
        self.sid_by_user: Dict[str, str] = {}
        self._map_lock = threading.Lock()

    def start(self):
        self.thread.start()

    def stop(self):
        if self.gate is not None:
            self.gate.stop()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def new_gate(self) -> Gate:
        if self.gate is not None:
            self.gate.stop()
        self.gate = Gate(self.sio, self.authority, self._guard)
        return self.gate

    def install_guard(self, guard: EmitGuard):
        self._guard = guard
        self.raw_emit = guard.wrap(self.sio)

    def connect_client(self, user):
        client = socketio_client.Client(reconnection=False)
        collector = ClientCollector(user, client)
        client.connect("http://127.0.0.1:5010", transports=["websocket"],
                       wait_timeout=5, auth={"user": user})
        sid = self.wait_sid(user)
        return client, collector, sid

    def wait_sid(self, user, timeout=3.0):
        ok = wait_for(lambda: self.sid_by_user.get(user), timeout)
        assert ok, f"no sid registered for {user}"
        return self.sid_by_user[user]

    def wire_handlers(self):
        from flask import request  # flask_socketio attaches .sid/.namespace

        @self.sio.on("connect")
        def _connected(auth=None):
            user = (auth or {}).get("user", "anon")
            sid = request.sid
            # connect runs outside any delivery critical section, so the
            # bounded blocking register here cannot collide with delivery.
            self.gate.register(sid, user)
            with self._map_lock:
                self.sid_by_user[user] = sid
            log("connect", f"user={user} sid={sid}")

        @self.sio.on("disconnect")
        def _disconnected(reason=None):
            # CONTROLLED handler: O(1) unlocked mark; never touches the gate
            # lock; never emits; never joins/leaves rooms (allow/deny list).
            self.gate.on_disconnected(request.sid, reason or "server-close")

        self._disconnect_handler = _disconnected


# ---------------------------------------------------------------------------
# scenarios
# ---------------------------------------------------------------------------
class Results:
    def __init__(self):
        self.rows = []

    def add(self, scenario, ok, detail):
        self.rows.append((scenario, "PASS" if ok else "FAIL", detail))
        log(scenario, f"{'PASS' if ok else 'FAIL'}: {detail}")

    def summary(self):
        return list(self.rows)


def scenario_negatives(fixture, results):
    """Round-1 negative probes replayed on a dedicated probe connection."""
    naive = threading.Lock()
    saw_locked = threading.Event()
    gate = fixture.gate
    guarded_emit = fixture.sio.emit

    def combined_probe_disconnect(reason=None):
        from flask import request  # flask_socketio attaches .sid/.namespace
        gate.on_disconnected(request.sid, reason or "probe-close")
        if not naive.acquire(blocking=False):
            saw_locked.set()
        else:
            naive.release()

    def injected_emit(event, data=None, **kwargs):
        sid = kwargs["to"]
        fixture.sio.server.enter_room(sid, "e1-probe", namespace="/")
        fixture.sio.server.disconnect(sid, namespace="/")
        return fixture.raw_emit(event, data, to=sid)

    fixture.sio.on("disconnect")(combined_probe_disconnect)
    try:
        client = socketio_client.Client()
        client.connect("http://127.0.0.1:5010", transports=["websocket"],
                       wait_timeout=5, auth={"user": "probe"})
        sid = fixture.wait_sid("probe")
        # N1: naive lock + injected emit callbacks (round-1 baseline)
        fixture.sio.emit = injected_emit
        try:
            with naive:
                fixture.sio.emit("e1-probe", {"probe": 1}, to=sid)
        except Exception as exc:
            log("N1", f"injected emit raised {type(exc).__name__} (expected)")
        assert saw_locked.is_set(), "disconnect callback did not run under lock"
        results.add(
            "N1 negative replay", True,
            "naive lock + injected callbacks: disconnect handler ran "
            "synchronously while the naive gate was held (round-1 baseline)")
        client.disconnect()
        # N2: real expired ping, no monkeypatch, on a fresh probe connection
        fixture.sio.emit = guarded_emit
        saw_locked.clear()
        client2 = socketio_client.Client()
        client2.connect("http://127.0.0.1:5010", transports=["websocket"],
                        wait_timeout=5, auth={"user": "probe2"})
        sid2 = fixture.wait_sid("probe2")
        esock, _ = eio_socket_of(fixture.sio, sid2)
        assert esock is not None, "probe2 engine.io socket missing"
        esock.last_ping = time.time() - fixture.sio.server.eio.ping_timeout - 10
        with naive:
            fixture.raw_emit("e1-probe2", {"probe": 2}, to=sid2)
        assert saw_locked.is_set(), "expired-ping disconnect did not run"
        results.add(
            "N2 negative replay", True,
            "real expired ping synchronously entered disconnect while the "
            "naive gate was held; no monkeypatch (round-1 baseline)")
        client2.disconnect()
    finally:
        fixture.sio.emit = guarded_emit
        fixture.sio.on("disconnect")(fixture._disconnect_handler)


def scenario_1(fixture, gate, collectors, results):
    """① re-entrancy injected into the gate's in-lock emit."""
    a_client, a_col, a_sid = collectors["uA"]
    b_client, b_col, b_sid = collectors["uB"]
    seen = {"recursive": None, "naked": None, "disconnect": None}
    inj_on = {"on": False}

    orig_send_eio_packet = fixture.sio.server._send_eio_packet

    def injecting_send_eio_packet(eio_sid, pkt):
        if inj_on["on"]:
            # runs inside the gate critical section (deliver call stack)
            if seen["recursive"] is None:
                d = Delivery(sid=a_sid,
                             generation=gate.sessions[a_sid].generation,
                             user_id="uA", payload={"inj": "recursive"})
                gate.deliver_with_snapshot(d)
                seen["recursive"] = f"{d.result}"
            if seen["disconnect"] is None:
                try:
                    fixture.sio.server.disconnect(a_sid, namespace="/")
                    seen["disconnect"] = "completed"
                except Exception as exc:
                    seen["disconnect"] = f"raised {type(exc).__name__}"
            if seen["naked"] is None:
                seen["naked"] = "attempted"     # occupy first: no re-entry
                try:
                    fixture.sio.emit(EVENT, {"inj": "naked"}, to=b_sid)
                    seen["naked"] = "passed (same-stack token shared)"
                except GateBypassError:
                    seen["naked"] = "blocked"
        return orig_send_eio_packet(eio_sid, pkt)

    fixture.sio.server._send_eio_packet = injecting_send_eio_packet
    try:
        inj_on["on"] = True
        d = Delivery(sid=a_sid, generation=gate.sessions[a_sid].generation,
                     user_id="uA", payload={"s": 1})
        started = time.time()
        gate.deliver_with_snapshot(d)
        elapsed = time.time() - started
        inj_on["on"] = False
        no_deadlock = elapsed < 5.0
        recursive_rejected = seen["recursive"] == "REJECTED_RECURSIVE"
        results.add(
            "S1 reentrancy",
            no_deadlock and recursive_rejected
            and seen["disconnect"] == "completed",
            f"callbacks injected inside the gate emit: recursive deliver -> "
            f"{seen['recursive']} (no deadlock, {elapsed:.2f}s); injected "
            f"disconnect -> {seen['disconnect']}; same-stack naked emit -> "
            f"{seen['naked']}; outer deliver -> {d.result}")
    finally:
        fixture.sio.server._send_eio_packet = orig_send_eio_packet
        inj_on["on"] = False
    # business-thread bypass outside the gate must raise
    try:
        fixture.sio.emit(EVENT, {"bypass": True}, to=b_sid)
        bypass_blocked = False
    except GateBypassError:
        bypass_blocked = True
    results.add(
        "S1b guard bypass", bypass_blocked,
        "business-thread direct emit outside the gate -> "
        f"{'GateBypassError (blocked)' if bypass_blocked else 'NOT blocked'}")


def scenario_2(fixture, gate, collectors, results):
    """② disconnect injected while the gate is held."""
    a_client, a_col, a_sid = collectors["uA"]
    d = Delivery(sid=a_sid, generation=gate.sessions[a_sid].generation,
                 user_id="uA", payload={"s": 2})
    holder = {}
    pre_frames = a_col.count()
    orig_read = gate.authority.read

    def authority_with_disconnect(user, budget=T_DB, delay=0.0):
        # runs while T1 is between phases (out-of-lock window)
        try:
            fixture.sio.server.disconnect(a_sid, namespace="/")
            holder["disconnect"] = "completed"
        except Exception as exc:
            holder["disconnect"] = f"raised {type(exc).__name__}"
        return orig_read(user, budget=budget, delay=delay)

    gate.authority.read = authority_with_disconnect
    try:
        gate.deliver_with_snapshot(d)
    finally:
        gate.authority.read = orig_read
    reaped = wait_for(
        lambda: gate.sessions.get(a_sid) is not None
        and not gate.sessions[a_sid].alive, timeout=3)
    gen = gate.sessions[a_sid].generation if gate.sessions.get(a_sid) else -1
    results.add(
        "S2 disconnect under gate",
        d.result == "REJECTED_CLOSED" and bool(reaped)
        and a_col.count() - pre_frames == 0,
        f"server disconnect injected during the out-of-lock window -> "
        f"{holder.get('disconnect')}; deliver -> {d.result} ({d.detail}); "
        f"registry reaped={bool(reaped)} gen={gen}; business frames delta="
        f"{a_col.count() - pre_frames}")


def scenario_3(fixture, gate, collectors, results):
    """③ disconnect and leave_room both fail; zero downstream to that SID."""
    b_client, b_col, b_sid = collectors["uB"]
    rec = gate.sessions[b_sid]
    pre_b_frames = b_col.count()
    # quarantine first (in-lock, cannot fail), then library cleanup fails twice
    gate.lock.acquire()
    rec.quarantined = True
    gate.lock.release()
    orig_disconnect = fixture.sio.server.disconnect
    orig_leave = fixture.sio.server.manager.leave_room
    failures = []

    def fail_disconnect(sid, namespace=None, ignore_queue=False):
        failures.append("disconnect")
        raise RuntimeError("injected disconnect failure")

    def fail_leave_room(sid, namespace=None, room=None):
        failures.append("leave_room")
        raise RuntimeError("injected leave_room failure")

    fixture.sio.server.disconnect = fail_disconnect
    fixture.sio.server.manager.leave_room = fail_leave_room
    try:
        # call the INJECTED functions: both operations fail (mock raise);
        # the real library calls must not execute on failure.
        for call in (lambda: fail_disconnect(b_sid, namespace="/"),
                     lambda: fail_leave_room(b_sid, namespace="/",
                                             room="room-x")):
            try:
                call()
            except RuntimeError:
                pass
    finally:
        fixture.sio.server.disconnect = orig_disconnect
        fixture.sio.server.manager.leave_room = orig_leave
    d = Delivery(sid=b_sid, generation=rec.generation, user_id="uB",
                 payload={"s": "3-q"})
    gate.deliver_with_snapshot(d)
    quarantined_zero = (d.result == "REJECTED_QUARANTINED"
                        and b_col.count() - pre_b_frames == 0
                        and len(failures) == 2)
    # failure isolation: another SID still delivers
    a_client, a_col, a_sid = collectors["uA"]
    pre_a_frames = a_col.count()
    d2 = Delivery(sid=a_sid, generation=gate.sessions[a_sid].generation,
                  user_id="uA", payload={"s": "3-iso"})
    gate.deliver_with_snapshot(d2)
    delivered = wait_for(lambda: a_col.count() >= 1, timeout=3)
    results.add(
        "S3 double failure",
        quarantined_zero and d2.result == "DELIVERED" and bool(delivered),
        f"injected disconnect+leave_room both failed ({len(failures)} "
        f"injections raised); quarantined sid deliver -> {d.result}, "
        f"frames delta={b_col.count() - pre_b_frames}; other sid -> "
        f"{d2.result}, frames delta={a_col.count() - pre_a_frames} "
        f"(failure isolated)")
    rec.quarantined = False


def scenario_9_cleanup_failure_e2e(fixture, gate, clients, results):
    """R2 (review N-2): real end-to-end cleanup-failure -> quarantine.

    Unlike the round-2 S3 setup (pre-seeded flag + direct calls), the
    failure here is injected on the REAL disconnect cleanup path:
    Server.disconnect -> manager.disconnect -> basic_disconnect ->
    per-room basic_leave_room raises INSIDE the library call (the real
    per-room cleanup entry; Manager.leave_room is only a pass-through the
    internal loop does not use), the exception surfaces to the tail thread
    that called the disconnect, that tail converts the failure through the
    controlled gate API (mark_quarantined), and the reaper converts the
    dead mark into a generation bump under the gate lock. A later delivery
    to the SID must be REJECTED_QUARANTINED with zero downstream while
    another SID still delivers (failure isolation).
    """
    a_client, a_col, a_sid = ensure_live_connection(
        fixture, gate, clients, "uA")
    b_client, b_col, b_sid = ensure_live_connection(
        fixture, gate, clients, "uB")
    q_room = "b5be-q-room"
    orig_leave = fixture.sio.server.manager.basic_leave_room
    arm = {"on": False}
    failed_rooms = []

    def failing_basic_leave_room(sid, namespace, room):
        if arm["on"] and sid == b_sid and room == q_room:
            failed_rooms.append(room)
            raise RuntimeError("injected basic_leave_room failure on the "
                               "real disconnect cleanup path")
        return orig_leave(sid, namespace, room)

    fixture.sio.server.manager.basic_leave_room = failing_basic_leave_room
    gen_before = gate.sessions[b_sid].generation
    pre_b_frames = b_col.count()
    cleanup_error = None
    marked = False
    reaped = False
    try:
        # room setup is a normal out-of-lock operation BEFORE arming
        fixture.sio.server.enter_room(b_sid, q_room, namespace="/")
        arm["on"] = True
        try:
            # real library disconnect: the per-room cleanup inside it hits
            # the injected failure and the exception surfaces here (the
            # tail thread), NOT via a direct call to a mock
            fixture.sio.server.disconnect(b_sid, namespace="/")
        except RuntimeError as exc:
            cleanup_error = str(exc)
        # controlled conversion (the round-2 model's missing link): the
        # tail that caught the failing cleanup marks quarantine; the
        # reaper (already queued by the controlled disconnect handler)
        # owns the generation bump under the gate lock
        marked = gate.mark_quarantined(b_sid)
        arm["on"] = False
        reaped = wait_for(
            lambda: gate.sessions.get(b_sid) is not None
            and not gate.sessions[b_sid].alive, timeout=3)
        gen_after = gate.sessions[b_sid].generation
    finally:
        arm["on"] = False
        fixture.sio.server.manager.basic_leave_room = orig_leave
    d = Delivery(sid=b_sid, generation=gate.sessions[b_sid].generation,
                 user_id="uB", payload={"s": "9-q"})
    gate.deliver_with_snapshot(d)
    frames_b = b_col.count() - pre_b_frames
    # failure isolation: another SID still delivers
    pre_a_frames = a_col.count()
    d2 = Delivery(sid=a_sid, generation=gate.sessions[a_sid].generation,
                  user_id="uA", payload={"s": "9-iso"})
    gate.deliver_with_snapshot(d2)
    delivered = wait_for(lambda: a_col.count() > pre_a_frames, timeout=3)
    ok = (cleanup_error is not None and len(failed_rooms) >= 1
          and marked and reaped and gen_after > gen_before
          and d.result == "REJECTED_QUARANTINED" and frames_b == 0
          and d2.result == "DELIVERED" and bool(delivered))
    results.add(
        "S9 cleanup failure -> quarantine (e2e)", ok,
        f"real Server.disconnect cleanup path: per-room basic_leave_room "
        f"failure injected INSIDE the library call (RuntimeError surfaced "
        f"to the tail thread, rooms={failed_rooms}); tail marked "
        f"quarantined={bool(marked)} via the controlled API; reaper bumped "
        f"gen {gen_before}->{gen_after} under the lock; later deliver -> "
        f"{d.result} ({d.detail}), frames delta={frames_b}; other sid -> "
        f"{d2.result}, frames delta={a_col.count() - pre_a_frames} "
        f"(failure isolated)")


def scenario_10_join_room_under_gate(fixture, gate, clients, results):
    """R3 (review N-1): join_room injected inside the gate's in-lock emit
    path (task-card scenario ① literal element).

    A join_room callback (Server.enter_room -> manager.enter_room, the same
    entry the flask_socketio join_room helper ends in) is invoked
    synchronously from the gate's emit call stack. Asserts: the injection
    really runs inside the gate critical section; the gate lock cannot be
    re-entered (non-blocking probe must fail); no deadlock; zero
    mis-delivery (exactly one frame to the target, zero to the joined SID);
    the room side effect is observable and is cleaned out-of-lock.
    """
    a_client, a_col, a_sid = ensure_live_connection(
        fixture, gate, clients, "uA")
    b_client, b_col, b_sid = ensure_live_connection(
        fixture, gate, clients, "uB")
    room = "b5be-lock-join"
    orig_send_eio_packet = fixture.sio.server._send_eio_packet
    inj_on = {"on": False}
    seen = {}

    def injecting_send_eio_packet(eio_sid, pkt):
        if inj_on["on"]:
            # runs inside the gate critical section (deliver call stack)
            seen["in_cs"] = (gate.holder == threading.get_ident())
            # re-entry probe: while the gate is held, a non-blocking
            # re-acquire must fail; proves join_room neither released nor
            # re-entered the gate lock
            seen["reentry"] = gate.lock.acquire(blocking=False)
            if seen["reentry"]:
                gate.lock.release()     # hygiene only; must not happen
            try:
                fixture.sio.server.enter_room(b_sid, room, namespace="/")
                seen["join"] = "completed"
            except Exception as exc:
                seen["join"] = f"raised {type(exc).__name__}"
        return orig_send_eio_packet(eio_sid, pkt)

    fixture.sio.server._send_eio_packet = injecting_send_eio_packet
    pre_a, pre_b = a_col.count(), b_col.count()
    try:
        inj_on["on"] = True
        d = Delivery(sid=a_sid, generation=gate.sessions[a_sid].generation,
                     user_id="uA", payload={"s": 10})
        started = time.time()
        gate.deliver_with_snapshot(d)
        elapsed = time.time() - started
        inj_on["on"] = False
    finally:
        fixture.sio.server._send_eio_packet = orig_send_eio_packet
        inj_on["on"] = False
    got = wait_for(lambda: a_col.count() - pre_a >= 1, timeout=3)
    joined = {sid for sid, _ in fixture.sio.server.manager.get_participants(
        "/", room)}
    ok = (d.result == "DELIVERED" and bool(got)
          and a_col.count() - pre_a == 1 and b_col.count() - pre_b == 0
          and elapsed < 5.0
          and seen.get("in_cs") is True and seen.get("reentry") is False
          and seen.get("join") == "completed" and b_sid in joined)
    results.add(
        "S10 join_room injected under the gate", ok,
        f"join_room (Server.enter_room -> manager.enter_room) injected on "
        f"the gate's in-lock emit path: ran inside the critical section "
        f"(in_cs={seen.get('in_cs')}); gate-lock re-entry probe refused "
        f"(reentry={seen.get('reentry')}); join -> {seen.get('join')}; no "
        f"deadlock ({elapsed:.2f}s); outer deliver -> {d.result} with "
        f"exactly one frame to the target (delta={a_col.count() - pre_a}) "
        f"and zero frames to the joined sid (delta={b_col.count() - pre_b}"
        f"); room side effect observed (joined={b_sid in joined}), cleaned "
        f"out-of-lock afterwards")
    # room side effect cleaned OUT of the gate (allow-list: room operations
    # belong outside the lock; leave_room on a room whose only member is the
    # joined sid is idempotent and harmless per base_manager)
    fixture.sio.server.manager.leave_room(b_sid, "/", room)


def scenario_4(fixture, gate, collectors, results):
    """④ ABA: old deliveries must never land on a new connection."""
    a_client, a_col, a_sid = collectors["uA"]
    old_gen = gate.sessions[a_sid].generation
    d_old = Delivery(sid=a_sid, generation=old_gen, user_id="uA",
                     payload={"s": 4})
    # phase ① snapshot of the old generation, then real disconnect/reconnect
    assert gate.phase1_snapshot(d_old)
    pre_count = a_col.count()
    a_client.disconnect()
    reaped = wait_for(
        lambda: gate.sessions.get(a_sid) is not None
        and not gate.sessions[a_sid].alive, timeout=3)
    a_client.connect("http://127.0.0.1:5010", transports=["websocket"],
                     wait_timeout=5, auth={"user": "uA"})
    new_sid = fixture.wait_sid("uA")
    new_gen = gate.sessions[new_sid].generation
    gate.phase23_commit(d_old)
    frames_after = a_col.count() - pre_count
    # keep the collectors dict pointing at the live connection
    collectors["uA"] = (a_client, a_col, new_sid)
    results.add(
        "S4 ABA real reconnect",
        d_old.result == "REJECTED_GENERATION" and frames_after == 0
        and new_sid != a_sid,
        f"old delivery (sid=…{a_sid[-6:]}, gen={old_gen}) snapped at phase ①, "
        f"then real disconnect+reconnect (new sid=…{new_sid[-6:]}, "
        f"gen={new_gen}); old commit -> {d_old.result} ({d_old.detail}); "
        f"frames on new connection={frames_after}; reaped={bool(reaped)}")
    # literal SID reuse simulation at module level
    dup = "dup-sid-literal"
    g1 = gate.register(dup, "uX")
    d_dup = Delivery(sid=dup, generation=g1, user_id="uX",
                     payload={"s": "4b"})
    gate.unregister_generation(dup)     # same literal sid re-registered
    g2 = gate.register(dup, "uX")
    gate.deliver_with_snapshot(d_dup)
    results.add(
        "S4b ABA literal reuse",
        d_dup.result == "REJECTED_GENERATION" and g2 > g1,
        f"same literal sid reuse gen {g1}->{g2} (close bump + re-register "
        f"bump, never reused or rewound); stale delivery -> "
        f"{d_dup.result} ({d_dup.detail}); zero delivery to the new "
        f"generation")


def scenario_5(fixture, gate, collectors, results):
    """⑤ injected >= threshold delay in the gate window: deterministic
    failure; other SIDs not blocked. Thresholds pinned: T_CS=0.5s,
    T_LOCKWAIT=0.2s, T_DB=1.0s, T_WAIT=3.0s; injected 0.6s >= T_CS."""
    a_client, a_col, a_sid = collectors["uA"]
    b_client, b_col, b_sid = collectors["uB"]
    # 5a: slow pre-commit window inside the critical section (0.6s >= T_CS);
    # watchdog discards before the transport commit; the other SID's delivery
    # fails closed on its bounded lock wait instead of being blocked.
    d = Delivery(sid=a_sid, generation=gate.sessions[a_sid].generation,
                 user_id="uA", payload={"s": "5a"})
    other = {}
    eio_sid_a = eio_socket_of(fixture.sio, a_sid)[1]
    pre_a_frames = a_col.count()

    def other_deliver():
        t0 = time.time()
        d2 = Delivery(sid=b_sid, generation=gate.sessions[b_sid].generation,
                      user_id="uB", payload={"s": "5a-other"})
        gate.deliver_with_snapshot(d2)
        other["result"] = d2.result
        other["elapsed"] = time.time() - t0

    def start_other():
        t = threading.Thread(target=other_deliver, name="s5-other")
        t.start()
        other["thread"] = t

    started = gate.phase1_snapshot(d)
    assert started
    orig_queue = inject_proxy_queue(fixture.sio, a_sid, delay=INJECT_SLOW_CS,
                                    discard_fn=lambda: d.discarded)
    try:
        puts_marker = LEDGER.marker()
        gate.phase23_commit(d, on_lock_acquired=start_other)
        other["thread"].join(timeout=5)
    finally:
        restore_queue(fixture.sio, a_sid, orig_queue)
    puts_delta = len(LEDGER.message_puts_between(puts_marker))
    ok = (d.result == "REJECTED_TIMEOUT_DISCARDED" and puts_delta == 0
          and a_col.count() - pre_a_frames == 0
          and other["result"] == "REJECTED_LOCK_TIMEOUT"
          and other["elapsed"] < T_LOCKWAIT + 0.2)
    results.add(
        "S5a slow commit discarded", ok,
        f"0.6s pre-commit window >= T_CS={T_CS}s: watchdog discarded before "
        f"the commit -> {d.result}; observed MESSAGE puts delta={puts_delta}; "
        f"frames delta={a_col.count() - pre_a_frames}; other sid -> "
        f"{other['result']} in {other['elapsed']:.2f}s (bounded "
        f"{T_LOCKWAIT}s wait, not blocked)")

    # 5b: real library timeout path (expired ping), no monkeypatch
    esock, _ = eio_socket_of(fixture.sio, a_sid)
    esock.last_ping = time.time() - fixture.sio.server.eio.ping_timeout - 10
    d = Delivery(sid=a_sid, generation=gate.sessions[a_sid].generation,
                 user_id="uA", payload={"s": "5b"})
    pre_a_frames = a_col.count()
    puts_marker = LEDGER.marker()
    gate.deliver_with_snapshot(d)
    puts_delta = len(LEDGER.message_puts_between(puts_marker))
    results.add(
        "S5b real ping-timeout",
        d.result == "REJECTED_CLOSED_UNCERTAIN" and puts_delta == 0
        and a_col.count() - pre_a_frames == 0,
        f"real expired ping during the gate emit: emit returned without a "
        f"commit (silent library branch); post-emit closing check -> "
        f"{d.result}; observed MESSAGE puts delta={puts_delta}; frames delta="
        f"{a_col.count() - pre_a_frames}")
    esock.last_ping = None  # restore sane ping state for later scenarios

    # 5c: slow authoritative read out of lock does not block other SIDs
    a_client, a_col, a_sid = ensure_live_connection(
        fixture, gate, collectors, "uA")
    orig_read = gate.authority.read
    slow_arm = {"armed": True}

    def slow_read(user, budget=T_DB, delay=0.0):
        if user == "uA" and slow_arm["armed"]:
            return orig_read(user, budget=budget, delay=INJECT_SLOW_DB)
        return orig_read(user, budget=budget, delay=delay)

    gate.authority.read = slow_read
    d = Delivery(sid=a_sid, generation=gate.sessions[a_sid].generation,
                 user_id="uA", payload={"s": "5c"})
    started = time.time()
    gate.deliver_with_snapshot(d)
    slow_elapsed = time.time() - started
    slow_arm["armed"] = False
    d2 = Delivery(sid=b_sid, generation=gate.sessions[b_sid].generation,
                  user_id="uB", payload={"s": "5c-other"})
    pre_b_frames = b_col.count()
    t0 = time.time()
    gate.deliver_with_snapshot(d2)
    fast_elapsed = time.time() - t0
    delivered = wait_for(lambda: b_col.count() > pre_b_frames, timeout=3)
    gate.authority.read = orig_read
    results.add(
        "S5c slow authority bounded",
        d.result == "REJECTED_DB_TIMEOUT" and d2.result == "DELIVERED"
        and bool(delivered) and fast_elapsed < 1.0,
        f"1.5s authoritative read > T_DB={T_DB}s: deliver -> {d.result} "
        f"({slow_elapsed:.2f}s); other sid -> {d2.result} in "
        f"{fast_elapsed:.2f}s, frames delta={b_col.count() - pre_b_frames} "
        f"(not blocked)")


def scenario_6(fixture, gate, collectors, results):
    """⑥ concurrent epoch bump across the check->commit window (barrier)."""
    a_client, a_col, a_sid = ensure_live_connection(
        fixture, gate, collectors, "uA")
    b_client, b_col, b_sid = collectors["uB"]
    rec = gate.sessions[a_sid]
    log("S6", f"live sid=…{a_sid[-6:]} gen={rec.generation} alive={rec.alive} "
        f"dead_mark={a_sid in gate.dead_marks} epoch={gate.epoch}")

    # 6a: stale authoritative read; epoch re-validation must reject.
    # Pure bump (no banned users) so the rejection is attributable to the
    # epoch re-check alone.
    d = Delivery(sid=a_sid, generation=rec.generation,
                 user_id="uA", payload={"s": "6a"})
    bump_time = {}
    pre_a_frames = a_col.count()
    b1 = threading.Barrier(2)
    b2 = threading.Event()

    def t1_flow():
        if not gate.phase1_snapshot(d):
            return
        b1.wait(timeout=3)                    # T2 bumps while T1 waits here
        b2.wait(timeout=3)                    # T2 done bumping
        stale_reader = lambda user: gate.authority.read_stale(user)
        gate.phase23_commit(d, auth_fn=stale_reader)

    def t2_flow():
        b1.wait(timeout=3)
        gate.authority.mark_banned("uA")       # authority moves first...
        bump_time["t"] = gate.close_gate([])   # ...then door-close bump
        b2.set()

    t2 = threading.Thread(target=t2_flow, name="s6-t2")
    t1 = threading.Thread(target=t1_flow, name="s6-t1")
    t2.start()
    t1.start()
    t1.join(timeout=5)
    t2.join(timeout=5)
    frames_6a = a_col.count() - pre_a_frames
    six_a_ok = (d.result == "REJECTED_EPOCH" and frames_6a == 0)
    results.add(
        "S6a bump before commit (door wins)", six_a_ok,
        f"T1 snapshot epoch={d.t_snap_epoch}; T2 banned + door-close bump -> "
        f"epoch={gate.epoch} (t_bump={bump_time.get('t', -1):.3f}); T1's "
        f"stale authority read=active, recheck -> {d.result} ({d.detail}); "
        f"frames delta={frames_6a}; no late re-delivery")
    gate.authority.refresh_stale()

    # 6b: authority visible before T1's read, with the door not yet closed:
    # T2's authority commit precedes the door-close bump, so T1's current
    # read sees `banned` and rejects at phase ②.
    d = Delivery(sid=a_sid, generation=gate.sessions[a_sid].generation,
                 user_id="uA", payload={"s": "6b"})
    gate.authority.mark_banned("uA")       # T2 authority commit visible first
    gate.deliver_with_snapshot(d)          # T1's current read sees banned
    gate.close_gate(["uA"])                # door-close bump follows
    results.add(
        "S6b visible authority", d.result == "REJECTED_STATE",
        f"T2 authority commit visible to T1's current read (door not yet "
        f"closed) -> {d.result} ({d.detail}); frames delta="
        f"{a_col.count() - pre_a_frames}; door-close bump afterwards")
    gate.authority.users["uA"] = "active"
    gate.open_gate(["uA"])     # reopen door with another bump (R7)

    # 6c: bump attempted DURING the emit (commit-first variant); T2 starts
    # from inside the gate critical section via on_lock_acquired.
    d = Delivery(sid=b_sid, generation=gate.sessions[b_sid].generation,
                 user_id="uB", payload={"s": "6c"})
    orig_queue = inject_proxy_queue(fixture.sio, b_sid, delay=0.3)
    bump_time = {}
    pre_b_frames = b_col.count()
    try:
        def t2_flow():
            bump_time["t"] = gate.close_gate(["uB"])

        t2 = threading.Thread(target=t2_flow, name="s6c-t2")
        puts_marker = LEDGER.marker()
        gate.deliver_with_snapshot(d, on_lock_acquired=t2.start)
        t2.join(timeout=5)
    finally:
        restore_queue(fixture.sio, b_sid, orig_queue)
    got = wait_for(lambda: b_col.count() - pre_b_frames >= 1, timeout=3)
    time.sleep(0.3)     # ensure no late duplicates
    total = b_col.count() - pre_b_frames
    puts = LEDGER.message_puts_between(puts_marker)
    t_put = puts[-1][1] if puts else -1.0
    t_bump = bump_time.get("t", 1e9)
    t_recv = b_col.events[-1][0] if b_col.events else -1.0
    commit_first = t_put >= 0 and t_put < t_bump
    results.add(
        "S6c bump during emit (commit wins)",
        d.result == "DELIVERED" and bool(got) and total == 1 and commit_first,
        f"emit held the gate ~0.3s; T2's close_gate started inside the "
        f"critical section and blocked on the gate until after the commit: "
        f"t_put={t_put:.6f} < t_bump={t_bump:.6f}; deliver -> {d.result}; "
        f"frames delta={total} (exactly once)")
    results.add(
        "BOUNDARY-2 commit-first accepted",
        bool(got) and total == 1 and commit_first,
        f"frame committed before the door-close arrived after the bump "
        f"(t_put={t_put:.6f} < t_bump={t_bump:.6f} <= t_recv={t_recv:.6f}) to "
        f"the same still-valid SID; accepted as historical signal, not a new "
        f"authorization; no rollback of the in-flight frame")
    results.add(
        "BOUNDARY-1 door-first rejected", six_a_ok,
        f"S6a evidence: once the close/bump won the gate order, the queue "
        f"item never reached the transport (no MESSAGE commit observed), the "
        f"stale delivery was rejected at recheck (REJECTED_EPOCH), zero "
        f"client frames; the two orders are mutually exclusive because both "
        f"the commit and the bump hold the same gate lock")
    gate.open_gate(["uB"])     # reopen for later scenarios


def scenario_redis(fixture, gate, collectors, results, r_real):
    """Real Redis: db4 live path + real unreachable-endpoint failure path."""
    a_client, a_col, a_sid = ensure_live_connection(
        fixture, gate, collectors, "uA")
    r_bad = redis.Redis(
        host="127.0.0.1", port=1, db=4, socket_connect_timeout=0.3,
        socket_timeout=0.3,
        retry=redis.retry.Retry(redis.backoff.NoBackoff(), 1),
        retry_on_error=[])
    started = time.time()
    try:
        r_bad.ping()
        failed, err = False, "no error"
    except Exception as exc:
        failed, err = True, type(exc).__name__
    elapsed = time.time() - started
    d = Delivery(sid=a_sid, generation=gate.sessions[a_sid].generation,
                 user_id="uA", payload={"s": "redis"})
    pre_a_frames = a_col.count()

    orig_read = gate.authority.read

    def read_with_redis(user, budget=T_DB, delay=0.0):
        state = orig_read(user, budget=budget, delay=delay)
        r_bad.ping()      # authority probe depending on a real Redis
        return state

    gate.authority.read = read_with_redis
    gate.deliver_with_snapshot(d)
    gate.authority.read = orig_read
    results.add(
        "S7 redis failure fail-closed",
        failed and d.result == "REJECTED_AUTH_FAILED"
        and a_col.count() - pre_a_frames == 0 and elapsed < 1.5,
        f"unreachable real redis endpoint -> {err} in {elapsed:.2f}s "
        f"(bounded); delivery with the redis-dependent authority probe -> "
        f"{d.result} ({d.detail}); frames delta="
        f"{a_col.count() - pre_a_frames}; zero delivery")
    key = "b5gate-proto:round2"
    r_real.set(key, "1")
    val = r_real.get(key)
    r_real.delete(key)
    results.add(
        "S8 real redis db4 live path", val == b"1",
        f"db4 SET/GET/DEL round-trip ok (value={val!r}); key deleted")


def isolation_check(r_real, phase):
    tables = -1
    try:
        conn = pymysql.connect(
            host=Config.MYSQL_HOST, port=Config.MYSQL_PORT,
            user=Config.MYSQL_USER, password=Config.MYSQL_PASSWORD,
            database="information_schema", connect_timeout=3)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM information_schema.TABLES "
                    "WHERE TABLE_SCHEMA=%s AND TABLE_NAME LIKE %s",
                    (Config.MYSQL_DB, "b5be-%"))
                (tables,) = cur.fetchone()
        finally:
            conn.close()
    except Exception as exc:
        log("isolation", f"{phase}: mysql check unavailable: "
            f"{type(exc).__name__} (E1 does not depend on MySQL)")
    keys = r_real.dbsize()
    log("isolation", f"{phase}: redis db4 keys={keys}; mysql "
        f"{Config.MYSQL_DB!r} b5be- tables={tables}; mongo/chroma untouched "
        f"(no imports, no writes)")
    return keys, tables


def main() -> int:
    # -- environment self-check -------------------------------------------
    assert Config.PORT == 5010
    assert Config.DB_TABLE_PREFIX == "b5be-"
    assert Config.REDIS_DB_BASE == 4
    assert Config.MONGO_DB == "campus_market_b5be"
    assert Config.CHROMA_COLLECTION_SUFFIX == "b5be"
    assert version("Flask-SocketIO") == "5.7.0"
    assert version("python-socketio") == "5.17.0"
    assert version("python-engineio") == "4.14.0"
    r_real = redis.Redis(
        host=Config.REDIS_HOST, port=Config.REDIS_PORT,
        password=Config.REDIS_PASSWORD or None, db=4,
        socket_connect_timeout=2, socket_timeout=2)
    assert r_real.ping()
    keys_before, tables_before = isolation_check(r_real, "before")

    authority = Authority()
    guard = EmitGuard()
    fixture = Fixture(authority, guard)
    install_send_observers(fixture.sio)
    fixture.install_guard(guard)
    results = Results()
    clients = {}
    try:
        fixture.start()
        fixture.wire_handlers()
        gate = fixture.new_gate()
        for user in ("uA", "uB"):
            clients[user] = fixture.connect_client(user)
        log("fixture", f"threading server on 5010; real websocket clients "
            f"uA=…{clients['uA'][2][-6:]} uB=…{clients['uB'][2][-6:]}")

        scenario_negatives(fixture, results)
        scenario_1(fixture, gate, clients, results)
        # S1's injected disconnect closes uA asynchronously; force a fresh
        # connection so later scenarios always use a live registered SID.
        ensure_live_connection(fixture, gate, clients, "uA")
        scenario_2(fixture, gate, clients, results)
        ensure_live_connection(fixture, gate, clients, "uA")
        scenario_3(fixture, gate, clients, results)
        # round-3 review reservations: R2 e2e cleanup-failure -> quarantine
        # (S9; leaves uB disconnected, re-established below) and R3 join_room
        # under the gate (S10).
        scenario_9_cleanup_failure_e2e(fixture, gate, clients, results)
        scenario_10_join_room_under_gate(fixture, gate, clients, results)
        scenario_4(fixture, gate, clients, results)
        scenario_5(fixture, gate, clients, results)
        scenario_6(fixture, gate, clients, results)
        scenario_redis(fixture, gate, clients, results, r_real)

        # -- verdict -------------------------------------------------------
        fails = [r for r in results.summary() if r[1] == "FAIL"]
        print("\n==== E1 round-3 scenario verdicts ====", flush=True)
        for s, v, d in results.summary():
            print(f"  {v:4s}  {s}: {d}", flush=True)
        if fails:
            print(f"E1 ROUND-3: NOT PASSED ({len(fails)} failing checks)",
                  flush=True)
            return 1
        print("E1 ROUND-3: all scenario checks passed (model-level; "
              "prototype pass != production gate correctness)", flush=True)
        return 0
    finally:
        for user, entry in clients.items():
            client = entry[0]
            try:
                if client.connected:
                    client.disconnect()
            except Exception:
                pass
        remove_send_observers()
        fixture.stop()
        r_real.delete("b5gate-proto:round2")
        keys_after, tables_after = isolation_check(r_real, "after")
        leftover = [t.name for t in threading.enumerate()
                    if t is not threading.current_thread()
                    and not t.daemon]
        log("cleanup", f"server stopped; clients closed; non-daemon threads "
            f"left={leftover}; redis db4 keys {keys_before}->{keys_after}; "
            f"mysql b5be- tables {tables_before}->{tables_after}")


if __name__ == "__main__":
    raise SystemExit(main())
