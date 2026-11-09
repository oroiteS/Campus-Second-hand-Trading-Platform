"""管理商品处置测试：全校列表、takedown 三 action、restore 活跃单分叉、
dismiss 误报放行、删除校验链、卖家删除活跃单校验、敏感词挂钩与变异。"""

from decimal import Decimal

import pytest

from src.common.auth import scoped_key
from src.common.errors import ApiError
from src.model import Order, Product, User, db
from src.services import product_service


@pytest.fixture()
def admin(db_create_all, user_factory):
    return user_factory(role="admin")


class AdminStub:
    def __init__(self, user_id: int) -> None:
        self.id = user_id


@pytest.fixture()
def seller(db_create_all, user_factory, school_fixtures):
    return user_factory(
        school_id=school_fixtures.multi.id,
        campus_id=school_fixtures.east.id,
        auth_status="approved",
    )


@pytest.fixture()
def seeded_order(db_create_all):
    """活跃订单造数（product 上 pending_payment/paid 单，跨校校验不拦）。"""

    def _make(product: Product, buyer: dict, school_id: int, status="pending_payment",
             order_no=None):
        order = Order(
            order_no=order_no or f"AO{product.id}{status[:4].upper()}",
            product_id=product.id,
            seller_id=product.seller_id,
            buyer_id=buyer["id"],
            school_id=school_id,
            amount=Decimal("10.00"),
            status=status,
        )
        db.session.add(order)
        db.session.commit()
        return order

    return _make


class TestAdminListProducts:
    def test_excludes_deleted_and_filters(
        self, admin, seller, category_fixtures, product_factory, school_fixtures
    ):
        p1 = product_factory(seller, category_fixtures.items[0].id)
        p2 = product_factory(
            seller, category_fixtures.items[0].id, status="off_sale", forced_off=True
        )
        sold = product_factory(seller, category_fixtures.items[0].id, status="sold")
        gone = product_factory(seller, category_fixtures.items[0].id)
        gone.status = "deleted"
        db.session.commit()
        result = product_service.admin_list_products(None, None, None, None, 1, 20)
        ids = {item["id"] for item in result["items"]}
        assert ids == {p1.id, p2.id, sold.id}  # 默认排除 deleted
        # 传 deleted 过滤值按契约拒绝（不新增该值）
        with pytest.raises(ApiError) as exc:
            product_service.admin_list_products(None, "deleted", None, None, 1, 20)
        assert exc.value.error.code == 9001
        result = product_service.admin_list_products(None, "off_sale", None, None, 1, 20)
        assert [item["id"] for item in result["items"]] == [p2.id]
        result = product_service.admin_list_products(
            school_fixtures.single.id, None, None, None, 1, 20
        )
        assert result["items"] == []  # 他校过滤

    def test_item_shape_contract_with_active_order_count(
        self, admin, seller, user_factory, category_fixtures, product_factory,
        school_fixtures, seeded_order,
    ):
        buyer = user_factory(school_id=school_fixtures.multi.id, auth_status="approved")
        product = product_factory(seller, category_fixtures.items[0].id)
        seeded_order(product, buyer, school_fixtures.multi.id)
        result = product_service.admin_list_products(None, None, None, None, 1, 20)
        item = result["items"][0]
        assert set(item) == {
            "id", "title", "price", "condition", "status", "moderation_status",
            "forced_off", "active_order_count", "school", "seller", "cover_image",
            "favorite_count", "created_at",
        }
        assert item["active_order_count"] == 1
        assert "email" not in item["seller"]

    def test_moderation_and_keyword_filters(
        self, admin, seller, category_fixtures, product_factory
    ):
        hit = product_factory(
            seller, category_fixtures.items[0].id, title="待复核键盘"
        )
        hit.moderation_status = "pending_review"
        product_factory(seller, category_fixtures.items[0].id, title="正常鼠标")
        db.session.commit()
        result = product_service.admin_list_products(
            None, None, "pending_review", None, 1, 20
        )
        assert [item["id"] for item in result["items"]] == [hit.id]
        result = product_service.admin_list_products(
            None, None, None, "键盘", 1, 20
        )
        assert [item["id"] for item in result["items"]] == [hit.id]
        # 字面通配符不误匹配
        result = product_service.admin_list_products(None, None, None, "键盘%", 1, 20)
        assert result["items"] == []


