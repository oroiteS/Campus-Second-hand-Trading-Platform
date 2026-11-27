import json
import logging
from datetime import datetime, timezone


class JsonFormatter(logging.Formatter):
    def format(self, record):
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        if hasattr(record, "operator"):
            payload["operator"] = record.operator
        if hasattr(record, "obj"):
            payload["obj"] = record.obj
        if hasattr(record, "result"):
            payload["result"] = record.result
        return json.dumps(payload, ensure_ascii=False)


def get_logger(name="campus_market"):
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger


def log_action(operator, action, target_type, target_id, result="ok", **extra):
    logger = get_logger("audit")
    extra_record = logging.makeLogRecord(
        {"msg": action, "levelno": logging.INFO, "levelname": "INFO",
         "operator": operator, "obj": {"target_type": target_type, "target_id": target_id}, "result": result}
    )
    for k, v in extra.items():
        setattr(extra_record, k, v)
    logger.handle(extra_record)