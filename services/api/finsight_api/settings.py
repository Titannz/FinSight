"""Runtime settings of the API, read from environment variables."""

import os
from collections.abc import Mapping
from dataclasses import dataclass

CORS_ORIGINS_ENV = "FINSIGHT_API_CORS_ORIGINS"


@dataclass(frozen=True)
class Settings:
    """Settings used by `create_app`.

    `cors_origins` lists browser origins allowed to call the API from another origin, for
    example a UI hosted on a different domain. Empty means same-origin only (the Vite dev
    server proxies `/v1` and `/healthz`, so local development needs no CORS).
    """

    cors_origins: tuple[str, ...] = ()

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "Settings":
        """Build settings from `FINSIGHT_API_CORS_ORIGINS` (comma-separated origins)."""
        env = os.environ if environ is None else environ
        raw = env.get(CORS_ORIGINS_ENV, "")
        origins = tuple(o.strip().rstrip("/") for o in raw.split(",") if o.strip())
        return cls(cors_origins=origins)
