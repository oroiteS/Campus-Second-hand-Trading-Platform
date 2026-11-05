"""v2.3 订单快照专项（A.3/B）：同版本快照三列 + 封面私有副本 + 失败回滚面。

覆盖：
- 下单成功：orders 快照三列同版本写入（title/condition/amount）、
  order_covers 引用（storage_key 形态/mime/size/sha256）、封面文件实测
  （目录 ``order_cover/YYYY-MM/<随机唯一键>/``、哈希命名、字节与源全等
  ——原始字节含元数据原样保留）；
- 源图缺失/字节篡改（hash 不符）/图集为空 → ``503/9004`` 固定文案且
  零写入（无订单/无流水/商品未 trading/无 order_cover 目录）；
- 锁内变价 → ``409/9003`` 固定变价文案且零写（不创建文件/不发事件）；
- expected_price 保真词法（``1.000``/``1.23e2`` 合法、缺价/类型错 422
  固定文案、语法坏沿 body 错优先）；
- uk 重试清理：首试终建文件确定未被引用 → 清理后重试成功。

真实 MySQL 行锁/并发交错与提交中断注入面移交 int5（SQLite FOR UPDATE
为 no-op；本文件断言语义与文件事实）。
"""

import hashlib
import re
from decimal import Decimal
from pathlib import Path

import pytest
from flask import current_app

from src.model import Order, OrderCover, OrderStatusLog, Product, ProductImage, User, db
from src.services import events, order_service
from tests.test_products import _verified

ORDERS_URL = "/api/orders"


def _user(user_id: int) -> User:
    return db.session.get(User, user_id)


@pytest.fixture()
def order_pair(user_factory, school_fixtures):
    """买家/卖家一对（同校 approved）。"""
    seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
    buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
    return seller, buyer


def _cover_paths() -> list[Path]:
    base = Path(current_app.config["UPLOAD_DIR"]) / "order_cover"
    return sorted(base.rglob("*")) if base.exists() else []


def _cover_files() -> list[Path]:
    return [p for p in _cover_paths() if p.is_file()]


def _first_image_file(product) -> bytes:
    image = product.product_images[0].image
    return (Path(current_app.config["UPLOAD_DIR"]) / image.path).read_bytes()


def _assert_zero_writes(product) -> None:
    db.session.expire_all()
    fresh = db.session.get(Product, product.id)
    assert fresh.status == "on_sale"  # 商品未 trading
    assert db.session.query(Order.id).count() == 0  # 无订单
    assert db.session.query(OrderStatusLog.id).count() == 0  # 无流水
    assert db.session.query(OrderCover.order_id).count() == 0  # 无封面引用
    assert _cover_paths() == []  # 零文件（含临时）


