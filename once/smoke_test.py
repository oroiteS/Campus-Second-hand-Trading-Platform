import json
import sys

sys.path.insert(0, 'backend')

from app import create_app
from extensions import db

app = create_app('testing')
client = app.test_client()
passed, failed = [], []


def check(name, cond, detail=''):
    (passed if cond else failed).append(f'{name}{" <- " + detail if detail and not cond else ""}')


r = client.get('/health')
check('GET /health', r.status_code == 200 and r.get_json().get('status') == 'ok', f'{r.status_code} {r.get_data(as_text=True)[:100]}')

r = client.post('/api/v1/auth/register', json={
    'account': 'smoke@stu.edu', 'password': 'Password123', 'nickname': '冒烟用户',
    'campus_no': '20260999', 'campus_name': '测试大学', 'real_name': '李四'})
check('注册 201', r.status_code == 201, f'{r.status_code} {r.get_data(as_text=True)[:200]}')
body = r.get_json() or {}
check('注册返回待认证', body.get('data', {}).get('status') == '待认证')

r = client.post('/api/v1/auth/register', json={
    'account': 'smoke@stu.edu', 'password': 'Password123', 'nickname': '冒烟用户',
    'campus_no': '20260999', 'campus_name': '测试大学', 'real_name': '李四'})
check('重复注册 409 ACCOUNT_EXISTS', r.status_code == 409 and (r.get_json() or {}).get('code') == 'ACCOUNT_EXISTS', f'{r.status_code}')

r = client.post('/api/v1/auth/login', json={'account': 'smoke@stu.edu', 'password': 'Password123'})
check('登录 200', r.status_code == 200, f'{r.status_code} {r.get_data(as_text=True)[:200]}')
token = (r.get_json() or {}).get('data', {}).get('access_token')
check('返回 access_token', bool(token))

r = client.post('/api/v1/auth/login', json={'account': 'smoke@stu.edu', 'password': 'WrongPass1'})
check('错误密码 401', r.status_code == 401, f'{r.status_code}')

r = client.get('/api/v1/users/me')
check('无token访问me 401', r.status_code == 401, f'{r.status_code}')

r = client.get('/api/v1/users/me', headers={'Authorization': f'Bearer {token}'})
check('带token访问me 200', r.status_code == 200, f'{r.status_code} {r.get_data(as_text=True)[:200]}')

r = client.post('/api/v1/users/me/certification', headers={'Authorization': f'Bearer {token}'},
                json={'campus_no': '20260999', 'campus_name': '测试大学', 'real_name': '李四'})
check('认证提交 202', r.status_code == 202, f'{r.status_code} {r.get_data(as_text=True)[:200]}')

r = client.get('/api/v1/users/me', headers={'Authorization': f'Bearer {token}'})
check('认证后状态已认证', (r.get_json() or {}).get('data', {}).get('cert_status') == '已认证', r.get_data(as_text=True)[:200])

r = client.get('/api/v1/meta/enums')
check('枚举接口 200', r.status_code == 200, f'{r.status_code}')

r = client.get('/api/v1/products')
check('商品列表 200(空)', r.status_code == 200, f'{r.status_code}')

r = client.post('/api/v1/products', headers={'Authorization': f'Bearer {token}'},
                json={'title': 'iPhone 15 99新', 'description': '自用一年，功能完好', 'price': 3999,
                      'category': '数码', 'condition': '九成新', 'trade_mode': 'escrow', 'images': ['test_img_001']})
check('发布商品 201 待审核', r.status_code == 201 and (r.get_json() or {}).get('data', {}).get('status') == '待审核',
      f'{r.status_code} {r.get_data(as_text=True)[:300]}')

r = client.post('/api/v1/auth/login', json={'account': 'admin@campus.com', 'password': 'Admin123'})
admin_token = (r.get_json() or {}).get('data', {}).get('access_token')
check('管理员登录', bool(admin_token), r.get_data(as_text=True)[:200])

if admin_token:
    r = client.get('/api/v1/admin/products?status=待审核', headers={'Authorization': f'Bearer {admin_token}'})
    items = (r.get_json() or {}).get('data', {}).get('items', [])
    check('管理端待审核列表含新商品', r.status_code == 200 and len(items) == 1, f'{r.status_code} n={len(items)}')
    pid = items[0]['id'] if items else None
    if pid:
        r = client.post(f'/api/v1/admin/products/{pid}/review', headers={'Authorization': f'Bearer {admin_token}'},
                        json={'decision': 'approve'})
        check('审核通过', r.status_code == 200 and (r.get_json() or {}).get('data', {}).get('status') == '在售',
              f'{r.status_code} {r.get_data(as_text=True)[:200]}')

r = client.get('/api/v1/products?keyword=iPhone')
data = (r.get_json() or {}).get('data', {})
check('检索到已上架商品', data.get('total', 0) >= 1, json.dumps(data, ensure_ascii=False)[:200])

print(f'通过 {len(passed)}/{len(passed) + len(failed)}')
for p in passed:
    print('  PASS', p)
for f_ in failed:
    print('  FAIL', f_)
raise SystemExit(1 if failed else 0)