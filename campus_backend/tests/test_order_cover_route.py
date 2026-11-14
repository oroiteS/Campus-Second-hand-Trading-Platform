"""v2.3 A.4：订单私有封面 GET/HEAD 路由专项（授权矩阵/头语义/完整性）。

覆盖（契约 getOrderCover + 设计 §6 可执行候选顺序）：
- Bearer 优先、无头才 Cookie；**有无效 Authorization 头不回退 Cookie**；
- 本人 student（管理员 404/9002）→ 本人 approved（403/1004）→ 订单成员
  （缺单/非成员统一 404/9002「资源不存在」data=null）→ 文件存在完整性；
- HEAD 同状态同头无体；Range 鉴权后忽略返回完整 200 不 206；条件头忽略
  无 ETag/Last-Modified/304；
- 成功/错误一律 ``private, no-store`` + ``nosniff``；
- 已提交后文件缺失/哈希不符 → 404/9002（快照保持，不用当前图补造）；
- 路径别名（storage_key 含 ``..``）防御面 404 不 500。

真实多设备/浏览器 Cookie 场景与 CORS 实测移交 int5（本文件为 test_client
语义面）。
"""

import pytest

from src.model import Order, OrderCover, User, db
from tests.test_order_projection import ORDERS_URL  # noqa: F401
from tests.test_products import _verified

COVER_URL = "/api/images/order-covers/{}"


@pytest.fixture()
def cover_context(client, db_create_all, category_fixtures, product_factory,
                  make_auth_header, user_factory, school_fixtures, fake_redis):
    """完整下单产出封面：返回 (order_id, 卖家, 买家, 买家headers, 原字节)。"""
    seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
    buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
    product = product_factory(seller, category_fixtures.items[0].id, price="80.00")
    res = client.post(
        ORDERS_URL,
        headers=make_auth_header(buyer["id"]),
        json={"product_id": product.id, "expected_price": 80.0},
    )
    assert res.status_code == 200
    order_id = res.get_json()["data"]["id"]
    cover = db.session.get(OrderCover, order_id)
    from pathlib import Path

    source = (Path(client.application.config["UPLOAD_DIR"]) / cover.storage_key).read_bytes()
    return {
        "order_id": order_id,
        "seller": seller,
        "buyer": buyer,
        "buyer_headers": make_auth_header(buyer["id"]),
        "seller_headers": make_auth_header(seller["id"]),
        "source": source,
        "mime": cover.mime,
    }


class TestCoverAuthorizationMatrix:
    def test_member_buyer_bearer_gets_bytes(
        self, client, cover_context,
    ):
        ctx = cover_context
        res = client.get(COVER_URL.format(ctx["order_id"]), headers=ctx["buyer_headers"])
        assert res.status_code == 200
        assert res.data == ctx["source"]  # 原始字节原样输出
        assert res.content_type == ctx["mime"]
        assert res.headers["Cache-Control"] == "private, no-store"
        assert res.headers["X-Content-Type-Options"] == "nosniff"

    def test_member_seller_via_cookie_channel(self, client, cover_context):
        """无 Authorization 头回退 img_token Cookie（登录时下发）。"""
        ctx = cover_context
        # 直接以 Cookie 通道（test_client set_cookie 模拟 <img> 同源请求）
        from types import SimpleNamespace

        from src.common.auth import IMG_COOKIE
        from src.common.security import issue_token

        with client.application.app_context():
            token, _ = issue_token(SimpleNamespace(id=ctx["seller"]["id"], token_version=0))
        client.set_cookie(IMG_COOKIE, token, domain="localhost")
        res = client.get(COVER_URL.format(ctx["order_id"]))
        assert res.status_code == 200
        assert res.data == ctx["source"]
        assert res.headers["Cache-Control"] == "private, no-store"

    def test_invalid_authorization_does_not_fall_back_to_cookie(
        self, client, cover_context,
    ):
        """有 Authorization 头（无效）不回退 Cookie → 401。"""
        ctx = cover_context
        from types import SimpleNamespace

        from src.common.auth import IMG_COOKIE
        from src.common.security import issue_token

        with client.application.app_context():
            token, _ = issue_token(SimpleNamespace(id=ctx["buyer"]["id"], token_version=0))
        client.set_cookie(IMG_COOKIE, token, domain="localhost")
        res = client.get(
            COVER_URL.format(ctx["order_id"]),
            headers={"Authorization": "Bearer not-a-token"},
        )
        assert (res.status_code, res.get_json()["code"]) == (401, 1001)
        assert res.headers["Cache-Control"] == "private, no-store"

    def test_anonymous_401(self, client, cover_context):
        res = client.get(COVER_URL.format(cover_context["order_id"]))
        assert (res.status_code, res.get_json()["code"]) == (401, 1001)
        assert res.headers["Cache-Control"] == "private, no-store"

    def test_non_member_and_missing_order_unified_404(
        self, client, cover_context, make_auth_header, user_factory, school_fixtures,
    ):
        ctx = cover_context
        third = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        res = client.get(
            COVER_URL.format(ctx["order_id"]), headers=make_auth_header(third["id"])
        )
        assert (res.status_code, res.get_json()["code"], res.get_json()["message"]) == (
            404, 9002, "资源不存在",
        )
        assert res.get_json()["data"] is None
        res = client.get(COVER_URL.format(424242), headers=ctx["buyer_headers"])
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)

    def test_admin_404_not_403(self, client, cover_context, make_auth_header,
                              user_factory, school_fixtures):
        admin = _verified(
            user_factory, school_fixtures.multi, school_fixtures.east,
            role="admin", username="coveradmin",
        )
        res = client.get(
            COVER_URL.format(cover_context["order_id"]),
            headers=make_auth_header(admin["id"]),
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)

    def test_unverified_member_403_1004(self, client, cover_context):
        """订单成员但本人未认证 → 403/1004（封面不绕过本人准入）。"""
        ctx = cover_context
        buyer_row = db.session.get(User, ctx["buyer"]["id"])
        buyer_row.auth_status = "unverified"
        db.session.commit()
        res = client.get(COVER_URL.format(ctx["order_id"]), headers=ctx["buyer_headers"])
        assert (res.status_code, res.get_json()["code"]) == (403, 1004)

    def test_banned_member_403_2006(self, client, cover_context):
        """成员被封禁（tv 匹配时汇合点 status 先判）→ 403/2006。"""
        ctx = cover_context
        buyer_row = db.session.get(User, ctx["buyer"]["id"])
        buyer_row.status = "banned"
        db.session.commit()
        res = client.get(COVER_URL.format(ctx["order_id"]), headers=ctx["buyer_headers"])
        assert (res.status_code, res.get_json()["code"]) == (403, 2006)

    def test_legacy_order_without_cover_reference_404(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair_factory,
    ):
        """旧单（升级前存量，无 OrderCover 引用）→ 404/9002 不回填现图。"""
        seller, buyer = order_pair_factory
        product = product_factory(seller, category_fixtures.items[0].id)
        order = Order(
            order_no="ORDLEGACYCOVER0000001",
            product_id=product.id,
            seller_id=seller["id"],
            buyer_id=buyer["id"],
            school_id=product.school_id,
            amount=product.price,
            status="completed",
            snapshot_state="unavailable",
        )
        db.session.add(order)
        db.session.commit()
        res = client.get(COVER_URL.format(order.id), headers=make_auth_header(buyer["id"]))
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)


