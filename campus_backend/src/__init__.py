"""campus_backend 源码包。

分层与依赖方向（flask-backend 规范，单向）：
main → app → router → routes → services → model；common/ 为横切件，
只被 router/routes/services 引用，不反向依赖。
"""

import sys
from importlib.util import find_spec, module_from_spec

from src.config import Config

# ORM 在类定义时绑定表名与外键。由包入口在执行模型模块前注入前缀，
# 使应用、服务和 Alembic 无论从哪个入口导入，都共用同一份模型声明。
_model_spec = find_spec(f"{__name__}.model")
model = module_from_spec(_model_spec)
model._TABLE_PREFIX = Config.DB_TABLE_PREFIX
sys.modules[_model_spec.name] = model
try:
    _model_spec.loader.exec_module(model)
except BaseException:
    del sys.modules[_model_spec.name]
    raise
