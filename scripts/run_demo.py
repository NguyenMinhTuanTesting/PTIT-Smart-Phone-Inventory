"""Chạy thử toàn bộ hệ thống bằng một lệnh, không cần Docker hay MySQL.

python scripts/run_demo.py            # lần đầu tự tạo dữ liệu và huấn luyện (khoảng 1 phút)
python scripts/run_demo.py --reset    # xóa dữ liệu demo rồi tạo lại
"""
import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "demo.db"
MODEL = ROOT / "backend/app/ml/artifacts/demo_model.joblib"


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")  # Windows mặc định cp1252, không in được tiếng Việt
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="Xóa dữ liệu demo cũ")
    parser.add_argument("--api-port", type=int, default=8000)
    parser.add_argument("--ui-port", type=int, default=8501)
    args = parser.parse_args()
    if args.reset:
        DB.unlink(missing_ok=True)
        MODEL.unlink(missing_ok=True)

    os.chdir(ROOT)
    os.environ.update(
        DATABASE_URL=f"sqlite:///{DB.as_posix()}", MODEL_PATH=str(MODEL), PYTHONUTF8="1",
        API_URL=f"http://127.0.0.1:{args.api_port}/api/v1",
    )
    default = "demo12345"
    password = os.environ.get("DEMO_PASSWORD") or dotenv_values(ROOT / ".env").get("DEMO_PASSWORD") or default
    os.environ["DEMO_PASSWORD"] = password
    python = [sys.executable, "-W", "ignore"]
    if not DB.exists():
        try:
            subprocess.run([*python, "scripts/seed_data.py", "--low-stock"], check=True)
        except BaseException:
            DB.unlink(missing_ok=True)  # không để lại CSDL tạo dở
            raise
    if not MODEL.exists():
        subprocess.run([*python, "-m", "backend.app.ml.train"], check=True)

    services = [
        subprocess.Popen([*python, "-m", "uvicorn", "backend.app.main:app", "--port", str(args.api_port)]),
        subprocess.Popen([
            *python, "-m", "streamlit", "run", "frontend/main.py",
            "--server.port", str(args.ui_port), "--server.address", "127.0.0.1", "--server.headless", "true",
        ]),
    ]
    try:
        print(f"\n>>> Mở http://127.0.0.1:{args.ui_port} và đăng nhập: quanly, kho hoặc banhang")
        print(f">>> Mật khẩu: {default if password == default else 'giá trị DEMO_PASSWORD bạn đã đặt'}. Nhấn Ctrl+C để dừng.\n")
        while all(p.poll() is None for p in services):
            time.sleep(1)
        print("Một dịch vụ đã dừng, xem lỗi ở trên (thường do cổng đang được dùng).")
    except KeyboardInterrupt:
        pass
    finally:
        for p in services:
            p.terminate()


if __name__ == "__main__":
    main()