class TestTakedownChains:
    def test_payload_validation(self, admin, seller, category_fixtures, product_factory):
        product = product_factory(seller, category_fixtures.items[0].id)
        with pytest.raises(ApiError) as exc:
            product_service.admin_takedown(
                AdminStub(admin["id"]), product.id, {"action": "nope"}
            )
        assert exc.value.error.code == 9001
        with pytest.raises(ApiError) as exc:
            product_service.admin_takedown(
                AdminStub(admin["id"]), product.id, {"action": "force_off"}
            )
        assert (exc.value.error.code, exc.value.data) == (
            9001, {"fields": {"reason": "请填写原因（1–200 字符）"}},
        )

    def test_missing_or_deleted_404(self, admin, seller, category_fixtures, product_factory):
        gone = product_factory(seller, category_fixtures.items[0].id)
        gone.status = "deleted"
        db.session.commit()
        with pytest.raises(ApiError) as exc:
            product_service.admin_takedown(
                AdminStub(admin["id"]), 999999, {"action": "dismiss"}
            )
        assert exc.value.error.code == 9002
        with pytest.raises(ApiError) as exc:
            product_service.admin_takedown(
                AdminStub(admin["id"]), gone.id, {"action": "dismiss"}
            )
        assert exc.value.error.code == 9002

    def test_force_off_on_sale_sets_off_sale_and_log(
        self, admin, seller, category_fixtures, product_factory
    ):
        product = product_factory(seller, category_fixtures.items[0].id)
        result = product_service.admin_takedown(
            AdminStub(admin["id"]),
            product.id,
            {"action": "force_off", "reason": "违规商品"},
        )
        row = db.session.get(Product, product.id)
        assert row.status == "off_sale"
        assert row.forced_off is True
        assert result["status"] == "off_sale"
        from src.model import AdminLog

        log = db.session.query(AdminLog).one()
        assert (log.action, log.reason, log.operator_id) == (
            "force_off", "违规商品", admin["id"],
        )

    def test_force_off_trading_allowed_and_pending_review_to_handled(
        self, admin, seller, category_fixtures, product_factory
    ):
        product = product_factory(seller, category_fixtures.items[0].id, status="trading")
        product.moderation_status = "pending_review"
        db.session.commit()
        product_service.admin_takedown(
            AdminStub(admin["id"]), product.id, {"action": "force_off", "reason": "x"}
        )
        row = db.session.get(Product, product.id)
        assert (row.status, row.forced_off, row.moderation_status) == (
            "off_sale", True, "handled",
        )

    def test_force_off_status_domain_9003(self, admin, seller, category_fixtures, product_factory):
        for status in ("sold", "off_sale"):
            product = product_factory(
                seller, category_fixtures.items[0].id, status=status
            )
            with pytest.raises(ApiError) as exc:
                product_service.admin_takedown(
                    AdminStub(admin["id"]), product.id,
                    {"action": "force_off", "reason": "x"},
                )
            assert exc.value.error.code == 9003
            db.session.delete(product)
            db.session.commit()

    def test_restore_requires_off_sale_with_forced_off(
        self, admin, seller, category_fixtures, product_factory
    ):
        plain = product_factory(seller, category_fixtures.items[0].id, status="off_sale")
        with pytest.raises(ApiError) as exc:  # 卖家主动下架不归管理员恢复
            product_service.admin_takedown(
                AdminStub(admin["id"]), plain.id, {"action": "restore"}
            )
        assert exc.value.error.code == 9003
        on_sale = product_factory(seller, category_fixtures.items[0].id)
        with pytest.raises(ApiError) as exc:
            product_service.admin_takedown(
                AdminStub(admin["id"]), on_sale.id, {"action": "restore"}
            )
        assert exc.value.error.code == 9003

    def test_restore_branches(
        self, admin, seller, category_fixtures, product_factory,
        school_fixtures, user_factory, seeded_order,
    ):
        buyer = user_factory(school_id=school_fixtures.multi.id, auth_status="approved")
        # 分叉 1：有活跃单 → trading
        with_order = product_factory(seller, category_fixtures.items[0].id, status="trading")
        seeded_order(with_order, buyer, school_fixtures.multi.id)
        product_service.admin_takedown(
            AdminStub(admin["id"]), with_order.id, {"action": "force_off", "reason": "x"}
        )
        result = product_service.admin_takedown(
            AdminStub(admin["id"]), with_order.id, {"action": "restore"}
        )
        assert result["status"] == "trading"  # 活跃单分叉
        assert result["moderation_status"] == "normal"
        assert db.session.get(Product, with_order.id).forced_off is False

        # 分叉 2：无活跃单且卖家 approved 同商品校 → on_sale
        plain = product_factory(seller, category_fixtures.items[0].id)
        product_service.admin_takedown(
            AdminStub(admin["id"]), plain.id, {"action": "force_off", "reason": "x"}
        )
        result = product_service.admin_takedown(
            AdminStub(admin["id"]), plain.id, {"action": "restore"}
        )
        assert result["status"] == "on_sale"

        # 分叉 3：卖家未认证 → 保持 off_sale（不代为上架）
        seller2 = user_factory(school_id=school_fixtures.multi.id, auth_status="approved")
        p2 = product_factory(seller2, category_fixtures.items[0].id)
        product_service.admin_takedown(
            AdminStub(admin["id"]), p2.id, {"action": "force_off", "reason": "x"}
        )
        with app_context_user_unverified(seller2["id"]):
            result = product_service.admin_takedown(
                AdminStub(admin["id"]), p2.id, {"action": "restore"}
            )
        assert result["status"] == "off_sale"  # 保持下架
        assert result["forced_off"] is False  # forced_off 已清除

        # 分叉 4：卖家异校（商品挂原校）→ 保持 off_sale
        seller3 = user_factory(school_id=school_fixtures.single.id, auth_status="approved")
        p3 = product_factory(
            seller3, category_fixtures.items[0].id,
            school_id=school_fixtures.multi.id,  # 商品属 multi 校
            campus_id=None,
        )
        product_service.admin_takedown(
            AdminStub(admin["id"]), p3.id, {"action": "force_off", "reason": "x"}
        )
        result = product_service.admin_takedown(
            AdminStub(admin["id"]), p3.id, {"action": "restore"}
        )
        assert result["status"] == "off_sale"

    def test_dismiss_only_resets_moderation(
        self, admin, seller, category_fixtures, product_factory
    ):
        product = product_factory(seller, category_fixtures.items[0].id)
        product.moderation_status = "pending_review"
        db.session.commit()
        result = product_service.admin_takedown(
            AdminStub(admin["id"]), product.id, {"action": "dismiss"}
        )
        row = db.session.get(Product, product.id)
        assert (row.status, row.forced_off, row.moderation_status) == (
            "on_sale", False, "normal",
        )
        assert result["moderation_status"] == "normal"
        # 非 pending_review dismiss → 9003
        with pytest.raises(ApiError) as exc:
            product_service.admin_takedown(
                AdminStub(admin["id"]), product.id, {"action": "dismiss"}
            )
        assert exc.value.error.code == 9003


