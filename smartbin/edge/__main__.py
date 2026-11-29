"""Chạy nút biên: `python -m edge serve` hoặc `python -m edge measure`."""

from __future__ import annotations

import argparse
import signal
import sys
import threading
from pathlib import Path

from edge.node import EdgeNode


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--broker", default="192.168.1.12")
    common.add_argument("--port", type=int, default=1883)
    common.add_argument("--qos", type=int, choices=(0, 1), default=0)
    common.add_argument("--distance-m", type=float, default=None)
    common.add_argument("--ack-timeout-ms", type=int, default=2000)
    common.add_argument("--debounce-ms", type=int, default=400)
    common.add_argument("--iface", default="wlo1")
    common.add_argument("--data-dir", default="data")
    common.add_argument("--http-port", type=int, default=8090)
    common.add_argument("--logger-url", default="http://127.0.0.1:8080")
    common.add_argument("--camera-stream", default="http://192.168.1.7:81/stream")

    parser = argparse.ArgumentParser(description="Nút biên smartbin")
    sub = parser.add_subparsers(dest="cmd", required=True)

    serve = sub.add_parser("serve", parents=[common], help="Nhận lệnh cục bộ và trang camera")
    serve.add_argument("--run-id", default="interactive")
    measure = sub.add_parser("measure", parents=[common], help="Phát N bản tin, chu kỳ cố định")
    measure.add_argument("--run-id", required=True)
    measure.add_argument("--count", type=int, default=100)
    measure.add_argument("--interval", type=float, default=1.0)
    measure.add_argument("--waste", default="rotate")
    return parser


def make_node(args: argparse.Namespace) -> EdgeNode:
    return EdgeNode(
        broker=args.broker,
        port=args.port,
        qos=args.qos,
        run_id=args.run_id,
        distance_m=args.distance_m,
        ack_timeout_ms=args.ack_timeout_ms,
        debounce_ms=args.debounce_ms,
        iface=args.iface,
        data_dir=Path(args.data_dir),
        http_port=args.http_port,
        logger_url=args.logger_url,
        camera_stream=args.camera_stream,
    )


def _stdin_loop(node: EdgeNode) -> None:
    print("Lenh: huu_co, tai_che, khac, alarm, full, available. Ctrl-D de thoat.", flush=True)
    for line in sys.stdin:
        command = line.strip().lower()
        if not command:
            continue
        result = node.handle_command(command)
        print(
            f"{result['reason']} lcd={result['lcd1'].strip()}|{result['lcd2'].strip()} coi={result['buzzer']}",
            flush=True,
        )


def main() -> None:
    args = build_parser().parse_args()
    if args.cmd == "measure" and args.distance_m is None:
        raise SystemExit("measure can --distance-m (2, 5, 10 hoac 15)")
    node = make_node(args)

    def _stop(*_args: object) -> None:
        node.close()
        raise SystemExit(0)

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    node.start()
    if args.cmd == "serve":
        node._announce_session()
        threading.Thread(target=_stdin_loop, args=(node,), name="edge-stdin", daemon=True).start()
        signal.pause()
    else:
        if not node.wait_connected(20):
            node.close()
            raise SystemExit("khong noi duoc broker trong 20 giay")
        node.run_measure(args.count, args.interval, args.waste)
        node.wait_pending(node.ack_timeout_s + 0.5)
        node.close()


if __name__ == "__main__":
    main()
