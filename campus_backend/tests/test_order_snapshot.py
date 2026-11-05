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
import json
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
        # 注意：product_factory 直插 DB 不经 service 校验，本断言仅证
        # 「快照原样映射商品行」，不构成「API→商品→订单快照原文往返」的
        # 证据——service 面原文往返见 TestTitleFidelity（v2.3 A.8）。
        assert order.snapshot_title == "  机械键盘 "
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


class TestTitleFidelity:
    """v2.3 A.8「标题空白与编码」：原文码点长度 + 判空 + 原样保存 + 不可编码防护。

    - 长度按**原文** Unicode 码点数（``len``）1–50；去空白仅用于判空
      （固定空白集合 = ``str.strip()`` 默认集；U+FEFF 不在集合）；
    - 入库/订单快照**存原文**（含前后空格/换行），不将去空白后的值存库
      ——API→商品→订单快照原文往返；
    - 纯空白（含 U+0085/U+001C–001F 规范空白组）→ 422/9001 非空校验失败
      且零写入；
    - 无效/不可编码 Unicode（孤立代理码点）→ 422/9001 字段错误且零写入
      （不得让 MySQL utf8mb4 写入报 500/9005）。
    """

    ORDERS_URL = "/api/orders"

    @staticmethod
    def _post_product(client, headers, category_id, image_ids, title):
        return client.post(
            "/api/products",
            headers=headers,
            json={
                "title": title, "description": "d", "price": 9.9,
                "category_id": category_id, "condition": "good",
                "image_ids": image_ids,
            },
        )

    @staticmethod
    def _post_product_raw(client, headers, category_id, image_ids, title):
        """以 ``\\udXXX`` 转义 ASCII 字节发送（客户端不先行编码失败），
        服务端 json.loads 解出含孤立代理的 str——真实跨端到达路径。"""
        raw = json.dumps(
            {
                "title": title, "description": "d", "price": 9.9,
                "category_id": category_id, "condition": "good",
                "image_ids": image_ids,
            },
            ensure_ascii=True,
        ).encode("ascii")
        return client.post(
            "/api/products", headers=headers, data=raw,
            content_type="application/json",
        )

    def test_roundtrip_50_codepoints_with_whitespace(
        self, client, db_create_all, category_fixtures,
        make_auth_header, order_pair, fake_redis, png_upload,
    ):
        """50 码点含前后空格/换行：成功且商品行/响应/订单快照字节含原文。

        全程真实链路：POST /api/uploads 真实字节图 → POST /api/products
        → GET 详情 → POST /api/orders → GET 订单详情。"""
        seller, buyer = order_pair
        up = client.post(
            "/api/uploads",
            headers=make_auth_header(seller["id"]),
            data={"purpose": "product", **png_upload()},
        )
        assert up.status_code == 200
        image_ids = [up.get_json()["data"]["id"]]
        # 5 前导（\n \t U+3000 空格 U+00A0）+ 40 正文 + 5 尾部（空格 \n \r
        # \x0c 空格）= 恰 50 码点；strip 后仅 40 码点
        title = "\n\t\u3000 \u00a0" + "原" * 40 + " \n\r\x0c "
        assert len(title) == 50
        res = self._post_product(
            client, make_auth_header(seller["id"]),
            category_fixtures.items[0].id, image_ids, title,
        )
        assert res.status_code == 200, res.get_json()
        assert res.get_json()["data"]["title"] == title  # 响应原文
        db.session.expire_all()
        product = db.session.get(Product, res.get_json()["data"]["id"])
        assert product.title == title  # 商品行存原文（非去空白后的值）
        res = client.get(
            f"/api/products/{product.id}", headers=make_auth_header(seller["id"])
        )
        assert res.get_json()["data"]["title"] == title  # 详情原文往返
        # 下单 → 订单快照同版本原样保存
        res = client.post(
            self.ORDERS_URL,
            headers=make_auth_header(buyer["id"]),
            json={"product_id": product.id, "expected_price": 9.9},
        )
        assert res.status_code == 200, res.get_json()
        db.session.expire_all()
        order = db.session.get(Order, db.session.query(Order.id).scalar())
        assert order.snapshot_title == title  # 快照字节含原文（含空白/换行）
        res = client.get(
            f"{self.ORDERS_URL}/{order.id}", headers=make_auth_header(buyer["id"])
        )
        assert res.get_json()["data"]["product"]["title"] == title  # 投影原文

    def test_51_codepoints_with_trailing_space_422_zero_write(
        self, client, db_create_all, category_fixtures, owned_product_images,
        make_auth_header, order_pair,
    ):
        """51 码点含尾部空格（strip 后 50）：按原文码点判长拒绝且零写入。"""
        seller, _ = order_pair
        image_ids = owned_product_images(seller["id"], 1)
        title = "原" * 50 + " "
        assert len(title) == 51 and len(title.strip()) == 50
        res = self._post_product(
            client, make_auth_header(seller["id"]),
            category_fixtures.items[0].id, image_ids, title,
        )
        body = res.get_json()
        assert (res.status_code, body["code"]) == (422, 9001)
        assert "title" in body["data"]["fields"]
        db.session.expire_all()
        assert db.session.query(Product.id).count() == 0  # 零写入

    @pytest.mark.parametrize(
        "title",
        [
            "",
            " ",
            "\t\n\r\x0b\x0c",  # U+0009–000D
            "\x1c\x1d\x1e\x1f",  # U+001C–001F
            "\u0085",  # NEL
            "\u00a0\u1680\u2000\u200a",  # NBSP/OGHAM/EN QUAD–HAIR SPACE
            "\u2028\u2029\u202f\u205f\u3000",  # 行分隔/窄不换行/全角空格
        ],
        ids=[
            "空串", "单个空格", "C0 控制空白", "U+001C-001F 组",
            "U+0085", "U+00A0 组", "U+2028 组",
        ],
    )
    def test_whitespace_only_422_zero_write(
        self, client, db_create_all, category_fixtures, owned_product_images,
        make_auth_header, order_pair, title,
    ):
        """纯规范空白（含 U+0085/U+001C–001F 组合按规范空白集判空）→ 422。"""
        seller, _ = order_pair
        image_ids = owned_product_images(seller["id"], 1)
        res = self._post_product(
            client, make_auth_header(seller["id"]),
            category_fixtures.items[0].id, image_ids, title,
        )
        body = res.get_json()
        assert (res.status_code, body["code"]) == (422, 9001), title
        assert "title" in body["data"]["fields"]
        db.session.expire_all()
        assert db.session.query(Product.id).count() == 0  # 零写入

    def test_non_blank_with_u0085_and_c1_group_accepted_verbatim(
        self, client, db_create_all, category_fixtures, owned_product_images,
        make_auth_header, order_pair,
    ):
        """U+0085/U+001C–001F 仅参与判空：与正文混合非纯空白 → 合法且存原文。"""
        seller, _ = order_pair
        image_ids = owned_product_images(seller["id"], 1)
        title = "a\u0085b\x1cc\x1d"  # 6 码点，strip 后非空
        res = self._post_product(
            client, make_auth_header(seller["id"]),
            category_fixtures.items[0].id, image_ids, title,
        )
        assert res.status_code == 200, res.get_json()
        db.session.expire_all()
        assert db.session.get(Product, res.get_json()["data"]["id"]).title == title
        # U+FEFF 不在规范空白集合：纯 U+FEFF 为合法 1 码点标题
        bom = "\ufeff"
        image_ids = owned_product_images(seller["id"], 1)
        res = self._post_product(
            client, make_auth_header(seller["id"]),
            category_fixtures.items[0].id, image_ids, bom,
        )
        assert res.status_code == 200, res.get_json()
        db.session.expire_all()
        assert db.session.get(Product, res.get_json()["data"]["id"]).title == bom

    @pytest.mark.parametrize(
        "title",
        ["\ud800", "\udcff", "标题\ud800正文"],
        ids=["孤立高代理", "孤立低代理", "正文内嵌孤立代理"],
    )
    def test_unpaired_surrogate_422_zero_write(
        self, client, db_create_all, category_fixtures, owned_product_images,
        make_auth_header, order_pair, title,
    ):
        """孤立代理码点不可编码（MySQL utf8mb4 写入将报错 500）→ 422 零写。"""
        seller, _ = order_pair
        image_ids = owned_product_images(seller["id"], 1)
        res = self._post_product_raw(
            client, make_auth_header(seller["id"]),
            category_fixtures.items[0].id, image_ids, title,
        )
        body = res.get_json()
        assert (res.status_code, body["code"]) == (422, 9001), title
        assert "title" in body["data"]["fields"]
        db.session.expire_all()
        assert db.session.query(Product.id).count() == 0  # 零写入

    def test_valid_surrogate_pair_emoji_accepted_verbatim(
        self, client, db_create_all, category_fixtures, owned_product_images,
        make_auth_header, order_pair,
    ):
        """合法代理对经 JSON 转义组合为单码点 emoji（非 BMP）→ 200 且存原文
        （不可编码防护不得误杀合法非 BMP 字符）。"""
        seller, _ = order_pair
        image_ids = owned_product_images(seller["id"], 1)
        res = self._post_product_raw(
            client, make_auth_header(seller["id"]),
            category_fixtures.items[0].id, image_ids, "\ud83d\ude00",
        )
        assert res.status_code == 200, res.get_json()
        db.session.expire_all()
        product = db.session.get(Product, res.get_json()["data"]["id"])
        assert product.title == "\U0001f600"  # 已组合为单码点（1 码点非 BMP）