def app_context_user_unverified(user_id: int):
    """把卖家置为未认证（撤证联动造场；用完恢复由用例自身生命周期兜底）。"""
    from contextlib import contextmanager

    @contextmanager
    def _ctx():
        row = db.session.get(User, user_id)
        row.auth_status = "unverified"
        db.session.commit()
        yield
        row.auth_status = "approved"
        db.session.commit()

    return _ctx()


class TestAdminDelete:
    def test_reason_required_9001(self, admin, seller, category_fixtures, product_factory):
        product = product_factory(seller, category_fixtures.items[0].id)
        with pytest.raises(ApiError) as exc:
            product_service.admin_delete(AdminStub(admin["id"]), product.id, {})
        assert (exc.value.error.code, exc.value.data) == (
            9001, {"fields": {"reason": "请填写原因（1–200 字符）"}},
        )

    def test_sold_and_deleted_404_9003(self, admin, seller, category_fixtures, product_factory):
        sold = product_factory(seller, category_fixtures.items[0].id, status="sold")
        with pytest.raises(ApiError) as exc:
            product_service.admin_delete(
                AdminStub(admin["id"]), sold.id, {"reason": "x"}
            )
        assert exc.value.error.code == 9003
        gone = product_factory(seller, category_fixtures.items[0].id)
        gone.status = "deleted"
        db.session.commit()
        with pytest.raises(ApiError) as exc:
            product_service.admin_delete(
                AdminStub(admin["id"]), gone.id, {"reason": "x"}
            )
        assert exc.value.error.code == 9002

    def test_active_order_blocks_delete_even_off_sale(
        self, admin, seller, user_factory, category_fixtures, product_factory,
        school_fixtures, seeded_order,
    ):
        buyer = user_factory(school_id=school_fixtures.multi.id, auth_status="approved")
        product = product_factory(seller, category_fixtures.items[0].id)
        seeded_order(product, buyer, school_fixtures.multi.id)
        product.status = "off_sale"  # off_sale 态同样禁删（判据是活跃单）
        db.session.commit()
        with pytest.raises(ApiError) as exc:
            product_service.admin_delete(
                AdminStub(admin["id"]), product.id, {"reason": "x"}
            )
        assert (exc.value.error.code, exc.value.message) == (
            9003, "商品存在进行中订单，暂不可删除",
        )

    def test_soft_delete_with_reason_and_log(
        self, admin, seller, category_fixtures, product_factory
    ):
        product = product_factory(seller, category_fixtures.items[0].id)
        result = product_service.admin_delete(
            AdminStub(admin["id"]), product.id, {"reason": "违规商品"}
        )
        assert result == {"id": product.id, "deleted": True}
        row = db.session.get(Product, product.id)
        assert row.status == "deleted"
        from src.model import AdminLog

        log = db.session.query(AdminLog).one()
        assert (log.action, log.reason) == ("delete_product", "违规商品")


