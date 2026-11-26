"""v2.3 A.5/A.6：普通图片按用途+真实关联独立授权与三态绑定专项。

覆盖：
- product：owner 本人 unused 独立预览（须本人 approved，未认证 403/1004）；
  consumed/unknown 无独立预览，须有**逐个独立校验可见**的关联商品（多关
  联取并集——一不可见另一可见即可读）；completed 后商品 sold 不可见 → 404
  （旧订单参与不当然放行，trading 活跃单买方按商品可见性放行）；管理员保
  留跨校管理能力；
- avatar：本人可读（含未认证）；他人同校可读、异校 404；管理员跨校；
- student_card：本人/管理员，他人 404（不扩大）；
- image_message：未发送新图（unused）仅上传者；已绑消息仅「当前可读会
  话」成员——pending 可读、suspended（对端撤证）不可读、invalidated 不
  可读；多会话引用并集；他人 unused 不放行；
- 三态绑定：发布/发图合法绑定事务置 consumed；consumed 后 owner 独立预
  览关闭；
- 未知 purpose 拒绝。

真实多设备/浏览器 Cookie 与并发绑定交错移交 int5。
"""

from decimal import Decimal

import pytest

from src.model import ChatMessage, Conversation, Image, Order, Product, ProductImage, User, db
from tests.test_products import _verified


@pytest.fixture()
def pair(user_factory, school_fixtures):
    seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
    other = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
    return seller, other


_IMG_SEQ = iter(range(1, 10_000))


def _image(owner_id: int, purpose: str, *, preview_state: str = "unused") -> Image:
    """造 Image 记录并落真实 PNG 字节（普通图路由 open_file 校验磁盘存在）。"""
    import hashlib
    from pathlib import Path as _Path

    from flask import current_app

    seq = next(_IMG_SEQ)
    rel = f"{purpose}/2026-11/img-{seq:05d}.png"
    data = b"PNG!" + bytes([seq % 256])
    abs_path = _Path(current_app.config["UPLOAD_DIR"]) / rel
    abs_path.parent.mkdir(parents=True, exist_ok=True)
    abs_path.write_bytes(data)
    image = Image(
        owner_id=owner_id,
        path=rel,
        mime="image/png",
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        purpose=purpose,
        preview_state=preview_state,
    )
    db.session.add(image)
    db.session.commit()
    return image


def _user(user_id: int) -> User:
    return db.session.get(User, user_id)


