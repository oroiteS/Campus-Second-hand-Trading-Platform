"""recommendation_service / recommendations 路由测试：配比、冷启动、缓存、降级矩阵。

画像召回经 fake_chroma 种子向量（以画像向量为准构造相似度序）；随机池
为 MySQL 在售商品（45 件）。
"""

from types import SimpleNamespace

import pytest

from src.common import embedding_client
from src.services.degradation import (
    EMBEDDING_UNAVAILABLE_REASON,
    PROFILE_STORE_UNAVAILABLE_REASON,
    RECALL_DEGRADED_REASON,
)
from tests.conftest import _pseudo_vector

_REAL_IS_AVAILABLE = embedding_client.is_available
_REAL_ACTIVE_MODEL = embedding_client.active_model

HOME_URL = "/api/recommendations/home"


@pytest.fixture()
def world(
    app, db_create_all, school_fixtures, user_factory, category_fixtures, product_factory
):
    """本校 45 件在售（含 viewer 自有 3 件）+ 3 件下架 + 他校 5 件；viewer/管理员。"""
    seller = user_factory(
        username="seller01",
        school_id=school_fixtures.multi.id,
        campus_id=school_fixtures.east.id,
        auth_status="approved",
    )
    viewer = user_factory(
        username="viewer01",
        school_id=school_fixtures.multi.id,
        campus_id=school_fixtures.west.id,
        auth_status="approved",
    )
    admin = user_factory(username="admin01", role="admin", school_id=school_fixtures.multi.id)
    other = user_factory(
        username="seller02", school_id=school_fixtures.single.id, auth_status="approved"
    )
    category = category_fixtures.by_name["数码电子"]
    pool = [
        product_factory(seller, category.id, title=f"在售商品{i:02d}") for i in range(45)
    ]
    own = [product_factory(viewer, category.id, title=f"自有商品{i}") for i in range(3)]
    off_sale = [
        product_factory(seller, category.id, title=f"下架商品{i}", status="off_sale")
        for i in range(3)
    ]
    other_school = [
        product_factory(other, category.id, title=f"他校商品{i}") for i in range(5)
    ]
    return SimpleNamespace(
        seller=seller,
        viewer=viewer,
        admin=admin,
        pool=pool,  # 45 件他人在售
        own=own,
        off_sale=off_sale,
        other_school=other_school,
        school_id=school_fixtures.multi.id,
        category=category,
    )


def _seed_profile(fake_mongo, app, user_id: int, *, model="fake-embedding-model") -> list[float]:
    """写入画像向量（确定性伪向量），返回同一向量供 Chroma 种子对齐。"""
    vector = _pseudo_vector("profile-seed", app.config["EMBEDDING_DIM"])
    fake_mongo["user_profiles"].update_one(
        {"user_id": user_id},
        {
            "$set": {
                "vector": vector,
                "dim": app.config["EMBEDDING_DIM"],
                "model": model,
                "behavior_count": 1,
            }
        },
        upsert=True,
    )
    return vector


def _seed_chroma(
    fake_chroma, product, profile_vector, weight: float, *, school_id: int, status: str = "on_sale",
    model: str = "fake-embedding-model",
):
    dim = len(profile_vector)
    axis = 0 if abs(profile_vector[0]) < 0.95 else 1
    noise = [0.0] * dim
    noise[axis] = 1.0
    mixed = [
        weight * pv + (1 - weight) * nz
        for pv, nz in zip(profile_vector, noise, strict=False)
    ]
    norm = sum(c * c for c in mixed) ** 0.5 or 1.0
    fake_chroma.upsert(
        ids=[str(product.id)],
        embeddings=[[c / norm for c in mixed]],
        metadatas=[{"school_id": school_id, "status": status, "model": model}],
    )


class TestColdStart:
    def test_random_40_no_degraded(
        self, app, client, world, fake_mongo, fake_chroma, fake_embedding, fake_redis,
        make_auth_header,
    ):
        res = client.get(HOME_URL, headers=make_auth_header(world.viewer["id"]))
        assert res.status_code == 200
        data = res.get_json()["data"]
        assert len(data["items"]) == 40  # 在售 48 件 → 随机 40
        assert "degraded" not in data  # 冷启动是正常路径
        assert all(item["status"] == "on_sale" for item in data["items"])
        # 全部本校（他校 5 件绝迹，AC-03）
        assert all(item["campus"]["school_id"] == world.school_id for item in data["items"])
        # 缓存已回写
        key = f"product:home:{world.school_id}:{world.viewer['id']}"
        assert key in fake_redis.store

    def test_random_40_excludes_own_products(
        self, app, client, world, fake_mongo, fake_chroma, fake_embedding, fake_redis,
        make_auth_header,
    ):
        """冷启动全随机排除自家在售（需求「首页推荐排除自己发布」）。"""
        res = client.get(HOME_URL, headers=make_auth_header(world.viewer["id"]))
        data = res.get_json()["data"]
        ids = [item["id"] for item in data["items"]]
        assert len(ids) == 40  # 排除自家 3 件后他人池 45 件仍足额
        own_ids = {p.id for p in world.own}
        assert own_ids.isdisjoint(ids)


