class AppError(Exception):
    """Lỗi nghiệp vụ có thông báo an toàn để hiển thị cho người dùng."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class NotFound(AppError):
    def __init__(self, message: str):
        super().__init__(message, 404)


class Conflict(AppError):
    def __init__(self, message: str):
        super().__init__(message, 409)
