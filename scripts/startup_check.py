import os
import secrets
import sqlite3
import struct
import sys
from pathlib import Path


def main():
    if sys.version_info[:2] != (3, 11) or struct.calcsize("P") != 8:
        raise SystemExit("Python 3.11 x64 is required.")
    if sys.argv[1] == "python":
        return

    from dotenv import load_dotenv
    from sqlalchemy.engine import make_url

    from facetrack.config import database_url
    from facetrack.tunnel import NGROK_HOST

    action = sys.argv[1]
    if action == "install" and not Path(".env").exists():
        template = Path(".env.example").read_text(encoding="utf-8-sig")
        with Path(".env").open("x", encoding="utf-8") as output:
            output.write(template.replace("SECRET_KEY=", "SECRET_KEY=" + secrets.token_hex(32), 1))
    load_dotenv(".env")
    secret = os.environ.get("SECRET_KEY", "")
    if not secret or (action == "Ngrok" and len(secret.encode()) < 32):
        raise SystemExit("Set a random SECRET_KEY in .env (at least 32 bytes for Ngrok).")

    url = make_url(database_url())
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:" or url.query:
        raise SystemExit("Configure DATABASE_URL as a local SQLite file.")
    database = (Path("instance") / url.database).resolve()
    if action == "install" and not database.exists():
        if database != Path("instance/facetrack.sqlite3").resolve() or url.database != "facetrack.sqlite3":
            raise SystemExit("INSTALL only creates the default database. Check DATABASE_URL.")
        print("new")
        return

    if not database.is_file():
        raise SystemExit("SQLite database missing. Run INSTALL.bat for a new installation.")
    from alembic.script import ScriptDirectory

    with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as connection:
        try:
            revisions = {row[0] for row in connection.execute("SELECT version_num FROM alembic_version")}
        except sqlite3.Error:
            raise SystemExit("SQLite migration version could not be read.") from None
    if revisions != set(ScriptDirectory("migrations").get_heads()):
        raise SystemExit("SQLite schema is out of date. Review the migration guide and back up before upgrading.")
    if action == "Ngrok":
        print(NGROK_HOST)
    if action == "install":
        print("existing")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("Could not validate the Python environment or configuration. Check dependencies, .env and SQLite access.")
