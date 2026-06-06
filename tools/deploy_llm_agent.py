#!/usr/bin/env python3
"""Deploy the SmartLab LLM agent HTTP service to the Qwen/Ollama host.

Required environment variables:
  SMARTLAB_REMOTE_PASSWORD  sudo/SSH password for the remote user

Optional environment variables:
  SMARTLAB_REMOTE_HOST      default: 192.168.50.66
  SMARTLAB_REMOTE_USER      default: luxrobot
"""

from __future__ import annotations

import argparse
import os
import posixpath
import sys
import time
from pathlib import Path

import paramiko


DEFAULT_HOST = "192.168.50.66"
DEFAULT_USER = "luxrobot"
DEFAULT_REMOTE_ROOT = "/opt/smartlab-llm-agent"
SERVICE_NAME = "smartlab-llm-agent"
REMOTE_UPLOAD_ROOT = f"/tmp/{SERVICE_NAME}-upload"


def iter_upload_files(repo_root: Path):
    """Yield local paths and remote relative paths for the deployable package."""

    rel_paths = [Path("services/__init__.py")]
    rel_paths.extend(sorted((Path("services") / "llm_agent").glob("*.py")))
    rel_paths.append(Path("services/llm_agent/README.md"))
    for rel_path in rel_paths:
        yield repo_root / rel_path, rel_path.as_posix()
    yield (
        repo_root / "services" / "llm_agent" / "smartlab-llm-agent.service",
        "smartlab-llm-agent.service",
    )


def render_default_env() -> str:
    """Render non-secret defaults for /etc/smartlab/llm-agent.env."""

    return "\n".join(
        [
            "SMARTLAB_OLLAMA_URL=http://127.0.0.1:11434",
            "SMARTLAB_OLLAMA_MODEL=qwen2.5:14b",
            "SMARTLAB_HA_URL=http://192.168.50.55:8123",
            "SMARTLAB_LIGHT_WEBHOOKS=switch.lab_light:on=smartlab_light_on,switch.lab_light:off=smartlab_light_off",
            "SMARTLAB_MQTT_HOST=192.168.50.55",
            "SMARTLAB_TTS_TOPIC=smartlab/alerts/tts",
            "SMARTLAB_REQUEST_TIMEOUT=30",
            "SMARTLAB_AGENT_HOST=0.0.0.0",
            "SMARTLAB_AGENT_PORT=8765",
            "SMARTLAB_LOCATION_NAME=苏州昆山",
            "SMARTLAB_LATITUDE=31.37762",
            "SMARTLAB_LONGITUDE=120.95431",
            "SMARTLAB_TIMEZONE=Asia/Shanghai",
            "SMARTLAB_WEATHER_PROVIDER=openmeteo",
            "SMARTLAB_ASR_MODEL=/opt/smartlab-models/faster-whisper-base",
            "SMARTLAB_ASR_DEVICE=cpu",
            "SMARTLAB_ASR_COMPUTE_TYPE=int8",
            "SMARTLAB_ASR_LOCAL_FILES_ONLY=1",
            "",
        ]
    )


