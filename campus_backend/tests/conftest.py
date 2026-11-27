"""pytest 公共 fixture：应用与测试客户端、内存 Redis 桩、建表与造数工厂。

b2be2 追加三桩（全手写、不引新包；b3/b4 可复用，接口形态如下）：

- ``fake_mongo``：内存 dict 集合桩 ``FakeMongoDatabase``，实现
  ``find_one(filter)`` / ``update_one(filter, {"$set"|"$inc"}, upsert)``
  / ``insert_one`` / ``delete_one`` / ``delete_many`` / ``find`` /
  ``create_index`` 子集，等值过滤语义；经 monkeypatch
  ``common.mongo_client.get_db`` 注入。置 ``db.fail = True`` 后 get_db
  抛 ``ConnectionError``（降级演练）。
- ``fake_chroma``：内存余弦 top-k 桩 ``FakeChromaCollection``，实现
  ``upsert(ids, embeddings, documents, metadatas)`` / ``query(
  query_embeddings, n_results, where)`` / ``update(ids, metadata)`` /
  ``get(ids)`` / ``delete(ids)`` 子集；``where`` 支持
  ``{"k": v}`` 与 ``{"$and": [...]}``；距离 = 1 − 余弦相似度（与真实
  Chroma cosine 同构）；经 monkeypatch ``common.chroma_client.
  get_collection`` / ``delete_collection`` 注入。置 ``stub.fail = True``
  后 get_collection 抛 ``ConnectionError``。metadata 中的 ``None`` 值按
  真实 Chroma 语义处理为**删键**（不是写 None），避免将来生产代码误用
  None 时被桩掩盖。
- ``fake_embedding``：确定性伪向量 ``fake_embedding(texts) ->
  list[list[float]]``——按文本全文 hash 生成 1024 维（EMBEDDING_DIM）
  单位向量，同文本恒同向量、异文本异向量；monkeypatch
  ``common.embedding_client`` 的 ``embed_texts`` / ``is_available`` /
  ``active_model``（模型名固定 ``fake-embedding-model``）。置
  ``fake_embedding.fail = True`` 后 embed 抛 ``ConnectionError``、
  is_available 返回 False。
"""

import base64
import fnmatch
import hashlib
import io
import math
from datetime import UTC, datetime
from decimal import Decimal
from itertools import count
from types import SimpleNamespace

import pytest
from chromadb.api.types import ReadLevel, validate_ids, validate_where
from redis.exceptions import ResponseError, WatchError

from src.app import create_app
from src.common import redis_client, security
from src.config import Config
from src.model import Campus, Category, Image, School, User, db

# 1×1 合法 PNG（上传四件套按扩展名/MIME/大小/内容哈希校验，不解析像素）
PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
    "YPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)
DEFAULT_PASSWORD = "Pass1234"

_user_seq = count(1)


class TestConfig(Config):
    """测试配置：不依赖真实凭据（依赖探针在各用例内注入替换）。"""

    TESTING = True
    DEBUG = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    # 固定测试密钥（≥32 字节，避开 pyjwt InsecureKeyLengthWarning）；不读真实 .env
    SECRET_KEY = "test-secret-key-0123456789abcdef-0123456789abcdef"
    JWT_SECRET_KEY = SECRET_KEY


@pytest.fixture()
def app(tmp_path):
    """应用实例；UPLOAD_DIR 统一指向用例级临时目录。

    v2.3 下单封面复制（A.3）按 Image 记录读真实磁盘源字节——任何造数
    工厂/服务层直调都会触达 ``app.config["UPLOAD_DIR"]``，因此全部用例
    （不再仅上传类）都指向 tmp，避免写仓库 uploads/。既有 ``upload_app``
    夹具保留同值重复设置（向后兼容显式引用）。
    """
    application = create_app(TestConfig)
    application.config["UPLOAD_DIR"] = str(tmp_path / "uploads")
    return application


@pytest.fixture(autouse=True)
def _reset_behavior_breaker():
    """隔离 ``behavior_service`` 的模块级熔断状态（S-4）。

    熔断状态是进程级全局量：某个用例注入 Mongo 故障后若不复位，同一进程
    内后续用例会被短路（画像静默不写）。这里统一前后各复位一次。
    """
    from src.services import behavior_service

    behavior_service._reset_circuit_for_tests()
    yield
    behavior_service._reset_circuit_for_tests()


@pytest.fixture(autouse=True)
def _reset_ws_gate():
    """隔离进程级 WS 出站门控状态（第 10 步）。

    门控单例与注册表是进程级全局量：注册表/世代/dead_marks/关门集合/统计
    跨用例残留会污染候选枚举与 epoch 断言。``reset_for_tests`` 仅 pytest
    隔离调用（生产生命周期内世代绝不回退，R7）；收尾挂钩为覆盖式注册，
    不在此清除。前后各复位一次（对齐 ``_reset_behavior_breaker`` 先例）。
    """
    from src.common.socketio import gate as ws_gate

    ws_gate.reset_for_tests()
    yield
    ws_gate.reset_for_tests()


@pytest.fixture()
def client(app):
    return app.test_client()


