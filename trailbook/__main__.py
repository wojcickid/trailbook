"""Run Trailbook with ``python -m trailbook`` or the ``trailbook`` command."""

import os

import uvicorn


def main() -> None:
    uvicorn.run(
        "trailbook.app:create_app",
        factory=True,
        host=os.environ.get("TRAILBOOK_HOST", "0.0.0.0"),
        port=int(os.environ.get("TRAILBOOK_LISTEN_PORT", "8080")),
        proxy_headers=True,
        forwarded_allow_ips="*",
    )


if __name__ == "__main__":
    main()
