import ast
import os
import py_compile
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.join(ROOT, 'backend')
FRONTEND = os.path.join(ROOT, 'frontend')
API_V1 = os.path.join(BACKEND, 'api', 'v1')

INTERNAL_PKGS = {'models', 'services', 'api', 'ws', 'utils', 'middlewares', 'seeds', 'tasks'}
INTERNAL_MODS = {'config', 'extensions', 'app'}

problems = []
warnings = []


def rel(p):
    return os.path.relpath(p, ROOT)


def collect_py_files(base):
    out = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in ('__pycache__', '.venv', 'venv', 'node_modules')]
        for f in filenames:
            if f.endswith('.py'):
                out.append(os.path.join(dirpath, f))
    return out


def module_symbols(path):
    """Top-level names defined or imported in a module file."""
    with open(path, encoding='utf-8') as fh:
        tree = ast.parse(fh.read(), filename=path)
    names = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    names.add(t.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for a in node.names:
                names.add(a.asname or a.name.split('.')[0])
    return names


# ---------- 1. compile all backend python ----------
print('== [1] py_compile 后端全部 .py ==')
py_files = collect_py_files(BACKEND)
fail_cnt = 0
for f in sorted(py_files):
    try:
        with open(f, encoding='utf-8') as fh:
            ast.parse(fh.read(), filename=f)
    except SyntaxError as e:
        problems.append(f'语法错误 {rel(f)}: {e}')
        fail_cnt += 1
print(f'  共 {len(py_files)} 个文件, 失败 {fail_cnt}')

# ---------- 2. internal named-import resolution ----------
print('== [2] 后端内部具名导入解析 ==')

pkg_symbols = {}
submodule_cache = {}


def submodule_symbols(module_path):
    if module_path not in submodule_cache:
        if os.path.exists(module_path + '.py'):
            submodule_cache[module_path] = module_symbols(module_path + '.py')
        elif os.path.exists(os.path.join(module_path, '__init__.py')):
            submodule_cache[module_path] = module_symbols(os.path.join(module_path, '__init__.py'))
        else:
            submodule_cache[module_path] = None
    return submodule_cache[module_path]


def resolve_pkg_root(name):
    p = os.path.join(BACKEND, *name.split('.'))
    return p if (os.path.exists(p + '.py') or os.path.isdir(p)) else None


import_issue = 0
for f in sorted(py_files):
    with open(f, encoding='utf-8') as fh:
        tree = ast.parse(fh.read(), filename=f)
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom) or not node.module:
            continue
        root = node.module.split('.')[0]
        is_internal = root in INTERNAL_PKGS or root in INTERNAL_MODS
        if not is_internal:
            continue
        pkg_path = resolve_pkg_root(node.module)
        if pkg_path is None:
            problems.append(f'{rel(f)}: 内部模块不存在 from {node.module} import ...')
            import_issue += 1
            continue
        syms = submodule_symbols(pkg_path)
        if syms is None:
            problems.append(f'{rel(f)}: 内部模块无法解析 {node.module}')
            import_issue += 1
            continue
        for a in node.names:
            target = pkg_path
            # from pkg.sub import name, name 可能是子模块
            mod_candidate = os.path.join(pkg_path, a.name.replace('.', os.sep))
            is_submodule = os.path.exists(mod_candidate + '.py') or os.path.isdir(mod_candidate)
            if not is_submodule and a.name not in syms:
                problems.append(f'{rel(f)}: 具名导入失败 from {node.module} import {a.name}')
                import_issue += 1
print(f'  内部导入问题: {import_issue}')

# ---------- 3. backend routes ----------
print('== [3] 提取后端路由契约 ==')
backend_routes = []  # (method_set, segment_list, source)

for fname in sorted(os.listdir(API_V1)):
    if not fname.endswith('.py'):
        continue
    fpath = os.path.join(API_V1, fname)
    with open(fpath, encoding='utf-8') as fh:
        src = fh.read()
    tree = ast.parse(src, filename=fpath)
    prefix = ''
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id == 'bp':
            for kw in node.value.keywords:
                if kw.arg == 'url_prefix':
                    prefix = kw.value.value if isinstance(kw.value, ast.Constant) else ''
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            methods = None
            route_path = None
            call = dec.func
            if isinstance(dec.func, ast.Attribute):  # bp.route / bp.get / ...
                callee = dec.func.attr
                if callee == 'route':
                    methods = {'GET'}
                    for kw in dec.keywords:
                        if kw.arg == 'methods':
                            v = kw.value
                            if isinstance(v, ast.List):
                                methods = {e.value.upper() for e in v.elts if isinstance(e, ast.Constant)}
                    if dec.args:
                        route_path = dec.args[0].value
                elif callee in ('get', 'post', 'put', 'delete', 'patch'):
                    methods = {callee.upper()}
                    if dec.args:
                        route_path = dec.args[0].value
                if route_path is not None:
                    full = prefix + route_path
                    segs = [s for s in full.split('/') if s]
                    backend_routes.append((methods, segs, f'{fname}::{node.name}'))