class FakeRedisPipeline:
    """WATCH 到 MULTI 之间立即读（含 EXISTS），EXEC 校验所有监视键。"""

    def __init__(self, client):
        self.client = client
        self.commands = []
        self.watched = {}
        self.in_multi = False

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.reset()

    def reset(self):
        self.commands.clear()
        self.watched.clear()
        self.in_multi = False

    def watch(self, *names):
        self.client._maybe_fail()
        self.watched.update((name, self.client.versions.get(name, 0)) for name in names)
        return True

    def unwatch(self):
        self.client._maybe_fail()
        self.watched.clear()
        return True

    def multi(self):
        self.in_multi = True

    def __getattr__(self, name):
        command = getattr(self.client, name)

        def enqueue(*args, **kwargs):
            if self.watched and not self.in_multi:
                return command(*args, **kwargs)
            self.commands.append((command, args, kwargs))
            return self

        return enqueue

    def execute(self, raise_on_error=True):
        results = []
        try:
            self.client._maybe_fail()
            if any(self.client.versions.get(name, 0) != old for name, old in self.watched.items()):
                raise WatchError("Watched variable changed.")
            for command, args, kwargs in self.commands:
                try:
                    results.append(command(*args, **kwargs))
                except ResponseError as exc:
                    results.append(exc)
            if raise_on_error:
                for result in results:
                    if isinstance(result, ResponseError):
                        raise result
            return results
        finally:
            self.reset()


