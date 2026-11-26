"""Socket.IO 实例 + 连接注册表 + 出站门控（横切件，类比 ``db`` 只在
``model.py`` 创建的先例）。

实例全项目唯一：``app.py`` 负责 ``socketio.init_app(app)``（TESTING 也
初始化——``socketio.test_client`` 依赖）；事件 handler 注册在
``routes/chat_ws.py`` 的 ``register_socketio_handlers``（router 接线）。

服务形态（决策点 9）：单进程 ``threading`` 模式，不引入 message queue
（演示与课程定位 YAGNI；跨进程扩展备案答辩讲清）。``app.py`` 将
``CORS_ORIGINS`` 同时传给 REST 和 Socket.IO。

------------------------------------------------------------------------------
E1 出站门控生产复用声明（R9/be-4 衔接①；对账方案 ④A1/A2）
------------------------------------------------------------------------------

本模块的 ``Gate``/``Rec``/``Delivery``/``EmitGuard``/``GateBypassError`` 与
阈值常量**逐字复用** ``scripts/b5_ws_gate_proto.py`` @ ``4bfb178b``（E1 第 3
轮终审原型，经独立审查「有保留通过」+ 复核通过）的同一门控模型，**未另写
一套**。生产模块相对原型的变更点逐条列出（清单外零改动）：

1. 时钟源：原型 ``tnow()`` 相对 ``main_start``（实验日志用），生产直接
   ``time.time()``（``close_gate``/``open_gate`` 返回值与投递时间戳）。
2. ``Delivery`` 增加 ``event`` 字段：生产按事件契约逐投递携带事件名
   （原型固定模块级 ``EVENT``）；另增 ``_attempted``/``_resulted`` 两个
   统计簿记标志（D4，不参与投递语义）。``user_id`` 类型由原型的实验
   字符串改为生产 ``int | None``（真实主键）。
3. ``Rec`` 增加 ``conversation_ids`` 字段：原 ``chat_ws._SID_CTX`` 的
   ``{user_id, conversation_ids}`` 上下文并档入同一记录（单一注册表，
   审查重点 9「无第二份注册表」）——``SID_USER_REGISTRY`` 即 ``gate.sessions``
   的模块级别名；``quarantined`` 标志按 §链.3 在记录上（入站隔离与出站
   复核同源同值，S9 转换经 ``mark_quarantined``）。
4. ``Gate.register`` 增加可选 ``conversation_ids`` 参数（默认 ``None`` 行为
   与原型逐字一致），并新增 ``set_conversations``/``append_conversation``
   两个锁内 O(1) 登记辅助（握手串行窗口内 join 清单登记用）。
5. 权威源由原型的进程内 ``Authority`` 对象改为**调用方注入回调**
   ``auth_fn``（生产 = services 层独立短连接 RC 当前读，对账方案 ③/D2）；
   ``auth_fn`` 缺省时 fail-closed 判 ``REJECTED_AUTH_FAILED``。
6. 新增批量投递 ``deliver_batch``：同一事件的 N 个候选 SID 在**一次**
   phase① 锁内快照、一次锁外权威读、一次 phase③ 锁内逐 SID 重验+投递
   （P2.4「短门控锁内快照…再取锁逐 SID 核验投递」的事件级原子裁定）；
   逐 SID 的 ``_recheck``/传输提交/post-emit 检查与原型单 SID 路径逐字同
   一把锁同一全序（关门 bump 与提交互斥关系不变）。
7. 新增 ``register_reap_hook``：reaper 持锁转世代**之后**、锁外调用收尾
   挂钩（presence 下线推送/在线键清理由 routes/chat_ws 注册的业务回调承
   担）；挂钩异常仅记录，绝不回流门控状态（受控 handler 纪律）。
8. 新增 ``snapshot_candidates``：锁内按用户 id 集合枚举活跃 SID 候选
   （P2.4「以当前会话双方用户 ID 查进程内注册表中双方所有仍活跃 SID」），
   纯内存读 + ``manager.is_connected``（允许清单第 4 项）。
9. 新增 D4 监控统计暴露面（``stats_snapshot``/``gate_stats``）与
   ``REJECTED_EPOCH`` 结构化告警日志；阈值语义不变（对账方案 D4：本轮仅
   记录/暴露，「立项改粒度」属未来决策）。
10. 新增 ``reset_for_tests``/``quiet``（仅 pytest 隔离调用；生产生命周期内
    世代绝不回退，R7）。
11. post-emit 存活检查区分两种传输形态：真实 engine.io socket 判
    ``closing/closed/None``（原型逐字）；flask_socketio **test client**
    以实例属性替换 ``_send_eio_packet``（无 eio socket，包由 mock 同步入
    队），该形态下 ``None`` 不构成静默丢包，等价防线为 ``is_connected``
    重验——真实服务器路径行为与原型逐字一致。

**允许·禁止清单（ⓑ 审查基准；E1 第 2 轮报告 :85-102 + 第 3 轮更新 :197-200
合并版全文迁入，生产逐条对齐，偏离即重跑 E1）**

门控锁内允许（全部实测无重入、无阻塞、无回调）：

1. 门控自身内存结构读写：``sessions``/``epoch``/``dead_marks``/``closed_users``/
   临界区簿记（``holder``/``cs``）与统计簿记（专用小锁，先例 = E1 实验仪
   ``SendLedger._lock`` 同在临界区内使用）。
2. ``socketio.Server.emit``（经守卫令牌；内部路径：packet 构造/encode →
   ``manager.get_participants`` → ``_send_eio_packet`` → ``eio.send_packet``
   → ``Socket.send`` → ``check_ping_timeout`` → ``queue.put``）。
3. 库在 send 内部可能触发的 ``Socket.close`` → **受控 disconnect handler**
   （O(1) 无锁标记 + 入队，禁止 emit/取锁/房间操作）→ ``send(CLOSE)`` →
   ``queue.put(None)``。
4. ``manager.is_connected(sid)``（纯 dict 读）与 eio sockets 字典查找
   （post-emit 存活检查用）；生产另含 ``server.__dict__`` 一次性读（测试
   mock 传输形态判别，见变更点 11）。
5. 标准库 logger。

门控锁内禁止（清单外一律停下上报）：

1. 门控锁重入或任何其他锁等待（``time.sleep``、DB/Redis/网络 IO）。
2. ``socketio.Server.disconnect``、``manager.enter_room/leave_room/disconnect``、
   ``flask_socketio.join_room/leave_room/disconnect/emit`` 模块级函数
   （房间与断连清理全部锁外由 reaper/收尾线程执行；S10 实证锁内房间操作
   可执行但会变更共享房间状态，维持禁止）。
3. 用户回调内的一切门控 API（重入检测拒绝：``REJECTED_RECURSIVE``）。
4. 直接调用 ``Socket.send``/``eio.send``/``_send_eio_packet`` 以下层的库
   内部（守卫不覆盖）。

锁外允许/职责：独立 DB 权威 RC 当前读（services 层，禁 ``FOR UPDATE``，
D2）、Redis 在线键查询、``Server.disconnect``/房间清理（reaper/收尾线程）、
关门 ``close_gate``（持锁 bump，关门优先可阻塞等待，等待上界=最长临界区
时长，有界）、``mark_quarantined``（收尾线程，锁内 O(1) 单向标记）。

**阈值钉死不变（G5；对账方案 ④D4）**：``T_CS=500ms`` / ``T_LOCKWAIT=200ms``
/ ``T_DB=1000ms`` / ``T_WAIT=3000ms``；传输提交点 = engineio
``socket.py:77`` ``queue.put(pkt)``（N-5 勘误后行号）。
"""

