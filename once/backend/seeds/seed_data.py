from werkzeug.security import generate_password_hash
from extensions import db
from models import User, SensitiveWord

SENSITIVE_WORDS = [
    {"word": "代考", "category": "product", "action": "block"},
    {"word": "论文代写", "category": "product", "action": "block"},
    {"word": "违禁品", "category": "product", "action": "block"},
    {"word": "赝品", "category": "product", "action": "block"},
    {"word": "赌博", "category": "chat", "action": "block"},
    {"word": "攻击", "category": "chat", "action": "block"},
    {"word": "骗子", "category": "chat", "action": "block"},
    {"word": "加微信", "category": "chat", "action": "warn"},
    {"word": "先付款", "category": "chat", "action": "warn"},
    {"word": "私下交易", "category": "chat", "action": "warn"},
]

ADMIN_ACCOUNT = {
    "account": "admin@campus.com",
    "password": "Admin123",
    "nickname": "平台管理员",
    "campus_no": "ADMIN001",
    "campus_name": "校园管理",
    "real_name": "平台管理员",
    "role": "admin",
    "cert_status": "已认证",
}


def run_seed():
    if User.query.filter_by(account=ADMIN_ACCOUNT["account"]).first() is None:
        admin = User(
            account=ADMIN_ACCOUNT["account"],
            password_hash=generate_password_hash(ADMIN_ACCOUNT["password"]),
            nickname=ADMIN_ACCOUNT["nickname"],
            campus_no=ADMIN_ACCOUNT["campus_no"],
            campus_name=ADMIN_ACCOUNT["campus_name"],
            real_name=ADMIN_ACCOUNT["real_name"],
            role=ADMIN_ACCOUNT["role"],
            cert_status=ADMIN_ACCOUNT["cert_status"],
        )
        db.session.add(admin)

    for item in SENSITIVE_WORDS:
        if SensitiveWord.query.filter_by(word=item["word"]).first() is None:
            db.session.add(SensitiveWord(**item))

    db.session.commit()