class FakeRedis:
    """内存 Redis 桩：覆盖限流（incr/expire/get/delete）与黑名单（setex/exists）。

    ``fail = True`` 后所有方法抛 ``ConnectionError``，用于降级演练
    （黑名单 fail-open、限流放行）。不引入任何新包。

    b3be 纯增量三件（任务卡 §前置 5 + 评价键表所需最小语义）：
    - ``set(key, value, nx=, ex=)``：下单锁 ``SET NX EX 10s`` 锁语义——
      ``nx=True`` 仅键不存在时写入（命中返回 None，成功 True）；``ex`` 为
      TTL 秒数，内存桩不做时钟回收，锁测试以显式 ``delete`` 模拟释放；
    - ``hset`` / ``hgetall``：评价统计 ``review:user:{id}:stats`` HASH
      （值一律存字符串，与真实 redis-py ``decode_responses=True`` 同构）；
    - ``keys(pattern)``：评价列表分页 ``review:user:{id}:page:*`` 失效用
      （fnmatch 语义，扫描所有键类型）。

    b4be 纯增量五件（任务卡 §前置 5，全部先 ``self._maybe_fail()``）：
    - ``lpush(key, value)``：聊天 recent LIST 左插（新元素在头）；
    - ``ltrim(key, start, end)`` / ``lrange(key, start, end)``：闭区间
      截取，负索引自尾数（redis-py 语义同构）；
    - ``hincrby(key, field, amount)``：HASH 字段整型自增，返回新值 int
      （存储仍字符串，与 decode_responses=True 一致）；
    - ``hset`` 双签名：既有 mapping 形式之外扩展单字段形式
      ``hset(key, key=field, value=...)``（redis-py 真实双签名，第二参数
      名恰为 key；返回新增字段数）。
    """

    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.lists: dict[str, list[str]] = {}
        self.hashes: dict[str, dict[str, str]] = {}
        # 有序集合（b5be jti 登记簿：member → float score）
        self.zsets: dict[str, dict[str, float]] = {}
        # TTL 记录（b4 F2：meta 键自愈 TTL 断言用；键 → 最近一次 EXPIRE 秒数）
        self.ttls: dict[str, int] = {}
        self.versions: dict[str, int] = {}
        self.fail = False

    def _maybe_fail(self) -> None:
        if self.fail:
            raise ConnectionError("模拟 Redis 故障")

    def pipeline(self, transaction: bool = True) -> FakeRedisPipeline:
        assert transaction
        return FakeRedisPipeline(self)

    def _touch(self, name: str) -> None:
        self.versions[name] = self.versions.get(name, 0) + 1

    def _check_type(self, name: str, expected: dict) -> None:
        for bucket in (self.store, self.lists, self.hashes, self.zsets):
            if bucket is not expected and name in bucket:
                raise ResponseError(
                    "WRONGTYPE Operation against a key holding the wrong kind of value"
                )

    def get(self, name: str) -> str | None:
        self._maybe_fail()
        self._check_type(name, self.store)
        return self.store.get(name)

    def set(
        self, name: str, value: str, ex: int | None = None, *, nx: bool = False
    ) -> bool | None:
        self._maybe_fail()
        if nx and self.exists(name):
            return None
        self.delete(name)
        self.store[name] = str(value)
        if ex is not None:
            self.ttls[name] = int(ex)
        self._touch(name)
        return True

    def setex(self, name: str, time: int, value: str) -> bool:
        return bool(self.set(name, value, ex=time))

    def delete(self, *names: str) -> int:
        """DEL 任意类型键（string/list/hash/zset 四键空间，与 redis-py 同构）。

        b4be 修正：既有实现只清 store——recent LIST 重写（delete + rpush）
        会因 list 未删而翻倍。返回删除键数（一键跨空间只计一次）。
        b5be 增量：纳入 zset 键空间（jti 登记簿 revoke_all 的 DEL）。
        """
        self._maybe_fail()
        removed = 0
        for key in names:
            existed = (
                self.store.pop(key, None) is not None
                or self.lists.pop(key, None) is not None
                or self.hashes.pop(key, None) is not None
                or self.zsets.pop(key, None) is not None
            )
            if existed:
                self.ttls.pop(key, None)
                self._touch(key)
                removed += 1
        return removed

    def exists(self, *names: str) -> int:
        """返回各类型键的存在数，供 WATCH 中的即时存在性检查使用。"""
        self._maybe_fail()
        return sum(
            name in self.store or name in self.lists or name in self.hashes or name in self.zsets
            for name in names
        )

    def incr(self, name: str, amount: int = 1) -> int:
        self._maybe_fail()
        self._check_type(name, self.store)
        try:
            value = int(self.store.get(name, "0")) + amount
        except ValueError as exc:
            raise ResponseError("value is not an integer or out of range") from exc
        if not -(2**63) <= value < 2**63:
            raise ResponseError("increment or decrement would overflow")
        self.store[name] = str(value)
        self._touch(name)
        return value

    def expire(self, name: str, time: int) -> bool:
        self._maybe_fail()
        if not self.exists(name):
            return False
        self.ttls[name] = time
        self._touch(name)
        return True

    # ---- 哈希操作（b3be 评价统计缓存；b4be 扩单字段与 hincrby）----

    def hset(
        self,
        name: str,
        key: str | None = None,
        value=None,
        mapping: dict | None = None,
    ) -> int:
        """redis-py 双签名：``hset(k, mapping={...})`` / ``hset(k, key=f, value=v)``。

        返回新增字段数（redis-py 语义）；值一律转字符串存储。
        """
        self._maybe_fail()
        self._check_type(name, self.hashes)
        self._touch(name)
        bucket = self.hashes.setdefault(name, {})
        added = 0
        if key is not None:
            if str(key) not in bucket:
                added += 1
            bucket[str(key)] = str(value)
        for field, val in (mapping or {}).items():
            if str(field) not in bucket:
                added += 1
            bucket[str(field)] = str(val)
        return added

    def hgetall(self, name: str) -> dict:
        self._maybe_fail()
        self._check_type(name, self.hashes)
        return dict(self.hashes.get(name, {}))

    def hincrby(self, name: str, key: str, amount: int = 1) -> int:
        """HASH 字段整型自增（返回自增后的值，int；存储字符串）。"""
        self._maybe_fail()
        self._check_type(name, self.hashes)
        self._touch(name)
        bucket = self.hashes.setdefault(name, {})
        current = int(bucket.get(str(key), "0"))
        bucket[str(key)] = str(current + amount)
        return current + amount

    def hdel(self, name: str, *keys: str) -> int:
        """HASH 删字段（redis-py 同构，返回实际删除字段数；b4 R2 F5 增量）。"""
        self._maybe_fail()
        self._check_type(name, self.hashes)
        bucket = self.hashes.get(name)
        if bucket is None:
            return 0
        removed = 0
        for field in keys:
            if str(field) in bucket:
                del bucket[str(field)]
                removed += 1
        if removed:
            self._touch(name)
        if not bucket:
            del self.hashes[name]
            self.ttls.pop(name, None)
        return removed

    def keys(self, pattern: str = "*") -> list[str]:
        self._maybe_fail()
        names = self.store.keys() | self.lists.keys() | self.hashes.keys() | self.zsets.keys()
        return [k for k in names if fnmatch.fnmatchcase(k, pattern)]

    # ---- 列表操作（b2be2 向量重试队列 queue:vector:retry）----

    def rpush(self, name: str, *values: str) -> int:
        self._maybe_fail()
        self._check_type(name, self.lists)
        self._touch(name)
        items = self.lists.setdefault(name, [])
        items.extend(map(str, values))
        return len(items)

    def lpop(self, name: str) -> str | None:
        self._maybe_fail()
        self._check_type(name, self.lists)
        items = self.lists.get(name)
        if not items:
            return None
        self._touch(name)
        value = items.pop(0)
        if not items:
            del self.lists[name]
            self.ttls.pop(name, None)
        return value

    def llen(self, name: str) -> int:
        self._maybe_fail()
        self._check_type(name, self.lists)
        return len(self.lists.get(name, []))

    # ---- 列表操作（b4be 聊天 recent LIST：LPUSH + LTRIM 0 49 + LRANGE）----

    @staticmethod
    def _list_window(items: list[str], start: int, end: int) -> list[str]:
        """redis 闭区间窗口：负索引自尾数，越界收敛（与 redis-py 同构）。"""
        n = len(items)
        start = start if start >= 0 else max(n + start, 0)
        end = end if end >= 0 else n + end
        if start > end or start >= n:
            return []
        return items[start : min(end, n - 1) + 1]

    def lpush(self, name: str, *values: str) -> int:
        """左插（新元素在头）；返回列表长度。"""
        self._maybe_fail()
        self._check_type(name, self.lists)
        self._touch(name)
        items = self.lists.setdefault(name, [])
        items[:0] = map(str, reversed(values))
        return len(items)

    def ltrim(self, name: str, start: int, end: int) -> bool:
        """闭区间截留（负索引支持）；空键 / 越界清空，恒返回 True。"""
        self._maybe_fail()
        self._check_type(name, self.lists)
        items = self.lists.get(name)
        if items is not None:
            self._touch(name)
            remaining = self._list_window(items, start, end)
            if remaining:
                self.lists[name] = remaining
            else:
                del self.lists[name]
                self.ttls.pop(name, None)
        return True

    def lrange(self, name: str, start: int, end: int) -> list[str]:
        """闭区间读取（负索引支持），返回字符串列表。"""
        self._maybe_fail()
        self._check_type(name, self.lists)
        return self._list_window(self.lists.get(name, []), start, end)

    # ---- 有序集合操作（b5be jti 登记簿：ZADD/ZREM/ZREMRANGEBYSCORE/
    #      ZRANGEBYSCORE/ZRANGE；score 一律 float，与 redis-py withscores
    #      语义同构；'-inf'/'+inf' 边界支持）----

    def zadd(self, name: str, mapping: dict[str, float]) -> int:
        """新增成员数（已存在成员仅更新 score，不重复计数，redis-py 语义）。"""
        self._maybe_fail()
        self._check_type(name, self.zsets)
        self._touch(name)
        bucket = self.zsets.setdefault(name, {})
        added = 0
        for member, score in mapping.items():
            if member not in bucket:
                added += 1
            bucket[member] = float(score)
        return added

    def zrem(self, name: str, *values: str) -> int:
        return self._zdrop(name, list(values))

    def zremrangebyscore(
        self, name: str, min: str | float, max: str | float
    ) -> int:
        """按 score 区间移除（'-inf' 含端点语义由闭区间表达）。"""
        removed = self._zrangebyscore(
            name, min, max, withscores=False
        )
        return self._zdrop(name, removed)

    def zrangebyscore(
        self,
        name: str,
        min: str | float,
        max: str | float,
        *,
        withscores: bool = False,
    ):
        return self._zrangebyscore(name, min, max, withscores=withscores)

    def zrange(self, name: str, start: int, end: int, *, withscores: bool = False):
        """按 score 升序闭区间切片（负索引自尾数，redis-py zrange 同构）。"""
        self._maybe_fail()
        self._check_type(name, self.zsets)
        bucket = self.zsets.get(name, {})
        ordered = sorted(bucket.items(), key=lambda pair: (pair[1], pair[0]))
        n = len(ordered)
        lo = start if start >= 0 else max(n + start, 0)
        hi = end if end >= 0 else n + end  # 闭区间含 end
        window = ordered[lo : hi + 1] if lo <= hi else []
        if withscores:
            return list(window)
        return [m for m, _ in window]

    def _zrangebyscore(self, key, min_score, max_score, *, withscores: bool):
        """score 区间过滤（支持 '-inf'/'+inf'/数值；升序、闭区间端点）。"""
        self._maybe_fail()
        self._check_type(key, self.zsets)
        bucket = self.zsets.get(key, {})
        lo = None if min_score in ("-inf",) else float(min_score)
        hi = None if max_score in ("+inf",) else float(max_score)
        rows = sorted(
            (
                (m, s)
                for m, s in bucket.items()
                if (lo is None or s >= lo) and (hi is None or s <= hi)
            ),
            key=lambda pair: (pair[1], pair[0]),
        )
        return rows if withscores else [m for m, _ in rows]

    def _zdrop(self, key: str, members: list[str]) -> int:
        self._maybe_fail()
        self._check_type(key, self.zsets)
        bucket = self.zsets.get(key)
        if bucket is None:
            return 0
        removed = 0
        for member in members:
            if member in bucket:
                del bucket[member]
                removed += 1
        if removed:
            self._touch(key)
        if not bucket:
            del self.zsets[key]
            self.ttls.pop(key, None)
        return removed


