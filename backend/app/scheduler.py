"""Tác vụ định kỳ, chạy thành tiến trình riêng: python -m backend.app.scheduler

- 23:00 hằng ngày: ghi dự báo 7 ngày tới, kiểm tra sai số và huấn luyện lại nếu sai số tăng.
- 02:00 Chủ nhật: huấn luyện lại mô hình.
Chạy ngay một lần rồi thoát: python -m backend.app.scheduler --once
"""
import argparse
import logging

from apscheduler.schedulers.blocking import BlockingScheduler

from .core.database import SessionLocal
from .ml.train import train_and_evaluate
from .services.replenishment_service import forecast_accuracy, log_forecasts

logger = logging.getLogger("scheduler")


def daily_job():
    with SessionLocal() as db:
        report = forecast_accuracy(db)
        if report["drift"]:
            logger.warning(
                "Sai số thực tế %.2f vượt ngưỡng (lúc kiểm thử %.2f), huấn luyện lại mô hình",
                report["live_mae"], report["expected_mae"],
            )
            train_and_evaluate(db, verbose=False)
        count = log_forecasts(db)
        db.commit()
        logger.info("Đã ghi dự báo cho %d SKU", count)


def weekly_job():
    with SessionLocal() as db:
        run = train_and_evaluate(db, verbose=False)
        logger.info("Đã huấn luyện lại: %s, R2 = %.3f", run.model_name, run.r2)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--once", action="store_true", help="Chạy tác vụ hằng ngày một lần rồi thoát")
    if parser.parse_args().once:
        daily_job()
    else:
        scheduler = BlockingScheduler()
        scheduler.add_job(daily_job, "cron", hour=23, minute=0, misfire_grace_time=3600)
        scheduler.add_job(weekly_job, "cron", day_of_week="sun", hour=2, misfire_grace_time=3600)
        logger.info("Bộ lập lịch đang chạy, nhấn Ctrl+C để dừng")
        scheduler.start()
