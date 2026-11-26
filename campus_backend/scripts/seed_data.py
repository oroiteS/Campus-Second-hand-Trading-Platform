"""离线加载校园交易演示数据。运行 python scripts/seed_data.py [--skip-vectors]。"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
import time
import zlib
from datetime import datetime, timedelta
from pathlib import Path

from flask import current_app

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.common import security, uploads  # noqa: E402
from src.config import get_config_class  # noqa: E402 - 直接执行脚本时先加入后端路径
from src.model import (  # noqa: E402
    PRODUCT_CONDITIONS,
    AuthApplication,
    Campus,
    Category,
    ChatMessage,
    Conversation,
    Image,
    Order,
    OrderCover,
    OrderStatusLog,
    Payment,
    Product,
    ProductImage,
    Review,
    School,
    User,
    as_cst,
    cst_now,
    db,
)
from src.services import review_service, vector_service  # noqa: E402

DEMO_PASSWORD = "CampusSeed123!"
SCHOOLS = (
    ("xinghai", "星海理工大学", ("东校区", "西校区", "南校区"),
     ("林晓", "许言", "陈羽", "周禾", "罗宁")),
    ("yunshan", "云杉师范大学", ("本部", "新校区"), ("孟初", "吴笛", "方晴", "叶安", "苏晓")),
    ("mingde", "明德学院", (), ("丁雨", "沈乔", "谢元", "袁青", "郑夏")),
)

# 每类五种商品，每种提供三个搭配。列顺序也是分类排序和 PNG 配色索引。
CATALOG = {
    "数码电子": (
        ("夜航 87 键桌面外设",
         "客制化青轴，段落感清脆，长文打字反馈明确；热插拔轴体配双色 PBT 键帽。"),
        ("白露 68 键紧凑套件",
         "客制化红轴直上直下，打字轻快；热插拔轴体支持换轴，磨砂 PBT 键帽耐用。"),
        ("松木 98 键打字工作台",
         "客制化青轴段落反馈和红轴顺滑手感皆可体验，热插拔轴体搭配 PBT 键帽。"),
        ("便携录音笔", "上课录音用，支持一键录制和 USB 导出，背夹适合随身携带。"),
        ("桌面 USB-C 扩展坞", "支持 HDMI 外接屏幕和 SD 卡读取，适合轻薄本接投影仪。"),
    ),
    "图书教材": (
        ("高等数学上下册", "同济版，微积分例题旁有铅笔标记，适合跟着工科高数课使用。"),
        ("英语六级阅读练习", "按题型整理历年长篇阅读，附逐题释义，未拆答题卡。"),
        ("线性代数基础", "收录矩阵分解和特征值习题，书中夹着期末错题索引。"),
        ("教育心理学导论", "适合师范专业读书报告，保留了几张发展心理学章节便签。"),
        ("现代汉语词典", "平装便携版，常用词检索方便，书脊完整。"),
    ),
    "生活用品": (
        ("折叠床上书桌", "宿舍上铺可用，桌脚带防滑垫，侧边留有水杯槽。"),
        ("暖光护眼台灯", "触摸调光，期末复习可调整亮度，电线收纳方便。"),
        ("双层抽屉收纳盒", "可放文具和数据线，透明盒面方便分类查找。"),
        ("不锈钢保温杯", "直饮杯口，杯盖密封圈可拆洗，适合装温水带去自习。"),
        ("宿舍静音风扇", "底座稳，可在床头和书桌间移动，三档风量。"),
    ),
    "运动户外": (
        ("羽毛球碳素球拍", "偏轻拍型，适合校队入门练习，穿线张力尚可。"),
        ("入门瑜伽垫", "加厚防滑，展开够长，可卷起放宿舍衣柜。"),
        ("城市骑行头盔", "通勤轻盔，后部旋钮可调，内衬拆洗方便。"),
        ("训练用弹力带", "可做肩背拉伸和基础抗阻训练，适合宿舍使用。"),
        ("折叠露营坐垫", "下课去操场草地或近郊看日落可用，背面防潮。"),
    ),
    "服饰鞋包": (
        ("帆布通勤双肩包", "可装教材和轻薄本，肩带有软垫，内侧有钥匙扣。"),
        ("浅蓝牛仔外套", "宽松版型，换季叠穿方便，袖口和前襟纽扣齐全。"),
        ("轻量灰色跑鞋", "网面透气，适合体育课短跑和操场慢跑。"),
        ("棕色斜挎邮差包", "宽肩带可调，放手机和折叠伞后仍有余量。"),
        ("深蓝针织开衫", "空调教室备用，衣摆宽松，领口无明显变形。"),
    ),
    "其他闲置": (
        ("木质拼图", "山间车站主题，适合周末在宿舍和室友一起拼。"),
        ("桌游卡牌收纳套", "分格放卡片和骰子，出门聚会携带方便。"),
        ("简易陶泥工具组", "含刮片和压纹工具，适合社团手作体验。"),
        ("旧式拍立得相册", "可放校园活动的迷你照片，内页采用独立插袋。"),
        ("迷你绿植花盆", "釉面带排水孔，窗台养多肉或薄荷都合适。"),
    ),
}
PALETTES = (
    ((35, 82, 169), (81, 223, 231)),
    ((153, 65, 36), (255, 195, 98)),
    ((18, 114, 95), (131, 239, 181)),
    ((105, 48, 133), (237, 173, 246)),
    ((170, 40, 90), (255, 149, 187)),
    ((65, 79, 93), (183, 214, 242)),
)
CONDITION_NOTES = (
    "未拆封，外包装完整。",
    "短暂试用过，表面几乎无使用痕迹。",
    "用过几次，能找到轻微痕迹，使用正常。",
    "使用了一学期，有日常磨损。",
    "磨损比较明显，仍能满足基础使用。",
)
PACKAGES = (
    ("单件", "单件转让，可在校内自提。", 18),
    ("实用搭配", "附日常收纳用品，可当面确认。", 96),
    ("社团套装", "连同备用的一份一起转让，适合社团或室友合购。", 238),
)
CARD_MARK = (
    "1110 1111 10001 0110",
    "1001 1000 11011 1001",
    "1001 1110 10101 1001",
    "1001 1000 10001 1001",
    "1110 1111 10001 0110",
)
PNG_MIME = "image/png"


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def _placeholder(identity: str, category_index: int, *, student_card: bool = False) -> bytes:
    """生成有实色边框、条纹和图案的 240×144 RGB PNG。"""
    width, height = 240, 144
    ink, accent = PALETTES[category_index]
    variant = hashlib.sha256(identity.encode()).digest()
    rows = bytearray()
    for y in range(height):
        rows.append(0)  # PNG filter: None
        for x in range(width):
            if student_card:
                color = (232, 235, 238)
                if y < 20 or y >= height - 20:
                    color = (242, 175, 44) if (x + y) // 10 % 2 else (55, 60, 70)
                elif (
                    80 <= x < 160 and 62 <= y < 82
                    and CARD_MARK[(y - 62) // 4][(x - 80) // 4] == "1"
                ):
                    color = (55, 60, 70)
            elif min(x, y, width - 1 - x, height - 1 - y) < 5:
                color = accent
            elif 24 <= y < 120 and 48 <= x < 192:
                # 中间色块的宽条与短条随商品身份变化。
                color = accent if (x + y + variant[0]) // 27 % 3 == 0 else ink
                if 90 <= y < 99 and 65 <= x < 65 + variant[1] % 100:
                    color = (255, 255, 255)
            else:
                color = accent if (x + y * (category_index + 1)) % 40 < 4 else ink
            rows.extend(color)
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(rows)) + _png_chunk(b"IEND", b"")
    )


class SeedRows:
    """用模型的自然键复用现有行，记录每张表的写入统计。"""

    def __init__(self):
        self.counts = {}
        self.created_files: set[Path] = set()

    def tally(self, model, *, created: bool, count: int = 1) -> None:
        name = model.__tablename__.removeprefix(current_app.config["DB_TABLE_PREFIX"])
        counts = self.counts.setdefault(name, {"created": 0, "skipped": 0})
        counts["created" if created else "skipped"] += count

    def ensure(self, model, key: dict, *, new_fields=None, allow_duplicates=False, **fields):
        query = db.select(model).filter_by(**key)
        if allow_duplicates:
            # 优先复用最早的匹配行，避免后续同名商品改变既有种子关联。
            row = db.session.scalars(query.order_by(model.id).limit(1)).first()
        else:
            row = db.session.execute(query).scalar_one_or_none()
        created = row is None
        if created:
            if new_fields is not None:
                fields.update(new_fields())
            row = model(**key, **fields)
            db.session.add(row)
            db.session.flush()
        self.tally(model, created=created)
        return row, created

    def save_png(self, path: str, data: bytes) -> None:
        created_path = uploads.save_exclusive(path, data)
        if created_path is not None:
            self.created_files.add(created_path)

    def image(self, owner: User, purpose: str, data: bytes) -> Image:
        digest = hashlib.sha256(data).hexdigest()
        path = f"{purpose}/seed/{digest}.png"
        self.save_png(path, data)
        image, _ = self.ensure(
            Image,
            {"owner_id": owner.id, "purpose": purpose, "path": path},
            mime=PNG_MIME, size_bytes=len(data), sha256=digest, preview_state="consumed",
        )
        return image


def _seed_user(rows: SeedRows, username: str, nickname: str, **fields) -> User:
    user, created = rows.ensure(
        User, {"username": username},
        student_no=f"seed-{username}", email=f"{username}@example.invalid",
        nickname=nickname, display_name=nickname,
        new_fields=lambda: {"password_hash": security.hash_password(DEMO_PASSWORD)},
        **fields,
    )
    if created:
        user.display_name_recalc(user.school, user.campus)
    return user


def _seed_students(
    rows: SeedRows, school: School, slug: str, campus_names: tuple, names: tuple, reviewer: User,
) -> list[User]:
    campuses = [
        rows.ensure(Campus, {"school_id": school.id, "name": name})[0]
        for name in campus_names
    ]
    approved = []
    for index, nickname in enumerate(names):
        username = f"{slug}{index + 1:02d}"
        campus = campuses[index % len(campuses)] if campuses else None
        if index < 3:
            user = _seed_user(
                rows, username, nickname, school=school, campus=campus, auth_status="approved",
                school_history_state="known", last_approved_school_id=school.id,
            )
            approved.append(user)
            continue
        status = "pending" if index == 3 else "rejected"
        user = _seed_user(rows, username, nickname, auth_status=status)
        card = rows.image(user, "student_card", _placeholder(username, 0, student_card=True))
        rejected = status == "rejected"
        rows.ensure(
            AuthApplication, {"user_id": user.id, "student_card_image_id": card.id},
            school_id=school.id, campus_id=campus.id if campus else None,
            real_name=nickname, student_no=user.student_no, status=status,
            reviewer_id=reviewer.id if rejected else None,
            reviewed_at=cst_now() if rejected else None,
            reject_reason=(
                "学生证照片的学号区域模糊，请重新上传清晰正面照片。" if rejected else None
            ),
        )
    return approved


def _seed_product(
    rows: SeedRows, seller: User, category: Category, category_index: int, title: str,
    description: str, price: int, condition: str, status: str = "on_sale",
    created_at: datetime | None = None, sold_at: datetime | None = None,
) -> tuple[Product, bytes]:
    listing, _ = rows.ensure(
        Product, {"seller_id": seller.id, "title": title},
        allow_duplicates=True,
        school_id=seller.school_id, campus_id=seller.campus_id, category_id=category.id,
        description=description, condition=condition, price=price, original_price=price * 2,
        status=status, created_at=created_at or cst_now(), sold_at=sold_at,
    )
    png = _placeholder(f"{seller.username}/{title}", category_index)
    image = rows.image(seller, "product", png)
    rows.ensure(ProductImage, {"product_id": listing.id, "image_id": image.id}, sort_order=0)
    return listing, png


def _seed_catalog(rows: SeedRows, students: list[User], categories: list[Category]) -> None:
    for category_index, category in enumerate(categories):
        items = zip(CATALOG[category.name], PRODUCT_CONDITIONS, strict=True)
        for index, ((name, detail), condition) in enumerate(items):
            for package, pickup, price in PACKAGES:
                _seed_product(
                    rows, students[index % len(students)], category, category_index,
                    f"{name}（{package}）", f"{detail}{CONDITION_NOTES[index]}{pickup}",
                    price + 3 * index + 2 * category_index, condition,
                )


def _seed_order(
    rows: SeedRows, index: int, listing: Product, buyer: User, status: str,
    created_at: datetime, now: datetime, cover: bytes,
) -> None:
    order_no = f"SEED-ORD-{index + 1:04d}"
    paid_at = (
        min(now, created_at + timedelta(minutes=2)) if status in ("paid", "completed") else None
    )
    completed_at = listing.sold_at if status == "completed" else None
    order, created = rows.ensure(
        Order, {"order_no": order_no},
        product_id=listing.id, seller_id=listing.seller_id, buyer_id=buyer.id,
        school_id=listing.school_id, amount=listing.price, status=status,
        created_at=created_at, paid_at=paid_at, completed_at=completed_at, deal_place="图书馆正门",
        snapshot_state="available", snapshot_title=listing.title,
        snapshot_condition=listing.condition,
    )
    if order.snapshot_state == "available":
        digest = hashlib.sha256(cover).hexdigest()
        storage_key = f"order_cover/seed/{order_no}/{digest}.png"
        existing_cover = db.session.get(OrderCover, order.id)
        if existing_cover is None or existing_cover.storage_key == storage_key:
            rows.save_png(storage_key, cover)
        rows.ensure(
            OrderCover, {"order_id": order.id}, storage_key=storage_key,
            mime=PNG_MIME, size_bytes=len(cover), sha256=digest, created_at=created_at,
        )
    if not created:
        # 演示期间发生的支付、取消和评价保留原样。
        for model, records in (
            (OrderStatusLog, len(order.status_logs)), (Payment, int(order.payment is not None)),
            (Review, int(order.review is not None)),
        ):
            rows.tally(model, created=False, count=records)
        return

    log = [(None, "pending_payment", created_at)]
    if paid_at is not None:
        log.append(("pending_payment", "paid", paid_at))
        order.payment = Payment(
            channel="wechat" if index % 2 == 0 else "alipay", status="paid",
            transaction_no=f"SEED-PAY-{index + 1:04d}", created_at=created_at, paid_at=paid_at,
        )
        rows.tally(Payment, created=True)
    if status == "cancelled":
        log.append(("pending_payment", "cancelled", min(now, created_at + timedelta(minutes=3))))
    if completed_at is not None:
        log.append(("paid", "completed", completed_at))
        order.review = Review(
            product_id=listing.id, reviewer_id=buyer.id, reviewee_id=listing.seller_id,
            rating=(5, 4, 5, 3)[index % 4],
            content="约在图书馆门口自提，沟通及时，实物和描述一致。",
            created_at=min(now, as_cst(completed_at) + timedelta(minutes=1)),
        )
        rows.tally(Review, created=True)
    order.status_logs = [
        OrderStatusLog(
            from_status=previous, to_status=next_status, operator_id=buyer.id,
            note="演示订单状态更新", created_at=at,
        )
        for previous, next_status, at in log
    ]
    rows.tally(OrderStatusLog, created=True, count=len(log))


def _seed_orders(
    rows: SeedRows, groups: list[list[User]], categories: list[Category], now: datetime,
) -> None:
    statuses = ("completed",) * 7 + ("paid", "pending_payment", "cancelled")
    product_status = {
        "completed": "sold", "paid": "trading", "pending_payment": "trading",
        "cancelled": "on_sale",
    }
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    day_anchor = max(midnight, now - timedelta(minutes=10))
    for school_index, students in enumerate(groups):
        for offset, status in enumerate(statuses):
            index = school_index * len(statuses) + offset
            seller = students[offset % len(students)]
            buyer = students[(offset + 1) % len(students)]
            category_index = offset % len(categories)
            category = categories[category_index]
            title, description = CATALOG[category.name][offset % 5]
            # 待付款的演示订单以当前时间为起点，其余订单覆盖最近 7 天。
            days_ago = 0 if status == "pending_payment" else index % 7
            created_at = day_anchor - timedelta(days=days_ago)
            sold_at = min(now, created_at + timedelta(minutes=5)) if status == "completed" else None
            listing, cover = _seed_product(
                rows, seller, category, category_index, f"{title}（校内自提）",
                f"{description}可在图书馆门口验收。", 32 + index * 5,
                PRODUCT_CONDITIONS[offset % 5], status=product_status[status],
                created_at=created_at - timedelta(minutes=20), sold_at=sold_at,
            )
            _seed_order(rows, index, listing, buyer, status, created_at, now, cover)
        for seller in students:
            review_service.recalc_credit_score(seller.id)


CHAT_EXAMPLES = (
    (
        "你好，桌面外设还在吗？", "还在，你平时喜欢哪种打字手感？",
        "我更喜欢段落感明显一点的。", None,
        "照片收到了，键帽看起来挺干净。", "配件都在，我明天可以带到东校区。",
        "明天下午图书馆门口方便吗？", "可以，我四点下课，四点半到。",
        "那我到之前给你发消息。", "好，见面可以先试一下。",
    ),
    (
        "你好，还出羽毛球拍吗？", "还出，拍框上有一点使用痕迹。",
        "能发张图让我看一下吗？", None,
        "谢谢，我想给体育课备一支。", "这支偏轻，新手练习挺合适。",
        "周五中午可以在体育馆见吗？", "可以，十二点半我会经过体育馆。",
        "我到了就在入口等你。", "好，我把拍袋一起带上。",
    ),
)


def _seed_chats(rows: SeedRows, groups: list[list[User]], now: datetime) -> None:
    for index, texts in enumerate(CHAT_EXAMPLES):
        users = groups[index][:2]
        user_a, user_b = sorted(users, key=lambda user: user.id)
        conversation, _ = rows.ensure(
            Conversation, {"user_a_id": user_a.id, "user_b_id": user_b.id},
            school_id=user_a.school_id, created_at=now - timedelta(days=2),
        )
        start = now - timedelta(days=1)
        for position, content in enumerate(texts):
            sender, receiver = users[position % 2], users[(position + 1) % 2]
            kind = "text"
            if content is None:
                png = _placeholder(f"chat/{sender.username}", 3 * index)
                content = str(rows.image(sender, "image_message", png).id)
                kind = "image"
            sent_at = start + timedelta(minutes=position)
            message, created = rows.ensure(
                ChatMessage,
                {"conversation_id": conversation.id, "sender_id": sender.id,
                 "content_type": kind, "content": content},
                allow_duplicates=True,
                receiver_id=receiver.id, created_at=sent_at,
                read_at=sent_at + timedelta(minutes=1) if position < 8 else None,
            )
            if created and (
                conversation.last_message_at is None
                or sent_at >= as_cst(conversation.last_message_at)
            ):
                conversation.last_message_id = message.id
                conversation.last_message_at = sent_at


def seed(*, skip_vectors: bool = False) -> dict:
    """在维护应用上下文内提交关系数据，然后可选重建向量。"""
    started = time.perf_counter()
    rows = SeedRows()
    now = cst_now()
    try:
        admins = [_seed_user(rows, f"admin{n:02d}", f"演示管理员{n}", role="admin") for n in (1, 2)]
        categories = [
            rows.ensure(Category, {"name": name}, sort_order=index)[0]
            for index, name in enumerate(CATALOG, 1)
        ]
        groups = []
        for slug, name, campuses, nicknames in SCHOOLS:
            school, _ = rows.ensure(School, {"name": name}, multi_campus=bool(campuses))
            students = _seed_students(rows, school, slug, campuses, nicknames, admins[0])
            groups.append(students)
            _seed_catalog(rows, students, categories)
        _seed_orders(rows, groups, categories, now)
        _seed_chats(rows, groups, now)
        db.session.flush()
    except Exception:
        db.session.rollback()
        for path in rows.created_files:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                current_app.logger.exception("播种回滚后无法清理新建文件 %s", path)
        raise

    try:
        db.session.commit()
    except Exception:
        current_app.logger.warning("播种事务提交结果未知，保留本次新建的文件")
        try:
            db.session.rollback()
        except Exception:
            current_app.logger.warning("播种事务提交异常后回滚失败", exc_info=True)
        raise

    vector_started = time.perf_counter()
    vectors = None if skip_vectors else vector_service.rebuild_all()
    return {
        "tables": rows.counts,
        "vectors": vectors,
        "vector_seconds": None if skip_vectors else round(time.perf_counter() - vector_started, 3),
        "elapsed_seconds": round(time.perf_counter() - started, 3),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="离线加载校园演示数据。管理员与学生的演示密码均为 " + DEMO_PASSWORD,
    )
    parser.add_argument("--skip-vectors", action="store_true", help="只写入 MySQL 与占位图")
    args = parser.parse_args(argv)

    from src.app import create_maintenance_app
    from src.common.file_coordination import acquire_single_instance_lock

    config = get_config_class()
    lease = acquire_single_instance_lock(config.UPLOAD_DIR)
    app = create_maintenance_app(lease, config)
    with app.app_context():
        result = seed(skip_vectors=args.skip_vectors)

    print(json.dumps(result, indent=2, ensure_ascii=False))
    print(f"演示管理员 admin01 / admin02，所有演示账号初始密码 {DEMO_PASSWORD}")
    print("演示学生账号 xinghai01–05、yunshan01–05、mingde01–05")
    return int(bool(result["vectors"] and result["vectors"]["failed"]))


if __name__ == "__main__":
    raise SystemExit(main())