@pytest.fixture(autouse=True)
def fake_redis(monkeypatch):
    """全用例隔离真实 Redis：get_redis 一律返回内存桩（防误连本机实例）。

    多库版 ``get_redis(db_offset)`` 按 offset 返回**同一**内存桩——测试
    用键名区分（product:* / auth:* / rate:*），键空间不隔离即可。
    """
    stub = FakeRedis()
    monkeypatch.setattr(redis_client, "get_redis", lambda db_offset=3: stub)
    return stub


@pytest.fixture()
def db_create_all(app):
    """应用上下文内建全部表；上下文在用例期间保持，可直接造数查询。"""
    with app.app_context():
        db.create_all()
        yield db


@pytest.fixture()
def school_fixtures(db_create_all):
    """学校/校区造数：多校区(2 启用校区)、单校区、停用学校各一。"""
    multi = School(name="示例大学", multi_campus=True, status="enabled")
    east = Campus(school=multi, name="东校区", status="enabled")
    west = Campus(school=multi, name="西校区", status="enabled")
    disabled_campus = Campus(school=multi, name="停用校区", status="disabled")
    single = School(name="示例学院", multi_campus=False, status="enabled")
    main_campus = Campus(school=single, name="主校区", status="enabled")
    disabled = School(name="停用学院", multi_campus=False, status="disabled")
    db.session.add_all(
        [multi, east, west, disabled_campus, single, main_campus, disabled]
    )
    db.session.commit()
    return SimpleNamespace(
        multi=multi,
        east=east,
        west=west,
        disabled_campus=disabled_campus,
        single=single,
        main_campus=main_campus,
        disabled=disabled,
    )


@pytest.fixture()
def user_factory(db_create_all):
    """用户造数工厂：直接落库，返回 detach 安全的标量 dict。"""

    def _create(**overrides) -> dict:
        password = overrides.pop("password", DEFAULT_PASSWORD)
        seq = overrides.pop("seq", next(_user_seq))
        fields = {
            "username": f"user{seq:04d}",
            "student_no": f"2024{seq:08d}",
            "email": f"user{seq:04d}@example.edu.cn",
            "nickname": f"用户{seq:04d}",
            "role": "student",
            "auth_status": "unverified",
            "status": "active",
        }
        fields.update(overrides)
        user = User(
            display_name=fields["nickname"],
            password_hash=security.hash_password(password),
            **fields,
        )
        if fields.get("school_id") is not None and fields["auth_status"] == "approved":
            school = db.session.get(School, fields["school_id"])
            campus = (
                db.session.get(Campus, fields["campus_id"])
                if fields.get("campus_id") is not None
                else None
            )
            user.display_name_recalc(school, campus)
        db.session.add(user)
        db.session.commit()
        return {
            "id": user.id,
            "username": user.username,
            "student_no": user.student_no,
            "email": user.email,
            "nickname": user.nickname,
            "display_name": user.display_name,
            "password": password,
            "role": user.role,
            "auth_status": user.auth_status,
            "status": user.status,
            "school_id": user.school_id,
            "campus_id": user.campus_id,
        }

    return _create


@pytest.fixture()
def approved_user(user_factory, school_fixtures):
    """已认证（approved）学生：挂多校区学校与东校区，展示名已重算。"""
    return user_factory(
        username="approved01",
        student_no="2024010101",
        nickname="小张",
        school_id=school_fixtures.multi.id,
        campus_id=school_fixtures.east.id,
        auth_status="approved",
    )


