"""Giữ app Streamlit luôn thức: mở trang như một người dùng thật; nếu app đang ngủ thì bấm nút đánh thức.
Chạy bởi GitHub Actions (miễn phí). Thoát mã 0 khi app đã hiện giao diện; mã 1 nếu không lên được."""
import sys
import time

from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "https://pdf-tan-vu-cong-cu.streamlit.app/"
MARK = "Công cụ PDF"             # chữ xuất hiện khi app đã chạy (tiêu đề trang)
WAKE = "get this app back up"    # nút trên trang "app đang ngủ"
LIMIT = 12 * 60                  # chờ tối đa 12 phút (đánh thức ngủ lâu ≈ 6 phút)


def app_text(page) -> str:
    """Gộp chữ của trang chính và mọi khung con (Streamlit chạy app trong iframe)."""
    out = []
    for fr in page.frames:
        try:
            out.append(fr.inner_text("body", timeout=3000))
        except Exception:
            pass
    return "\n".join(out)


def main() -> int:
    with sync_playwright() as p:
        br = p.chromium.launch()
        page = br.new_page(viewport={"width": 1280, "height": 900})
        t0 = time.time()
        page.goto(URL, wait_until="domcontentloaded", timeout=120000)
        clicked = False
        while time.time() - t0 < LIMIT:
            txt = app_text(page)
            if MARK in txt:
                print(f"OK: app đã chạy sau {int(time.time() - t0)} giây" + (" (đã bấm đánh thức)" if clicked else " (đang thức sẵn)"))
                time.sleep(20)  # giữ kết nối vài giây để được tính là có người dùng
                br.close()
                return 0
            if WAKE in txt and not clicked:
                for fr in page.frames:
                    try:
                        fr.get_by_text("Yes, get this app back up", exact=False).first.click(timeout=3000)
                        clicked = True
                        print("Đã bấm nút đánh thức")
                        break
                    except Exception:
                        pass
            time.sleep(5)
        print("LỖI: quá 12 phút app chưa lên. Chữ hiện tại:\n" + app_text(page)[:500])
        br.close()
        return 1


if __name__ == "__main__":
    sys.exit(main())
