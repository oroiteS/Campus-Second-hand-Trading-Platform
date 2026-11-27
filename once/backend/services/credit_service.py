from extensions import db
from models import User, CreditRecord
from utils import enums


def apply_delta(user_id: int, delta: int, reason: str, ref_type: str = None, ref_id: int = None):
    user = User.query.get(user_id)
    if user is None:
        return
    record = CreditRecord(user_id=user_id, delta=delta, reason=reason, ref_type=ref_type, ref_id=ref_id)
    db.session.add(record)
    user.credit_score = (user.credit_score or 100) + delta
    user.credit_level = enums.credit_level_of(user.credit_score)
    return record