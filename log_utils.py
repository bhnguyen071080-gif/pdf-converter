"""Nhật ký thao tác (R8): ghi vào bảng Supabase `pdf_tool_log`; lỗi mạng không làm hỏng ứng dụng.

Cấu hình trong .streamlit/secrets.toml (hoặc mục Secrets trên Streamlit Cloud):
    SUPABASE_URL = "https://xxxx.supabase.co"
    SUPABASE_KEY = "khóa anon/publishable"
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

TABLE = "pdf_tool_log"
EXTRA_COLS = ("duration_s", "method", "review_count", "auto_fixed", "form")


def write_log(url: str | None, key: str | None, file_name: str, kind: str, result: str,
              detail: dict | None = None, token: str | None = None) -> tuple[bool, str]:
    """Trả (đã ghi?, thông báo). Không ném lỗi ra ngoài."""
    if not url or not key:
        return False, "Chưa cấu hình Supabase (SUPABASE_URL / SUPABASE_KEY)"
    # Cột thật của bảng: action, file_name, page_count, status (user_id/created_at tự điền)
    row = {"action": kind, "file_name": file_name, "page_count": (detail or {}).get("pages"),
           "status": result}
    # cột đo lường (R61): thời gian xử lý, cách xử lý, số chỗ hỏi lại, số ô tự sửa, biểu mẫu nhận được
    extra = {k: (detail or {}).get(k) for k in EXTRA_COLS if (detail or {}).get(k) is not None}

    def post(body):
        req = urllib.request.Request(
            f"{url.rstrip('/')}/rest/v1/{TABLE}", data=json.dumps(body).encode("utf-8"), method="POST",
            headers={"apikey": key, "Authorization": f"Bearer {token or key}",
                     "Content-Type": "application/json", "Prefer": "return=minimal"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status in (200, 201, 204), f"HTTP {r.status}"

    try:
        return post({**row, **extra})
    except urllib.error.HTTPError as e:
        if extra and e.code == 400:  # bảng chưa có cột đo lường: ghi phần cơ bản như cũ
            try:
                return post(row)
            except Exception as e2:  # noqa: BLE001
                return False, f"Không ghi được nhật ký: {e2}"
        return False, f"Không ghi được nhật ký: {e}"
    except Exception as e:  # noqa: BLE001 - nhật ký không được làm hỏng thao tác chính
        return False, f"Không ghi được nhật ký: {e}"