import dataclasses
import logging
import queue
import threading
import time
from collections.abc import Callable, Iterable
from typing import Any

from flask_socketio import SocketIO

logger = logging.getLogger(__name__)

socketio = SocketIO(async_mode="threading")

# ---------------------------------------------------------------------------
# 钉死阈值（E1 G5，逐字沿用；生产不得调整——调整即偏离清单，重跑 E1）
# ---------------------------------------------------------------------------
T_CS = 0.5          # 临界区 watchdog 预算（正常 <2ms；场景⑤注入 600ms ≥ 阈值）
T_LOCKWAIT = 0.2    # 门控锁有界等待；超时 = fail-closed 拒绝
T_DB = 1.0          # 锁外权威读预算（不影响锁）
T_WAIT = 3.0        # 调用方等终态上界（测试断言引用——N-5 一致性修正）


class GateBypassError(Exception):
    """emit 守卫：门控令牌外的直接 ``Server.emit``（业务线程绕过）必抛。"""


class GateDiscarded(Exception):
    """watchdog 丢弃超预算提交时由注入队列抛出（E1 场景⑤ 仪器语义）。"""


@dataclasses.dataclass
class Rec:
    """单 SID 注册记录（E1 同构 + ``conversation_ids`` 并档，见变更点 3）。"""

    sid: str
    generation: int
    user_id: int | None
    alive: bool = True
    quarantined: bool = False
    conversation_ids: list[int] = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class Delivery:
    """逐 SID 投递任务（E1 同构 + ``event``，见变更点 2）。

    ``result`` 终态语义与原型逐字一致：``DELIVERED`` 或 ``REJECTED_*``
    （fail-closed；post-emit 不确定按拒绝计，绝不误报成功）。
    """

    sid: str
    generation: int
    user_id: int | None
    payload: dict = dataclasses.field(default_factory=dict)
    event: str = ""
    result: str | None = None
    detail: str = ""
    t_snap: float = 0.0
    t_auth: float = 0.0
    t_commit: float = 0.0
    t_snap_epoch: int | None = None
    discarded: bool = False     # 仅由 watchdog 置位
    _attempted: bool = False    # 统计簿记：进入投递流程即计 attempted（D4）
    _resulted: bool = False     # 统计簿记：首个终态只计一次（D4）


