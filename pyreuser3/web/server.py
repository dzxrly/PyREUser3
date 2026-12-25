"""Parse Web UI options, assemble dependencies, and run the local HTTP server."""

from __future__ import annotations

import argparse
from http.server import ThreadingHTTPServer
from typing import Sequence

from .handler import make_handler
from .jobs import JobStore
from .runners import ConversionRunners
from .settings import WebSettings


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    """Threading HTTP server variant that can immediately reuse a recently released local port.
    """

    allow_reuse_address = True


def run_server(settings: WebSettings) -> None:
    """Start the configured local Web server and block until interrupted.

    Args:
        settings (WebSettings): Web server settings.

    Returns:
        None. The method performs its documented side effect in place and raises on invalid input.
    """
    handler = make_handler(
        jobs=JobStore(max_jobs=settings.max_jobs),
        runners=ConversionRunners(),
    )

    server = ReusableThreadingHTTPServer((settings.host, settings.port), handler)
    url = f"http://{settings.host}:{settings.port}/"
    print(f"RE User3 JSON Web is running at: {url}")
    print("Select absolute paths in the Web form.")
    print("Press Ctrl+C to stop the server.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server...")
    finally:
        # Always close the server so the local port is released after shutdown.
        server.server_close()


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command line arguments for the Web server.

    Args:
        argv (Sequence[str] | None): Optional argument list; None means use the process command line.

    Returns:
        argparse.Namespace: Parsed command-line arguments for the Web server entry point.
    """
    parser = argparse.ArgumentParser(description="Start the local Vue Web UI.")
    parser.add_argument("--host", default="127.0.0.1", help="Host interface where the local Web server listens.")
    parser.add_argument("--port", type=int, default=8765, help="TCP port where the local Web server listens.")
    parser.add_argument(
        "--max-jobs",
        type=int,
        default=50,
        help="Maximum number of jobs to keep in memory.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    """Run the command entry point.

    Args:
        argv (Sequence[str] | None): Optional argument list; None means use the process command line.

    Returns:
        None. The method performs its documented side effect in place and raises on invalid input.
    """
    args = parse_args(argv)
    run_server(
        settings=WebSettings(
            host=args.host,
            port=args.port,
            max_jobs=args.max_jobs,
        )
    )