class TestProfileFeed:
    def test_ratio_32_plus_8_exclusions(
        self, app, client, world, fake_mongo, fake_chroma, fake_embedding, make_auth_header
    ):
        profile_vector = _seed_profile(fake_mongo, app, world.viewer["id"])
        eligible = world.pool[:32]
        for product in eligible:
            _seed_chroma(fake_chroma, product, profile_vector, 0.9, school_id=world.school_id)
        # 应被过滤的三类：自己发布 / 非 on_sale / 他校（相似度更高也不入选）
        _seed_chroma(fake_chroma, world.own[0], profile_vector, 0.99, school_id=world.school_id)
        _seed_chroma(
            fake_chroma, world.off_sale[0], profile_vector, 0.99,
            school_id=world.school_id, status="off_sale",
        )
        _seed_chroma(
            fake_chroma, world.other_school[0], profile_vector, 0.99,
            school_id=world.other_school[0].school_id,
        )

        res = client.get(HOME_URL, headers=make_auth_header(world.viewer["id"]))

        assert res.status_code == 200
        data = res.get_json()["data"]
        assert "degraded" not in data
        ids = [item["id"] for item in data["items"]]
        assert len(ids) == 40  # 32 画像 + 8 随机补足
        profile_ids = set(ids[:32])
        random_ids = set(ids[32:])
        assert profile_ids == {p.id for p in eligible}  # 前 32 全为画像召回
        assert world.own[0].id not in profile_ids  # 自己发布被排除
        assert world.off_sale[0].id not in profile_ids  # 非 on_sale 被排除
        assert world.other_school[0].id not in profile_ids  # 他校被排除
        assert random_ids.isdisjoint(profile_ids)  # 批内按 id 去重
        assert len(random_ids) == 8

    def test_recall_shortfall_random_fill(
        self, app, client, world, fake_mongo, fake_chroma, fake_embedding, make_auth_header
    ):
        """召回 10 → 随机补 30（AC-07 缺口补足）。"""
        profile_vector = _seed_profile(fake_mongo, app, world.viewer["id"])
        recalled = world.pool[:10]
        for product in recalled:
            _seed_chroma(fake_chroma, product, profile_vector, 0.9, school_id=world.school_id)

        res = client.get(HOME_URL, headers=make_auth_header(world.viewer["id"]))

        data = res.get_json()["data"]
        ids = [item["id"] for item in data["items"]]
        assert len(ids) == 40
        assert set(ids[:10]) == {p.id for p in recalled}
        assert len(set(ids)) == 40  # 无重复

    def test_random_fill_excludes_own_products(
        self, app, client, world, product_factory, fake_mongo, fake_chroma, fake_embedding,
        fake_redis, make_auth_header,
    ):
        """P1（int2 联调）：召回缺口 ≫ 池内剩余自家数时，随机补足不得回流自家商品。

        viewer 追加 45 件自家在售（占随机候选池多数），画像仅召回 2 件 →
        补 38 件；补足池必须排除自家全部 48 件在售。
        """
        own_more = [
            product_factory(world.viewer, world.category.id, title=f"自有追加{i:02d}")
            for i in range(45)
        ]
        profile_vector = _seed_profile(fake_mongo, app, world.viewer["id"])
        recalled = world.pool[:2]
        for product in recalled:
            _seed_chroma(fake_chroma, product, profile_vector, 0.9, school_id=world.school_id)

        res = client.get(
            HOME_URL,
            headers=make_auth_header(world.viewer["id"]),
            query_string={"refresh": "true"},
        )

        data = res.get_json()["data"]
        ids = [item["id"] for item in data["items"]]
        assert len(ids) == 40  # 2 画像 + 38 随机补足
        own_ids = {p.id for p in world.own + own_more}
        assert own_ids.isdisjoint(ids)  # 自家商品绝不回流
        assert set(ids[:2]) == {p.id for p in recalled}  # 前 2 仍为画像召回

    def test_cache_hit_skips_recompute(
        self, app, client, world, fake_mongo, fake_chroma, fake_embedding, fake_redis,
        make_auth_header, monkeypatch,
    ):
        from src.services import product_service

        vector = _seed_profile(fake_mongo, app, world.viewer["id"])
        _seed_chroma(fake_chroma, world.pool[0], vector, 1, school_id=world.school_id)
        first = client.get(HOME_URL, headers=make_auth_header(world.viewer["id"]))
        key = f"product:home:{world.school_id}:{world.viewer['id']}"
        assert key in fake_redis.store

        # 暖命中验证索引兼容和商品状态，保留缓存顺序且不重算随机池。
        monkeypatch.setattr(
            product_service,
            "list_on_sale_random",
            lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("缓存命中不应重算随机池")),
        )
        second = client.get(HOME_URL, headers=make_auth_header(world.viewer["id"]))
        assert second.get_json()["data"]["items"] == first.get_json()["data"]["items"]
        assert "degraded" not in second.get_json()["data"]

    def test_refresh_bypasses_cache(
        self, app, client, world, product_factory, fake_mongo, fake_chroma, fake_embedding,
        make_auth_header,
    ):
        profile_vector = _seed_profile(fake_mongo, app, world.viewer["id"])
        for product in world.pool[:5]:
            _seed_chroma(fake_chroma, product, profile_vector, 0.9, school_id=world.school_id)
        first_ids = [
            i["id"] for i in client.get(
                HOME_URL, headers=make_auth_header(world.viewer["id"])
            ).get_json()["data"]["items"]
        ]

        # 新增一件最相似商品；refresh=true 强制重算
        new_product = product_factory(world.seller, world.category.id, title="新上架商品")
        _seed_chroma(fake_chroma, new_product, profile_vector, 0.999, school_id=world.school_id)
        refreshed = client.get(
            HOME_URL,
            headers=make_auth_header(world.viewer["id"]),
            query_string={"refresh": "true"},
        )
        refreshed_ids = [i["id"] for i in refreshed.get_json()["data"]["items"]]
        assert new_product.id in refreshed_ids
        assert new_product.id not in first_ids

    def test_recalled_order_reflects_profile_vector(
        self, app, client, world, fake_mongo, fake_chroma, fake_embedding, make_auth_header
    ):
        """「纯随机冒充推荐」反目标不成立：召回序由画像向量决定（近者优先）。"""
        profile_vector = _seed_profile(fake_mongo, app, world.viewer["id"])
        near, far = world.pool[0], world.pool[1]
        _seed_chroma(fake_chroma, far, profile_vector, 0.5, school_id=world.school_id)
        _seed_chroma(fake_chroma, near, profile_vector, 0.95, school_id=world.school_id)
        # 其余商品不进 Chroma：召回池仅 near/far
        ids = [
            i["id"] for i in client.get(
                HOME_URL,
                headers=make_auth_header(world.viewer["id"]),
                query_string={"refresh": "true"},
            ).get_json()["data"]["items"]
        ]
        assert ids.index(near.id) < ids.index(far.id)  # 相似度序