AuthFn = Callable[[], str]


class EmitGuard:
    """拦部门控令牌外的直接 Socket.IO emit（业务线程绕过防护）。

    应用层包装（非库文件修改）。已声明边界（E1 报告未证明项 2）：同线程
    门控 emit 调用栈上的裸 emit 共享内部令牌，运行时不可区分——该路径由
    受控 handler 纪律（只标记）+ 允许·禁止清单排除。
    """

    def __init__(self) -> None:
        self._tls = threading.local()

    def enter_internal(self) -> None:
        self._tls.internal = True

    def exit_internal(self) -> None:
        self._tls.internal = False

    def wrap(self, server) -> Callable:
        """单一必经点守卫：``SocketIO.emit`` 与 ``Server.emit`` 均汇入
        ``Server.emit``，守卫该层即覆盖两个入口（B2）。

        按 **server 实例**包裹：flask_socketio 每次 ``init_app`` 都会重建
        ``self.server``（测试多次 ``create_app`` 亦然），守卫随实例标记
        （``_ws_gate_guarded``）幂等重装——旧实例上的包裹随旧实例一并废弃。
        """
        guard = self
        orig_server_emit = server.emit

        def guarded_server_emit(event, data=None, to=None, room=None,
                                skip_sid=None, namespace=None, callback=None,
                                ignore_queue=False):
            if not getattr(guard._tls, "internal", False):
                raise GateBypassError("direct Server.emit outside the gate")
            return orig_server_emit(event, data, to=to, room=room,
                                    skip_sid=skip_sid, namespace=namespace,
                                    callback=callback,
                                    ignore_queue=ignore_queue)

        server.emit = guarded_server_emit
        return orig_server_emit