@pytest.fixture()
def make_auth_header(app):
    """按用户 id 签发 JWT 并返回 Authorization 头。

    b5（R5/B7）：签发侧携带 ``tv`` 声明——存根用户显式 ``token_version=0``
    （与库内默认一致），签发/比对链路在生产代码上无桩分支。
    """

    def _make(user_id: int) -> dict[str, str]:
        with app.app_context():
            token, _ = security.issue_token(
                SimpleNamespace(id=user_id, token_version=0)
            )
        return {"Authorization": f"Bearer {token}"}

    return _make


@pytest.fixture()
def upload_app(app, tmp_path):
    """UPLOAD_DIR 指向用例级临时目录，避免写入仓库 uploads/。"""
    app.config["UPLOAD_DIR"] = str(tmp_path / "uploads")
    return app


@pytest.fixture()
def category_fixtures(db_create_all):
    """分类造数：6 个启用分类（sort_order 1–6，联调同款命名）。"""
    names = ["数码电子", "图书教材", "生活用品", "运动户外", "服饰鞋包", "其他"]
    items = [
        Category(name=name, sort_order=i + 1, status="enabled")
        for i, name in enumerate(names)
    ]
    db_create_all.session.add_all(items)
    db_create_all.session.commit()
    return SimpleNamespace(items=items, by_name={c.name: c for c in items})


@pytest.fixture()
def product_factory(db_create_all):
    """商品造数工厂：含 purpose=product 图片记录与 product_images 关联。

    参数化 status/school/campus/price/condition/forced_off/image_count；
    默认卖家本人的学校与校区、1 张图、在售。

    v2.3 下单封面复制（A.3）按 Image 记录读真实源字节并核验 hash/魔数/
    长度——本工厂为每张图落真实 PNG 字节到 ``UPLOAD_DIR``（逐图尾字节
    区分内容，sha256/size 与记录一致）。
    """
    import hashlib as _hashlib
    from pathlib import Path as _Path

    from flask import current_app as _current_app

    from src.model import Product, ProductImage

    _img_seq = count(1)

    def _create(
        seller: dict,
        category_id: int,
        *,
        status: str = "on_sale",
        price: str = "100.00",
        condition: str = "excellent",
        school_id: int | None = None,
        campus_id: int | None = None,
        title: str = "测试商品",
        description: str = "测试描述",
        image_count: int = 1,
        forced_off: bool = False,
    ) -> Product:
        upload_dir = _Path(_current_app.config["UPLOAD_DIR"])
        images = []
        for _ in range(image_count):
            seq = next(_img_seq)
            rel = f"product/2026-10/{seq:04d}.png"
            data = PNG_1PX + bytes([seq % 256])  # 尾字节区分内容（PNG 头不破坏）
            abs_path = upload_dir / rel
            abs_path.parent.mkdir(parents=True, exist_ok=True)
            abs_path.write_bytes(data)
            images.append(
                Image(
                    owner_id=seller["id"],
                    path=rel,
                    mime="image/png",
                    size_bytes=len(data),
                    sha256=_hashlib.sha256(data).hexdigest(),
                    purpose="product",
                )
            )
        product = Product(
            seller_id=seller["id"],
            school_id=school_id if school_id is not None else seller["school_id"],
            campus_id=campus_id if campus_id is not None else seller["campus_id"],
            category_id=category_id,
            title=title,
            description=description,
            price=Decimal(price),
            condition=condition,
            status=status,
            forced_off=forced_off,
        )
        db_create_all.session.add_all(images)
        db_create_all.session.flush()
        for i, image in enumerate(images):
            db_create_all.session.add(
                ProductImage(product=product, image=image, sort_order=i)
            )
        db_create_all.session.add(product)
        db_create_all.session.commit()
        return product

    return _create


@pytest.fixture()
def owned_product_images(db_create_all):
    """为指定用户造 n 张 purpose=product 的图片记录（不经上传接口），
    返回图片 id 列表——发布接口用例的 image_ids 素材。"""
    _seq = count(1)

    def _make(owner_id: int, n: int = 1) -> list[int]:
        ids = []
        for _ in range(n):
            seq = next(_seq)
            image = Image(
                owner_id=owner_id,
                path=f"product/2026-10/img{seq:04d}.png",
                mime="image/png",
                size_bytes=100,
                sha256=f"{seq:064x}",
                purpose="product",
            )
            db_create_all.session.add(image)
            db_create_all.session.flush()
            ids.append(image.id)
        db_create_all.session.commit()
        return ids

    return _make


@pytest.fixture()
def png_upload():
    """构造 PNG multipart 文件字段（可改文件名/MIME 做类型校验反例）。"""

    def _make(name: str = "a.png", mime: str = "image/png", data: bytes | None = None):
        return {"file": (io.BytesIO(data or PNG_1PX), name, mime)}

    return _make


# ============================================================
# b2be2 三桩：fake_mongo / fake_chroma / fake_embedding
# （接口形态见模块 docstring；b3/b4 可复用）
# ============================================================


def _normalize_dt(value):
    """与真实 PyMongo/BSON 对齐：无时区 datetime 视作 UTC，统一按 UTC 瞬间比较。"""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)
    return value


