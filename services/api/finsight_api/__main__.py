"""Run the API with uvicorn on CPU: `python -m finsight_api [--host H] [--port P] [--workers N]`.

`services/api/start.sh` sets PYTHONPATH and is the documented way to start the server.
Defaults come from FINSIGHT_API_HOST (127.0.0.1), FINSIGHT_API_PORT (8000) and
FINSIGHT_API_WORKERS (1). Each worker process loads its own copy of the risk context.

Unless already set, GPUs are hidden (inference is CPU-only) and OpenMP uses one thread per
request: each request predicts 7 rows, and the default all-core OpenMP team only adds tail
latency (p95 38 ms -> 8 ms on the dev machine). Scale throughput with --workers instead.
"""

import argparse
import copy
import os


def main(argv: list[str] | None = None) -> None:
    """Parse arguments and serve `finsight_api.app:app`."""
    os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    import uvicorn
    from uvicorn.config import LOGGING_CONFIG

    parser = argparse.ArgumentParser(description="FinSight payment-risk API (CPU inference)")
    parser.add_argument("--host", default=os.environ.get("FINSIGHT_API_HOST", "127.0.0.1"))
    parser.add_argument(
        "--port", type=int, default=int(os.environ.get("FINSIGHT_API_PORT", "8000"))
    )
    parser.add_argument(
        "--workers", type=int, default=int(os.environ.get("FINSIGHT_API_WORKERS", "1"))
    )
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error("--workers must be >= 1")

    log_config = copy.deepcopy(LOGGING_CONFIG)
    log_config["loggers"]["finsight_api"] = {
        "handlers": ["default"],
        "level": "INFO",
        "propagate": False,
    }
    uvicorn.run(
        "finsight_api.app:app",
        host=args.host,
        port=args.port,
        workers=args.workers,
        log_config=log_config,
    )


if __name__ == "__main__":
    main()