class Gate:
    """单进程出站门控（E1 同模型；变更点见模块 docstring 逐条清单）。

    锁内允许/禁止清单见模块 docstring（A2 全文迁入）；``_recheck`` 检查
    顺序与原型逐字一致：generation → quarantine（前移，S9）→ alive →
    dead_marks → closed_users → epoch → is_connected。
    """

    def __init__(self, sio: SocketIO, guard: EmitGuard):
        self.sio = sio
        self.guard = guard
        # B2：守卫不在此安装——flask_socketio 的 ``server`` 直到 init_app
        # 才创建；安装点见模块底部 ``_wrap_init_app``（init_app=Socket.IO
        # 实例的唯一启动入口，server 创建即安装，幂等）。
        self.lock = threading.Lock()
        self.epoch = 0
        self.sessions: dict[str, Rec] = {}
        self.dead_marks: dict[str, str] = {}       # 无锁单向标记
        self.closed_users: set[int] = set()
        self.holder: int | None = None              # 持门控锁的线程 tid
        self.cs: tuple[tuple[Delivery, ...], float] | None = None
        self.reap_queue: queue.Queue[str] = queue.Queue()
        self.reaper_stop = threading.Event()
        self._reaper = threading.Thread(
            target=self._reaper_loop, name="gate-reaper", daemon=True)
        self._reaper.start()
        self._wd_stop = threading.Event()
        self._watchdog = threading.Thread(
            target=self._watchdog_loop, name="gate-watchdog", daemon=True)
        self._watchdog.start()
        # 收尾挂钩（生产：routes/chat_ws 注册 presence 收尾；覆盖式注册）
        self._reap_hook: Callable[[str], None] | None = None
        self._followups_in_flight = 0   # 仅 reaper 线程读写（quiet 探针用）
        # D4 监控统计（专用小锁；先例 = E1 SendLedger._lock 临界区簿记）
        self._stats_lock = threading.Lock()
        self._stats: dict[str, int] = {}
        self._init_stats()

    def _init_stats(self) -> None:
        """统计键集稳定预置（监控暴露面恒定键集；计数自 0 起）。"""
        for key in (
            "registered", "unregistered", "gate_closes", "gate_opens",
            "reaped", "quarantine_marks", "deliveries_attempted", "delivered",
            "rejected_generation", "rejected_quarantined", "rejected_closed",
            "rejected_gate_closed", "rejected_epoch", "rejected_not_connected",
            "rejected_state", "rejected_auth_failed", "rejected_db_timeout",
            "rejected_lock_timeout", "rejected_timeout_discarded",
            "rejected_recursive", "rejected_closed_uncertain",
        ):
            self._stats[key] = 0

    def install_guard(self) -> None:
        """B2：守卫安装（init_app 装配钩子调用；按 server 实例标记幂等）。"""
        server = self.sio.server
        if server is None or getattr(server, "_ws_gate_guarded", False):
            return
        self.guard.wrap(server)
        server._ws_gate_guarded = True   # noqa: B010 - 实例级安装标记

    # -- 注册 / 生命周期 -----------------------------------------------------
    def register(self, sid: str, user_id: int | None,
                 conversation_ids: Iterable[int] | None = None) -> int:
        with self.lock:
            prev = self.sessions.get(sid)
            gen = (prev.generation + 1) if prev else 1
            ids = list(conversation_ids) if conversation_ids is not None \
                else (list(prev.conversation_ids) if prev else [])
            self.sessions[sid] = Rec(
                sid=sid, generation=gen, user_id=user_id, conversation_ids=ids)
            self.epoch += 1     # 注册表任何变更都 bump（绝不回退）
            self._bump_stat("registered")
            return self.sessions[sid].generation

    def set_conversations(self, sid: str, conversation_ids: Iterable[int]) -> bool:
        """握手串行窗口内补记 join 清单（锁内 O(1) 簿记；清单整体替换）。"""
        with self.lock:
            rec = self.sessions.get(sid)
            if rec is None:
                return False
            rec.conversation_ids = list(conversation_ids)
            return True

    def append_conversation(self, sid: str, conversation_id: int) -> bool:
        """``conversation:join`` / 会话补挂的锁内登记（集合去重语义）。"""
        with self.lock:
            rec = self.sessions.get(sid)
            if rec is None:
                return False
            if conversation_id not in rec.conversation_ids:
                rec.conversation_ids.append(conversation_id)
            return True

    def unregister_generation(self, sid: str) -> Rec | None:
        with self.lock:
            rec = self.sessions.get(sid)
            if rec and rec.alive:
                rec.alive = False
                rec.generation += 1
                self.epoch += 1
                self._bump_stat("unregistered")
            return self.sessions.get(sid)

    def close_gate(self, user_ids: Iterable[int]) -> float:
        """关门：登记受限用户 + 持锁 bump（R7 规则 3：先锁用户行再关门）。"""
        with self.lock:
            self.closed_users.update(user_ids)
            self.epoch += 1
            self._bump_stat("gate_closes")
            return time.time()

    def open_gate(self, user_ids: Iterable[int]) -> float:
        """开门：commit/rollback 后再次 bump（R7；防 ABA，世代绝不回退）。"""
        with self.lock:
            self.closed_users -= set(user_ids)
            self.epoch += 1
            self._bump_stat("gate_opens")
            return time.time()

    # -- 断连回调：绝不取门控锁 ------------------------------------------------
    def on_disconnected(self, sid: str, reason: Any) -> None:
        """Engine.IO close / ``Server.disconnect`` 内运行。O(1)，无锁。"""
        self.dead_marks[sid] = str(reason)      # 无锁写，单向
        self.reap_queue.put(sid)

    def mark_quarantined(self, sid: str) -> bool:
        """清理失败的受控转换（E1 第 3 轮 S9 / R2 出账）。

        收尾线程在门控锁内置 quarantine：O(1) 短临界区、单向（永不撤销）、
        无 emit、无房间操作。世代推进仍归 reaper。``_recheck`` 中 quarantine
        检查**前移于 alive 之前**：清理失败可疑态不得被世代转换「洗白」。
        """
        with self.lock:
            rec = self.sessions.get(sid)
            if rec is None:
                return False
            rec.quarantined = True
            self._bump_stat("quarantine_marks")
            return True

    def register_reap_hook(self, hook: Callable[[str], None]) -> None:
        """注册 reaper 收尾挂钩（覆盖式；挂钩在锁外调用，异常仅记录）。"""
        self._reap_hook = hook

    def _reaper_loop(self) -> None:
        while not self.reaper_stop.is_set():
            try:
                sid = self.reap_queue.get(timeout=0.1)
            except queue.Empty:
                continue
            # 世代转换本身幂等（E1 逐字）；业务收尾挂钩仅在该标记**首次**
            # 完成转换时触发一次（重复标记不重复推送 presence 下线；同字面
            # SID 重新登记后再断开是新世代，照常触发）
            with self.lock:
                rec = self.sessions.get(sid)
                fresh = bool(rec is not None and rec.alive)
            self.unregister_generation(sid)
            self._bump_stat("reaped")
            if not fresh:
                continue
            self._followups_in_flight += 1
            try:
                hook = self._reap_hook
                if hook is not None:
                    try:
                        hook(sid)
                    except Exception:  # noqa: BLE001 - 挂钩异常只记录，不回流门控
                        logger.exception("gate reap followup failed sid=%s", sid)
            finally:
                self._followups_in_flight -= 1

    def quiet(self) -> bool:
        """测试探针：reap 队列已排空且无在途收尾（隔离纪律用）。"""
        return self.reap_queue.qsize() == 0 and self._followups_in_flight == 0

    # -- watchdog ------------------------------------------------------------
    def _watchdog_loop(self) -> None:
        while not self._wd_stop.is_set():
            batch = self.cs
            if batch is not None:
                deliveries, since = batch
                if time.time() - since > T_CS:
                    for delivery in deliveries:
                        delivery.discarded = True
                    logger.warning(
                        "gate critical section over budget (> %ss); commits "
                        "of %d delivery(ies) marked for discard", T_CS,
                        len(deliveries))
            self._wd_stop.wait(0.01)

    # -- 检查 ------------------------------------------------------------------
    def _target_socket(self, sid: str):
        eio_sid = self.sio.server.manager.eio_sid_from_sid(sid, "/")
        return self.sio.server.eio.sockets.get(eio_sid)

    def _post_emit_ok(self, sid: str) -> bool:
        """post-emit 存活检查（E1 G3：``Socket.send`` 无返回值，静默分支
        存在，「emit 返回」不可读作提交成功——fail-closed）。

        真实传输：socket ``None``/``closing``/``closed`` 一律拒绝（含 eio
        sockets KeyError 静默丢包路径）。flask_socketio test client 以实例
        属性替换 ``_send_eio_packet``（无 eio socket、包由 mock 同步入队），
        该形态下 ``None`` 不构成静默丢包，等价防线为 ``is_connected`` 重验
        （变更点 11）。判定均为纯内存读（允许清单第 4 项）。
        """
        mocked = "_send_eio_packet" in self.sio.server.__dict__
        if mocked:
            return self.sio.server.manager.is_connected(sid, "/")
        sock = self._target_socket(sid)
        return not (sock is None or sock.closing or sock.closed)

    def _recheck(self, delivery: Delivery, snap_epoch: int) -> tuple[str, str]:
        rec = self.sessions.get(delivery.sid)
        if rec is None:
            return "REJECTED_GENERATION", "sid not registered"
        if rec.generation != delivery.generation:
            return "REJECTED_GENERATION", (
                f"gen {rec.generation} != snapshot {delivery.generation}")
        # quarantine 前移于 plain-close 之前（E1 第 3 轮 R2/S9）：清理失败
        # 可疑态不得被 reaper 世代转换洗白为普通断开。
        if rec.quarantined:
            return "REJECTED_QUARANTINED", "quarantined"
        if not rec.alive:
            return "REJECTED_CLOSED", "record not alive"
        if delivery.sid in self.dead_marks:
            return "REJECTED_CLOSED", (
                f"dead mark: {self.dead_marks[delivery.sid]}")
        if delivery.user_id is not None and delivery.user_id in self.closed_users:
            return "REJECTED_GATE_CLOSED", "user gate closed"
        if self.epoch != snap_epoch:
            return "REJECTED_EPOCH", (
                f"epoch {self.epoch} != snapshot {snap_epoch}")
        if not self.sio.server.manager.is_connected(delivery.sid, "/"):
            return "REJECTED_NOT_CONNECTED", "manager lost the sid"
        return None, ""

    # -- 统计（D4 监控暴露面）---------------------------------------------------
    def _bump_stat(self, key: str, by: int = 1) -> None:
        with self._stats_lock:
            self._stats[key] = self._stats.get(key, 0) + by

    def _tally(self, delivery: Delivery) -> None:
        if not delivery._attempted:
            delivery._attempted = True
            self._bump_stat("deliveries_attempted")
        if delivery.result is None or delivery._resulted:
            return
        delivery._resulted = True
        if delivery.result == "DELIVERED":
            self._bump_stat("delivered")
        elif delivery.result.startswith("REJECTED_"):
            self._bump_stat(delivery.result.lower())
            if delivery.result == "REJECTED_EPOCH":
                # D4：误拒监控记录（持续 >5% 即立项改粒度并重跑 E1——未来决策）
                logger.warning(
                    "gate REJECTED_EPOCH sid=%s user=%s detail=%s", delivery.sid,
                    delivery.user_id, delivery.detail)

    def _tally_all(self, deliveries: Iterable[Delivery]) -> None:
        for delivery in deliveries:
            self._tally(delivery)

    def stats_snapshot(self) -> dict[str, int]:
        with self._stats_lock:
            stats = dict(self._stats)
        with self.lock:
            stats["alive_sids"] = sum(1 for r in self.sessions.values() if r.alive)
            stats["registered_sids"] = len(self.sessions)
            stats["epoch"] = self.epoch
        return stats

    # -- 投递三段（phase① 快照 → 锁外权威读 → phase②③ 重验+物理提交）-----------
    def phase1_snapshot(self, delivery: Delivery) -> bool:
        passed = self.phase1_snapshot_batch([delivery])
        return any(p is delivery for p in passed)

    def phase1_snapshot_batch(self, deliveries: list[Delivery]) -> list[Delivery]:
        """phase①：一次锁内对整批候选做快照 + 重验（P2.4 事件级快照）。"""
        tid = threading.get_ident()
        if self.holder == tid:
            for delivery in deliveries:
                delivery.result = "REJECTED_RECURSIVE"
                delivery.detail = "re-entrant deliver from inside the gate"
            self._tally_all(deliveries)
            return []
        if not self.lock.acquire(timeout=T_LOCKWAIT):
            for delivery in deliveries:
                delivery.result = "REJECTED_LOCK_TIMEOUT"
                delivery.detail = f"snapshot acquire exceeded {T_LOCKWAIT}s"
            self._tally_all(deliveries)
            return []
        self.holder = tid
        self.cs = (tuple(deliveries), time.time())
        passed: list[Delivery] = []
        try:
            snap_epoch = self.epoch
            for delivery in deliveries:
                delivery.t_snap_epoch = snap_epoch
                err, detail = self._recheck(delivery, snap_epoch=snap_epoch)
                delivery.result = err
                delivery.detail = detail
                delivery.t_snap = time.time()
                if err is None:
                    passed.append(delivery)
            self._tally_all(deliveries)
            return passed
        finally:
            self.cs = None
            self.holder = None
            self.lock.release()

    def phase23_commit(self, delivery: Delivery, auth_fn: AuthFn | None = None,
                       on_lock_acquired: Callable[[], None] | None = None) -> Delivery:
        """单投递 phase②③（E1 逐字；生产 ``auth_fn`` 注入，变更点 5）。"""
        self.phase23_commit_batch([delivery], auth_fn, on_lock_acquired)
        return delivery

    def phase23_commit_batch(
        self, deliveries: list[Delivery], auth_fn: AuthFn | None = None,
        on_lock_acquired: Callable[[], None] | None = None,
    ) -> list[Delivery]:
        """phase② 权威读（锁外）→ phase③ 重验 + 逐 SID 物理提交（锁内）。

        phase② 失败语义（D3）：超时 → ``REJECTED_DB_TIMEOUT``；异常/不确定
        → ``REJECTED_AUTH_FAILED``；非 ``active`` → ``REJECTED_STATE``；一律
        拒绝、单次尝试、无补发（ⓔ）。phase③ 与关门 bump 持同一把锁全序互斥
        （S6a/S6c 两种先后均被原型钉住）。
        """
        if auth_fn is None:     # 生产必须显式注入权威回调；缺省 fail-closed
            for delivery in deliveries:
                delivery.result = "REJECTED_AUTH_FAILED"
                delivery.detail = "authority callback missing"
            self._tally_all(deliveries)
            return []
        # phase ② 锁外权威读（生产：独立短连接 RC 当前读，禁 FOR UPDATE）
        try:
            state = auth_fn()
            for delivery in deliveries:
                delivery.t_auth = time.time()
        except TimeoutError as exc:
            for delivery in deliveries:
                delivery.result = "REJECTED_DB_TIMEOUT"
                delivery.detail = str(exc)
            self._tally_all(deliveries)
            return []
        except Exception as exc:  # noqa: BLE001 - 权威查询失败/不确定一律拒绝（D3）
            for delivery in deliveries:
                delivery.result = "REJECTED_AUTH_FAILED"
                delivery.detail = f"{type(exc).__name__}: {exc}"
            self._tally_all(deliveries)
            return []
        if state != "active":
            for delivery in deliveries:
                delivery.result = "REJECTED_STATE"
                delivery.detail = f"authority state={state}"
            self._tally_all(deliveries)
            return []
        # phase ③ 锁内重验 + 逐 SID 提交；提交 = queue.put（传输提交点）
        if not self.lock.acquire(timeout=T_LOCKWAIT):
            for delivery in deliveries:
                delivery.result = "REJECTED_LOCK_TIMEOUT"
                delivery.detail = f"commit acquire exceeded {T_LOCKWAIT}s"
            self._tally_all(deliveries)
            return []
        self.holder = threading.get_ident()
        self.cs = (tuple(deliveries), time.time())
        committed: list[Delivery] = []
        try:
            survivors: list[Delivery] = []
            for delivery in deliveries:
                err, detail = self._recheck(
                    delivery, snap_epoch=delivery.t_snap_epoch or self.epoch)
                if err is not None:
                    delivery.result = err
                    delivery.detail = detail
                else:
                    survivors.append(delivery)
            if on_lock_acquired is not None:
                on_lock_acquired()
            if survivors:
                self.guard.enter_internal()
                try:
                    for delivery in survivors:
                        self.sio.emit(
                            delivery.event, delivery.payload, to=delivery.sid)
                        delivery.t_commit = time.time()
                finally:
                    self.guard.exit_internal()
            # post-emit 存活检查：逐 SID fail-closed（E1 G3）
            for delivery in survivors:
                if delivery.discarded:
                    delivery.result = "REJECTED_TIMEOUT_DISCARDED"
                    delivery.detail = "watchdog discard before transport commit"
                elif self._post_emit_ok(delivery.sid):
                    delivery.result = "DELIVERED"
                    committed.append(delivery)
                else:
                    delivery.result = "REJECTED_CLOSED_UNCERTAIN"
                    delivery.detail = (
                        "socket closing/closed at post-emit check; commit "
                        "state uncertain, treated as rejected (fail-closed)")
            self._tally_all(deliveries)
        except GateDiscarded:
            for delivery in deliveries:
                delivery.result = "REJECTED_TIMEOUT_DISCARDED"
                delivery.detail = "watchdog discard before transport commit"
            self._tally_all(deliveries)
        except Exception as exc:  # noqa: BLE001 - 库内失败按拒绝处理（fail-closed）
            for delivery in deliveries:
                if delivery.result is None:
                    delivery.result = "REJECTED_CLOSED"
                    delivery.detail = f"library failure: {type(exc).__name__}: {exc}"
            self._tally_all(deliveries)
        finally:
            self.cs = None
            self.holder = None
            self.lock.release()
        return committed

    def deliver_with_snapshot(self, delivery: Delivery, auth_fn: AuthFn | None = None,
                              on_lock_acquired: Callable[[], None] | None = None,
                              ) -> Delivery:
        if self.phase1_snapshot(delivery):
            self.phase23_commit(delivery, auth_fn=auth_fn,
                                on_lock_acquired=on_lock_acquired)
        return delivery

    def deliver_batch(self, deliveries: list[Delivery], auth_fn: AuthFn,
                      on_lock_acquired: Callable[[], None] | None = None,
                      ) -> list[Delivery]:
        """事件级批量投递（变更点 6）：一次 phase① 快照 → 一次权威读 →
        一次 phase③ 逐 SID 重验 + 提交。单次尝试、无补发（ⓔ）。"""
        if not deliveries:
            return []
        passed = self.phase1_snapshot_batch(deliveries)
        if not passed:
            return []
        committed = self.phase23_commit_batch(
            passed, auth_fn=auth_fn, on_lock_acquired=on_lock_acquired)
        return committed

    def snapshot_candidates(self, user_ids: Iterable[int]) -> list[Delivery]:
        """锁内候选枚举（P2.4）：按用户 id 集合取全部仍活跃且未隔离/未标记
        死亡、且 manager 侧仍连接的 SID（纯内存读 + is_connected，允许清单
        第 1/4 项）。返回仅含骨架的 ``Delivery``（generation 已快照）。

        注意：本方法持锁后立即释放，不与 phase① 合并——调用方随后走
        ``deliver_batch``（其 phase① 重新快照 epoch/世代并全量重验，此处
        仅为候选收集，授权一律以 phase①/②/③ 为准）。
        """
        wanted = set(user_ids)
        with self.lock:
            candidates: list[Delivery] = []
            for rec in list(self.sessions.values()):
                if (rec.alive and not rec.quarantined
                        and rec.user_id in wanted
                        and rec.sid not in self.dead_marks):
                    candidates.append(Delivery(
                        sid=rec.sid, generation=rec.generation,
                        user_id=rec.user_id))
        live = [c for c in candidates
                if self.sio.server.manager.is_connected(c.sid, "/")]
        return live

    def generation_of(self, sid: str) -> int | None:
        """当前世代快照（测试与调用方取数用；无锁单值读）。"""
        rec = self.sessions.get(sid)
        return rec.generation if rec else None

    def record_of(self, sid: str) -> Rec | None:
        rec = self.sessions.get(sid)
        if rec is None:
            return None
        with self.lock:
            return Rec(
                sid=rec.sid, generation=rec.generation, user_id=rec.user_id,
                alive=rec.alive, quarantined=rec.quarantined,
                conversation_ids=list(rec.conversation_ids))

    def stop(self) -> None:
        self._wd_stop.set()
        self.reaper_stop.set()
        self._watchdog.join(timeout=1)
        self._reaper.join(timeout=1)

    def reset_for_tests(self) -> None:
        """**仅 pytest 隔离调用**：清空注册表/世代/标记/关门集合/统计。

        生产生命周期内世代绝不回退（R7）；本方法不得出现在任何生产调用
        路径（审查以 grep 核对）。收尾挂钩不在此清除（覆盖式重注册幂等）。
        """
        with self.lock:
            self.sessions.clear()
            self.dead_marks.clear()
            self.closed_users.clear()
            self.epoch = 0
            self.holder = None
            self.cs = None
        with self._stats_lock:
            self._stats.clear()
            self._init_stats()
        drained = 0
        while True:
            try:
                self.reap_queue.get_nowait()
                drained += 1
            except queue.Empty:
                break
        if drained:
            logger.debug("gate reset drained %d pending reap marks", drained)