class FakeCursor:
    """``pymongo.Cursor`` 语义最小桩：只可迭代 + 链式 ``sort``/``limit``。

    **刻意不实现** ``__bool__`` / ``__len__``：真实 ``pymongo.Cursor``
    两者皆无，``if cursor:`` 恒为真。空结果集上误用真值判断会走到
    ``max(<空游标>)`` 并抛 ``ValueError``——桩必须保留该语义，否则
    测试抓不到这类回归（只返回 list 会让 ``if recent:`` 假阴性通过）。
    """

    def __init__(self, docs: list[dict], trace: dict) -> None:
        self._docs = [dict(doc) for doc in docs]
        self._trace = trace

    @staticmethod
    def _sort_key(doc: dict, name: str):
        value = _normalize_dt(doc.get(name))
        # None 排序位用同型哨兵，避免 tuple 比较落到 ``None < None``
        return (value is None, 0 if value is None else value)

    def sort(self, key_or_list, direction=None):
        keys = (
            [(key_or_list, 1 if direction is None else direction)]
            if isinstance(key_or_list, str)
            else list(key_or_list)
        )
        self._trace["sort"] = keys
        for name, order in reversed(keys):
            self._docs.sort(
                key=lambda doc, key=name: self._sort_key(doc, key),
                reverse=order < 0,
            )
        return self

    def limit(self, count: int):
        self._trace["limit"] = count
        self._docs = self._docs[:count]
        return self

    def __iter__(self):
        return iter(self._docs)


class FakeMongoCollection:
    """内存集合桩：等值/比较/存在性/$in 过滤 + $set/$inc 更新 + upsert。

    与 PyMongo 4.19.0 公共参数名（``document`` / ``filter``）及 ``_id`` 原生
    主键唯一约束对齐；不预置二级唯一索引，建唯一索引时校验存量重复键。
    ``find`` 返回 ``FakeCursor``（不可判真）；``find_one`` 支持 pymongo
    关键字 ``sort=``。两者均记录调用参数（``find_calls`` /
    ``find_one_calls``），供「有界查询」断言使用。
    """

    def __init__(self, unique_fields: list[tuple[str, ...]] | None = None) -> None:
        self.docs: list[dict] = []
        self.indexes: list[tuple] = []
        self._unique_fields: list[tuple[str, ...]] = [("_id",)]
        for fields in unique_fields or ():
            if fields not in self._unique_fields:
                self._unique_fields.append(fields)
        self._seq = 0
        self.find_calls: list[dict] = []
        self.find_one_calls: list[dict] = []

    def _next_auto_id(self) -> str:
        self._seq += 1
        return f"auto_{self._seq}"

    @staticmethod
    def _is_operator_dict(value: object) -> bool:
        return isinstance(value, dict) and bool(value) and all(
            isinstance(op, str) and op.startswith("$") for op in value
        )

    @classmethod
    def _match(cls, doc: dict, filter_: dict | None) -> bool:
        if not filter_:
            return True
        for key, value in filter_.items():
            actual = doc.get(key)
            if cls._is_operator_dict(value):
                # 比较、存在性与集合成员操作符子集（$gte/$gt/$lte/$lt/$exists/$in）
                norm_actual = _normalize_dt(actual)
                for op, operand in value.items():
                    norm_operand = _normalize_dt(operand)
                    if op == "$gte":
                        if not (norm_actual is not None and norm_actual >= norm_operand):
                            return False
                    elif op == "$gt":
                        if not (norm_actual is not None and norm_actual > norm_operand):
                            return False
                    elif op == "$lte":
                        if not (norm_actual is not None and norm_actual <= norm_operand):
                            return False
                    elif op == "$lt":
                        if not (norm_actual is not None and norm_actual < norm_operand):
                            return False
                    elif op == "$exists":
                        if (key in doc) != bool(operand):
                            return False
                    elif op == "$in":
                        if actual not in operand:
                            return False
                    else:
                        raise NotImplementedError(
                            f"FakeMongoCollection 不支持过滤操作符: {op}"
                        )
                continue
            if _normalize_dt(actual) != _normalize_dt(value):
                return False
        return True

    @staticmethod
    def _normalize_index_fields(keys: tuple) -> tuple[str, ...]:
        fields: list[str] = []
        for item in keys:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, (list, tuple)):
                for sub in item:
                    if isinstance(sub, str):
                        fields.append(sub)
                    elif isinstance(sub, (list, tuple)) and sub and isinstance(sub[0], str):
                        fields.append(sub[0])
        return tuple(fields)

    def _check_unique(self, candidate: dict, *, exclude_index: int | None = None) -> None:
        if not self._unique_fields:
            return
        from src.common import mongo_client

        for fields in self._unique_fields:
            key_vals = tuple(candidate.get(field) for field in fields)
            for idx, existing in enumerate(self.docs):
                if idx == exclude_index:
                    continue
                if tuple(existing.get(field) for field in fields) == key_vals:
                    raise mongo_client.DuplicateKeyError(
                        f"E11000 duplicate key error on {fields}={key_vals}"
                    )

    @staticmethod
    def _apply(doc: dict, update: dict) -> None:
        unknown = set(update) - {"$set", "$inc"}
        if unknown:
            raise NotImplementedError(f"FakeMongoCollection 不支持操作符: {unknown}")
        for key, value in (update.get("$set") or {}).items():
            doc[key] = value
        for key, value in (update.get("$inc") or {}).items():
            doc[key] = doc.get(key, 0) + value

    def _filtered(self, filter_: dict | None) -> list[dict]:
        return [doc for doc in self.docs if self._match(doc, filter_)]

    def find_one(self, filter: dict | None = None, *args, **kwargs) -> dict | None:
        """``find_one(filter, sort=[("k", -1)])``：sort 为 pymongo 关键字参数。"""
        import copy

        trace: dict = {"filter": filter, "sort": kwargs.get("sort"), "limit": None}
        self.find_one_calls.append(trace)
        cursor = FakeCursor(self._filtered(filter), trace)
        if kwargs.get("sort"):
            cursor.sort(kwargs["sort"])
        doc = next(iter(cursor), None)
        return copy.deepcopy(doc) if doc is not None else None

    def find(self, filter: dict | None = None, *args, **kwargs) -> FakeCursor:
        trace: dict = {"filter": filter, "sort": None, "limit": None}
        self.find_calls.append(trace)
        return FakeCursor(self._filtered(filter), trace)

    def insert_one(self, document: dict, *args, **kwargs):
        import copy

        copy_doc = copy.deepcopy(document)
        if "_id" not in copy_doc:
            copy_doc["_id"] = self._next_auto_id()
        self._check_unique(copy_doc)
        self.docs.append(copy_doc)
        return SimpleNamespace(inserted_id=copy_doc["_id"])

    def update_one(
        self, filter: dict, update: dict, upsert: bool = False, *args, **kwargs
    ):
        import copy

        for idx, doc in enumerate(self.docs):
            if self._match(doc, filter):
                updated = copy.deepcopy(doc)
                self._apply(updated, copy.deepcopy(update))
                self._check_unique(updated, exclude_index=idx)
                modified = 1 if updated != doc else 0
                self.docs[idx] = updated
                return SimpleNamespace(
                    matched_count=1, modified_count=modified, upserted_id=None
                )
        if upsert:
            doc = {
                key: copy.deepcopy(value)
                for key, value in filter.items()
                if not self._is_operator_dict(value)
            }
            self._apply(doc, copy.deepcopy(update))
            if "_id" not in doc:
                doc["_id"] = self._next_auto_id()
            self._check_unique(doc)
            self.docs.append(doc)
            return SimpleNamespace(
                matched_count=0, modified_count=0, upserted_id=doc["_id"]
            )
        return SimpleNamespace(matched_count=0, modified_count=0, upserted_id=None)

    def delete_one(self, filter: dict, *args, **kwargs):
        for i, doc in enumerate(self.docs):
            if self._match(doc, filter):
                del self.docs[i]
                return SimpleNamespace(deleted_count=1)
        return SimpleNamespace(deleted_count=0)

    def delete_many(self, filter: dict | None = None, *args, **kwargs):
        before = len(self.docs)
        self.docs = [d for d in self.docs if not self._match(d, filter)]
        return SimpleNamespace(deleted_count=before - len(self.docs))

    def create_index(self, keys, *args, unique: bool = False, **kwargs):
        """幂等记录签名供断言，兼容位置与 keys= 关键字参数，unique=True 时先查重。"""
        recorded_keys = (keys, *args)
        recorded_kwargs = dict(kwargs)
        if unique:
            recorded_kwargs["unique"] = True
            fields = self._normalize_index_fields(recorded_keys)
            if fields:
                from src.common import mongo_client

                seen: set[tuple] = set()
                for existing in self.docs:
                    key_vals = tuple(existing.get(field) for field in fields)
                    if key_vals in seen:
                        raise mongo_client.DuplicateKeyError(
                            f"E11000 duplicate key error building index {fields}={key_vals}"
                        )
                    seen.add(key_vals)
                if fields not in self._unique_fields:
                    self._unique_fields.append(fields)
        self.indexes.append((recorded_keys, tuple(sorted(recorded_kwargs.items()))))
        return f"idx_{len(self.indexes)}"