class TestProductPolicy:
    def test_owner_unused_preview_requires_approved(
        self, client, db_create_all, pair, make_auth_header,
    ):
        seller, _ = pair
        image = _image(seller["id"], "product")
        res = client.get(
            f"/api/images/{image.id}", headers=make_auth_header(seller["id"])
        )
        assert res.status_code == 200  # 本人 unused 独立预览
        # 本人被撤证 → 403/1004（本人预览须满足本人认证）
        _user(seller["id"]).auth_status = "unverified"
        db.session.commit()
        res = client.get(
            f"/api/images/{image.id}", headers=make_auth_header(seller["id"])
        )
        assert (res.status_code, res.get_json()["code"]) == (403, 1004)

    def test_consumed_owner_without_visible_link_404(
        self, client, db_create_all, pair, make_auth_header,
    ):
        """consumed 图：owner 无独立预览；无可见关联 → 404。"""
        seller, _ = pair
        image = _image(seller["id"], "product", preview_state="consumed")
        res = client.get(
            f"/api/images/{image.id}", headers=make_auth_header(seller["id"])
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)

    def test_binding_grants_via_visible_product_union(
        self, client, db_create_all, pair, make_auth_header, category_fixtures,
    ):
        """多关联并集：一关联异校不可见、另一关联同校在售 → 可读。"""
        seller, other = pair
        image = _image(seller["id"], "product", preview_state="consumed")
        p_off = Product(
            seller_id=seller["id"], school_id=424242, campus_id=None,
            category_id=category_fixtures.items[0].id,
            title="异校商品", description="d", price=Decimal("1.00"),
            condition="good", status="off_sale",
        )
        p_on = Product(
            seller_id=seller["id"], school_id=other["school_id"],
            campus_id=other["campus_id"],
            category_id=category_fixtures.items[0].id,
            title="同校在售", description="d", price=Decimal("1.00"),
            condition="good", status="on_sale",
        )
        db.session.add_all([p_off, p_on])
        db.session.flush()
        db.session.add_all([
            ProductImage(product_id=p_off.id, image_id=image.id, sort_order=0),
            ProductImage(product_id=p_on.id, image_id=image.id, sort_order=0),
        ])
        db.session.commit()
        res = client.get(
            f"/api/images/{image.id}", headers=make_auth_header(other["id"])
        )
        assert res.status_code == 200  # 并集：可见关联放行

    def test_sold_product_link_not_granted_after_completion(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, pair, fake_redis,
    ):
        """旧订单参与不当然放行：完成后商品 sold 不可见 → 关联图对买方 404
        （trading 活跃单期间按商品可见性放行）。"""
        seller, buyer = pair
        product = product_factory(seller, category_fixtures.items[0].id)
        image_id = product.product_images[0].image_id
        res = client.post(
            "/api/orders",
            headers=make_auth_header(buyer["id"]),
            json={"product_id": product.id, "expected_price": float(product.price)},
        )
        assert res.status_code == 200
        res = client.get(
            f"/api/images/{image_id}", headers=make_auth_header(buyer["id"])
        )
        assert res.status_code == 200  # trading 买方按商品可见性放行
        order = db.session.query(Order).order_by(Order.id.desc()).first()
        from src.services import order_service

        order_service.pay_intent(_user(buyer["id"]), order.id, None)
        order_service.pay_status(_user(buyer["id"]), order.id)
        order_service.complete(_user(buyer["id"]), order.id)
        res = client.get(
            f"/api/images/{image_id}", headers=make_auth_header(buyer["id"])
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)  # sold 不可见

    def test_admin_keeps_cross_school_product_image(
        self, client, db_create_all, pair, make_auth_header, user_factory,
        school_fixtures,
    ):
        seller, _ = pair
        image = _image(seller["id"], "product", preview_state="consumed")
        admin = _verified(
            user_factory, school_fixtures.multi, school_fixtures.east,
            role="admin", username="imgadmin",
        )
        res = client.get(
            f"/api/images/{image.id}", headers=make_auth_header(admin["id"])
        )
        assert res.status_code == 200  # 管理员保留原商品管理能力


class TestAvatarPolicy:
    def test_owner_readable_even_unverified(
        self, client, db_create_all, pair, make_auth_header,
    ):
        seller, _ = pair
        image = _image(seller["id"], "avatar")
        _user(seller["id"]).auth_status = "unverified"
        db.session.commit()
        res = client.get(
            f"/api/images/{image.id}", headers=make_auth_header(seller["id"])
        )
        assert res.status_code == 200  # 本人含未认证可读

    def test_peer_same_school_readable_off_school_404(
        self, client, db_create_all, pair, make_auth_header, user_factory,
        school_fixtures,
    ):
        seller, other = pair
        image = _image(seller["id"], "avatar")
        _user(seller["id"]).avatar_image_id = image.id
        db.session.commit()
        res = client.get(
            f"/api/images/{image.id}", headers=make_auth_header(other["id"])
        )
        assert res.status_code == 200  # 同校可读
        outsider = user_factory(
            school_id=school_fixtures.single.id,
            campus_id=school_fixtures.main_campus.id, auth_status="approved",
        )
        res = client.get(
            f"/api/images/{image.id}", headers=make_auth_header(outsider["id"])
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)


class TestStudentCardPolicy:
    def test_owner_and_admin_only(
        self, client, db_create_all, pair, make_auth_header, user_factory,
        school_fixtures,
    ):
        seller, other = pair
        image = _image(seller["id"], "student_card")
        res = client.get(
            f"/api/images/{image.id}", headers=make_auth_header(seller["id"])
        )
        assert res.status_code == 200
        res = client.get(
            f"/api/images/{image.id}", headers=make_auth_header(other["id"])
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)
        admin = _verified(
            user_factory, school_fixtures.multi, school_fixtures.east,
            role="admin", username="cardadmin",
        )
        res = client.get(
            f"/api/images/{image.id}", headers=make_auth_header(admin["id"])
        )
        assert res.status_code == 200