class TestSellerDeleteActiveOrder:
    def test_seller_delete_blocked_by_active_order(
        self, seller, user_factory, category_fixtures, product_factory,
        school_fixtures, seeded_order,
    ):
        buyer = user_factory(school_id=school_fixtures.multi.id, auth_status="approved")
        for status in ("on_sale", "off_sale"):
            product = product_factory(seller, category_fixtures.items[0].id, status=status)
            seeded_order(product, buyer, school_fixtures.multi.id)
            with pytest.raises(ApiError) as exc:
                product_service.delete(
                    db.session.get(User, seller["id"]), product.id
                )
            assert (exc.value.error.code, exc.value.message) == (
                9003, "商品存在进行中订单，暂不可删除",
            )
            assert db.session.get(Product, product.id).status == status  # 零写入

    def test_seller_delete_without_order_still_works(
        self, seller, category_fixtures, product_factory
    ):
        product = product_factory(seller, category_fixtures.items[0].id)
        product_service.delete(db.session.get(User, seller["id"]), product.id)
        assert db.session.get(Product, product.id).status == "deleted"

    def test_seller_delete_lock_order_seller_then_product_then_orders(
        self, seller, category_fixtures, product_factory, monkeypatch
    ):
        """§链.9/R5/B3 锁序断言：卖家行 → 商品行 → 活跃订单当前读。

        SQLite 下 FOR UPDATE 编译为 no-op，按语句对象的锁定标记与实体
        断言三条 SELECT FOR UPDATE 的**获取顺序**（真实 MySQL 全序互斥
        交错归 int5，与实现注释声明一致）。
        """
        from sqlalchemy.orm import Session

        seq: list[str] = []
        real_execute = Session.execute

        def _spy(session, statement, *args, **kwargs):
            if getattr(statement, "_for_update_arg", None) is not None:
                entity = statement.column_descriptions[0]["entity"]
                if entity is not None:
                    seq.append(entity.__name__)
            return real_execute(session, statement, *args, **kwargs)

        monkeypatch.setattr(Session, "execute", _spy)
        product = product_factory(seller, category_fixtures.items[0].id)
        product_service.delete(db.session.get(User, seller["id"]), product.id)
        assert seq == ["User", "Product", "Order"]

    def test_moderated_product_seller_delete_then_restore_is_explicit_404(
        self, admin, seller, category_fixtures, product_factory
    ):
        """与 restore 并发残余窗口的桩级用例（报告 P1 影响面）。

        处置中（off_sale + forced_off，无活跃单）商品被卖家删除 →
        restore 对 deleted 商品锁后复核明确 404/9002、零写入、无复活
        （不出现 deleted 被覆盖回 on_sale 的第三态）。对称的 restore-先
        分支（恢复成功 → 卖家随后删除，合法时序）同断言。SQLite 桩锁
        no-op，两个方向即全序串行化下仅有的两种确定结果；真实 MySQL
        交错归 int5。
        """
        # delete-先侧：处置中商品被卖家删除 → restore 明确 404
        product = product_factory(seller, category_fixtures.items[0].id)
        product_service.admin_takedown(
            AdminStub(admin["id"]), product.id, {"action": "force_off", "reason": "x"}
        )
        product_service.delete(db.session.get(User, seller["id"]), product.id)
        assert db.session.get(Product, product.id).status == "deleted"
        with pytest.raises(ApiError) as exc:
            product_service.admin_takedown(
                AdminStub(admin["id"]), product.id, {"action": "restore"}
            )
        assert exc.value.error.code == 9002
        row = db.session.get(Product, product.id)
        assert (row.status, row.forced_off) == ("deleted", True)  # 零写入无复活

        # restore-先侧：处置中商品恢复（approved 同校 → on_sale）→ 卖家删除
        p2 = product_factory(seller, category_fixtures.items[0].id)
        product_service.admin_takedown(
            AdminStub(admin["id"]), p2.id, {"action": "force_off", "reason": "x"}
        )
        product_service.admin_takedown(
            AdminStub(admin["id"]), p2.id, {"action": "restore"}
        )
        assert db.session.get(Product, p2.id).status == "on_sale"
        product_service.delete(db.session.get(User, seller["id"]), p2.id)
        assert db.session.get(Product, p2.id).status == "deleted"


