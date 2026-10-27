"""聊天图上传测试（b4be）：purpose=image_message 扩展。

覆盖任务卡 §交付物 6 第五项：正例（目录规则与商品图同构）+ 非法 purpose
9001 + 管理员 9003（契约 409 example 逐字）+ 引用他人图片 9001 + 聊天图
不参与孤儿清理。
"""

import pytest

from src.model import Image, db
from src.services import conversation_service as cs
from src.services import upload_service


@pytest.fixture()
def student(school_fixtures, user_factory):
    return user_factory(
        username="imguser", student_no="2024060601", nickname="传图者",
        school_id=school_fixtures.multi.id, auth_status="approved",
    )


@pytest.fixture()
def peer(school_fixtures, user_factory):
    return user_factory(
        username="imgpeer", student_no="2024060602", nickname="对端",
        school_id=school_fixtures.multi.id, auth_status="approved",
    )


class TestUploadImageMessage:
    def test_upload_ok(self, client, student, make_auth_header, png_upload, upload_app):
        res = client.post(
            "/api/uploads",
            data={**png_upload(), "purpose": "image_message"},
            headers=make_auth_header(student["id"]),
        )
        assert res.status_code == 200
        data = res.get_json()["data"]
        assert set(data) == {"id", "url"}
        assert data["url"] == f"/api/images/{data['id']}"
        image = db.session.get(Image, data["id"])
        assert image.purpose == "image_message"
        assert image.owner_id == student["id"]
        assert image.path.startswith("image_message/")  # 目录规则与商品图同构
        assert "/" in image.path  # <purpose>/<年月>/<hash>.<ext>
        assert image.sha256 and image.mime == "image/png"

    def test_invalid_purpose_9001(self, client, student, make_auth_header, png_upload, upload_app):
        res = client.post(
            "/api/uploads",
            data={**png_upload(), "purpose": "avatar"},
            headers=make_auth_header(student["id"]),
        )
        assert res.status_code == 422
        body = res.get_json()
        assert body["code"] == 9001
        assert "purpose" in body["data"]["fields"]

    def test_admin_9003_contract_message(
        self, client, school_fixtures, user_factory, make_auth_header, png_upload, upload_app
    ):
        admin = user_factory(
            username="upadmin", student_no="2024060699", nickname="管理员丁",
            school_id=school_fixtures.multi.id, auth_status="approved", role="admin",
        )
        res = client.post(
            "/api/uploads",
            data={**png_upload(), "purpose": "image_message"},
            headers=make_auth_header(admin["id"]),
        )
        assert res.status_code == 409
        assert res.get_json()["message"] == "管理员无交易能力，不能上传聊天图片"

    def test_product_purpose_still_works(
        self, client, student, make_auth_header, png_upload, upload_app
    ):
        """既有商品图用途无回归（同一接口双用途）。"""
        res = client.post(
            "/api/uploads",
            data={**png_upload(), "purpose": "product"},
            headers=make_auth_header(student["id"]),
        )
        assert res.status_code == 200
        assert db.session.get(Image, res.get_json()["data"]["id"]).purpose == "product"


class TestSendMessageImageOwnership:
    def _conv(self, student, peer):
        from src.model import User

        return cs.get_or_create(db.session.get(User, student["id"]), {"peer_id": peer["id"]})["id"]

    def test_own_chat_image_ok(self, student, peer, db_create_all):
        conv_id = self._conv(student, peer)
        image = Image(
            owner_id=student["id"], path="image_message/2026-10/a.png",
            mime="image/png", size_bytes=9, sha256="e" * 64, purpose="image_message",
        )
        db.session.add(image)
        db.session.commit()
        result = cs.send_message(student["id"], conv_id, {
            "client_msg_id": "c", "content": None,
            "content_type": "image", "image_id": image.id,
        })
        assert result["message"]["image"]["id"] == image.id

    def test_others_image_rejected_9001(self, student, peer, db_create_all):
        conv_id = self._conv(student, peer)
        image = Image(
            owner_id=peer["id"], path="image_message/2026-10/b.png",
            mime="image/png", size_bytes=9, sha256="f" * 64, purpose="image_message",
        )
        db.session.add(image)
        db.session.commit()
        from src.common.errors import ApiError

        with pytest.raises(ApiError) as ei:
            cs.send_message(student["id"], conv_id, {
                "client_msg_id": "c", "content": None,
                "content_type": "image", "image_id": image.id,
            })
        assert ei.value.error.code == 9001
        assert "image_id" in ei.value.data["fields"]


class TestChatImageNotOrphanCleaned:
    def test_cleanup_keeps_chat_images(self, student, db_create_all):
        """聊天图不参与发布前孤儿清理（消息即消费方，任务卡交付物 5）。"""
        chat = Image(
            owner_id=student["id"], path="image_message/2026-10/c.png",
            mime="image/png", size_bytes=9, sha256="1" * 64, purpose="image_message",
        )
        from datetime import datetime, timedelta, timezone

        stale_product = Image(
            owner_id=student["id"], path="product/2026-01/d.png",
            mime="image/png", size_bytes=9, sha256="2" * 64, purpose="product",
            created_at=datetime.now(timezone(timedelta(hours=8))) - timedelta(hours=48),
        )
        db.session.add_all([chat, stale_product])
        db.session.commit()
        cleaned = upload_service.cleanup_orphan_product_images(older_than_hours=24)
        assert cleaned == 1  # 只清超龄商品图
        assert db.session.get(Image, chat.id) is not None
        assert db.session.get(Image, stale_product.id) is None
