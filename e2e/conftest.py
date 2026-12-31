"""Chạy hệ thống thật (API + giao diện) trên CSDL tạm rồi thao tác bằng trình duyệt.

Dùng trình duyệt có sẵn trên máy: Edge trên Windows, Chrome ở nơi khác. Đổi bằng biến E2E_BROWSER.
Mặc định dùng SQLite. E2E_DATABASE_URL trỏ tới CSDL khác thì mọi dữ liệu trong đó SẼ BỊ XÓA.
Đặt E2E_SHOTS=<thư mục> để lưu ảnh chụp khi một ca thất bại.
"""
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
import requests
from playwright.sync_api import Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PASSWORD = "demo12345"
expect.set_options(timeout=20_000)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def stack(tmp_path_factory):
    """Trả về (địa chỉ giao diện, địa chỉ API)."""
    folder = tmp_path_factory.mktemp("e2e")
    api, ui = free_port(), free_port()
    env = {
        **os.environ, "DATABASE_URL": os.environ.get("E2E_DATABASE_URL") or f"sqlite:///{(folder / 'e2e.db').as_posix()}", "MODEL_PATH": str(folder / "model.joblib"),
        "DEMO_PASSWORD": PASSWORD, "JWT_SECRET": "khoa-chi-dung-cho-test-0123456789abcdef", "PYTHONUTF8": "1",
        "API_URL": f"http://127.0.0.1:{api}/api/v1",
    }
    python = [sys.executable, "-W", "ignore"]
    for step in (["scripts/seed_data.py", "--low-stock", "--reset"], ["-m", "backend.app.ml.train"]):
        subprocess.run([*python, *step], cwd=ROOT, env=env, check=True, stdout=subprocess.DEVNULL)
    log = open(folder / "server.log", "w", encoding="utf-8")
    services = [
        subprocess.Popen([*python, *args], cwd=ROOT, env=env, stdout=log, stderr=log) for args in (
            ["-m", "uvicorn", "backend.app.main:app", "--port", str(api)],
            ["-m", "streamlit", "run", "frontend/main.py", "--server.port", str(ui),
             "--server.address", "127.0.0.1", "--server.headless", "true"],
        )
    ]
    try:
        for port in (api, ui):
            for _ in range(120):
                try:
                    requests.get(f"http://127.0.0.1:{port}/", timeout=2)
                    break
                except requests.RequestException:
                    time.sleep(0.5)
            else:
                pytest.fail(f"Cổng {port} không khởi động được, xem {log.name}")
        yield f"http://127.0.0.1:{ui}", f"http://127.0.0.1:{api}/api/v1"
    finally:
        for p in services:
            p.terminate()
            p.wait(20)
        log.close()
    assert "Traceback" not in (folder / "server.log").read_text(encoding="utf-8"), f"Có lỗi trong {log.name}"


@pytest.fixture(scope="session")
def api(stack):
    """Đọc dữ liệu qua API bằng quyền quản lý để đối chiếu với giao diện."""
    session = requests.Session()
    token = session.post(stack[1] + "/auth/login", data={"username": "quanly", "password": PASSWORD}).json()
    session.headers["Authorization"] = f"Bearer {token['access_token']}"

    def get(path):
        res = session.get(stack[1] + path)
        res.raise_for_status()
        return res.json()

    return get


@pytest.fixture(scope="session")
def browser():
    channel = os.environ.get("E2E_BROWSER") or ("msedge" if sys.platform == "win32" else "chrome")
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=channel)
        yield browser
        browser.close()


class App:
    """Vài thao tác thường dùng trên giao diện Streamlit."""

    def __init__(self, page: Page, url: str):
        self.page, self.url, self.errors = page, url, []
        page.on("pageerror", lambda e: self.errors.append(str(e)))

    @property
    def area(self):
        """Phần đang nhìn thấy: tab đang mở, hoặc cả trang nếu trang không có tab."""
        panel = self.page.locator("[role=tabpanel]:visible")
        return panel.last if panel.count() else self.page.get_by_test_id("stMain")

    def idle(self):
        self.page.wait_for_timeout(300)
        expect(self.page.get_by_test_id("stStatusWidget")).to_have_count(0, timeout=60_000)
        self.page.wait_for_timeout(200)

    def login(self, username, password=PASSWORD):
        self.page.goto(self.url)
        self.page.get_by_label("Tên đăng nhập").fill(username)
        self.page.get_by_role("textbox", name="Mật khẩu").fill(password)
        self.page.keyboard.press("Enter")
        self.idle()
        return self

    def open(self, name):
        self.page.get_by_test_id("stSidebarNav").get_by_text(name, exact=True).click()
        expect(self.page.get_by_role("heading", level=1)).to_contain_text(name)
        self.idle()
        return self

    def tab(self, name):
        self.page.get_by_role("tab", name=name, exact=True).click()
        self.idle()

    def current_tab(self):
        return self.page.locator("[role=tab][aria-selected=true]").first.inner_text()

    def fill(self, label, value):
        box = self.area.get_by_label(label)
        box.fill(str(value))
        box.press("Tab")
        self.idle()

    def choose(self, label, option):
        self.area.get_by_role("combobox", name=re.compile(re.escape(label))).click()
        self.page.keyboard.type(option)
        self.page.get_by_role("option", name=re.compile(re.escape(option))).first.click()
        self.idle()

    def click(self, name):
        self.area.get_by_role("button", name=name, exact=True).click()
        self.idle()

    def sees(self, text):
        expect(self.page.get_by_test_id("stAlert").filter(has_text=text).first).to_be_visible()

    def healthy(self):
        assert self.page.get_by_test_id("stException").count() == 0
        assert not self.errors


@pytest.fixture
def user(stack, browser, request):
    """Mở một phiên trình duyệt riêng: user("kho") hoặc user() khi chưa đăng nhập."""
    opened = []

    def start(username=None, password=PASSWORD, **options):
        page = browser.new_context(**{"viewport": {"width": 1366, "height": 900}, **options}).new_page()
        app = App(page, stack[0])
        opened.append(app)
        return app.login(username, password) if username else app

    yield start
    folder = os.environ.get("E2E_SHOTS")
    for i, app in enumerate(opened):
        if folder and getattr(request.node, "failed", False):
            Path(folder).mkdir(parents=True, exist_ok=True)
            app.page.screenshot(path=f"{folder}/{request.node.name}_{i}.png", full_page=True)
        app.page.context.close()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item):
    report = (yield).get_result()
    if report.when == "call":
        item.failed = report.failed
