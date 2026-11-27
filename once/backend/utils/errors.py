class BizError(Exception):
    def __init__(self, code: str, message: str, http_status: int = 400, extra: dict | None = None):
        self.code = code
        self.message = message
        self.http_status = http_status
        self.extra = extra or {}
        super().__init__(message)


ERR_ACCOUNT_EXISTS = lambda: BizError("ACCOUNT_EXISTS", "该账号已注册", 409)
ERR_ACCOUNT_NOT_EXIST = lambda: BizError("ACCOUNT_NOT_EXIST", "账号或密码错误", 401)
ERR_BAD_CREDENTIALS = lambda: BizError("BAD_CREDENTIALS", "账号或密码错误", 401)
ERR_ACCOUNT_LOCKED = lambda lock_until: BizError("ACCOUNT_LOCKED", "账号已锁定，请稍后重试", 423, {"lock_until": str(lock_until)})
ERR_ACCOUNT_BANNED = lambda: BizError("ACCOUNT_BANNED", "账号已被禁用，请联系平台", 403)
ERR_CREDIT_BLOCKED = lambda: BizError("CREDIT_BLOCKED", "信用等级不足，无法执行该操作", 403)
ERR_NOT_CERTIFIED = lambda: BizError("NOT_CERTIFIED", "请先完成校园身份认证", 403)
ERR_FORBIDDEN = lambda msg="无权访问该资源": BizError("FORBIDDEN", msg, 403)
ERR_NOT_FOUND = lambda msg="资源不存在": BizError("NOT_FOUND", msg, 404)
ERR_FORBIDDEN_ITEM = lambda reason="含有违禁内容": BizError("FORBIDDEN_ITEM", f"发布内容被拦截：{reason}", 422, {"reason": reason})
ERR_SENSITIVE_WORD = lambda: BizError("SENSITIVE_WORD", "消息含有违禁内容，已被拦截", 422)
ERR_PEER_BANNED = lambda: BizError("PEER_BANNED", "该用户涉嫌违规，无法发送消息", 403)
ERR_PRODUCT_ALREADY_ORDERED = lambda: BizError("PRODUCT_ALREADY_ORDERED", "该商品已有买家下单", 409)
ERR_ALREADY_HANDLED = lambda: BizError("ALREADY_HANDLED", "该对象已被其他管理员处理", 409)
ERR_INVALID_STATE = lambda msg="当前状态不允许该操作": BizError("INVALID_STATE", msg, 409)
ERR_CANNOT_OFF_SHELF = lambda: BizError("CANNOT_OFF_SHELF", "该商品存在进行中的订单，禁止下架", 409)
ERR_EVALUATION_EXPIRED = lambda: BizError("EVALUATION_EXPIRED", "评价已超时关闭", 410)
ERR_VALIDATION = lambda errors: BizError("VALIDATION_ERROR", "参数校验失败", 422, {"errors": errors})