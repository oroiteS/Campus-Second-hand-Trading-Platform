import json
from extensions import db
from models import AdminLog
from utils.logger import log_action


def record(operator_id, operator_name, action, target_type, target_id, detail):
    detail_json = json.dumps(detail, ensure_ascii=False)
    log = AdminLog(admin_id=operator_id, action=action, target_type=target_type, target_id=target_id, detail=detail_json)
    db.session.add(log)
    log_action(operator_name, action, target_type, target_id, "ok")
    return log