class TestDegraded:
    def test_warm_cache_reports_embedding_outage_until_recovery(
        self, app, client, world, fake_mongo, fake_chroma, fake_embedding, fake_redis,
        make_auth_header,
    ):
        vector = _seed_profile(fake_mongo, app, world.viewer["id"])
        _seed_chroma(fake_chroma, world.pool[0], vector, 1, school_id=world.school_id)
        headers = make_auth_header(world.viewer["id"])
        key = f"product:home:{world.school_id}:{world.viewer['id']}"
        warm = client.get(HOME_URL, headers=headers).get_json()["data"]
        cached = fake_redis.store[key]

        fake_embedding.fail = True
        for _ in range(2):
            data = client.get(HOME_URL, headers=headers).get_json()["data"]
            assert data["degraded"] is True
            assert data["degraded_reason"] == EMBEDDING_UNAVAILABLE_REASON
            assert len(data["items"]) == 40
            assert fake_redis.store[key] == cached

        fake_embedding.fail = False
        assert client.get(HOME_URL, headers=headers).get_json()["data"] == warm
        assert "degraded" not in warm

    @pytest.mark.parametrize("refresh", ["false", "true"])
    def test_cold_start_reports_embedding_outage_and_caches_only_recovery(
        self, client, world, fake_embedding, fake_redis, make_auth_header, refresh,
    ):
        headers = make_auth_header(world.viewer["id"])
        key = f"product:home:{world.school_id}:{world.viewer['id']}"
        fake_embedding.fail = True

        response = client.get(HOME_URL, headers=headers, query_string={"refresh": refresh})
        data = response.get_json()["data"]
        assert data["degraded"] is True
        assert data["degraded_reason"] == EMBEDDING_UNAVAILABLE_REASON
        assert len(data["items"]) == 40
        assert key not in fake_redis.store

        fake_embedding.fail = False
        recovered = client.get(HOME_URL, headers=headers).get_json()["data"]
        assert "degraded" not in recovered
        assert key in fake_redis.store

    def test_warm_cache_reports_mongo_outage_until_recovery(
        self, app, client, world, fake_mongo, fake_chroma, fake_embedding, fake_redis,
        make_auth_header,
    ):
        vector = _seed_profile(fake_mongo, app, world.viewer["id"])
        _seed_chroma(fake_chroma, world.pool[0], vector, 1, school_id=world.school_id)
        headers = make_auth_header(world.viewer["id"])
        key = f"product:home:{world.school_id}:{world.viewer['id']}"
        warm = client.get(HOME_URL, headers=headers).get_json()["data"]
        cached = fake_redis.store[key]
        own_ids = {p.id for p in world.own}

        fake_mongo.fail = True
        data = client.get(HOME_URL, headers=headers).get_json()["data"]
        assert data["degraded"] is True
        assert data["degraded_reason"] == PROFILE_STORE_UNAVAILABLE_REASON
        assert len(data["items"]) == 40
        assert own_ids.isdisjoint({i["id"] for i in data["items"]})
        assert fake_redis.store[key] == cached

        fake_mongo.fail = False
        assert client.get(HOME_URL, headers=headers).get_json()["data"] == warm

    def test_warm_cache_reports_chroma_outage_until_recovery(
        self, app, client, world, fake_mongo, fake_chroma, fake_embedding, fake_redis,
        make_auth_header, monkeypatch,
    ):
        vector = _seed_profile(fake_mongo, app, world.viewer["id"])
        _seed_chroma(fake_chroma, world.pool[0], vector, 1, school_id=world.school_id)
        headers = make_auth_header(world.viewer["id"])
        key = f"product:home:{world.school_id}:{world.viewer['id']}"
        warm = client.get(HOME_URL, headers=headers).get_json()["data"]
        cached = fake_redis.store[key]
        own_ids = {p.id for p in world.own}

        fake_chroma.fail["fail"] = True
        data = client.get(HOME_URL, headers=headers).get_json()["data"]
        assert data["degraded"] is True
        assert data["degraded_reason"] == RECALL_DEGRADED_REASON
        assert len(data["items"]) == 40
        assert own_ids.isdisjoint({i["id"] for i in data["items"]})
        assert fake_redis.store[key] == cached

        # 即使 get_collection() 返回已缓存句柄，count() 抛错也必须触发降级
        fake_chroma.fail["fail"] = False
        with monkeypatch.context() as ctx:
            ctx.setattr(
                fake_chroma,
                "count",
                lambda *args, **kwargs: (_ for _ in ()).throw(ConnectionError("count 失败")),
            )
            count_fail_data = client.get(HOME_URL, headers=headers).get_json()["data"]
        assert count_fail_data["degraded"] is True
        assert count_fail_data["degraded_reason"] == RECALL_DEGRADED_REASON
        assert fake_redis.store[key] == cached

        assert client.get(HOME_URL, headers=headers).get_json()["data"] == warm

    def test_warm_cache_degraded_priority_mongo_over_embedding_over_chroma(
        self, app, client, world, fake_mongo, fake_chroma, fake_embedding, fake_redis,
        make_auth_header,
    ):
        vector = _seed_profile(fake_mongo, app, world.viewer["id"])
        _seed_chroma(fake_chroma, world.pool[0], vector, 1, school_id=world.school_id)
        headers = make_auth_header(world.viewer["id"])
        key = f"product:home:{world.school_id}:{world.viewer['id']}"
        client.get(HOME_URL, headers=headers)
        cached = fake_redis.store[key]

        fake_mongo.fail = True
        fake_embedding.fail = True
        fake_chroma.fail["fail"] = True
        assert client.get(HOME_URL, headers=headers).get_json()["data"]["degraded_reason"] == (
            PROFILE_STORE_UNAVAILABLE_REASON
        )

        fake_mongo.fail = False
        assert client.get(HOME_URL, headers=headers).get_json()["data"]["degraded_reason"] == (
            EMBEDDING_UNAVAILABLE_REASON
        )

        fake_embedding.fail = False
        assert client.get(HOME_URL, headers=headers).get_json()["data"]["degraded_reason"] == (
            RECALL_DEGRADED_REASON
        )
        assert fake_redis.store[key] == cached

    @pytest.mark.parametrize("refresh", ["false", "true"])
    def test_cold_start_reports_chroma_outage_and_caches_only_recovery(
        self, client, world, fake_chroma, fake_redis, make_auth_header, refresh,
    ):
        headers = make_auth_header(world.viewer["id"])
        key = f"product:home:{world.school_id}:{world.viewer['id']}"
        own_ids = {p.id for p in world.own}
        fake_chroma.fail["fail"] = True

        data = client.get(
            HOME_URL, headers=headers, query_string={"refresh": refresh}
        ).get_json()["data"]
        assert data["degraded"] is True
        assert data["degraded_reason"] == RECALL_DEGRADED_REASON
        assert len(data["items"]) == 40
        assert own_ids.isdisjoint({i["id"] for i in data["items"]})
        assert key not in fake_redis.store

        fake_chroma.fail["fail"] = False
        recovered = client.get(HOME_URL, headers=headers).get_json()["data"]
        assert "degraded" not in recovered
        assert key in fake_redis.store

    @pytest.mark.parametrize("mode", ["local", "cloud"])
    def test_fixed_mode_http_503_degrades_warm_refresh_and_cold_start(
        self, app, client, world, fake_mongo, fake_chroma, fake_embedding, fake_redis,
        make_auth_header, monkeypatch, mode,
    ):
        from unittest.mock import Mock

        app.config.update(
            EMBEDDING_MODE=mode,
            EMBEDDING_BASE_URL="https://cloud.invalid/v1",
            EMBEDDING_API_KEY="cloud-key",
            EMBEDDING_MODEL="cloud-model",
            EMBEDDING_LOCAL_BASE_URL="http://127.0.0.1:8010/v1",
            EMBEDDING_LOCAL_MODEL="qwen3_embedding_0_6b",
            EMBEDDING_LOCAL_ENABLED=True,
        )
        batch = Mock(return_value=[[0.1] * app.config["EMBEDDING_DIM"]])
        monkeypatch.setattr(embedding_client, "is_available", _REAL_IS_AVAILABLE)
        monkeypatch.setattr(embedding_client, "_embed_batch", batch)

        vector = _seed_profile(fake_mongo, app, world.viewer["id"])
        _seed_chroma(fake_chroma, world.pool[0], vector, 1, school_id=world.school_id)
        headers = make_auth_header(world.viewer["id"])
        key = f"product:home:{world.school_id}:{world.viewer['id']}"
        warm = client.get(HOME_URL, headers=headers).get_json()["data"]
        cached = fake_redis.store[key]

        # 模拟 TCP 可连但真实推理 POST /v1/embeddings 返回 HTTP 503
        batch.reset_mock()
        batch.side_effect = RuntimeError("Error code: 503 - Service Unavailable")

        for query in ({}, {"refresh": "true"}):
            data = client.get(HOME_URL, headers=headers, query_string=query).get_json()["data"]
            assert data["degraded"] is True
            assert data["degraded_reason"] == EMBEDDING_UNAVAILABLE_REASON
            assert len(data["items"]) == 40
        assert fake_redis.store[key] == cached

        # 冷启动路径（无画像 + 无缓存）同样降级且不写降级缓存
        fake_mongo["user_profiles"].delete_many({"user_id": world.viewer["id"]})
        fake_redis.delete(key)
        cold = client.get(HOME_URL, headers=headers).get_json()["data"]
        assert cold["degraded"] is True
        assert cold["degraded_reason"] == EMBEDDING_UNAVAILABLE_REASON
        assert len(cold["items"]) == 40
        assert key not in fake_redis.store
        assert all(call.args[0].mode == mode for call in batch.call_args_list)

        # 故障恢复后重新写入缓存并返回正常推荐
        batch.side_effect = None
        batch.return_value = [[0.1] * app.config["EMBEDDING_DIM"]]
        _seed_profile(fake_mongo, app, world.viewer["id"])
        fake_redis.store[key] = cached
        assert client.get(HOME_URL, headers=headers).get_json()["data"] == warm

    def test_mongo_down_random_with_degraded(
        self, app, client, world, fake_mongo, fake_chroma, fake_embedding, fake_redis,
        make_auth_header,
    ):
        fake_mongo.fail = True
        res = client.get(HOME_URL, headers=make_auth_header(world.viewer["id"]))
        data = res.get_json()["data"]
        assert data["degraded"] is True
        assert data["degraded_reason"]
        assert len(data["items"]) == 40  # 全随机
        # P1 修复③回归守卫：降级全随机同样排除自家商品
        own_ids = {p.id for p in world.own}
        assert own_ids.isdisjoint({i["id"] for i in data["items"]})

    def test_embedding_down_random_with_degraded(
        self, app, client, world, fake_mongo, fake_chroma, fake_embedding, make_auth_header
    ):
        _seed_profile(fake_mongo, app, world.viewer["id"])
        fake_embedding.fail = True
        res = client.get(HOME_URL, headers=make_auth_header(world.viewer["id"]))
        data = res.get_json()["data"]
        assert data["degraded"] is True
        assert len(data["items"]) == 40
        # P1 修复③回归守卫：降级全随机同样排除自家商品
        own_ids = {p.id for p in world.own}
        assert own_ids.isdisjoint({i["id"] for i in data["items"]})

    def test_redis_down_direct_compute_not_degraded(
        self, app, client, world, fake_mongo, fake_chroma, fake_embedding, fake_redis,
        make_auth_header,
    ):
        fake_redis.fail = True  # 缓存读写均故障
        res = client.get(HOME_URL, headers=make_auth_header(world.viewer["id"]))
        data = res.get_json()["data"]
        assert len(data["items"]) == 40
        assert "degraded" not in data  # Redis 不可用不算 degraded


