"""微信小程序版后端启动入口。

监听 0.0.0.0，启动时直接打印手机端该填的局域网地址。
用法：python run_mp.py            # 默认 5001（5000 留给网页版 run_app.py）
      python run_mp.py --port 8000 --debug
"""

from __future__ import annotations

import argparse
import socket

from app import create_app

DEFAULT_PORT = 5001  # 与 miniprogram/pages 及 utils/api.js 的默认地址保持一致


def lan_ip() -> str:
    """取本机对外可用的局域网 IP（不会真的发包）。"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        sock.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="中药饮片识别 · 微信小程序后端")
    parser.add_argument("--weights", default=None, help="权重文件路径，默认自动查找")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    app = create_app(weights=args.weights)
    ip = lan_ip()

    print("=" * 62)
    print("  中药饮片识别 · 微信小程序后端")
    print(f"  服务已启动，监听 0.0.0.0:{args.port}")
    print(f"  电脑浏览器 : http://127.0.0.1:{args.port}")
    print(f"  小程序填写 : http://{ip}:{args.port}")
    print("  （手机与电脑需能互相访问：同一 Wi-Fi，或电脑连手机热点）")
    print()
    print("  真机调试三件事：")
    print("   1. 手机上打开小程序 → 右上角「···」→「开发调试」打开")
    print(f"   2. 地址就是上面那行 http://{ip}:{args.port}")
    print("      换网络后执行 py scripts/update_lan_ip.py 可自动改 miniprogram/config.js")
    print("   3. Windows 防火墙放行该端口（管理员执行一次）：")
    print(f"      netsh advfirewall firewall add rule name=\"herb-mp-{args.port}\" "
          f"dir=in action=allow protocol=TCP localport={args.port}")
    print("=" * 62)

    app.run(host="0.0.0.0", port=args.port, debug=args.debug, threaded=True)


if __name__ == "__main__":
    main()
