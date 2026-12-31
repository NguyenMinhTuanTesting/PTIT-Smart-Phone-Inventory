import sys
import os
import time

# Add the parent directory to sys.path so we can import from backend
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
sys.path.append(project_root)

from backend.app.core.config import settings
from sqlalchemy import create_engine, text

def check_connection():
    engine = create_engine(settings.db_url)
    print(f"Testing connection to: {engine.url.render_as_string(hide_password=True)}")
    max_retries = 30
    for i in range(max_retries):
        try:
            with engine.connect() as connection:
                result = connection.execute(text("SELECT 1"))
                print("Successfully connected to the database!")
                print(f"Result: {result.scalar()}")
                return
        except Exception as e:
            # Sai mật khẩu, thiếu quyền hoặc sai tên CSDL: chờ thêm cũng không khác đi
            code = getattr(getattr(e, "orig", None), "args", [None])[0]
            if code in (1044, 1045, 1049):
                sys.exit(f"Không vào được CSDL, hãy xem lại MYSQL_* trong .env: {e.orig.args[1]}")
            print(f"Attempt {i+1}/{max_retries} failed. Retrying in 2 seconds...")
            time.sleep(2)
    
    print("Failed to connect to the database after multiple attempts.")
    sys.exit(1)

if __name__ == "__main__":
    check_connection()
