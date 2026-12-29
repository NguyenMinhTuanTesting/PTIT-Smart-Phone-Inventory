import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, RegressorMixin, clone


class MovingAverage(RegressorMixin, BaseEstimator):
    """Phương pháp cơ sở: lấy luôn trung bình trượt làm dự báo."""

    def __init__(self, column="rolling_mean_7d"):
        self.column = column

    def fit(self, X, y):
        self.fitted_ = True
        return self

    def predict(self, X):
        return X[self.column].to_numpy(dtype=float)


class SeasonalBlend(RegressorMixin, BaseEstimator):
    """Kết hợp mô hình học máy với trung bình trượt 7 ngày.

    Trọng số được chọn riêng cho ngày thường và đợt cao điểm, trên 20% dữ liệu cuối của
    tập huấn luyện. Yêu cầu các dòng của X được sắp theo thời gian.
    """

    def __init__(self, base):
        self.base = base

    def fit(self, X, y):
        y = np.asarray(y, dtype=float)
        cut = int(len(X) * 0.8)
        model = clone(self.base).fit(X.iloc[:cut], y[:cut])
        valid, target = X.iloc[cut:], y[cut:]
        ml, average = model.predict(valid), valid["rolling_mean_7d"].to_numpy()
        flag = valid["is_holiday_or_campaign"].to_numpy()
        self.weights_ = {}
        for value in (0, 1):
            mask = flag == value
            grid = np.linspace(0, 1, 11)
            errors = [np.mean((target - w * ml - (1 - w) * average)[mask] ** 2) for w in grid] if mask.any() else []
            self.weights_[value] = float(grid[int(np.argmin(errors))]) if errors else 1.0
        self.model_ = clone(self.base).fit(X, y)
        return self

    def predict(self, X: pd.DataFrame):
        w = X["is_holiday_or_campaign"].map(self.weights_).to_numpy(dtype=float)
        return w * self.model_.predict(X) + (1 - w) * X["rolling_mean_7d"].to_numpy()


class TrendCorrection(RegressorMixin, BaseEstimator):
    """Lấy trung bình trượt 7 ngày làm nền, mô hình học máy chỉ học phần chênh lệch.

    Ngày thường chênh lệch gần 0 nên dự báo ổn định như trung bình trượt; khi vào hoặc ra
    khỏi mùa cao điểm, mô hình học máy bổ sung phần tăng giảm mà trung bình trượt bỏ lỡ.
    """

    def __init__(self, base):
        self.base = base

    def fit(self, X, y):
        self.model_ = clone(self.base).fit(X, np.asarray(y, dtype=float) - X["rolling_mean_7d"].to_numpy())
        return self

    def predict(self, X):
        return np.maximum(X["rolling_mean_7d"].to_numpy() + self.model_.predict(X), 0.0)