class TestSnapshotWrite:
    def test_create_writes_snapshot_columns_and_cover_reference(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair, fake_redis,
    ):
        app = client.application
        seller, buyer = order_pair
        product = product_factory(
            seller, category_fixtures.items[0].id, price="199.00",
            title="  机械键盘 ", condition="good",
        )
        res = client.post(
            ORDERS_URL,
            headers=make_auth_header(buyer["id"]),
            json={"product_id": product.id, "expected_price": 199.0},
        )
        assert res.status_code == 200

        db.session.expire_all()
        order = db.session.get(Order, db.session.query(Order.id).scalar())
        # ---- 快照三列同版本（商品锁内当前读标题/成色；amount=确认价）----
        assert order.snapshot_state == "available"
        assert order.snapshot_title == "  机械键盘 "  # 原样保存（不 strip）
        assert order.snapshot_condition == "good"
        assert str(order.amount) == "199.00"
        # ---- 封面引用 ----
        cover = db.session.get(OrderCover, order.id)
        assert cover is not None
        assert cover.mime == "image/png"
        assert cover.sha256 == product.product_images[0].image.sha256
        m = re.fullmatch(
            r"order_cover/(\d{4}-\d{2})/([0-9a-f]{16})/([0-9a-f]{64})\.(png|jpg|webp)",
            cover.storage_key,
        )
        assert m, cover.storage_key
        assert m.group(3) == cover.sha256 and m.group(4) == "png"

        # ---- 封面文件实测：目录结构与哈希命名、字节与源全等 ----
        target = Path(app.config["UPLOAD_DIR"]) / cover.storage_key
        assert target.is_file()
        source_bytes = _first_image_file(product)
        assert target.read_bytes() == source_bytes  # 原始字节（含元数据）原样
        assert len(target.read_bytes()) == cover.size_bytes
        assert hashlib.sha256(target.read_bytes()).hexdigest() == cover.sha256
        # 无临时文件残留
        assert not list(target.parent.glob(".tmp-*"))

    def test_create_keeps_source_bytes_identical(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair, fake_redis,
    ):
        """「原始字节原样保留（含 EXIF）」：源字节 → 副本逐字节一致。"""
        app = client.application
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        source = _first_image_file(product)
        res = client.post(
            ORDERS_URL,
            headers=make_auth_header(buyer["id"]),
            json={"product_id": product.id, "expected_price": 100.00},
        )
        assert res.status_code == 200
        db.session.expire_all()
        cover = db.session.get(OrderCover, db.session.query(Order.id).scalar())
        assert (Path(app.config["UPLOAD_DIR"]) / cover.storage_key).read_bytes() == source

    def test_service_direct_decimal_price_lexically_trailing_zeros(
        self, db_create_all, category_fixtures, product_factory, order_pair, fake_redis,
    ):
        """``12.3000`` 词法尾零：Decimal 保真后与锁内价相等 → 合法。"""
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id, price="12.30")
        order = order_service.create(
            _user(buyer["id"]), {"product_id": product.id}, Decimal("12.3000")
        )
        assert str(order.amount) == "12.30"


class TestSnapshotFailures:
    def test_missing_source_rolls_back_503_9004(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair, fake_redis,
    ):
        app = client.application
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        image = product.product_images[0].image
        (Path(app.config["UPLOAD_DIR"]) / image.path).unlink()  # 源图缺失
        res = client.post(
            ORDERS_URL,
            headers=make_auth_header(buyer["id"]),
            json={"product_id": product.id, "expected_price": 100.0},
        )
        body = res.get_json()
        assert (res.status_code, body["code"], body["message"]) == (
            503, 9004, "商品图片暂不可用，请稍后重试",
        )
        assert body["data"] is None
        _assert_zero_writes(product)

    def test_tampered_source_hash_mismatch_rolls_back(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair, fake_redis,
    ):
        app = client.application
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        image = product.product_images[0].image
        (Path(app.config["UPLOAD_DIR"]) / image.path).write_bytes(b"tampered!!")
        res = client.post(
            ORDERS_URL,
            headers=make_auth_header(buyer["id"]),
            json={"product_id": product.id, "expected_price": 100.0},
        )
        assert (res.status_code, res.get_json()["code"]) == (503, 9004)
        _assert_zero_writes(product)

    def test_missing_image_record_rolls_back(
        self, db_create_all, category_fixtures, product_factory, order_pair, fake_redis,
    ):
        """图集为空（防御）→ 同 9004 语义。"""
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        db.session.query(ProductImage).filter(
            ProductImage.product_id == product.id
        ).delete()
        db.session.commit()
        with pytest.raises(order_service.ApiError) as exc_info:
            order_service.create(
                _user(buyer["id"]), {"product_id": product.id}, Decimal("100.00")
            )
        assert (exc_info.value.error.code, exc_info.value.message) == (
            9004, "商品图片暂不可用，请稍后重试",
        )
        _assert_zero_writes(product)


class TestPriceChanged:
    def test_locked_price_compare_rejects_with_zero_writes(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair, fake_redis, monkeypatch,
    ):
        """锁内比价不等 → 仅本创建入口 409/9003 变价文案且零写（零文件零事件）。"""
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id, price="100.00")
        emitted: list[tuple] = []
        monkeypatch.setattr(
            events, "emit", lambda event, *args: emitted.append((event, args))
        )
        res = client.post(
            ORDERS_URL,
            headers=make_auth_header(buyer["id"]),
            json={"product_id": product.id, "expected_price": 99.99},
        )
        body = res.get_json()
        assert (res.status_code, body["code"], body["message"]) == (
            409, 9003, "商品价格已变化，请刷新后重新确认",
        )
        assert body["data"] is None
        assert emitted == []  # 零事件
        _assert_zero_writes(product)  # 零订单/流水/引用/文件 + 商品未 trading


