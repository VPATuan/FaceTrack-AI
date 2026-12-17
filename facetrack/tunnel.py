import re
from ipaddress import ip_address

from sqlalchemy.engine import make_url


NGROK_HOST = "expulsion-booth-vocation.ngrok-free.dev"


def configure_tunnel(app):
    ngrok = app.config["FACETRACK_ENV"] == "ngrok"
    host = NGROK_HOST if ngrok else app.config["TUNNEL_HOST"]
    if not ngrok and not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.trycloudflare\.com", host):
        raise RuntimeError("FACETRACK_TUNNEL_HOST phải là hostname trycloudflare.com chính xác.")
    if make_url(app.config["SQLALCHEMY_DATABASE_URI"]).get_backend_name() != "sqlite":
        raise RuntimeError("Origin công khai yêu cầu SQLite cục bộ.")
    secret = app.secret_key
    if len(secret.encode("utf-8") if isinstance(secret, str) else secret) < 32:
        raise RuntimeError("SECRET_KEY cho origin công khai cần ít nhất 32 byte ngẫu nhiên.")

    app.config.update(DEBUG=False, TRUSTED_HOSTS=[host], SESSION_COOKIE_SECURE=True)

    def tunnel_origin(environ, start_response):
        if environ.get("wsgi.url_scheme") != "https":
            return _reject(start_response)
        remote = environ.get("REMOTE_ADDR")
        if not ngrok and remote != "127.0.0.1":
            return _reject(start_response)
        try:
            if ngrok:
                # Waitress retains exactly the last hop from its trusted loopback peer.
                client = ip_address(environ.get("HTTP_X_FORWARDED_FOR", ""))
                if ip_address(remote) != client:
                    return _reject(start_response)
            else:
                client = ip_address(environ.get("HTTP_CF_CONNECTING_IP", ""))
        except (ValueError, TypeError):
            return _reject(start_response)
        environ["REMOTE_ADDR"] = str(client)
        return downstream(environ, start_response)

    downstream = app.wsgi_app
    app.wsgi_app = tunnel_origin


def _reject(start_response):
    start_response("400 Bad Request", [("Content-Type", "text/plain; charset=utf-8"), ("Cache-Control", "no-store")])
    return [b"Invalid tunnel origin."]
