from flask import Blueprint
from utils.enums import enums_dict
from utils.response import success

bp = Blueprint("meta", __name__, url_prefix="/api/v1/meta")


@bp.get("/enums")
def enums():
    return success(enums_dict())