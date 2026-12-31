"""Kiểu dữ liệu dùng chung. Số vượt cỡ cột trong CSDL phải bị chặn ở đây, nếu không sẽ thành lỗi 500."""
from typing import Annotated

from pydantic import Field, StringConstraints

MAX_INT = 2**31 - 1
MAX_PRICE = 10_000_000_000  # 10 tỷ đồng một máy

Id = Annotated[int, Field(gt=0, le=MAX_INT)]
Price = Annotated[float, Field(ge=1, le=MAX_PRICE, allow_inf_nan=False)]


def Text(max_length: int):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length)]
