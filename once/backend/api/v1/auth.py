from datetime import timedelta
from flask import Blueprint, request, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from flask_jwt_extended import create_access_token, create_refresh_token, jwt_required, get_jwt_identity, get_jwt
from extensions import db
from models import User, Certification
from schemas import RegisterSchema, LoginSchema
from utils.errors import ERR_ACCOUNT_EXISTS, ERR_BAD_CREDENTIALS, ERR_ACCOUNT_LOCKED, ERR_ACCOUNT_BANNED, ERR_VALIDATION
from utils.response import success, fail
from services.campus_auth_service import campus_auth
from utils import enums
from utils.times import utcnow

bp = Blueprint("auth", __name__, url_prefix="/api/v1/auth")


@bp.post("/register")
def register():
    schema = RegisterSchema()
    data = schema.load(request.get_json())
    if User.query.filter_by(account=data["account"]).first():
        raise ERR_ACCOUNT_EXISTS()
    user = User(
        account=data["account"],
        password_hash=generate_password_hash(data["password"]),
        nickname=data["nickname"],
        campus_no=data["campus_no"],
        campus_name=data["campus_name"],
        real_name=data["real_name"],
        avatar_url=data.get("avatar_url"),
        cert_status="待认证",
        credit_score=100,
        credit_level=enums.credit_level_of(100),
    )
    db.session.add(user)
    db.session.flush()
    db.session.add(Certification(user_id=user.id, campus_no=data["campus_no"], campus_name=data["campus_name"], real_name=data["real_name"], status="审核中"))
    db.session.commit()
    return success({"user_id": user.id, "status": user.cert_status}, 201)


@bp.post("/login")
def login():
    schema = LoginSchema()
    data = schema.load(request.get_json())
    user = User.query.filter_by(account=data["account"]).first()
    now = utcnow()
    if user is not None and user.lock_until and user.lock_until > now:
        raise ERR_ACCOUNT_LOCKED(user.lock_until)
    if user is None or not check_password_hash(user.password_hash, data["password"]):
        if user is not None:
            user.fail_count = (user.fail_count or 0) + 1
            if user.fail_count >= 5:
                user.lock_until = now + timedelta(minutes=15)
                user.account_status = "锁定"
                user.fail_count = 0
            db.session.commit()
        raise ERR_BAD_CREDENTIALS()
    if user.account_status == "禁用":
        raise ERR_ACCOUNT_BANNED()
    if user.account_status == "锁定":
        user.account_status = "正常"
    user.fail_count = 0
    user.lock_until = None
    db.session.commit()
    access = create_access_token(identity=str(user.id), additional_claims={"role": user.role})
    refresh = create_refresh_token(identity=str(user.id), additional_claims={"role": user.role})
    return success({
        "access_token": access,
        "refresh_token": refresh,
        "user": user.to_brief(),
        "role": user.role,
    })


@bp.post("/refresh")
@jwt_required()
def refresh():
    identity = get_jwt_identity()
    user = User.query.get(int(identity))
    access = create_access_token(identity=identity, additional_claims={"role": user.role})
    return success({"access_token": access})


@bp.post("/logout")
@jwt_required()
def logout():
    return success({"result": "ok"})