class TestSensitiveHook:
    """敏感词挂钩（发布/编辑命中 → pending_review 照常上架；变异测试）。"""

    def _publish_payload(self, seller, owned_product_images, category_fixtures, **over):
        payload = {
            "title": over.pop("title", "出一台九成新键盘"),
            "description": over.pop("description", "自用一年，无拆修"),
            "price": "66.00",
            "category_id": category_fixtures.items[0].id,
            "condition": "excellent",
            "image_ids": owned_product_images(seller["id"], 1),
        }
        payload.update(over)
        return payload

    def _publish(self, seller, owned_product_images, category_fixtures, **over) -> Product:
        user = db.session.get(User, seller["id"])
        payload = self._publish_payload(
            seller, owned_product_images, category_fixtures, **over
        )
        return product_service.create(user, payload)

    def test_hit_marks_pending_review_and_lists_normally(
        self, seller, owned_product_images, category_fixtures
    ):
        product = self._publish(
            seller, owned_product_images, category_fixtures,
            description="便宜出，加微信详聊",
        )
        assert product.moderation_status == "pending_review"  # 命中即标记
        assert product.status == "on_sale"  # 照常上架（不拦截发布）

    def test_miss_keeps_normal(self, seller, owned_product_images, category_fixtures):
        product = self._publish(seller, owned_product_images, category_fixtures)
        assert product.moderation_status == "normal"

    def test_edit_rematches(self, seller, owned_product_images, category_fixtures):
        user = db.session.get(User, seller["id"])
        product = self._publish(seller, owned_product_images, category_fixtures)
        assert product.moderation_status == "normal"
        payload = self._publish_payload(
            seller, owned_product_images, category_fixtures,
            description="加微信自提",  # 编辑后命中
        )
        updated = product_service.update(user, product.id, payload)
        assert updated.moderation_status == "pending_review"

    def test_mutation_add_word_turns_red_then_remove_turns_green(
        self, seller, owned_product_images, category_fixtures, monkeypatch
    ):
        """变异测试：词表增删 → 用例恰红恰绿（以 moderation 判据双向实证）。"""
        from src.common import sensitive_words

        # 基线：词表无「试试看」→ normal
        base = self._publish(
            seller, owned_product_images, category_fixtures,
            description="全新未拆封试试看",
        )
        assert base.moderation_status == "normal"
        # 变异一：词表增词 → 恰红（命中标记）
        monkeypatch.setattr(
            sensitive_words, "WORDS", sensitive_words.WORDS + ("试试看",)
        )
        hit = self._publish(
            seller, owned_product_images, category_fixtures,
            description="全新未拆封试试看",
        )
        assert hit.moderation_status == "pending_review"
        # 变异二：词表删词 → 恰绿（原本命中的「加微信」不再命中）
        monkeypatch.setattr(
            sensitive_words, "WORDS",
            tuple(w for w in sensitive_words.WORDS if w != "加微信"),
        )
        green = self._publish(
            seller, owned_product_images, category_fixtures,
            description="便宜出，加微信详聊",
        )
        assert green.moderation_status == "normal"

    def test_miss_path_zero_diff_from_baseline(
        self, seller, owned_product_images, category_fixtures, app
    ):
        """未命中路径与基线零 diff：事件序列、缓存键、向量元数据键一致。"""
        from src.services import events

        user = db.session.get(User, seller["id"])
        product = self._publish(seller, owned_product_images, category_fixtures)
        body = product_service.detail_payload(product, user)
        # moderation 不进向量 metadata（词表命中与否不影响 vector 链路入参键）
        from src.services import vector_service

        metadata_keys = set(vector_service._product_metadata(product))
        assert "moderation_status" not in metadata_keys
        # detail 缓存键只含 school/product 段（缓存键零变化）
        assert product_service._detail_cache_key(product) == (
            scoped_key("product:detail", product.school_id, product.id)
        )
        # 正常路径事件签名不变（PUBLISHED 仍按 (product) 触发）
        seen: list[int] = []

        def _record(*args):  # 总线契约：handler 只收载荷（不含事件名）
            seen.append(len(args))

        events.subscribe(events.PRODUCT_PUBLISHED, _record)
        try:
            self._publish(seller, owned_product_images, category_fixtures)
            assert seen == [1]  # PUBLISHED 仍按 (product) 单参签名触发
        finally:
            events._HANDLERS[events.PRODUCT_PUBLISHED].remove(_record)
        assert body["status"] == "on_sale"  # C 端投影无 moderation 面（零 diff）

    def test_hit_words_list_not_exposed(
        self, seller, owned_product_images, category_fixtures
    ):
        """命中词列表不进响应（避免向发布者泄露词库）；用户原文原样保留。

        description 是发布者自己的文本（原样保存口径）；「不进响应」约束
        的是**命中的词库条目清单**——响应不得出现 hits/matched 之类字段。
        """
        user = db.session.get(User, seller["id"])
        product = self._publish(
            seller, owned_product_images, category_fixtures,
            description="加微信详聊",
        )
        detail = product_service.detail_payload(product, user)
        assert detail["description"] == "加微信详聊"  # 原文保留
        assert not any(
            key in detail for key in ("hits", "matched_words", "sensitive_words")
        )
        assert product.moderation_status == "pending_review"