class TestExpectedPriceValidation:
    @staticmethod
    def _post(client, headers, raw: bytes):
        return client.post(
            ORDERS_URL, headers=headers, data=raw, content_type="application/json"
        )

    def test_missing_price_422_fixed_copy(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair,
    ):
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        res = self._post(
            client, make_auth_header(buyer["id"]),
            b'{"product_id": %d}' % product.id,
        )
        body = res.get_json()
        assert (res.status_code, body["code"]) == (422, 9001)
        assert body["data"]["fields"] == {"expected_price": "请提供有效的确认价格"}

    def test_raw_trailing_zeros_accepted(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair,
    ):
        """raw token ``199.000``（词法尾零）：保真 Decimal 后与价相等 → 200。"""
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id, price="199.00")
        res = self._post(
            client, make_auth_header(buyer["id"]),
            b'{"product_id": %d, "expected_price": 199.000}' % product.id,
        )
        assert res.status_code == 200

    def test_raw_exponent_form_accepted(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair,
    ):
        """raw token ``1.23e2``（指数形态）= 123.0 → 与价相等 → 200。"""
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id, price="123.00")
        res = self._post(
            client, make_auth_header(buyer["id"]),
            b'{"product_id": %d, "expected_price": 1.23e2}' % product.id,
        )
        assert res.status_code == 200

    def test_raw_string_and_bool_and_null_rejected(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair,
    ):
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        for raw in (
            b'{"product_id": %d, "expected_price": "100.00"}' % product.id,
            b'{"product_id": %d, "expected_price": true}' % product.id,
            b'{"product_id": %d, "expected_price": null}' % product.id,
            b'{"product_id": %d, "expected_price": NaN}' % product.id,
        ):
            res = self._post(client, make_auth_header(buyer["id"]), raw)
            body = res.get_json()
            assert (res.status_code, body["code"]) == (422, 9001), raw
            assert body["data"]["fields"] == {"expected_price": "请提供有效的确认价格"}
        _assert_zero_writes(product)

    def test_bad_body_takes_precedence(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair,
    ):
        """语法错误/非对象沿原 body 错优先（9001 fields.body）。"""
        seller, buyer = order_pair
        product_factory(seller, category_fixtures.items[0].id)
        res = self._post(client, make_auth_header(buyer["id"]), b"{broken")
        assert res.status_code == 422
        assert res.get_json()["data"]["fields"] == {"body": "请求体必须为 JSON 对象"}
        res = self._post(client, make_auth_header(buyer["id"]), b"[1,2]")
        assert res.get_json()["data"]["fields"] == {"body": "请求体必须为 JSON 对象"}


class TestUkRetryCleanup:
    def test_order_no_conflict_cleans_then_retries(
        self, db_create_all, category_fixtures, product_factory, order_pair,
        fake_redis, app, monkeypatch,
    ):
        """uk 冲突：首试终建文件确定未被引用 → 清理（目录不残留）后重试成功。"""
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        real_generate = order_service._generate_no
        calls = {"n": 0}

        def _conflict_once(prefix: str) -> str:
            calls["n"] += 1
            if calls["n"] == 1:
                return "ORD" + "9" * 20  # 与第二次生成不同即可触发 uk
            return real_generate(prefix)

        monkeypatch.setattr(order_service, "_generate_no", _conflict_once)
        order = order_service.create(
            _user(buyer["id"]), {"product_id": product.id}, Decimal("100.00")
        )
        assert order.id > 0
        db.session.expire_all()
        assert db.session.query(Order.id).count() == 1
        assert db.session.query(OrderCover.order_id).count() == 1
        # 首试目录已清理：order_cover 下仅剩成功那单的文件
        files = _cover_files()
        assert len(files) == 1
        cover = db.session.get(OrderCover, order.id)
        assert str(files[0]) == str(Path(app.config["UPLOAD_DIR"]) / cover.storage_key)