# ---------------------------------------------------------------------------
# 进程级单例（B2：守卫经 init_app 装配钩子安装=应用启动唯一入口）
# ---------------------------------------------------------------------------
gate = Gate(socketio, EmitGuard())


def _wrap_init_app() -> None:
    """装配钩子：``init_app`` 返回后立即安装 emit 守卫（幂等）。

    flask_socketio 的 ``server`` 在首次 ``init_app`` 时创建；守卫必须覆盖
    该实例的全部 ``emit`` 入口，且先于任何事件 handler / 请求可被处理
    （handler 注册与 ``test_client`` 均以 ``init_app`` 为前置）。重复
    ``init_app``（测试多次 ``create_app``）下守卫只包一层。
    """
    orig_init_app = socketio.init_app

    def init_app_with_guard(app, **kwargs):
        result = orig_init_app(app, **kwargs)
        gate.install_guard()
        return result

    socketio.init_app = init_app_with_guard   # noqa: B010 - 装配钩子（实例级）


_wrap_init_app()

# 唯一注册表（§链.3 迁移；审查重点 9「无第二份注册表」——chat_ws 读写
# 一律 import 本名，禁止另建 sid→user 映射）。
SID_USER_REGISTRY: dict[str, Rec] = gate.sessions


def is_quarantined(sid: str) -> bool:
    """§链.3 事件守卫单一查询点：入站隔离标记（单向，无锁单值读）。"""
    rec = SID_USER_REGISTRY.get(sid)
    return bool(rec and rec.quarantined)