class FakeMongoDatabase:
    """内存库桩：按集合名懒建集合（dict 与属性两种访问形态），不预置二级唯一索引。"""

    def __init__(self) -> None:
        self._collections: dict[str, FakeMongoCollection] = {}
        self.fail = False

    def __getitem__(self, name: str) -> FakeMongoCollection:
        return self._collections.setdefault(name, FakeMongoCollection())

    def __getattr__(self, name: str) -> FakeMongoCollection:
        # 仅在常规属性查找失败时进入（_collections 已在 __init__ 落 __dict__）
        return self[name]


@pytest.fixture(autouse=True)
def fake_mongo(monkeypatch):
    """monkeypatch ``common.mongo_client.get_db`` 注入内存库桩。

    autouse：router 接线后事件订阅者在全部用例中可达，桩化保证任何
    用例（含 b2be 存量）都不触真实 Mongo。"""
    from src.common import mongo_client

    stub = FakeMongoDatabase()

    def _get_db():
        if stub.fail:
            raise ConnectionError("模拟 Mongo 故障")
        return stub

    monkeypatch.setattr(mongo_client, "get_db", _get_db)
    return stub


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def _match_where(metadata: dict, where: dict | None) -> bool:
    """Chroma where 子集：等值与 $and（b2be2 仅用这两种形态）。"""
    if not where:
        return True
    if "$and" in where:
        return all(_match_where(metadata, cond) for cond in where["$and"])
    return all(metadata.get(key) == value for key, value in where.items())


