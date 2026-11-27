from functools import wraps
from flask import request
from flask_jwt_extended import verify_jwt_in_request, get_jwt_identity
from models import User
from utils.errors import ERR_FORBIDDEN, ERR_NOT_CERTIFIED, ERR_ACCOUNT_BANNED


def get_current_user() -> User:
    identity = get_jwt_identity()
    if identity is None:
        raise ERR_FORBIDDEN("未登录")
    user = User.query.get(identity)
    if user is None:
        raise ERR_FORBIDDEN("用户不存在")
    if user.account_status == "禁用":
        raise ERR_ACCOUNT_BANNED()
    return user


def _optional_paren(decorator):
    def outer(fn=None):
        if fn is None:
            return decorator
        return decorator(fn)

    return outer


@_optional_paren
def jwt_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        verify_jwt_in_request()
        request.current_user = get_current_user()
        return fn(*args, **kwargs)

    return wrapper


@_optional_paren
def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        verify_jwt_in_request()
        user = get_current_user()
        if user.role != "admin":
            raise ERR_FORBIDDEN("无权限访问，仅管理员可操作")
        request.current_user = user
        return fn(*args, **kwargs)

    return wrapper


@_optional_paren
def cert_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        verify_jwt_in_request()
        user = get_current_user()
        if user.cert_status != "已认证":
            raise ERR_NOT_CERTIFIED()
        if user.credit_level == "待提升":
            from utils.errors import ERR_CREDIT_BLOCKED
            raise ERR_CREDIT_BLOCKED()
        request.current_user = user
        return fn(*args, **kwargs)

    return wrapper