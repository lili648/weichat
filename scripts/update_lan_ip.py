"""把本机当前的局域网 IP 写进 miniprogram/config.js。

换 Wi-Fi / 换网线 / 重启路由后，电脑 IP 会变，手机就连不上了。
在后端那台电脑上执行一次即可：

    py scripts/update_lan_ip.py

只依赖标准库，不需要装 torch/flask。
"""

from __future__ import annotations

import re
import socket
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "miniprogram" / "config.js"
DEFAULT_PORT = 5001


def lan_ip() -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def main() -> None:
    port = DEFAULT_PORT
    if CONFIG.exists():
        match = re.search(r"LAN_BASE:\s*'http://[^:']+:(\d+)'", CONFIG.read_text(encoding="utf-8"))
        if match:
            port = int(match.group(1))

    ip = lan_ip()
    url = f"http://{ip}:{port}"
    content = (
        "// config.js —— 真机调试唯一需要改的地方：跑 Flask 的那台电脑的局域网地址\n"
        "//\n"
        "// 本文件由 scripts/update_lan_ip.py 自动生成，也可以手动改。\n"
        "// 换 Wi-Fi / 换网线 / 重启路由后 IP 会变，重新执行：\n"
        "//     py scripts/update_lan_ip.py\n"
        "// 模拟器不受影响，仍用 127.0.0.1。\n"
        "//\n"
        "// 注意：手机和电脑必须能互相访问（同一 Wi-Fi，或电脑连手机热点）。\n"
        "module.exports = {\n"
        f"  LAN_BASE: '{url}'\n"
        "}\n"
    )
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(content, encoding="utf-8")

    print(f"已写入 {CONFIG}")
    print(f"  LAN_BASE = {url}")
    if ip.startswith(("192.168.", "10.", "172.")):
        print("提示：在手机浏览器里打开上面的地址，能看到 JSON 就说明手机能连到电脑。")
    else:
        print("警告：没取到局域网 IP，请手动改 miniprogram/config.js。")


if __name__ == "__main__":
    main()
