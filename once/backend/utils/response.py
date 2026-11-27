from flask import jsonify


def success(data=None, status_code=200):
    return jsonify({"status": "success", "data": data}), status_code


def fail(code, message, status_code=400, extra=None):
    body = {"status": "fail", "code": code, "message": message}
    if extra:
        body.update(extra)
    return jsonify(body), status_code


def error(code, message, status_code=500):
    return jsonify({"status": "error", "code": code, "message": message}), status_code