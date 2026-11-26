"""演示数据的体量、幂等、业务关系和 PNG 文件。"""

import hashlib
import struct
import zlib
from collections import Counter
from itertools import product
from pathlib import Path

from scripts import seed_data
from src.common import security, uploads
from src.model import (
    PRODUCT_CONDITIONS,
    AuthApplication,
    Campus,
    Category,
    ChatMessage,
    Conversation,
    Image,
    Order,
    OrderCover,
    Product,
    ProductImage,
    Review,
    School,
    User,
    as_cst,
    cst_now,
    db,
)


def _all(model):
    return db.session.scalars(db.select(model)).all()


def _check_png(path: Path, sha256: str, size: int) -> None:
    data = path.read_bytes()
    assert uploads.magic_matches("image/png", data)
    assert len(data) == size
    assert hashlib.sha256(data).hexdigest() == sha256 == path.stem

    offset = 8
    chunks = {}
    while offset < size:
        length, kind = struct.unpack_from(">I4s", data, offset)
        payload = data[offset + 8 : offset + 8 + length]
        crc = struct.unpack_from(">I", data, offset + 8 + length)[0]
        assert zlib.crc32(kind + payload) == crc
        chunks[kind] = payload
        offset += 12 + length
    assert offset == size
    assert tuple(chunks) == (b"IHDR", b"IDAT", b"IEND")
    width, height, *mode = struct.unpack(">IIBBBBB", chunks[b"IHDR"])
    assert (width, height) == (240, 144)
    assert mode == [8, 2, 0, 0, 0]
    pixels = zlib.decompress(chunks[b"IDAT"])
    assert len(pixels) == height * (1 + 3 * width)
    assert set(pixels[:: 1 + 3 * width]) == {0}


def test_seed_data_and_replay(
    app, db_create_all, fake_mongo, fake_chroma, fake_embedding, make_auth_header,
):
    first = seed_data.seed()
    assert first["vectors"] == {"total": 300, "synced": 300, "failed": 0}
    assert len(fake_chroma.vectors) == len(fake_mongo["product_vectors"].docs) == 300
    assert all(value["skipped"] == 0 for value in first["tables"].values())

    schools, categories = _all(School), _all(Category)
    assert {school.name: (school.multi_campus, len(school.campuses)) for school in schools} == {
        "星海理工大学": (True, 3), "云杉师范大学": (True, 2), "明德学院": (False, 0),
    }
    assert {campus.name for campus in _all(Campus)} == {
        "东校区", "西校区", "南校区", "本部", "新校区",
    }
    assert {category.name for category in categories} == set(seed_data.CATALOG)
    assert all(category.status == "enabled" for category in categories)

    users = _all(User)
    assert len(users) == 17
    assert {user.username for user in users if user.role == "admin"} == {"admin01", "admin02"}
    assert len({user.password_hash for user in users}) == 17
    assert security.verify_password(seed_data.DEMO_PASSWORD, users[0].password_hash)
    products = _all(Product)
    assert len(products) == len(_all(ProductImage)) == 300
    apps = _all(AuthApplication)
    assert Counter(item.status for item in apps) == {"pending": 3, "rejected": 3}
    rejected = [item for item in apps if item.status == "rejected"]
    assert all(item.reject_reason and item.reviewer_id for item in rejected)

    for school in schools:
        school_students = [user for user in users if user.school_id == school.id]
        assert len(school_students) == 3
        assert all(user.auth_status == "approved" and user.credit_score for user in school_students)
        assert len({user.campus_id for user in school_students}) == max(1, len(school.campuses))
        for user in school_students:
            suffix = f"({user.campus.name})" if user.campus else ""
            assert user.display_name == f"{user.nickname}-{school.name}{suffix}"
        school_apps = [item for item in apps if item.school_id == school.id]
        assert {db.session.get(User, item.user_id).auth_status for item in school_apps} == {
            "pending", "rejected",
        }
        listings = [
            item for item in products if item.school_id == school.id and item.status == "on_sale"
        ]
        assert len(listings) >= 90
        assert {
            (item.category_id, item.condition, int(item.price >= 75) + int(item.price >= 175))
            for item in listings
        } == set(product((category.id for category in categories), PRODUCT_CONDITIONS, range(3)))
        assert sum(
            "机械键盘" not in item.title and "PBT 键帽" in item.description
            and "热插拔" in item.description for item in listings
        ) >= 3

    orders = _all(Order)
    assert len(orders) == len(_all(OrderCover)) == 30
    assert {order.order_no for order in orders} == {f"SEED-ORD-{n:04d}" for n in range(1, 31)}
    assert Counter(order.status for order in orders) == {
        "completed": 21, "paid": 3, "pending_payment": 3, "cancelled": 3,
    }
    today = cst_now().date()
    ages = {(today - as_cst(order.created_at).date()).days for order in orders}
    assert ages == set(range(7))
    assert len(_all(Review)) == 21
    upload_dir = Path(app.config["UPLOAD_DIR"])
    for order in orders:
        cover = db.session.get(OrderCover, order.id)
        product_image = order.product.product_images[0].image
        assert order.snapshot_state == "available"
        assert order.snapshot_title == order.product.title
        assert order.snapshot_condition == order.product.condition
        assert cover.sha256 == product_image.sha256
        _check_png(upload_dir / cover.storage_key, cover.sha256, cover.size_bytes)

    conversations = _all(Conversation)
    assert len(conversations) == 2
    messages = _all(ChatMessage)
    assert Counter(message.content_type for message in messages) == {"text": 18, "image": 2}
    for conv in conversations:
        assert conv.user_a.school_id == conv.user_b.school_id == conv.school_id
        assert conv.last_message.content_type == "text"

    images = _all(Image)
    assert Counter(image.purpose for image in images) == {
        "product": 300, "student_card": 6, "image_message": 2,
    }
    for image in images:
        assert image.preview_state == "consumed"
        assert image.path.startswith(f"{image.purpose}/seed/")
        _check_png(upload_dir / image.path, image.sha256, image.size_bytes)
    # 代表性商品图、学生证、聊天图及订单封面均可经真实鉴权路由读取。
    client = app.test_client()
    for purpose in ("product", "student_card", "image_message"):
        image = next(image for image in images if image.purpose == purpose)
        headers = make_auth_header(image.owner_id)
        response = client.get(f"/api/images/{image.id}", headers=headers)
        assert response.status_code == 200 and response.mimetype == "image/png"
    order = next(order for order in orders if order.status == "completed")
    response = client.get(
        f"/api/images/order-covers/{order.id}", headers=make_auth_header(order.buyer_id)
    )
    assert response.status_code == 200 and response.mimetype == "image/png"

    second = seed_data.seed(skip_vectors=True)
    assert second["vectors"] is None
    assert second["tables"] == {
        table: {"created": 0, "skipped": value["created"]}
        for table, value in first["tables"].items()
    }
    assert len(fake_chroma.vectors) == 300