app_py = os.path.join(BACKEND, 'app.py')
print(f'  api/v1 路由总数: {len(backend_routes)}')


def segs_match(pattern_segs, req_segs):
    if len(pattern_segs) != len(req_segs):
        return False
    for p, r in zip(pattern_segs, req_segs):
        if p.startswith('<') and p.endswith('>'):
            if p.startswith('<path:') and '/' in r:
                return False
            continue
        if p != r:
            return False
    return True


# ---------- 4. frontend api calls ----------
print('== [4] 提取前端 API 调用并交叉验证 ==')
api_js = os.path.join(FRONTEND, 'src', 'api', 'index.js')
http_js = os.path.join(FRONTEND, 'src', 'api', 'http.js')
with open(http_js, encoding='utf-8') as fh:
    http_src = fh.read()
m = re.search(r"baseURL\s*:\s*['\"]([^'\"]+)['\"]", http_src)
if not m:
    problems.append('http.js 中未找到 baseURL 配置')
    base_segs = []
else:
    base_segs = [s for s in m.group(1).split('/') if s]
    print(f'  http baseURL = {m.group(1)}')

with open(api_js, encoding='utf-8') as fh:
    api_src = fh.read()

call_re = re.compile(r"http\.(get|post|put|delete|patch)\(\s*[`'\"]([^`'\"]+)[`'\"]")
calls = call_re.findall(api_src)
print(f'  前端 API 调用总数: {len(calls)}')
unmatched = 0
for method, url in calls:
    path = re.sub(r'\$\{[^}]+\}', 'VAR', url).split('?')[0]
    req_segs = base_segs + [s for s in path.split('/') if s]
    ok = any(method.lower() in {x.lower() for x in ms} and segs_match(segs, req_segs)
             for ms, segs, _ in backend_routes)
    if not ok:
        problems.append(f'前端调用无后端路由匹配: {method.upper()} {m.group(1) if m else ""}{url}')
        unmatched += 1
print(f'  未匹配调用: {unmatched}')

# 后端路由中从未被前端调用的(信息性)
called = set()
for method, url in calls:
    path = re.sub(r'\$\{[^}]+\}', 'VAR', url).split('?')[0]
    called.add((method.lower(), tuple(s for s in path.split('/') if s)))
for ms, segs, src in backend_routes:
    hit = False
    for method, usegs in called:
        if method in {x.lower() for x in ms} and segs_match(segs, base_segs + list(usegs)):
            hit = True
            break
    if not hit:
        warnings.append(f'后端路由未被前端调用: {sorted(ms)} /{" ".join(segs)} ({src})')

# ---------- 5. frontend router component existence ----------
print('== [5] 前端路由组件文件存在性 ==')
router_js = os.path.join(FRONTEND, 'src', 'router', 'index.js')
with open(router_js, encoding='utf-8') as fh:
    rsrc = fh.read()
comp_re = re.compile(r"import\(\s*['\"]([^'\"]+)['\"]\s*\)")
missing_comp = 0
for c in set(comp_re.findall(rsrc)):
    p = os.path.normpath(os.path.join(FRONTEND, 'src', c.replace('../', '')[0:0] or c))
    # normalize relative to src/router
    p = os.path.normpath(os.path.join(FRONTEND, 'src', 'router', c))
    if not os.path.exists(p):
        problems.append(f'路由组件不存在: {c} -> {rel(p)}')
        missing_comp += 1
print(f'  缺失组件: {missing_comp}')

# ---------- summary ----------
print()
print('========== 验收结果 ==========')
if warnings:
    print(f'提示 ({len(warnings)}):')
    for w in warnings:
        print('  [WARN]', w)
if problems:
    print(f'问题 ({len(problems)}):')
    for p in problems:
        print('  [FAIL]', p)
    sys.exit(1)
print('全部静态验收检查通过 ✓')