@pytest.fixture()
def order_pair_factory(user_factory, school_fixtures):
    seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
    buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
    return seller, buyer


class TestCoverFileIntegrity:
    def test_missing_file_404_and_keeps_snapshot(
        self, client, cover_context, app,
    ):
        ctx = cover_context
        cover = db.session.get(OrderCover, ctx["order_id"])
        from pathlib import Path

        (Path(app.config["UPLOAD_DIR"]) / cover.storage_key).unlink()
        res = client.get(COVER_URL.format(ctx["order_id"]), headers=ctx["buyer_headers"])
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)
        db.session.expire_all()
        order = db.session.get(Order, ctx["order_id"])
        assert order.snapshot_state == "available"  # 快照保持，不用当前图补造

    def test_tampered_bytes_treated_as_missing(
        self, client, cover_context, app,
    ):
        ctx = cover_context
        from pathlib import Path

        cover = db.session.get(OrderCover, ctx["order_id"])
        target = Path(app.config["UPLOAD_DIR"]) / cover.storage_key
        target.write_bytes(b"corrupted!")
        res = client.get(COVER_URL.format(ctx["order_id"]), headers=ctx["buyer_headers"])
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)

    def test_storage_key_alias_defense_404(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair_factory, fake_redis,
    ):
        """storage_key 越界别名（防御面）→ 404 不 500。"""
        seller, buyer = order_pair_factory
        product = product_factory(seller, category_fixtures.items[0].id)
        order = Order(
            order_no="ORDALIASCOVER00000001",
            product_id=product.id,
            seller_id=seller["id"],
            buyer_id=buyer["id"],
            school_id=product.school_id,
            amount=product.price,
            status="completed",
        )
        db.session.add(order)
        db.session.flush()
        db.session.add(
            OrderCover(
                order_id=order.id,
                storage_key="order_cover/../../etc/passwd",
                mime="image/png",
                size_bytes=4,
                sha256="0" * 64,
            )
        )
        db.session.commit()
        res = client.get(COVER_URL.format(order.id), headers=make_auth_header(buyer["id"]))
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)


class TestCoverHeadRangeConditional:
    def test_head_same_status_no_body(self, client, cover_context):
        ctx = cover_context
        res = client.head(COVER_URL.format(ctx["order_id"]), headers=ctx["buyer_headers"])
        assert res.status_code == 200
        assert res.data == b""  # 无体
        assert res.content_type == ctx["mime"]
        assert res.headers["Cache-Control"] == "private, no-store"
        assert res.headers["X-Content-Type-Options"] == "nosniff"

    def test_head_error_same_status_no_body(self, client, cover_context,
                                            make_auth_header):
        ctx = cover_context
        res = client.head(COVER_URL.format(424242), headers=ctx["buyer_headers"])
        assert res.status_code == 404
        assert res.data == b""
        assert res.headers["Cache-Control"] == "private, no-store"

    def test_range_ignored_full_200_no_206(self, client, cover_context):
        ctx = cover_context
        res = client.get(
            COVER_URL.format(ctx["order_id"]),
            headers={**ctx["buyer_headers"], "Range": "bytes=0-3"},
        )
        assert res.status_code == 200  # 鉴权后忽略 Range，完整 200 不返 206
        assert res.data == ctx["source"]

    def test_conditional_headers_ignored_no_validators(
        self, client, cover_context,
    ):
        ctx = cover_context
        res = client.get(
            COVER_URL.format(ctx["order_id"]),
            headers={
                **ctx["buyer_headers"],
                "If-None-Match": '"whatever"',
                "If-Modified-Since": "Wed, 21 Oct 2026 07:28:00 GMT",
            },
        )
        assert res.status_code == 200
        assert res.headers.get("ETag") is None
        assert res.headers.get("Last-Modified") is None