class FakeChromaCollection:
    """内存余弦 top-k 桩：距离 = 1 − 余弦相似度（与真实 cosine 空间同构）。"""

    def __init__(self) -> None:
        self.name = "product_vectors-test"
        self.metadata = {"hnsw:space": "cosine"}
        self.vectors: dict[str, list[float]] = {}
        self.documents: dict[str, str] = {}
        self.metadatas: dict[str, dict] = {}

    @staticmethod
    def _apply_metadata(target: dict, updates: dict) -> None:
        """metadata 写值语义：``None`` 表示**删键**（与真实 Chroma 一致）。"""
        for key, value in updates.items():
            if value is None:
                target.pop(key, None)
            else:
                target[key] = value

    def upsert(
        self, ids, embeddings=None, metadatas=None, documents=None, images=None, uris=None
    ):
        ids = [ids] if isinstance(ids, str) else ids
        validate_ids(ids)
        for i, item_id in enumerate(ids):
            self.vectors[str(item_id)] = list(embeddings[i])
            if documents is not None:
                self.documents[str(item_id)] = documents[i]
            if metadatas is not None:
                merged: dict = {}
                self._apply_metadata(merged, dict(metadatas[i]))
                self.metadatas[str(item_id)] = merged

    def query(
        self, query_embeddings=None, query_texts=None, query_images=None, query_uris=None,
        ids=None, n_results=10, where=None, where_document=None,
        include=("metadatas", "documents", "distances"),
    ):
        if where is not None:
            validate_where(where)
        if ids is not None:
            ids = [ids] if isinstance(ids, str) else ids
            validate_ids(ids)
        scored: list[tuple[str, float]] = []
        query = query_embeddings[0]
        for item_id, vector in self.vectors.items():
            if ids is not None and item_id not in ids:
                continue
            if _match_where(self.metadatas.get(item_id, {}), where):
                scored.append((item_id, 1.0 - _cosine(query, vector)))
        scored.sort(key=lambda pair: pair[1])
        top = scored[:n_results]
        return {
            "ids": [[item_id for item_id, _ in top]],
            "distances": [[distance for _, distance in top]],
        }

    def update(
        self,
        ids,
        embeddings=None,
        metadatas=None,
        documents=None,
        images=None,
        uris=None,
    ):
        """镜像 chromadb-client 1.5.9 ``Collection.update`` 真实签名。

        参数名与真实 API 逐字一致（``metadatas`` 复数、无 ``**kwargs``），
        作为生产调用侧关键字拼写的防回归锚点——传 ``metadata=`` 单数将直接
        TypeError，与真实 Chroma 行为同构。语义：仅更新已存在条目的提供字段
        （metadata 按键合并，与真实 update 一致），不创建新条目。
        """
        ids = [ids] if isinstance(ids, str) else ids
        validate_ids(ids)
        for i, item_id in enumerate(ids):
            if item_id not in self.vectors:
                continue
            if embeddings is not None:
                self.vectors[item_id] = list(embeddings[i])
            if documents is not None:
                self.documents[item_id] = documents[i]
            if metadatas is not None:
                self._apply_metadata(self.metadatas[item_id], dict(metadatas[i]))

    def get(self, ids=None):
        wanted = [str(i) for i in ids] if ids else list(self.vectors)
        return {"ids": [i for i in wanted if i in self.vectors]}

    def count(self, read_level: ReadLevel = ReadLevel.INDEX_AND_WAL) -> int:
        """镜像 chromadb-client 1.5.9 ``Collection.count`` 真实签名。"""
        _ = read_level
        return len(self.vectors)

    def delete(self, ids=None):
        for item_id in [str(i) for i in (ids or [])]:
            self.vectors.pop(item_id, None)
            self.documents.pop(item_id, None)
            self.metadatas.pop(item_id, None)


@pytest.fixture(autouse=True)
def fake_chroma(monkeypatch):
    """monkeypatch ``common.chroma_client.get_collection/delete_collection``。

    autouse 理由同 fake_mongo。"""
    from src.common import chroma_client

    stub = FakeChromaCollection()
    state = {"fail": False}

    def _get_collection():
        if state["fail"]:
            raise ConnectionError("模拟 Chroma 故障")
        return stub

    def _delete_collection():
        stub.vectors.clear()
        stub.documents.clear()
        stub.metadatas.clear()

    monkeypatch.setattr(chroma_client, "get_collection", _get_collection)
    monkeypatch.setattr(chroma_client, "delete_collection", _delete_collection)
    stub.fail = state  # 用例经 stub.fail["fail"] = True 演练故障
    return stub


def _pseudo_vector(text: str, dim: int) -> list[float]:
    """确定性伪向量：全文 SHA-256 hash 决定相位，正弦叠加后归一化为单位向量。"""
    seed = int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")
    raw = [
        math.sin(seed * 0.37 + i * 0.11) + 0.05 * ((seed + i) % 5 - 2)
        for i in range(dim)
    ]
    norm = math.sqrt(sum(v * v for v in raw)) or 1.0
    return [v / norm for v in raw]


@pytest.fixture(autouse=True)
def fake_embedding(monkeypatch):
    """确定性伪 embedding：同文本恒同向量；记录调用文本供断言。

    autouse 理由同 fake_mongo（测试一律走桩，不依赖真实侧车）。"""
    from flask import current_app

    from src.common import embedding_client

    def _embed(texts, *, interactive=False):
        if _embed.fail:
            raise ConnectionError("模拟 embedding 故障")
        _embed.calls.extend(texts)
        try:
            dim = current_app.config["EMBEDDING_DIM"]
        except RuntimeError:  # 无应用上下文（纯函数测试）
            dim = 1024
        return [_pseudo_vector(text, dim) for text in texts]

    _embed.calls = []
    _embed.fail = False

    def _is_available():
        if _embed.fail:
            return False, "embedding 不可用（测试桩）"
        return True, "ok"

    monkeypatch.setattr(embedding_client, "embed_texts", _embed)
    monkeypatch.setattr(embedding_client, "is_available", _is_available)
    monkeypatch.setattr(embedding_client, "active_model", lambda: "fake-embedding-model")
    return _embed


@pytest.fixture()
def wired_events():
    """重置并注册 b2be2 事件订阅（幂等接线在测试中的可重复形态）。

    router 在 create_app 时已调用 ``register_all``，但个别用例（如
    test_product_events）会清空 ``events._HANDLERS``；本夹具显式复位
    注册态，用例结束再清场，避免跨用例泄漏。
    """
    from src.services import events_subscribers

    events_subscribers._reset_for_tests()
    events_subscribers.register_all()
    yield
    events_subscribers._reset_for_tests()