class TestDegradedReason:
    """S-1：降级原因只回固定文案，异常/主机/端口只进日志。"""

    LEAKS = ("Exception", "Error", "10.9.9.9", "8010", "127.0.0.1", "Chroma", "chroma")

    @staticmethod
    def _assert_clean(reason: str) -> None:
        assert isinstance(reason, str) and reason
        assert not any(leak in reason for leak in TestDegradedReason.LEAKS), reason

    def test_embedding_probe_reason_not_leaked(
        self, app, client, world, fake_mongo, fake_chroma, fake_embedding, monkeypatch,
        make_auth_header,
    ):
        from src.common import embedding_client

        _seed_profile(fake_mongo, app, world.viewer["id"])
        monkeypatch.setattr(
            embedding_client,
            "is_available",
            lambda: (False, "ConnectionError: 10.9.9.9:8010 refused"),
        )

        res = client.get(HOME_URL, headers=make_auth_header(world.viewer["id"]))
        data = res.get_json()["data"]

        assert data["degraded"] is True
        assert data["degraded_reason"] == EMBEDDING_UNAVAILABLE_REASON
        self._assert_clean(data["degraded_reason"])

    def test_recall_exception_not_leaked(
        self, app, client, world, fake_mongo, fake_chroma, fake_embedding, make_auth_header
    ):
        from src.services.degradation import RECALL_DEGRADED_REASON

        _seed_profile(fake_mongo, app, world.viewer["id"])
        fake_chroma.fail["fail"] = True

        res = client.get(HOME_URL, headers=make_auth_header(world.viewer["id"]))
        data = res.get_json()["data"]

        assert data["degraded"] is True
        assert data["degraded_reason"] == RECALL_DEGRADED_REASON
        self._assert_clean(data["degraded_reason"])

    def test_mongo_failure_reason_not_leaked(
        self, app, client, world, fake_mongo, fake_chroma, fake_embedding, make_auth_header
    ):
        from src.services.degradation import PROFILE_STORE_UNAVAILABLE_REASON

        fake_mongo.fail = True

        res = client.get(HOME_URL, headers=make_auth_header(world.viewer["id"]))
        data = res.get_json()["data"]

        assert data["degraded"] is True
        assert data["degraded_reason"] == PROFILE_STORE_UNAVAILABLE_REASON
        self._assert_clean(data["degraded_reason"])


class TestStaleProfileRecovery:
    """B-2 端到端：768 维存量画像在一次点击后即被纠正，推荐不再永久降级。"""

    def test_stale_dim_profile_overwritten_then_feed_not_degraded(
        self, app, client, world, fake_mongo, fake_chroma, fake_embedding, fake_redis,
        make_auth_header,
    ):
        from src.services import behavior_service, vector_service

        dim = app.config["EMBEDDING_DIM"]
        # 存量旧画像：768 维，dim 字段却谎报 1024
        fake_mongo["user_profiles"].update_one(
            {"user_id": world.viewer["id"]},
            {
                "$set": {
                    "vector": [0.02] * (dim - 256),
                    "dim": dim,
                    "model": "fake-embedding-model",
                    "behavior_count": 4,
                }
            },
            upsert=True,
        )
        target = world.pool[0]
        vector_service.sync_product(target)

        behavior_service.record_view(world.viewer["id"], target)  # 一次详情点击

        profile = fake_mongo["user_profiles"].find_one({"user_id": world.viewer["id"]})
        assert len(profile["vector"]) == dim
        assert profile["dim"] == dim

        for product in world.pool[:5]:
            _seed_chroma(
                fake_chroma, product, profile["vector"], 0.9, school_id=world.school_id
            )
        res = client.get(
            HOME_URL,
            headers=make_auth_header(world.viewer["id"]),
            query_string={"refresh": "true"},
        )
        data = res.get_json()["data"]
        assert "degraded" not in data  # 不再触发 Chroma 维度错误降级
        # 非空召回：推荐链路真的走通（静默返回空列表不能过关）
        assert data["items"]
        assert len(data["items"]) > 0
        assert res.status_code == 200


class TestAdmin:
    def test_admin_empty_list(
        self, app, client, world, fake_mongo, fake_chroma, fake_embedding, fake_redis,
        make_auth_header,
    ):
        res = client.get(HOME_URL, headers=make_auth_header(world.admin["id"]))
        assert res.status_code == 200
        assert res.get_json()["data"]["items"] == []
        assert not any(key.startswith("product:home") for key in fake_redis.store)


def test_auto_home_refuses_wrong_space_on_failover_and_recovery(
    app, client, world, fake_mongo, fake_chroma, fake_redis, make_auth_header, monkeypatch,
):
    app.config.update(
        EMBEDDING_MODE="auto", EMBEDDING_BASE_URL="https://cloud.invalid/v1",
        EMBEDDING_API_KEY="key", EMBEDDING_MODEL="cloud-review-model",
        EMBEDDING_LOCAL_BASE_URL="http://127.0.0.1:8010/v1",
        EMBEDDING_LOCAL_MODEL="local-review-model", EMBEDDING_LOCAL_ENABLED=True,
    )
    cloud_model = app.config["EMBEDDING_MODEL"]
    local_model = app.config["EMBEDDING_LOCAL_MODEL"]
    cloud_online = True
    vector = _seed_profile(fake_mongo, app, world.viewer["id"], model=cloud_model)

    def embed_batch(endpoint, texts, *, timeout):
        assert timeout == 3.0
        if endpoint.mode == "cloud" and not cloud_online:
            raise TimeoutError("cloud timeout")
        return [vector for _ in texts]

    monkeypatch.setattr(embedding_client, "_embed_batch", embed_batch)
    monkeypatch.setattr(embedding_client, "is_available", _REAL_IS_AVAILABLE)
    monkeypatch.setattr(embedding_client, "active_model", _REAL_ACTIVE_MODEL)
    cloud_item, local_item = world.pool[:2]
    _seed_chroma(fake_chroma, cloud_item, vector, 0.6, school_id=world.school_id, model=cloud_model)
    _seed_chroma(fake_chroma, local_item, vector, 1, school_id=world.school_id, model=local_model)
    headers = make_auth_header(world.viewer["id"])
    cache_key = f"product:home:{world.school_id}:{world.viewer['id']}"

    def feed():
        response = client.get(HOME_URL, headers=headers)
        assert response.status_code == 200
        return response.get_json()["data"]

    def assert_normal_first(item):
        data = feed()
        assert "degraded" not in data
        assert data["items"][0]["id"] == item.id

    assert_normal_first(cloud_item)
    initial = fake_redis.store[cache_key]
    cloud_online = False
    assert feed()["degraded"] is True
    assert fake_redis.store[cache_key] == initial

    _seed_profile(fake_mongo, app, world.viewer["id"], model=local_model)
    fake_chroma.delete(ids=[str(local_item.id)])
    assert feed()["degraded"] is True
    _seed_chroma(fake_chroma, local_item, vector, 0.5, school_id=world.school_id, model=local_model)
    assert_normal_first(local_item)

    cloud_online = True
    assert feed()["degraded"] is True
    _seed_profile(fake_mongo, app, world.viewer["id"], model=cloud_model)
    assert_normal_first(cloud_item)
    _seed_profile(fake_mongo, app, world.viewer["id"], model=None)
    assert feed()["degraded"] is True


def test_home_warm_cache_rechecks_products_after_certification_revoked(
    client, world, user_factory, make_auth_header, fake_redis,
):
    viewer_headers = make_auth_header(world.viewer["id"])
    cache_key = f"product:home:{world.school_id}:{world.viewer['id']}"
    warm = client.get(HOME_URL, headers=viewer_headers).get_json()["data"]
    assert len(warm["items"]) == 40
    previous_cache = fake_redis.store[cache_key]

    admin = user_factory(role="admin")
    revoke = client.post(
        f"/api/admin/users/{world.seller['id']}/certification/revoke",
        headers=make_auth_header(admin["id"]),
    )
    assert revoke.status_code == 200

    response = client.get(HOME_URL, headers=viewer_headers)
    assert response.status_code == 200
    data = response.get_json()["data"]
    revoked_ids = {item.id for item in world.pool}
    assert revoked_ids.isdisjoint(item["id"] for item in data["items"])
    assert "degraded" not in data
    assert fake_redis.store[cache_key] != previous_cache


