import argparse
import webbrowser

import uvicorn

from fm_ai.app import create_app
from fm_ai.config import Settings


def main() -> None:
    parser = argparse.ArgumentParser(description="Run FM AI Assistent")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8080, type=int)
    parser.add_argument("--allow-external", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    settings = Settings(host=args.host, port=args.port)
    settings.validate_binding(args.allow_external)
    if not args.no_browser:
        webbrowser.open(f"http://{settings.host}:{settings.port}")
    uvicorn.run(create_app(settings.database_url), host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
