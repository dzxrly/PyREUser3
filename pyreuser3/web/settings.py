"""Define immutable runtime settings for the local Web UI server."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class WebSettings:
    """Keep the Web server's host, port, and job-retention settings.

    Attributes:
        host (str): Host interface where the local Web server listens.
        port (int): TCP port where the local Web server listens.
        max_jobs (int): Maximum number of retained Web jobs.
    """

    host: str = "127.0.0.1"
    port: int = 8765
    max_jobs: int = 50

    def __post_init__(self) -> None:
        if not isinstance(self.max_jobs, int):
            raise TypeError("max_jobs must be an integer")