class TestProfileUpdateRefreshesHomeFeed:
    """画像更新联动首页推荐：主动缓存失效 + profile_version 兜底防漂移。"""

    @staticmethod
    def _seed_product_vector(
        fake_mongo,
        fake_chroma,
        product,
        vector: list[float],
        *,
        model: str = "fake-embedding-model",
    ) -> None:
        fake_mongo["product_vectors"].update_one(
            {"product_id": int(product.id)},
            {"$set": {"vector": list(vector), "dim": len(vector), "model": model}},
            upsert=True,
        )
        fake_chroma.upsert(
            ids=[str(product.id)],
            embeddings=[list(vector)],
            metadatas=[
                {
                    "school_id": int(product.school_id),
                    "status": product.status,
                    "model": model,
                }
            ],
        )

    @pytest.mark.parametrize("action", ["view", "favorite", "purchase"])
    def test_valid_behavior_invalidates_warm_cache_and_refreshes_without_refresh_flag(
        self,
        app,
        client,
        world,
        fake_mongo,
        fake_chroma,
        fake_embedding,
        fake_redis,
        make_auth_header,
        action,
    ):
        import json

        from src.services import behavior_service

        dim = app.config["EMBEDDING_DIM"]
        vec_a = [1.0] + [0.0] * (dim - 1)
        vec_b = [0.0, 1.0] + [0.0] * (dim - 2)
        weight = behavior_service.ACTION_WEIGHTS[action]
        mix_raw = [weight, 1.0 - weight] + [0.0] * (dim - 2)
        mix_norm = sum(c * c for c in mix_raw) ** 0.5
        vec_mix = [c / mix_norm for c in mix_raw]

        p_a, p_b, p_mix = world.pool[0], world.pool[1], world.pool[2]
        self._seed_product_vector(fake_mongo, fake_chroma, p_a, vec_a)
        self._seed_product_vector(fake_mongo, fake_chroma, p_b, vec_b)
        self._seed_product_vector(fake_mongo, fake_chroma, p_mix, vec_mix)

        headers = make_auth_header(world.viewer["id"])
        cache_key = f"product:home:{world.school_id}:{world.viewer['id']}"

        # 1) 冷启动先建立暖缓存（profile_version = None）
        cold_res = client.get(HOME_URL, headers=headers)
        assert cold_res.status_code == 200
        assert cache_key in fake_redis.store
        assert json.loads(fake_redis.store[cache_key])["profile_version"] is None

        # 2) 有效行为（点击/收藏/购买）更新画像 → 主动清缓存 → 不带 refresh=true 立刻命中新画像
        if action == "view":
            behavior_service.record_view(world.viewer["id"], p_a)
        elif action == "favorite":
            behavior_service.record_favorite(world.viewer["id"], p_a, favorited=True)
        else:
            behavior_service.record_purchase(world.viewer["id"], p_a)
        assert cache_key not in fake_redis.store

        first_profile_res = client.get(HOME_URL, headers=headers)
        first_data = first_profile_res.get_json()["data"]
        assert "degraded" not in first_data
        assert first_data["items"][0]["id"] == p_a.id
        assert cache_key in fake_redis.store
        v1 = json.loads(fake_redis.store[cache_key])["profile_version"]
        assert v1 == "rev:1"

        # 3) 已有画像暖缓存后再发生有效行为 → 画像从 vec_a 漂移到 vec_mix → 缓存失效并立刻反映新排序
        if action == "view":
            behavior_service.record_view(world.viewer["id"], p_b)
        elif action == "favorite":
            behavior_service.record_favorite(world.viewer["id"], p_b, favorited=True)
        else:
            behavior_service.record_purchase(world.viewer["id"], p_b)
        assert cache_key not in fake_redis.store

        second_profile_res = client.get(HOME_URL, headers=headers)
        second_data = second_profile_res.get_json()["data"]
        assert "degraded" not in second_data
        assert second_data["items"][0]["id"] == p_mix.id
        v2 = json.loads(fake_redis.store[cache_key])["profile_version"]
        assert v2 != v1 and v2 == "rev:2"

    def test_dedup_unfavorite_and_missing_vector_keep_warm_cache(
        self,
        app,
        client,
        world,
        fake_mongo,
        fake_chroma,
        fake_embedding,
        fake_redis,
        make_auth_header,
        monkeypatch,
    ):
        from src.services import behavior_service, product_service

        dim = app.config["EMBEDDING_DIM"]
        vec_a = [1.0] + [0.0] * (dim - 1)
        p_a, p_b, p_c = world.pool[0], world.pool[1], world.pool[2]
        self._seed_product_vector(fake_mongo, fake_chroma, p_a, vec_a)

        headers = make_auth_header(world.viewer["id"])
        cache_key = f"product:home:{world.school_id}:{world.viewer['id']}"

        behavior_service.record_view(world.viewer["id"], p_a)
        warm = client.get(HOME_URL, headers=headers).get_json()["data"]
        cached_before = fake_redis.store[cache_key]

        # 24h 去重跳过、取消收藏、商品向量缺失跳过均不得误清暖缓存
        behavior_service.record_view(world.viewer["id"], p_a)
        assert fake_redis.store[cache_key] == cached_before

        behavior_service.record_favorite(world.viewer["id"], p_b, favorited=False)
        assert fake_redis.store[cache_key] == cached_before

        fake_embedding.fail = True
        behavior_service.record_view(world.viewer["id"], p_c)
        fake_embedding.fail = False
        assert fake_redis.store[cache_key] == cached_before

        # 再次访问首页仍命中暖缓存，不触发随机池重算
        monkeypatch.setattr(
            product_service,
            "list_on_sale_random",
            lambda *args, **kwargs: (_ for _ in ()).throw(
                AssertionError("暖缓存未被误清，不应重算")
            ),
        )
        again = client.get(HOME_URL, headers=headers).get_json()["data"]
        assert again == warm

    def test_redis_invalidation_failure_falls_back_to_profile_version_check(
        self,
        app,
        client,
        world,
        fake_mongo,
        fake_chroma,
        fake_embedding,
        fake_redis,
        make_auth_header,
        monkeypatch,
        caplog,
    ):
        import json

        from src.services import behavior_service

        dim = app.config["EMBEDDING_DIM"]
        vec_a = [1.0] + [0.0] * (dim - 1)
        vec_b = [0.0, 1.0] + [0.0] * (dim - 2)
        mix_raw = [0.55, 0.45] + [0.0] * (dim - 2)
        mix_norm = sum(c * c for c in mix_raw) ** 0.5
        vec_mix = [c / mix_norm for c in mix_raw]

        p_a, p_b, p_mix = world.pool[0], world.pool[1], world.pool[2]
        self._seed_product_vector(fake_mongo, fake_chroma, p_a, vec_a)
        self._seed_product_vector(fake_mongo, fake_chroma, p_b, vec_b)
        self._seed_product_vector(fake_mongo, fake_chroma, p_mix, vec_mix)

        headers = make_auth_header(world.viewer["id"])
        cache_key = f"product:home:{world.school_id}:{world.viewer['id']}"

        behavior_service.record_view(world.viewer["id"], p_a)
        first = client.get(HOME_URL, headers=headers).get_json()["data"]
        assert first["items"][0]["id"] == p_a.id
        stale_cache = fake_redis.store[cache_key]

        # 模拟主动删缓存时 Redis 瞬时异常：行为写入与画像更新必须成功、不触发 Mongo 熔断
        with monkeypatch.context() as ctx:
            ctx.setattr(
                fake_redis,
                "delete",
                lambda *_args, **_kwargs: (_ for _ in ()).throw(ConnectionError("redis down")),
            )
            with caplog.at_level("WARNING"):
                behavior_service.record_purchase(world.viewer["id"], p_b)

        assert behavior_service._failures == 0
        assert behavior_service._circuit_open() is False
        assert any("首页推荐缓存失效失败" in record.message for record in caplog.records)
        # 删缓存失败后旧暖缓存仍停留在 Redis 中
        assert fake_redis.store[cache_key] == stale_cache

        # 回到首页（不传 refresh=true）：经 profile_version 校验感知画像变化并重算刷新缓存
        refreshed = client.get(HOME_URL, headers=headers).get_json()["data"]
        assert "degraded" not in refreshed
        assert refreshed["items"][0]["id"] == p_mix.id
        assert fake_redis.store[cache_key] != stale_cache
        assert json.loads(fake_redis.store[cache_key])["profile_version"] == "rev:2"

    def test_concurrent_initial_views_same_ms_blend_without_lost_update_and_refresh_home(
        self,
        app,
        client,
        world,
        fake_mongo,
        fake_chroma,
        fake_embedding,
        fake_redis,
        make_auth_header,
        monkeypatch,
    ):
        """两路同毫秒并发首建画像（均先读 None）且后写入 DEL 失败时，不得丢更新且首页立刻刷新。"""
        import json
        from datetime import datetime

        from src.services import behavior_service
        from src.services.vector_service import CST

        dim = app.config["EMBEDDING_DIM"]
        vec_a = [1.0] + [0.0] * (dim - 1)
        vec_b = [0.0, 1.0] + [0.0] * (dim - 2)
        w = behavior_service.ACTION_WEIGHTS["view"]
        mix_raw = [w, 1.0 - w] + [0.0] * (dim - 2)
        mix_norm = sum(c * c for c in mix_raw) ** 0.5
        vec_mix = [c / mix_norm for c in mix_raw]

        p_a, p_b, p_mix = world.pool[0], world.pool[1], world.pool[2]
        self._seed_product_vector(fake_mongo, fake_chroma, p_a, vec_a)
        self._seed_product_vector(fake_mongo, fake_chroma, p_b, vec_b)
        self._seed_product_vector(fake_mongo, fake_chroma, p_mix, vec_mix)

        frozen_ts = datetime(2026, 4, 15, 12, 0, 0, tzinfo=CST)
        monkeypatch.setattr(behavior_service, "now_cst", lambda: frozen_ts)

        headers = make_auth_header(world.viewer["id"])
        cache_key = f"product:home:{world.school_id}:{world.viewer['id']}"
        profiles = fake_mongo["user_profiles"]
        orig_insert_one = profiles.insert_one
        orig_redis_delete = fake_redis.delete
        interleaved = {"done": False}
        fail_b_delete = {"active": False}

        def _guarded_delete(key: str):
            if fail_b_delete["active"]:
                raise ConnectionError("redis del failed for B")
            return orig_redis_delete(key)

        def _interleaving_insert_one(doc: dict):
            # B 刚读到 None 准备 insert_one 前，让 A 完成建档并把首页缓存预热为 A 的 rev:1
            if not interleaved["done"]:
                interleaved["done"] = True
                behavior_service.record_view(world.viewer["id"], p_a)
                warm_a = client.get(HOME_URL, headers=headers).get_json()["data"]
                assert warm_a["items"][0]["id"] == p_a.id
                assert json.loads(fake_redis.store[cache_key])["profile_version"] == "rev:1"
                # 随后让 B 的 DEL 失败，保留 A 的暖缓存以验证 profile_rev 兜底
                fail_b_delete["active"] = True
            return orig_insert_one(doc)

        monkeypatch.setattr(fake_redis, "delete", _guarded_delete)
        monkeypatch.setattr(profiles, "insert_one", _interleaving_insert_one)

        behavior_service.record_view(world.viewer["id"], p_b)
        fail_b_delete["active"] = False

        profile = profiles.find_one({"user_id": world.viewer["id"]})
        assert profile is not None
        assert profile["behavior_count"] == 2
        assert profile["profile_rev"] == 2
        assert profile["vector"] == pytest.approx(vec_mix, rel=1e-6, abs=1e-6)
        # B 的 DEL 失败后，Redis 仍驻留 A 的旧暖缓存（rev:1）
        assert json.loads(fake_redis.store[cache_key])["profile_version"] == "rev:1"

        # 不带 refresh=true 的普通首页请求立刻感知 rev:1 != rev:2 并返回融合后的排序
        refreshed = client.get(HOME_URL, headers=headers).get_json()["data"]
        assert "degraded" not in refreshed
        assert refreshed["items"][0]["id"] == p_mix.id
        assert json.loads(fake_redis.store[cache_key])["profile_version"] == "rev:2"

    def test_concurrent_existing_profile_updates_same_ms_cas_retry_preserves_both(
        self,
        app,
        client,
        world,
        fake_mongo,
        fake_chroma,
        fake_embedding,
        fake_redis,
        make_auth_header,
        monkeypatch,
    ):
        """已有画像同毫秒并发更新：条件 update_one 返回 modified_count=0 后重试，不丢任意一路。"""
        import json
        from datetime import datetime

        from src.services import behavior_service
        from src.services.vector_service import CST

        dim = app.config["EMBEDDING_DIM"]
        vec_a = [1.0] + [0.0] * (dim - 1)
        vec_b = [0.0, 1.0] + [0.0] * (dim - 2)
        vec_c = [0.0, 0.0, 1.0] + [0.0] * (dim - 3)

        w_view = behavior_service.ACTION_WEIGHTS["view"]
        w_fav = behavior_service.ACTION_WEIGHTS["favorite"]
        ab_raw = [w_view, 1.0 - w_view] + [0.0] * (dim - 2)
        ab_norm = sum(c * c for c in ab_raw) ** 0.5
        vec_ab = [c / ab_norm for c in ab_raw]
        abc_raw = [
            vec_ab[0] * w_fav,
            vec_ab[1] * w_fav,
            1.0 - w_fav,
        ] + [0.0] * (dim - 3)
        abc_norm = sum(c * c for c in abc_raw) ** 0.5
        vec_abc = [c / abc_norm for c in abc_raw]

        p_a, p_b, p_c, p_abc = world.pool[0], world.pool[1], world.pool[2], world.pool[3]
        self._seed_product_vector(fake_mongo, fake_chroma, p_a, vec_a)
        self._seed_product_vector(fake_mongo, fake_chroma, p_b, vec_b)
        self._seed_product_vector(fake_mongo, fake_chroma, p_c, vec_c)
        self._seed_product_vector(fake_mongo, fake_chroma, p_abc, vec_abc)

        frozen_ts = datetime(2026, 4, 15, 12, 0, 0, tzinfo=CST)
        monkeypatch.setattr(behavior_service, "now_cst", lambda: frozen_ts)

        headers = make_auth_header(world.viewer["id"])
        cache_key = f"product:home:{world.school_id}:{world.viewer['id']}"

        behavior_service.record_view(world.viewer["id"], p_a)
        profiles = fake_mongo["user_profiles"]
        assert profiles.find_one({"user_id": world.viewer["id"]})["profile_rev"] == 1

        orig_update_one = profiles.update_one
        interleaved = {"done": False}
        cas_misses = {"count": 0}

        def _interleaving_update_one(filter_: dict, update: dict, upsert: bool = False):
            # C 读取 rev=1 后准备条件更新前，让 B 先抢占 rev=1 -> rev=2
            if not interleaved["done"] and filter_.get("profile_rev") == 1:
                interleaved["done"] = True
                behavior_service.record_view(world.viewer["id"], p_b)
                warm_ab = client.get(HOME_URL, headers=headers).get_json()["data"]
                assert "degraded" not in warm_ab
                assert json.loads(fake_redis.store[cache_key])["profile_version"] == "rev:2"
            res = orig_update_one(filter_, update, upsert=upsert)
            if res.modified_count == 0:
                cas_misses["count"] += 1
            return res

        monkeypatch.setattr(profiles, "update_one", _interleaving_update_one)
        behavior_service.record_favorite(world.viewer["id"], p_c, favorited=True)

        assert cas_misses["count"] == 1
        profile = profiles.find_one({"user_id": world.viewer["id"]})
        assert profile["behavior_count"] == 3
        assert profile["profile_rev"] == 3
        assert profile["vector"] == pytest.approx(vec_abc, rel=1e-6, abs=1e-6)

        refreshed = client.get(HOME_URL, headers=headers).get_json()["data"]
        assert "degraded" not in refreshed
        assert refreshed["items"][0]["id"] == p_abc.id
        assert json.loads(fake_redis.store[cache_key])["profile_version"] == "rev:3"

    def test_legacy_profile_without_profile_rev_upgrades_and_refreshes_home(
        self,
        app,
        client,
        world,
        fake_mongo,
        fake_chroma,
        fake_embedding,
        fake_redis,
        make_auth_header,
        monkeypatch,
    ):
        """存量无 profile_rev 的画像经 $exists: False 升级并刷新同毫秒暖缓存。"""
        import json
        from datetime import datetime

        from src.services import behavior_service
        from src.services.vector_service import CST

        dim = app.config["EMBEDDING_DIM"]
        vec_a = [1.0] + [0.0] * (dim - 1)
        vec_b = [0.0, 1.0] + [0.0] * (dim - 2)
        w = behavior_service.ACTION_WEIGHTS["view"]
        mix_raw = [w, 1.0 - w] + [0.0] * (dim - 2)
        mix_norm = sum(c * c for c in mix_raw) ** 0.5
        vec_mix = [c / mix_norm for c in mix_raw]

        p_a, p_b, p_mix = world.pool[0], world.pool[1], world.pool[2]
        self._seed_product_vector(fake_mongo, fake_chroma, p_a, vec_a)
        self._seed_product_vector(fake_mongo, fake_chroma, p_b, vec_b)
        self._seed_product_vector(fake_mongo, fake_chroma, p_mix, vec_mix)

        frozen_ts = datetime(2026, 4, 15, 12, 0, 0, tzinfo=CST)
        monkeypatch.setattr(behavior_service, "now_cst", lambda: frozen_ts)

        fake_mongo["user_profiles"].insert_one(
            {
                "user_id": world.viewer["id"],
                "vector": vec_a,
                "dim": dim,
                "model": "fake-embedding-model",
                "behavior_count": 2,
                "updated_at": frozen_ts,
            }
        )

        headers = make_auth_header(world.viewer["id"])
        cache_key = f"product:home:{world.school_id}:{world.viewer['id']}"
        warm = client.get(HOME_URL, headers=headers).get_json()["data"]
        assert warm["items"][0]["id"] == p_a.id
        legacy_version = json.loads(fake_redis.store[cache_key])["profile_version"]
        assert legacy_version == f"2:{frozen_ts.isoformat()}"

        with monkeypatch.context() as ctx:
            ctx.setattr(
                fake_redis,
                "delete",
                lambda *_args, **_kwargs: (_ for _ in ()).throw(ConnectionError("redis down")),
            )
            behavior_service.record_view(world.viewer["id"], p_b)

        upgraded = fake_mongo["user_profiles"].find_one({"user_id": world.viewer["id"]})
        assert upgraded["behavior_count"] == 3
        assert upgraded["profile_rev"] == 3
        assert fake_redis.store[cache_key] is not None
        assert json.loads(fake_redis.store[cache_key])["profile_version"] == legacy_version

        refreshed = client.get(HOME_URL, headers=headers).get_json()["data"]
        assert "degraded" not in refreshed
        assert refreshed["items"][0]["id"] == p_mix.id
        assert json.loads(fake_redis.store[cache_key])["profile_version"] == "rev:3"

    def test_r2_02_concurrent_initial_create_without_secondary_index_produces_single_profile(
        self,
        app,
        client,
        world,
        fake_mongo,
        fake_chroma,
        fake_embedding,
        fake_redis,
        make_auth_header,
        monkeypatch,
    ):
        """R2-02：二级 user_id 唯一索引未建时，依靠原生 _id 唯一性保证并发首建仅落 1 份文档。"""
        import json
        from datetime import datetime

        from src.services import behavior_service, events_subscribers
        from src.services.vector_service import CST

        profiles = fake_mongo["user_profiles"]
        assert profiles.indexes == []
        assert profiles._unique_fields == [("_id",)]

        dim = app.config["EMBEDDING_DIM"]
        vec_a = [1.0] + [0.0] * (dim - 1)
        vec_b = [0.0, 1.0] + [0.0] * (dim - 2)
        w = behavior_service.ACTION_WEIGHTS["view"]
        mix_raw = [w, 1.0 - w] + [0.0] * (dim - 2)
        mix_norm = sum(c * c for c in mix_raw) ** 0.5
        vec_mix = [c / mix_norm for c in mix_raw]

        p_a, p_b, p_mix = world.pool[0], world.pool[1], world.pool[2]
        self._seed_product_vector(fake_mongo, fake_chroma, p_a, vec_a)
        self._seed_product_vector(fake_mongo, fake_chroma, p_b, vec_b)
        self._seed_product_vector(fake_mongo, fake_chroma, p_mix, vec_mix)

        frozen_ts = datetime(2026, 4, 15, 12, 0, 0, tzinfo=CST)
        monkeypatch.setattr(behavior_service, "now_cst", lambda: frozen_ts)

        orig_insert_one = profiles.insert_one
        interleaved = {"done": False}

        def _interleaving_insert_one(document: dict, *args, **kwargs):
            if not interleaved["done"]:
                interleaved["done"] = True
                behavior_service.record_view(world.viewer["id"], p_a)
            return orig_insert_one(document, *args, **kwargs)

        monkeypatch.setattr(profiles, "insert_one", _interleaving_insert_one)
        behavior_service.record_view(world.viewer["id"], p_b)

        user_docs = [
            d for d in profiles.docs if d.get("user_id") == world.viewer["id"]
        ]
        assert len(user_docs) == 1
        doc = user_docs[0]
        assert doc["_id"] == f"user:{world.viewer['id']}"
        assert doc["behavior_count"] == 2
        assert doc["profile_rev"] == 2
        assert doc["vector"] == pytest.approx(vec_mix, rel=1e-6, abs=1e-6)

        # 后续索引补建恢复时，因无重复文档而一次成功
        with app.app_context():
            assert events_subscribers.ensure_indexes() is True
        assert ("user_id",) in profiles._unique_fields

        headers = make_auth_header(world.viewer["id"])
        cache_key = f"product:home:{world.school_id}:{world.viewer['id']}"
        res = client.get(HOME_URL, headers=headers).get_json()["data"]
        assert res["items"][0]["id"] == p_mix.id
        assert json.loads(fake_redis.store[cache_key])["profile_version"] == "rev:2"

    def test_r2_03_concurrent_same_product_views_dedup_atomically(
        self,
        app,
        client,
        world,
        fake_mongo,
        fake_chroma,
        fake_embedding,
        fake_redis,
        make_auth_header,
        monkeypatch,
    ):
        """R2-03：同商品双请求并发均判定首次时，流水留 2 条、画像经 dedup_claims 原子只计 1 次。"""
        from datetime import datetime

        from src.services import behavior_service
        from src.services.vector_service import CST

        dim = app.config["EMBEDDING_DIM"]
        vec_a = [1.0] + [0.0] * (dim - 1)
        vec_b = [0.0, 1.0] + [0.0] * (dim - 2)
        p_a, p_b = world.pool[0], world.pool[1]
        self._seed_product_vector(fake_mongo, fake_chroma, p_a, vec_a)
        self._seed_product_vector(fake_mongo, fake_chroma, p_b, vec_b)

        frozen_ts = datetime(2026, 4, 15, 12, 0, 0, tzinfo=CST)
        monkeypatch.setattr(behavior_service, "now_cst", lambda: frozen_ts)

        profiles = fake_mongo["user_profiles"]
        behaviors = fake_mongo["user_behaviors"]

        # 场景 A：无画像时，同商品 p_a 两路并发均先看到 latest=None
        orig_insert_one = profiles.insert_one
        raced_init = {"done": False}

        def _race_same_init(document: dict, *args, **kwargs):
            if not raced_init["done"]:
                raced_init["done"] = True
                # 另一路也绕开前置 find_one 完成写入（模拟两路并发都判定首次）
                behavior_service.record_view(world.viewer["id"], p_a)
            return orig_insert_one(document, *args, **kwargs)

        # 为了让内层 record_view 也看到 latest=None，在外层插入流水前先挂钩 find_one
        orig_beh_find_one = behaviors.find_one
        allow_none = {"remaining": 2}

        def _both_see_none(filter=None, *args, **kwargs):
            if (
                filter
                and filter.get("product_id") == p_a.id
                and "action" in filter
                and allow_none["remaining"] > 0
            ):
                allow_none["remaining"] -= 1
                return None
            return orig_beh_find_one(filter, *args, **kwargs)

        with monkeypatch.context() as ctx:
            ctx.setattr(behaviors, "find_one", _both_see_none)
            ctx.setattr(profiles, "insert_one", _race_same_init)
            behavior_service.record_view(world.viewer["id"], p_a)

        assert len([d for d in behaviors.docs if d["product_id"] == p_a.id]) == 2
        profile_after_a = profiles.find_one({"user_id": world.viewer["id"]})
        assert profile_after_a["behavior_count"] == 1
        assert profile_after_a["profile_rev"] == 1
        assert profile_after_a["vector"] == pytest.approx(vec_a, rel=1e-6, abs=1e-6)

        # 场景 B：已有画像时，同商品 p_b 两路并发均看到 latest=None，CAS 原子认领只推进一次
        orig_update_one = profiles.update_one
        raced_upd = {"done": False}
        allow_none_b = {"remaining": 2}

        def _both_see_none_b(filter=None, *args, **kwargs):
            if (
                filter
                and filter.get("product_id") == p_b.id
                and "action" in filter
                and allow_none_b["remaining"] > 0
            ):
                allow_none_b["remaining"] -= 1
                return None
            return orig_beh_find_one(filter, *args, **kwargs)

        def _race_same_update(filter, update, upsert=False, *args, **kwargs):
            if not raced_upd["done"] and filter.get("profile_rev") == 1:
                raced_upd["done"] = True
                behavior_service.record_view(world.viewer["id"], p_b)
            return orig_update_one(filter, update, upsert, *args, **kwargs)

        with monkeypatch.context() as ctx:
            ctx.setattr(behaviors, "find_one", _both_see_none_b)
            ctx.setattr(profiles, "update_one", _race_same_update)
            behavior_service.record_view(world.viewer["id"], p_b)

        assert len([d for d in behaviors.docs if d["product_id"] == p_b.id]) == 2
        profile_after_b = profiles.find_one({"user_id": world.viewer["id"]})
        assert profile_after_b["behavior_count"] == 2
        assert profile_after_b["profile_rev"] == 2

        # 场景 C：收藏 → 取消收藏（不改 rev/不清暖缓存）→ 再收藏仍可更新画像
        headers = make_auth_header(world.viewer["id"])
        cache_key = f"product:home:{world.school_id}:{world.viewer['id']}"
        behavior_service.record_favorite(world.viewer["id"], p_a, favorited=True)
        assert profiles.find_one({"user_id": world.viewer["id"]})["profile_rev"] == 3
        client.get(HOME_URL, headers=headers)
        warm_before_unfav = fake_redis.store[cache_key]

        behavior_service.record_favorite(world.viewer["id"], p_a, favorited=False)
        assert profiles.find_one({"user_id": world.viewer["id"]})["profile_rev"] == 3
        assert fake_redis.store[cache_key] == warm_before_unfav

        behavior_service.record_favorite(world.viewer["id"], p_a, favorited=True)
        assert profiles.find_one({"user_id": world.viewer["id"]})["profile_rev"] == 4
        assert profiles.find_one({"user_id": world.viewer["id"]})["behavior_count"] == 4

    def test_r2_01_high_contention_persists_pending_and_replays_idempotently(
        self,
        app,
        client,
        world,
        fake_mongo,
        fake_chroma,
        fake_embedding,
        fake_redis,
        make_auth_header,
        monkeypatch,
    ):
        """R2-01：连续 6 次竞争耗尽后落入 pending 队列，首页推荐与重试均能幂等折入不丢行为。"""
        import json
        from datetime import datetime

        from src.services import behavior_service
        from src.services.vector_service import CST

        dim = app.config["EMBEDDING_DIM"]
        products = world.pool[:8]
        basis_vecs = []
        for idx, prod in enumerate(products):
            vec = [0.0] * dim
            vec[idx] = 1.0
            basis_vecs.append(vec)
            self._seed_product_vector(fake_mongo, fake_chroma, prod, vec)

        # 模拟顺序折入 0..6 再排空折入 7 后的目标融合向量，绑定到第 9 件商品做首页排名校验
        w = behavior_service.ACTION_WEIGHTS["view"]
        expected = list(basis_vecs[0])
        for idx in range(1, 8):
            blended = [
                basis_vecs[idx][k] * (1.0 - w) + expected[k] * w for k in range(dim)
            ]
            norm = sum(c * c for c in blended) ** 0.5
            expected = [c / norm for c in blended]
        p_target_rank = world.pool[8]
        self._seed_product_vector(fake_mongo, fake_chroma, p_target_rank, expected)

        frozen_ts = datetime(2026, 4, 15, 12, 0, 0, tzinfo=CST)
        monkeypatch.setattr(behavior_service, "now_cst", lambda: frozen_ts)

        # 1) 商品 0 首建画像 (rev:1)
        behavior_service.record_view(world.viewer["id"], products[0])
        profiles = fake_mongo["user_profiles"]
        pending = fake_mongo["profile_pending_updates"]
        assert profiles.find_one({"user_id": world.viewer["id"]})["profile_rev"] == 1

        # 2) 商品 7 发起 6 次条件写，每次均被商品 1..6 的正常浏览抢先推进 rev
        preemptors = list(products[1:7])
        orig_update_one = profiles.update_one
        in_preempt = {"active": False}

        def _six_way_preempt_update_one(filter, update, upsert=False, *args, **kwargs):
            if not in_preempt["active"] and preemptors:
                in_preempt["active"] = True
                try:
                    behavior_service.record_view(world.viewer["id"], preemptors.pop(0))
                finally:
                    in_preempt["active"] = False
            return orig_update_one(filter, update, upsert, *args, **kwargs)

        with monkeypatch.context() as ctx:
            ctx.setattr(profiles, "update_one", _six_way_preempt_update_one)
            behavior_service.record_view(world.viewer["id"], products[7])

        # 8 件商品流水齐全，商品 7 进入 profile_pending_updates 而不丢失
        assert len(fake_mongo["user_behaviors"].docs) == 8
        assert profiles.find_one({"user_id": world.viewer["id"]})["behavior_count"] == 7
        assert profiles.find_one({"user_id": world.viewer["id"]})["profile_rev"] == 7
        assert len(pending.docs) == 1
        assert pending.docs[0]["product_id"] == products[7].id

        # 3) 访问首页推荐（不传 refresh=true）自动排空 pending，画像达到 8/8 并命中融合排名
        headers = make_auth_header(world.viewer["id"])
        cache_key = f"product:home:{world.school_id}:{world.viewer['id']}"
        home_data = client.get(HOME_URL, headers=headers).get_json()["data"]
        assert "degraded" not in home_data
        assert pending.docs == []
        final_profile = profiles.find_one({"user_id": world.viewer["id"]})
        assert final_profile["behavior_count"] == 8
        assert final_profile["profile_rev"] == 8
        assert final_profile["vector"][7] > 0.0
        assert final_profile["vector"] == pytest.approx(expected, rel=1e-6, abs=1e-6)
        assert home_data["items"][0]["id"] == p_target_rank.id
        assert json.loads(fake_redis.store[cache_key])["profile_version"] == "rev:8"

        # 4) 再次重试商品 7 与再次排空均幂等（不双计）
        behavior_service.record_view(world.viewer["id"], products[7])
        assert behavior_service.drain_pending_profile_updates(world.viewer["id"]) == 0
        after_retry = profiles.find_one({"user_id": world.viewer["id"]})
        assert after_retry["behavior_count"] == 8
        assert after_retry["profile_rev"] == 8

    def test_r2_01_retry_same_product_drains_pending_bypassing_behavior_log_dedup(
        self,
        app,
        world,
        fake_mongo,
        fake_chroma,
        fake_embedding,
        monkeypatch,
    ):
        """R2-01 补充：6 次冲突落入 pending 后，直接重试同商品可绕开流水去重并一次折入。"""
        from datetime import datetime

        from src.services import behavior_service
        from src.services.vector_service import CST

        dim = app.config["EMBEDDING_DIM"]
        products = world.pool[:8]
        for idx, prod in enumerate(products):
            vec = [0.0] * dim
            vec[idx] = 1.0
            self._seed_product_vector(fake_mongo, fake_chroma, prod, vec)

        frozen_ts = datetime(2026, 4, 15, 12, 0, 0, tzinfo=CST)
        monkeypatch.setattr(behavior_service, "now_cst", lambda: frozen_ts)

        behavior_service.record_view(world.viewer["id"], products[0])
        profiles = fake_mongo["user_profiles"]
        pending = fake_mongo["profile_pending_updates"]

        preemptors = list(products[1:7])
        orig_update_one = profiles.update_one
        in_preempt = {"active": False}

        def _preempt(filter, update, upsert=False, *args, **kwargs):
            if not in_preempt["active"] and preemptors:
                in_preempt["active"] = True
                try:
                    behavior_service.record_view(world.viewer["id"], preemptors.pop(0))
                finally:
                    in_preempt["active"] = False
            return orig_update_one(filter, update, upsert, *args, **kwargs)

        with monkeypatch.context() as ctx:
            ctx.setattr(profiles, "update_one", _preempt)
            behavior_service.record_view(world.viewer["id"], products[7])

        assert len(pending.docs) == 1
        assert profiles.find_one({"user_id": world.viewer["id"]})["profile_rev"] == 7

        # 不先查首页，直接再次浏览同一商品 products[7] → 自动排空 pending 并精确推至 8/8
        behavior_service.record_view(world.viewer["id"], products[7])
        assert pending.docs == []
        final_profile = profiles.find_one({"user_id": world.viewer["id"]})
        assert final_profile["behavior_count"] == 8
        assert final_profile["profile_rev"] == 8
        assert final_profile["vector"][7] > 0.0
