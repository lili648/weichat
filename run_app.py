"""启动演示界面：`python run_app.py`。

默认监听 0.0.0.0，电脑用 http://127.0.0.1:5000 打开，
同一 Wi-Fi 下的手机用启动日志里打印的局域网地址打开。
只想本机访问可加 `--host 127.0.0.1`。

`use_reloader=False` 是故意的：debug 自动重载会把模型加载两遍，显存直接翻倍。
"""

import argparse
import socket

from app import create_app
from app.infer import ModelNotReady


def lan_ips():
    """尽力收集本机局域网 IPv4，用于提示手机访问地址。"""
    ips = set()
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(("8.8.8.8", 80))
            ips.add(sock.getsockname()[0])
        finally:
            sock.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127.") and not ip.startswith("169.254."):
                ips.add(ip)
    except OSError:
        pass
    return sorted(ips)


def main():
    parser = argparse.ArgumentParser(description="中药饮片识别演示界面")
    parser.add_argument("--weights", default=None, help="默认 runs/resnet18/best.pth")
    parser.add_argument("--host", default="0.0.0.0", help="默认 0.0.0.0（允许手机访问）")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    app = create_app(weights=args.weights)
    predictor = app.extensions["predictor"]
    try:
        predictor.load()
        status = predictor.status()
        print(f"模型已加载 {status['weights']} · epoch {status['epoch']} · {status['device']}")
    except ModelNotReady as exc:
        print(f"警告：{exc}。页面仍可打开，但识别会返回错误提示。")

    print(f"电脑访问 http://127.0.0.1:{args.port}")
    if args.host == "0.0.0.0":
        for ip in lan_ips():
            print(f"手机访问 http://{ip}:{args.port}   (需与电脑同一 Wi-Fi)")
    else:
        print(f"界面地址 http://{args.host}:{args.port}")
    print("Ctrl+C 退出")

    app.run(host=args.host, port=args.port, debug=args.debug, use_reloader=False, threaded=True)


if __name__ == "__main__":
    main()