class TestImageMessagePolicy:
    @staticmethod
    def _conversation(a_id: int, b_id: int, school_id: int) -> Conversation:
        conv = Conversation(user_a_id=a_id, user_b_id=b_id, school_id=school_id)
        db.session.add(conv)
        db.session.commit()
        return conv

    @staticmethod
    def _bound_message(conv: Conversation, sender_id: int, receiver_id: int,
                       image_id: int) -> ChatMessage:
        message = ChatMessage(
            conversation_id=conv.id, sender_id=sender_id, receiver_id=receiver_id,
            content_type="image", content=str(image_id),
        )
        db.session.add(message)
        db.session.commit()
        return message

    def test_unused_only_uploader(self, client, db_create_all, pair,
                                  make_auth_header):
        seller, other = pair
        image = _image(seller["id"], "image_message")
        res = client.get(
            f"/api/images/{image.id}", headers=make_auth_header(seller["id"])
        )
        assert res.status_code == 200  # 未发送新图仅上传者预览
        res = client.get(
            f"/api/images/{image.id}", headers=make_auth_header(other["id"])
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)

    def test_bound_states_pending_readable_suspended_invalidated_not(
        self, client, db_create_all, pair, make_auth_header, school_fixtures,
    ):
        seller, other = pair
        conv = self._conversation(seller["id"], other["id"], school_fixtures.multi.id)
        image = _image(seller["id"], "image_message")
        self._bound_message(conv, seller["id"], other["id"], image.id)
        image.preview_state = "consumed"
        db.session.commit()
        # verified：双方成员可读
        for uid in (seller["id"], other["id"]):
            res = client.get(f"/api/images/{image.id}", headers=make_auth_header(uid))
            assert res.status_code == 200, uid
        # pending（只读待核）：读放行
        conv.history_audit_state = "pending"
        db.session.commit()
        for uid in (seller["id"], other["id"]):
            res = client.get(f"/api/images/{image.id}", headers=make_auth_header(uid))
            assert res.status_code == 200, uid
        # suspended（对端撤证）：不可读
        _user(other["id"]).auth_status = "unverified"
        db.session.commit()
        res = client.get(f"/api/images/{image.id}", headers=make_auth_header(seller["id"]))
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)
        # invalidated：永久不可读
        _user(other["id"]).auth_status = "approved"
        db.session.expire_all()
        conv = db.session.get(Conversation, conv.id)
        conv.history_audit_state = "verified"
        conv.invalidated_at = conv.created_at
        db.session.commit()
        res = client.get(f"/api/images/{image.id}", headers=make_auth_header(seller["id"]))
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)

    def test_union_over_multiple_conversations(
        self, client, db_create_all, pair, make_auth_header, school_fixtures,
        user_factory,
    ):
        """多会话引用并集：不可读会话引用之外另有可读会话 → 可读。"""
        seller, other = pair
        third = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        conv_bad = self._conversation(seller["id"], third["id"], school_fixtures.multi.id)
        conv_good = self._conversation(seller["id"], other["id"], school_fixtures.multi.id)
        image = _image(seller["id"], "image_message")
        self._bound_message(conv_bad, seller["id"], third["id"], image.id)
        self._bound_message(conv_good, seller["id"], other["id"], image.id)
        image.preview_state = "consumed"
        db.session.commit()
        # third 撤证 → conv_bad suspended；另一会话可读即可读（并集）
        _user(third["id"]).auth_status = "unverified"
        db.session.commit()
        res = client.get(f"/api/images/{image.id}", headers=make_auth_header(other["id"]))
        assert res.status_code == 200


class TestPreviewStateBinding:
    def test_publish_marks_consumed(
        self, client, db_create_all, pair, make_auth_header,
        category_fixtures, fake_redis,
    ):
        """发布绑定事务置 consumed；owner 独立预览关闭。"""
        seller, _ = pair
        ids = [_image(seller["id"], "product").id]
        res = client.post(
            "/api/products", headers=make_auth_header(seller["id"]),
            json={
                "title": "三态商品", "description": "d", "price": 9.9,
                "category_id": category_fixtures.items[0].id,
                "condition": "good", "image_ids": ids,
            },
        )
        assert res.status_code == 200
        db.session.expire_all()
        image = db.session.get(Image, ids[0])
        assert image.preview_state == "consumed"  # 绑定事务置位（unused → consumed）
        res = client.get(
            f"/api/images/{ids[0]}", headers=make_auth_header(seller["id"])
        )
        assert res.status_code == 200  # 经商品关联仍可读（发布者本人可见）

    def test_send_image_message_marks_consumed(
        self, client, db_create_all, pair, make_auth_header, school_fixtures,
        fake_redis, upload_app, png_upload,
    ):
        """聊天发图绑定事务置 consumed。"""
        seller, other = pair
        res = client.post(
            "/api/uploads", headers=make_auth_header(seller["id"]),
            data={"purpose": "image_message", **png_upload("m.png")},
            content_type="multipart/form-data",
        )
        assert res.status_code == 200
        image_id = res.get_json()["data"]["id"]
        conv = Conversation(
            user_a_id=seller["id"], user_b_id=other["id"],
            school_id=school_fixtures.multi.id,
        )
        db.session.add(conv)
        db.session.commit()
        from src.services import conversation_service

        conversation_service.send_message(
            seller["id"], conv.id,
            {"client_msg_id": "c1", "content_type": "image", "image_id": image_id},
        )
        db.session.expire_all()
        assert db.session.get(Image, image_id).preview_state == "consumed"