def disconnect_user_sockets(user_id: int) -> int:
    """返回断连成功数。"""
    succeeded, _ = disconnect_user_sockets_with_status(user_id)
    return succeeded


def disconnect_user_sockets_with_status(user_id: int) -> tuple[int, bool]:
    """§链.3：**调用方必须在 DB 变更 commit 之后调用**（R5/B1 顺序约定）。

    遍历注册表（O(n)，课程量级 <100 连接/进程）→ 先置 quarantine（入站
    隔离，出站另由门控拒绝）→ 再 ``socketio.server.disconnect(sid)``。断连
    成功触发受控 disconnect handler（O(1) 标记 + 入队 reaper 转世代 + 锁外
    收尾挂钩）；**清理失败按 S9 模式**：异常冒出至本收尾线程时保持
    quarantine（单向不撤销）并告警——该 SID 永不可再获得下行（出站重验
    ``REJECTED_QUARANTINED``），不会被世代转换洗白。

    返回断连成功数与清理失败标志。
    """
    targets = [
        rec.sid for rec in list(SID_USER_REGISTRY.values())
        if rec.alive and rec.user_id == user_id
    ]
    succeeded = 0
    for sid in targets:
        gate.mark_quarantined(sid)      # 先置隔离标记（§链.3 顺序）
        try:
            socketio.server.disconnect(sid, namespace="/")
            succeeded += 1
        except Exception as exc:  # noqa: BLE001 - 清理失败保持 quarantine（S9）
            logger.exception(
                "disconnect cleanup failed; sid=%s kept quarantined user=%s: "
                "%s: %s", sid, user_id, type(exc).__name__, exc)
    if targets:
        logger.info(
            "disconnect sweep user=%s targets=%d succeeded=%d",
            user_id, len(targets), succeeded)
    return succeeded, succeeded != len(targets)


def close_gate(user_ids: Iterable[int]) -> float:
    """模块级关门委托（R7 规则 3 管理事务接线：先锁用户行 → 关门 bump）。"""
    return gate.close_gate(user_ids)


def open_gate(user_ids: Iterable[int]) -> float:
    """模块级开门委托（commit/rollback 后 bump；世代绝不回退）。"""
    return gate.open_gate(user_ids)


def gate_stats() -> dict[str, int]:
    """D4 监控统计暴露面：投递/拒绝分桶计数 + 注册表/epoch 快照。

    阈值判据（对账方案 D4，本轮只记录不实现改粒度）：``REJECTED_EPOCH`` 率
    持续 >5%、``alive_sids`` >500/进程、``gate_closes`` 折算管理事务 >10/s
    即触发「立项改粒度并重跑 E1」的未来决策。
    """
    return gate.stats_snapshot()