@pytest.mark.parametrize("current_status", ["on_sale", "sold", "deleted", "off_sale"])
def test_r7_takedown_consumes_fresh_locked_identity(
    app, monkeypatch, tmp_path, fake_redis, current_status,
):
    """两连接真实SQL新值覆盖ORM旧对象；SQLite不证明FOR UPDATE排他性。

    A保留trading identity，B独立提交新态；A普通ORM读取仍旧，但标量SQL
    已读到新值。随后必须由生产锁读刷新，既检查状态域也检查事件old_status。
    """
    from types import SimpleNamespace

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from src.model import AdminLog
    from src.services import admin_log_service, events
    from tests.test_order_service import TestPayStatusInterleavedAdvance

    engine = create_engine(f"sqlite:///{tmp_path / 'r7-fresh.sqlite3'}")
    db.metadata.create_all(engine)
    session_a = sessionmaker(bind=engine)()
    session_b = sessionmaker(bind=engine)()
    observed = []
    real_emit = events.emit

    def emit(name, *args):
        if name == events.PRODUCT_STATUS_CHANGED:
            observed.append((args[1], args[0].status))
        real_emit(name, *args)

    try:
        with app.app_context():
            oid, buyer_id = TestPayStatusInterleavedAdvance._seed_pending_order(session_a)
            old = session_a.get(Order, oid).product
            pid = old.id
            assert old.status == "trading"
            current = session_b.get(Product, pid)
            current.status = current_status
            session_b.commit()
            assert session_a.get(Product, pid) is old
            assert old.status == "trading"
            assert session_a.execute(
                db.select(Product.status).where(Product.id == pid)
            ).scalar_one() == current_status  # DB返回新值，而identity map仍旧
            assert old.status == "trading"
            isolated_db = SimpleNamespace(session=session_a, select=db.select)
            monkeypatch.setattr(product_service, "db", isolated_db)
            monkeypatch.setattr(admin_log_service, "db", isolated_db)
            monkeypatch.setattr(events, "emit", emit)
            if current_status == "on_sale":
                result = product_service.admin_takedown(
                    AdminStub(buyer_id), pid, {"action": "force_off", "reason": "R7"},
                )
                assert result["status"] == "off_sale"
                assert observed == [("on_sale", "off_sale")]
                assert session_a.query(AdminLog).count() == 1
            else:
                with pytest.raises(ApiError) as exc:
                    product_service.admin_takedown(
                        AdminStub(buyer_id), pid, {"action": "force_off", "reason": "R7"},
                    )
                assert exc.value.error.code == (9002 if current_status == "deleted" else 9003)
                assert old.status == current_status  # 不是仅断言populate_existing参数
                session_a.rollback()
                assert session_a.query(AdminLog).count() == 0
                assert observed == []
                session_b.expire_all()
                assert session_b.get(Product, pid).status == current_status
    finally:
        session_a.close()
        session_b.close()
        engine.dispose()
