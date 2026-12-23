from http.server import ThreadingHTTPServer

from backend.config import get_settings, load_env
from backend.handler import RagHandler


def main() -> None:
    load_env()
    settings = get_settings()
    server = ThreadingHTTPServer((settings.host, settings.port), RagHandler)  # NOSONAR: loopback default; HOST=0.0.0.0 for container/PaaS deploy
    print(f"DocRAG running at http://{settings.host}:{settings.port}")
    try:
        server.serve_forever()  # NOSONAR
    except KeyboardInterrupt:
        print("\nServer stopped.")
        server.server_close()


if __name__ == "__main__":
    main()