class TestRealUploadPreviewState:
    """v2.3 A.5/A.6 三态「新上传写 unused」真实链路（上传→owner GET）。

    此前 preview_state 用例全部手工构造行（``_image`` 直插），真实上传
    落库值零覆盖——本类经 ``POST /api/uploads`` 真实链路断言：新上传即
    ``unused``（owner 未绑定可预览 200）、非 owner 未绑定仍 404、发布/
    发送合法绑定事务置 ``consumed``。avatar/student_card 走 owner/管理员
    专用路径，不读 preview_state，其授权语义不因本链路改变。
    """

    def test_product_upload_owner_preview_then_binding_consumed(
        self, client, db_create_all, pair, make_auth_header,
        category_fixtures, owned_product_images, png_upload,
    ):
        seller, other = pair
        res = client.post(
            "/api/uploads",
            headers=make_auth_header(seller["id"]),
            data={"purpose": "product", **png_upload()},
        )
        assert res.status_code == 200
        image_id = res.get_json()["data"]["id"]
        db.session.expire_all()
        assert db.session.get(Image, image_id).preview_state == "unused"
        # owner 本人未绑定预览 200（真实上传落 unused；unknown 会 404）
        res = client.get(
            f"/api/images/{image_id}", headers=make_auth_header(seller["id"])
        )
        assert res.status_code == 200
        # 非 owner 未绑定仍 404（unused 仅 owner 独立预览）
        res = client.get(
            f"/api/images/{image_id}", headers=make_auth_header(other["id"])
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)
        # 发布绑定事务置 consumed；owner 经商品关联仍 200
        res = client.post(
            "/api/products",
            headers=make_auth_header(seller["id"]),
            json={
                "title": "真实上传绑定", "description": "d", "price": 9.9,
                "category_id": category_fixtures.items[0].id,
                "condition": "good", "image_ids": [image_id],
            },
        )
        assert res.status_code == 200
        db.session.expire_all()
        assert db.session.get(Image, image_id).preview_state == "consumed"
        res = client.get(
            f"/api/images/{image_id}", headers=make_auth_header(seller["id"])
        )
        assert res.status_code == 200  # consumed 后经关联商品可读

    def test_chat_upload_owner_preview_other_404(
        self, client, db_create_all, pair, make_auth_header, png_upload,
    ):
        """聊天图真实上传：owner 未发送预览 200、非 owner 404（A.5 四态
        面的真实链路补盖，此前仅手工构造行）。"""
        seller, other = pair
        res = client.post(
            "/api/uploads",
            headers=make_auth_header(seller["id"]),
            data={"purpose": "image_message", **png_upload()},
        )
        assert res.status_code == 200
        image_id = res.get_json()["data"]["id"]
        db.session.expire_all()
        assert db.session.get(Image, image_id).preview_state == "unused"
        res = client.get(
            f"/api/images/{image_id}", headers=make_auth_header(seller["id"])
        )
        assert res.status_code == 200
        res = client.get(
            f"/api/images/{image_id}", headers=make_auth_header(other["id"])
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)


class TestUnknownPurpose:
    def test_unknown_purpose_rejected(self, client, db_create_all, pair,
                                      make_auth_header):
        seller, _ = pair
        image = _image(seller["id"], "mystery")
        res = client.get(
            f"/api/images/{image.id}", headers=make_auth_header(seller["id"])
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)
