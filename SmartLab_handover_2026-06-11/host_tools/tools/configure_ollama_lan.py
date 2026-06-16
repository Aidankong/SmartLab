#!/usr/bin/env python3
"""Configure a remote Ollama service to listen on the LAN.

Environment variables:
  SMARTLAB_REMOTE_HOST      default: 192.168.50.66
  SMARTLAB_REMOTE_USER      default: luxrobot
  SMARTLAB_REMOTE_PASSWORD  required
"""

from __future__ import annotations

import os
import sys
import time

import paramiko


HOST = os.environ.get("SMARTLAB_REMOTE_HOST", "192.168.50.66")
USER = os.environ.get("SMARTLAB_REMOTE_USER", "luxrobot")
PASSWORD = os.environ.get("SMARTLAB_REMOTE_PASSWORD", "")


def main() -> int:
    if not PASSWORD:
        print("SMARTLAB_REMOTE_PASSWORD is required", file=sys.stderr)
        return 2

    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    print(f"Connecting to {USER}@{HOST}...")
    ssh.connect(
        HOST,
        username=USER,
        password=PASSWORD,
        timeout=10,
        auth_timeout=10,
        look_for_keys=False,
        allow_agent=False,
    )

    try:
        print(run(ssh, "hostname && whoami && ss -lntp | grep 11434 || true")[1])

        commands = [
            (
                "sudo -S mkdir -p /etc/systemd/system/ollama.service.d && "
                "sudo -S bash -c 'printf \"%s\\n\" "
                "\"[Service]\" "
                "\"Environment=\\\"OLLAMA_HOST=0.0.0.0:11434\\\"\" "
                "> /etc/systemd/system/ollama.service.d/override.conf'"
            ),
            "sudo -S systemctl daemon-reload",
            "sudo -S systemctl restart ollama",
            "if command -v ufw >/dev/null 2>&1; then sudo -S ufw allow from 192.168.50.0/24 to any port 11434 proto tcp || true; fi",
        ]
        for command in commands:
            code, output = run_sudo(ssh, command)
            if code != 0:
                print(output, file=sys.stderr)
                return code

        time.sleep(2)
        code, output = run(ssh, "systemctl is-active ollama; ss -lntp | grep 11434 || true")
        print(output)
        return code
    finally:
        ssh.close()


def run(ssh: paramiko.SSHClient, command: str) -> tuple[int, str]:
    stdin, stdout, stderr = ssh.exec_command(f"bash -lc {quote(command)}", timeout=30)
    output = stdout.read().decode("utf-8", errors="replace")
    error = stderr.read().decode("utf-8", errors="replace")
    return stdout.channel.recv_exit_status(), output + error


def run_sudo(ssh: paramiko.SSHClient, command: str) -> tuple[int, str]:
    sudo_count = command.count("sudo -S")
    stdin, stdout, stderr = ssh.exec_command(f"bash -lc {quote(command)}", timeout=60)
    stdin.write((PASSWORD + "\n") * max(1, sudo_count))
    stdin.flush()
    output = stdout.read().decode("utf-8", errors="replace")
    error = stderr.read().decode("utf-8", errors="replace")
    return stdout.channel.recv_exit_status(), scrub(output + error)


def quote(value: str) -> str:
    return "'" + value.replace("'", "'\"'\"'") + "'"


def scrub(value: str) -> str:
    return value.replace(PASSWORD, "***")


if __name__ == "__main__":
    raise SystemExit(main())
