"""What ha-deploy's release mode needs from this repo: /healthz reporting the deployed commit, and deploy/
(manifest, build script, init script) staying in step with the installer."""
import os
import re
import shutil
import subprocess
import tomllib

import pytest

import app as exchange

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A, B = "0123456789abcdef0123456789abcdef01234567", "f" * 40


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def test_healthz_reports_the_first_line_of_commit_read_on_every_request(client, tmp_path, monkeypatch):
    monkeypatch.setattr(exchange, "BASE", str(tmp_path))
    r = client.get("/healthz")
    assert r.status_code == 200 and r.mimetype == "application/json"
    assert r.get_json() == {"ok": True, "status": "ok", "commit": None}   # no COMMIT file
    (tmp_path / "COMMIT").write_text(f"{A}\nexample/gift-exchange\n")
    assert client.get("/healthz").get_json() == {"ok": True, "status": "ok", "commit": A}
    (tmp_path / "COMMIT").write_text(f"{B}\nexample/gift-exchange\n")       # a deploy: no restart needed
    assert client.get("/healthz").get_json()["commit"] == B


@pytest.mark.parametrize("bad", ["", "\n", "abc1234\n", A[:39] + "\n", A + "0\n", A.upper() + "\n", "g" * 40 + "\n",
                                 f"example/gift-exchange\n{A}\n", "\xff\xfe\n"])
def test_healthz_commit_is_null_for_anything_but_a_full_lowercase_sha(client, tmp_path, monkeypatch, bad):
    monkeypatch.setattr(exchange, "BASE", str(tmp_path))
    (tmp_path / "COMMIT").write_bytes(bad.encode("latin-1"))
    r = client.get("/healthz")
    assert r.status_code == 200 and r.get_json() == {"ok": True, "status": "ok", "commit": None}


def test_manifest_matches_the_installer():
    m = tomllib.loads(read("deploy", "app.toml"))
    assert m["schema"] == 1 and m["service_user"] == "exchange" and m["services"] == ["exchange"]
    assert m["data_dirs"] == ["/var/lib/exchange"] and m["build"] == ["sh", "deploy/build.sh"]
    assert m["init_scripts"] == {"exchange": "deploy/exchange.initd"}
    assert "cron" not in m and "migrate" not in m   # the backup is root-run; the app migrates at start
    apk = re.search(r"^apk add --no-cache (.+?) >", read("installer", "setup-head.sh"), re.M).group(1).split()
    assert m["apk_packages"] == apk
    for path in m["ignore_paths"]:
        assert os.path.exists(os.path.join(ROOT, path)), path
    # nothing a release runs may be ignored
    shipped = [f for f in os.listdir(ROOT) if f.endswith(".py")] + [
        "static", "ops", "deploy/app.toml", "deploy/build.sh", "deploy/exchange.initd"]
    assert not [s for s in shipped for i in m["ignore_paths"] if s == i or s.startswith(i + "/") or i.startswith(s + "/")]


def test_build_script_ships_what_the_installer_ships(tmp_path):
    """deploy/build.sh fills HADEPLOY_OUT with the installer's payload, less COMMIT (the deployer writes it) and
    the init script (the deployer copies it from the commit)."""
    out = tmp_path / "out"
    out.mkdir()
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "HADEPLOY_OUT": str(out), "HADEPLOY_SHA": A}
    subprocess.run(["sh", "deploy/build.sh"], cwd=ROOT, env=env, check=True)
    built = {os.path.relpath(os.path.join(d, f), out) for d, _, files in os.walk(out) for f in files}
    built = {b for b in built if "__pycache__" not in b}
    assert "COMMIT" not in built and not [b for b in built if b.startswith(".ha-deploy")]

    from test_installer_static import _build, _payload_names
    payload = {n.removeprefix("exchange/") for n in _payload_names(_build())}
    payload = {n for n in payload if os.path.isfile(os.path.join(ROOT, n)) and "__pycache__" not in n}
    assert built == payload - {"COMMIT", "deploy/exchange.initd"}
    assert {"app.py", "manage.py", "static/index.html", "ops/exchange-backup"} <= built

    r = subprocess.run(["sh", "deploy/build.sh"], cwd=ROOT, env={"PATH": os.environ["PATH"]}, capture_output=True)
    assert r.returncode != 0   # refuses to run without HADEPLOY_OUT


def test_installer_ships_and_installs_the_tracked_init_script():
    from test_installer_static import _build, _payload_names
    assert "exchange/deploy/exchange.initd" in _payload_names(_build())
    head = read("installer", "setup-head.sh")
    assert '[ "$RELEASE" = 1 ] || install -m 755 "$APP_DIR/deploy/exchange.initd" "$INITD"' in head
    assert "openrc-run" not in head   # no second copy of the service script to drift


def test_init_script_runs_from_current_when_it_exists():
    initd = read("deploy", "exchange.initd")
    assert initd.startswith("#!/sbin/openrc-run\n")
    assert ("  if [ -e /opt/exchange/current ]; then\n    exchange_dir=/opt/exchange/current\n  else\n"
            "    exchange_dir=/opt/exchange\n  fi\n") in initd
    assert ('command_args="--preload --workers 2 --threads 4 --timeout 60 --bind 127.0.0.1:${EXCHANGE_PORT} '
            '--chdir ${exchange_dir} --error-logfile /var/log/exchange.log app:app"') in initd
    assert "0.0.0.0" not in initd
    for line in ('supervisor="supervise-daemon"', 'command="/usr/bin/gunicorn"', 'command_user="exchange"',
                 ": ${EXCHANGE_PORT:=8770}", "depend() { need net; after firewall; }",
                 "export HOME=/var/lib/exchange DATA_DIR=/var/lib/exchange",
                 "export EXCHANGE_PORT APP_NAME ADMIN_PASSWORD_HASH",
                 "checkpath -f -o exchange:exchange -m 0640 /var/log/exchange.log"):
        assert line in initd, line


@pytest.mark.skipif(not shutil.which("sh"), reason="needs a POSIX shell")
@pytest.mark.parametrize("name", ["build.sh", "rehearse.sh", "exchange.initd"])
def test_shell_files_parse(name):
    r = subprocess.run(["sh", "-n", os.path.join(ROOT, "deploy", name)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
