from utils.enums import credit_level_of

USER_ACCOUNT = "test@stu.edu"
USER_PASSWORD = "Password123"
USER_CAMPUS_NO = "20260001"


def register_user(client, campus_no=USER_CAMPUS_NO, account=USER_ACCOUNT):
    return client.post(
        "/api/v1/auth/register",
        json={
            "account": account,
            "password": USER_PASSWORD,
            "nickname": "测试用户",
            "campus_no": campus_no,
            "campus_name": "测试大学",
            "real_name": "张三",
        },
    )


def login_user(client, account=USER_ACCOUNT, password=USER_PASSWORD):
    return client.post("/api/v1/auth/login", json={"account": account, "password": password})


def certify(client, token):
    return client.post(
        "/api/v1/users/me/certification",
        headers={"Authorization": f"Bearer {token}"},
        json={"campus_no": USER_CAMPUS_NO, "campus_name": "测试大学", "real_name": "张三"},
    )


def test_register_and_duplicate(client):
    resp = register_user(client)
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["status"] == "success"
    assert body["data"]["status"] == "待认证"
    resp2 = register_user(client)
    assert resp2.status_code == 409
    assert resp2.get_json()["code"] == "ACCOUNT_EXISTS"


def test_login_lock_after_failures(client):
    register_user(client)
    for _ in range(5):
        resp = client.post("/api/v1/auth/login", json={"account": USER_ACCOUNT, "password": "WrongPass1"})
    assert resp.status_code == 401
    resp_locked = client.post("/api/v1/auth/login", json={"account": USER_ACCOUNT, "password": USER_PASSWORD})
    assert resp_locked.status_code == 423
    assert resp_locked.get_json()["code"] == "ACCOUNT_LOCKED"


def test_certification_flow(client):
    register_user(client)
    r = login_user(client)
    token = r.get_json()["data"]["access_token"]
    resp = certify(client, token)
    assert resp.status_code == 202
    me = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})
    assert me.get_json()["data"]["cert_status"] == "已认证"


def test_credit_level_mapping():
    assert credit_level_of(160) == "优秀"
    assert credit_level_of(120) == "良好"
    assert credit_level_of(80) == "一般"
    assert credit_level_of(30) == "待提升"