class TestUkRetryCleanup:
    def test_order_no_conflict_cleans_then_retries(
        self, db_create_all, category_fixtures, product_factory, order_pair,
        fake_redis, app, monkeypatch,
    ):
        """真实 uk 冲突：预插同 ``order_no`` 行使首试在 helper 内 flush 即撞
        ``uk_order_no``（报告 F3 插桩口径）→ 本次独占终建文件清理后重试成功。

        插桩断言非空转：helper 调用 ≥2、单号生成 ≥2、首试清理恰 1 次、
        重试成功后孤儿文件零残留（order_cover 下仅剩成功单封面）。
        修复前行为：``except IntegrityError`` 分支引用未绑定变量
        ``created_final_abs`` → NameError → 500/9005（red 复现）。
        """
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        conflict_no = "ORD" + "9" * 20
        # 预插同 order_no 行（不经 service）：首试 flush 真实撞 uk
        db.session.add(
            Order(
                order_no=conflict_no,
                product_id=product.id,
                seller_id=product.seller_id,
                buyer_id=buyer["id"],
                school_id=product.school_id,
                amount=Decimal("100.00"),
                status="canceled",  # 预插行不占用商品 trading 态
            )
        )
        db.session.commit()

        real_generate = order_service._generate_no
        no_calls = {"n": 0}

        def _conflict_once(prefix: str) -> str:
            no_calls["n"] += 1
            if no_calls["n"] == 1:
                return conflict_no  # 首试与预插行真撞 uk_order_no
            return real_generate(prefix)

        monkeypatch.setattr(order_service, "_generate_no", _conflict_once)

        real_helper = order_service._copy_cover_and_write_order
        helper_calls = {"n": 0}

        def _counting_helper(*args, **kwargs):
            helper_calls["n"] += 1
            return real_helper(*args, **kwargs)

        monkeypatch.setattr(
            order_service, "_copy_cover_and_write_order", _counting_helper
        )

        real_cleanup = order_service._cleanup_unreferenced_cover
        cleanup_calls: list[Path] = []

        def _counting_cleanup(target_abs: Path) -> None:
            cleanup_calls.append(target_abs)
            real_cleanup(target_abs)

        monkeypatch.setattr(
            order_service, "_cleanup_unreferenced_cover", _counting_cleanup
        )

        order = order_service.create(
            _user(buyer["id"]), {"product_id": product.id}, Decimal("100.00")
        )
        assert order.id > 0
        # ---- 插桩非空转断言（报告 F3 口径）----
        assert helper_calls["n"] >= 2  # 首试 + 重试
        assert no_calls["n"] >= 2  # 重试重新生成新目录键下的单号
        assert len(cleanup_calls) == 1  # 首试本次独占终建文件被清理恰一次
        db.session.expire_all()
        assert db.session.query(Order.id).count() == 2  # 预插行 + 重试成功单
        assert db.session.query(OrderCover.order_id).count() == 1  # 仅成功单有封面
        # 孤儿文件零残留：order_cover 下仅剩成功单封面（首试终建已清理）
        files = _cover_files()
        assert len(files) == 1
        cover = db.session.get(OrderCover, order.id)
        assert str(files[0]) == str(Path(app.config["UPLOAD_DIR"]) / cover.storage_key)