def build_post_upload_commands(remote_root: str = DEFAULT_REMOTE_ROOT) -> list[str]:
    quoted_root = quote(remote_root)
    quoted_upload = quote(REMOTE_UPLOAD_ROOT)
    return [
        f"sudo -S mkdir -p {quoted_root} /etc/smartlab",
        f"sudo -S rm -rf {quoted_root}/services",
        f"sudo -S cp -r {quoted_upload}/services {quoted_root}/services",
        f"sudo -S cp {quoted_upload}/smartlab-llm-agent.service /etc/systemd/system/smartlab-llm-agent.service",
        (
            "if [ ! -f /etc/smartlab/llm-agent.env ]; then "
            f"sudo -S cp {quoted_upload}/llm-agent.env /etc/smartlab/llm-agent.env; "
            "fi"
        ),
        f"sudo -S chown -R root:root {quoted_root}",
        "sudo -S systemctl daemon-reload",
        "sudo -S systemctl enable --now smartlab-llm-agent",
        "sudo -S systemctl restart smartlab-llm-agent",
        (
            "if command -v ufw >/dev/null 2>&1; then "
            "sudo -S ufw allow from 192.168.50.0/24 to any port 8765 proto tcp || true; "
            "fi"
        ),
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deploy SmartLab LLM Agent to the Qwen/Ollama host")
    parser.add_argument("--host", default=os.environ.get("SMARTLAB_REMOTE_HOST", DEFAULT_HOST))
    parser.add_argument("--user", default=os.environ.get("SMARTLAB_REMOTE_USER", DEFAULT_USER))
    parser.add_argument("--remote-root", default=DEFAULT_REMOTE_ROOT)
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args(argv)

    password = os.environ.get("SMARTLAB_REMOTE_PASSWORD", "")
    if not password:
        print("SMARTLAB_REMOTE_PASSWORD is required for SSH and sudo deployment", file=sys.stderr)
        return 2

    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    print(f"Connecting to {args.user}@{args.host}...")
    ssh.connect(
        args.host,
        username=args.user,
        password=password,
        timeout=10,
        auth_timeout=10,
        look_for_keys=False,
        allow_agent=False,
    )

    try:
        run_checked(ssh, f"rm -rf {quote(REMOTE_UPLOAD_ROOT)} && mkdir -p {quote(REMOTE_UPLOAD_ROOT)}")
        with ssh.open_sftp() as sftp:
            upload_package(sftp, args.repo_root, REMOTE_UPLOAD_ROOT)
            upload_text(sftp, render_default_env(), f"{REMOTE_UPLOAD_ROOT}/llm-agent.env")

        for command in build_post_upload_commands(args.remote_root):
            run_checked(ssh, command, password=password)

        time.sleep(2)
        code, output = run(
            ssh,
            "systemctl is-active smartlab-llm-agent; ss -lntp | grep ':8765' || true",
        )
        print(output.strip())
        return code
    finally:
        ssh.close()


def upload_package(sftp, repo_root: Path, remote_upload_root: str) -> None:
    for local_path, remote_rel in iter_upload_files(repo_root):
        if not local_path.exists():
            raise FileNotFoundError(local_path)
        remote_path = posixpath.join(remote_upload_root, remote_rel)
        ensure_remote_dir(sftp, posixpath.dirname(remote_path))
        sftp.put(str(local_path), remote_path)


def upload_text(sftp, text: str, remote_path: str) -> None:
    ensure_remote_dir(sftp, posixpath.dirname(remote_path))
    with sftp.open(remote_path, "w") as handle:
        handle.write(text)


def ensure_remote_dir(sftp, remote_dir: str) -> None:
    parts = [part for part in remote_dir.split("/") if part]
    current = ""
    for part in parts:
        current += "/" + part
        try:
            sftp.stat(current)
        except FileNotFoundError:
            sftp.mkdir(current)


def run_checked(ssh: paramiko.SSHClient, command: str, password: str = "") -> str:
    code, output = run(ssh, command, password=password)
    if code != 0:
        raise RuntimeError(f"remote command failed ({code}): {scrub(output, password)}")
    if output.strip():
        print(scrub(output.strip(), password))
    return output


def run(ssh: paramiko.SSHClient, command: str, password: str = "") -> tuple[int, str]:
    stdin, stdout, stderr = ssh.exec_command(f"bash -lc {quote(command)}", timeout=120)
    sudo_count = command.count("sudo -S")
    if sudo_count and password:
        stdin.write((password + "\n") * sudo_count)
        stdin.flush()
    output = stdout.read().decode("utf-8", errors="replace")
    error = stderr.read().decode("utf-8", errors="replace")
    return stdout.channel.recv_exit_status(), scrub(output + error, password)


def quote(value: str) -> str:
    return "'" + value.replace("'", "'\"'\"'") + "'"


def scrub(value: str, secret: str = "") -> str:
    return value.replace(secret, "***") if secret else value


if __name__ == "__main__":
    raise SystemExit(main())
