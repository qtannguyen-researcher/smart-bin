"""Chạy logger: `python -m logger`."""

from __future__ import annotations

import argparse
import signal
from pathlib import Path

from logger.service import LoggerService


def main() -> None:
    parser = argparse.ArgumentParser(description="Logger smartbin")
    parser.add_argument("--broker", default="192.168.1.12")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--run-id", default="interactive")
    parser.add_argument("--distance-m", type=float, default=None)
    parser.add_argument("--qos", type=int, choices=(0, 1), default=0)
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--listen", default="0.0.0.0")
    parser.add_argument("--http-port", type=int, default=8080)
    args = parser.parse_args()

    service = LoggerService(
        broker=args.broker,
        port=args.port,
        run_id=args.run_id,
        distance_m=args.distance_m,
        qos=args.qos,
        data_dir=Path(args.data_dir),
        http_host=args.listen,
        http_port=args.http_port,
    )

    def _stop(*_args: object) -> None:
        service.close()
        raise SystemExit(0)

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    service.start()


if __name__ == "__main__":
    main()
