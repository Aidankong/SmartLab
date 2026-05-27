#!/usr/bin/env python3
"""Tkinter GUI for SmartLab RK1126B serial maintenance."""

import argparse
import json
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, scrolledtext, ttk

sys.path.insert(0, str(Path(__file__).resolve().parent))
from smartlab_serial_console import DEFAULT_BAUD, DEFAULT_COMMAND_TIMEOUT, DEFAULT_PORT, LoginRequiredError, SerialConsoleError, SerialShell


def build_wifi_set_parts(ssid, password, ip="", gateway="", dns=""):
    parts = ["wifi", "set", "--ssid", ssid.strip(), "--password", password]
    if ip.strip():
        parts.extend(["--ip", ip.strip()])
    if gateway.strip():
        parts.extend(["--gateway", gateway.strip()])
    if dns.strip():
        parts.extend(["--dns", dns.strip()])
    return parts


def build_audio_set_parts(sink_volume="", mic_volume="", capture=None):
    parts = ["audio", "set"]
    if str(sink_volume).strip():
        parts.extend(["--sink-volume", str(sink_volume).strip()])
    if str(mic_volume).strip():
        parts.extend(["--mic-volume", str(mic_volume).strip()])
    if capture is not None and str(capture).strip() != "":
        parts.extend(["--capture", str(capture).strip()])
    return parts


def build_face_set_parts(threshold="", poll=None, ha_webhook="", poll_interval=""):
    parts = ["face", "set"]
    if str(threshold).strip():
        parts.extend(["--threshold", str(threshold).strip()])
    if poll is not None:
        parts.extend(["--poll", "1" if bool(poll) else "0"])
    if str(poll_interval).strip():
        parts.extend(["--poll-interval", str(poll_interval).strip()])
    if str(ha_webhook).strip():
        parts.extend(["--ha-webhook", str(ha_webhook).strip()])
    return parts


def redact_command_parts(parts):
    redacted = []
    mask_next = False
    for part in parts:
        if mask_next:
            redacted.append("***")
            mask_next = False
            continue
        redacted.append(str(part))
        if str(part).lower() in {"--password", "--token", "--ha-token"}:
            mask_next = True
    return " ".join(redacted)


def service_label(service_payload):
    if service_payload.get("running") is True:
        return "running"
    if service_payload.get("audio_init") is True:
        return "ready"
    return "stopped"


def summarize_status(payload):
    wifi = payload.get("wifi", {})
    services = payload.get("services", {})
    system = payload.get("system", {})
    ssid = wifi.get("ssid") or wifi.get("configured_ssid") or "-"
    lines = [
        f"WiFi: {ssid}",
        f"IP: {wifi.get('ip') or '-'}",
        f"Gateway: {wifi.get('gateway') or '-'}",
        f"face: {service_label(services.get('face', {}))}",
        f"audio: {service_label(services.get('audio', {}))}",
        f"voice: {service_label(services.get('voice', {}))}",
        f"Load: {system.get('loadavg') or '-'}",
    ]
    return "\n".join(lines)


class SmartLabSerialGUI:
    def __init__(self, root, default_port=DEFAULT_PORT, default_baud=DEFAULT_BAUD, command_timeout=DEFAULT_COMMAND_TIMEOUT):
        self.root = root
        self.root.title("SmartLab 串口应急上位机")
        self.root.geometry("980x680")
        self.shell = None
        self.command_timeout = float(command_timeout)
        self.command_running = False
        self.results = queue.Queue()
        self.port_var = tk.StringVar(value=default_port)
        self.baud_var = tk.StringVar(value=str(default_baud))
        self.status_var = tk.StringVar(value="未连接")
        self.busy_var = tk.StringVar(value="")

        self.ssid_var = tk.StringVar(value="RoboticLab")
        self.password_var = tk.StringVar(value="")
        self.ip_var = tk.StringVar(value="192.168.10.50/24")
        self.gateway_var = tk.StringVar(value="192.168.10.1")
        self.dns_var = tk.StringVar(value="192.168.10.1")

        self.sink_volume_var = tk.StringVar(value="130%")
        self.mic_volume_var = tk.StringVar(value="110%")
        self.capture_var = tk.StringVar(value="54")
        self.threshold_var = tk.StringVar(value="0.45")
        self.poll_var = tk.BooleanVar(value=False)
        self.poll_interval_var = tk.StringVar(value="1.0")
        self.ha_webhook_var = tk.StringVar(value="http://192.168.10.136:8123/api/webhook/face_detected")

        self._build()
        self.root.after(100, self._drain_results)

    def _build(self):
        outer = ttk.Frame(self.root, padding=10)
        outer.pack(fill=tk.BOTH, expand=True)

        conn = ttk.LabelFrame(outer, text="连接")
        conn.pack(fill=tk.X)
        ttk.Label(conn, text="串口").grid(row=0, column=0, padx=6, pady=8, sticky=tk.W)
        ttk.Entry(conn, textvariable=self.port_var, width=12).grid(row=0, column=1, padx=6, pady=8)
        ttk.Label(conn, text="波特率").grid(row=0, column=2, padx=6, pady=8, sticky=tk.W)
        ttk.Entry(conn, textvariable=self.baud_var, width=12).grid(row=0, column=3, padx=6, pady=8)
        ttk.Button(conn, text="连接", command=self.connect).grid(row=0, column=4, padx=6, pady=8)
        ttk.Button(conn, text="断开", command=self.disconnect).grid(row=0, column=5, padx=6, pady=8)
        ttk.Label(conn, textvariable=self.status_var).grid(row=0, column=6, padx=12, pady=8, sticky=tk.W)
        ttk.Label(conn, textvariable=self.busy_var).grid(row=0, column=7, padx=12, pady=8, sticky=tk.W)
        conn.columnconfigure(7, weight=1)

        tabs = ttk.Notebook(outer)
        tabs.pack(fill=tk.BOTH, expand=True, pady=(10, 0))

        self.output = scrolledtext.ScrolledText(outer, height=12, wrap=tk.WORD)
        self.output.pack(fill=tk.BOTH, expand=True, pady=(10, 0))

        tabs.add(self._status_tab(tabs), text="状态")
        tabs.add(self._wifi_tab(tabs), text="WiFi")
        tabs.add(self._service_tab(tabs), text="服务")
        tabs.add(self._params_tab(tabs), text="参数")
        tabs.add(self._diag_tab(tabs), text="诊断")

    def _status_tab(self, parent):
        frame = ttk.Frame(parent, padding=10)
        ttk.Button(frame, text="读取完整状态", command=lambda: self.run_board(["status"], summarize=True)).pack(side=tk.LEFT, padx=6)
        ttk.Button(frame, text="读取 WiFi 状态", command=lambda: self.run_board(["wifi", "show"])).pack(side=tk.LEFT, padx=6)
        ttk.Button(frame, text="服务状态", command=lambda: self.run_board(["service", "status", "all"])).pack(side=tk.LEFT, padx=6)
        return frame

    def _wifi_tab(self, parent):
        frame = ttk.Frame(parent, padding=10)
        fields = [
            ("SSID", self.ssid_var, False),
            ("密码", self.password_var, True),
            ("固定 IP/CIDR", self.ip_var, False),
            ("网关", self.gateway_var, False),
            ("DNS", self.dns_var, False),
        ]
        for row, (label, var, secret) in enumerate(fields):
            ttk.Label(frame, text=label).grid(row=row, column=0, padx=6, pady=6, sticky=tk.W)
            ttk.Entry(frame, textvariable=var, width=32, show="*" if secret else "").grid(row=row, column=1, padx=6, pady=6, sticky=tk.W)
        ttk.Button(frame, text="写入 WiFi 配置", command=self.set_wifi).grid(row=0, column=2, padx=8, pady=6, sticky=tk.W)
        ttk.Button(frame, text="重启 WiFi", command=lambda: self.run_board(["wifi", "restart"])).grid(row=1, column=2, padx=8, pady=6, sticky=tk.W)
        ttk.Button(frame, text="查看 WiFi", command=lambda: self.run_board(["wifi", "show"])).grid(row=2, column=2, padx=8, pady=6, sticky=tk.W)
        frame.columnconfigure(3, weight=1)
        return frame

    def _service_tab(self, parent):
        frame = ttk.Frame(parent, padding=10)
        buttons = [
            ("查看全部服务", ["service", "status", "all"]),
            ("重启 audio", ["service", "restart", "audio"]),
            ("重启 face", ["service", "restart", "face"]),
            ("重启 voice", ["service", "restart", "voice"]),
            ("重启 all", ["service", "restart", "all"]),
        ]
        for index, (label, parts) in enumerate(buttons):
            ttk.Button(frame, text=label, command=lambda p=parts: self.run_board(p)).grid(row=0, column=index, padx=6, pady=8)
        return frame

    def _params_tab(self, parent):
        frame = ttk.Frame(parent, padding=10)
        audio = ttk.LabelFrame(frame, text="音频")
        audio.pack(fill=tk.X, pady=(0, 10))
        for col, (label, var) in enumerate(
            [("音箱音量", self.sink_volume_var), ("麦克风音量", self.mic_volume_var), ("采集增益 0-60", self.capture_var)]
        ):
            ttk.Label(audio, text=label).grid(row=0, column=col * 2, padx=6, pady=8)
            ttk.Entry(audio, textvariable=var, width=12).grid(row=0, column=col * 2 + 1, padx=6, pady=8)
        ttk.Button(audio, text="应用音频参数", command=self.set_audio).grid(row=0, column=6, padx=10, pady=8)

        face = ttk.LabelFrame(frame, text="人脸")
        face.pack(fill=tk.X)
        ttk.Label(face, text="识别阈值").grid(row=0, column=0, padx=6, pady=8)
        ttk.Entry(face, textvariable=self.threshold_var, width=12).grid(row=0, column=1, padx=6, pady=8)
        ttk.Checkbutton(face, text="启用轮询", variable=self.poll_var).grid(row=0, column=2, padx=6, pady=8)
        ttk.Label(face, text="轮询间隔").grid(row=0, column=3, padx=6, pady=8)
        ttk.Entry(face, textvariable=self.poll_interval_var, width=10).grid(row=0, column=4, padx=6, pady=8)
        ttk.Label(face, text="HA Webhook").grid(row=1, column=0, padx=6, pady=8)
        ttk.Entry(face, textvariable=self.ha_webhook_var, width=62).grid(row=1, column=1, columnspan=4, sticky=tk.W, padx=6, pady=8)
        ttk.Button(face, text="应用人脸参数", command=self.set_face).grid(row=1, column=5, padx=10, pady=8)
        return frame

    def _diag_tab(self, parent):
        frame = ttk.Frame(parent, padding=10)
        ttk.Button(frame, text="一键诊断", command=lambda: self.run_board(["diag"])).pack(side=tk.LEFT, padx=6)
        ttk.Button(frame, text="清空输出", command=self.clear_output).pack(side=tk.LEFT, padx=6)
        return frame

    def connect(self):
        if self.shell is not None:
            return
        try:
            self.shell = SerialShell(
                self.port_var.get().strip(),
                int(self.baud_var.get().strip()),
                command_timeout=self.command_timeout,
            )
            self.shell.__enter__()
            self.status_var.set(f"已连接 {self.port_var.get().strip()}")
            self.write_output("已连接串口。")
        except LoginRequiredError as exc:
            self.shell = None
            messagebox.showwarning("需要登录", str(exc))
            self.status_var.set("需要先串口登录")
        except (SerialConsoleError, ValueError) as exc:
            self.shell = None
            messagebox.showerror("连接失败", str(exc))
            self.status_var.set("连接失败")

    def disconnect(self):
        if self.shell is not None:
            self.shell.__exit__(None, None, None)
            self.shell = None
        self.status_var.set("未连接")
        self.write_output("已断开。")

    def require_shell(self):
        if self.shell is None:
            messagebox.showwarning("未连接", "请先连接串口。")
            return None
        return self.shell

    def run_board(self, parts, summarize=False):
        shell = self.require_shell()
        if shell is None:
            return
        if self.command_running:
            messagebox.showinfo("正在执行", "上一条串口命令还没有结束。")
            return
        self.command_running = True
        self.busy_var.set("执行中...")

        def worker():
            try:
                payload = shell.run_json(parts)
                self.results.put(("ok", parts, payload, summarize))
            except Exception as exc:
                self.results.put(("error", parts, exc, summarize))

        threading.Thread(target=worker, daemon=True).start()

    def set_wifi(self):
        password = self.password_var.get()
        if not self.ssid_var.get().strip():
            messagebox.showwarning("缺少 SSID", "请输入 WiFi SSID。")
            return
        if not password:
            messagebox.showwarning("缺少密码", "请输入 WiFi 密码。")
            return
        self.run_board(build_wifi_set_parts(self.ssid_var.get(), password, self.ip_var.get(), self.gateway_var.get(), self.dns_var.get()))

    def set_audio(self):
        self.run_board(build_audio_set_parts(self.sink_volume_var.get(), self.mic_volume_var.get(), self.capture_var.get()))

    def set_face(self):
        self.run_board(
            build_face_set_parts(
                self.threshold_var.get(),
                self.poll_var.get(),
                self.ha_webhook_var.get(),
                self.poll_interval_var.get(),
            )
        )

    def _drain_results(self):
        try:
            while True:
                kind, parts, value, summarize = self.results.get_nowait()
                self.command_running = False
                self.busy_var.set("")
                if kind == "ok":
                    self.write_output(f"$ smartlabctl {redact_command_parts(parts)} --json")
                    if summarize and parts == ["status"]:
                        self.write_output(summarize_status(value))
                    self.write_output(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))
                else:
                    self.write_output(f"命令失败 {' '.join(parts)}: {value}")
                    messagebox.showerror("命令失败", str(value))
        except queue.Empty:
            pass
        self.root.after(100, self._drain_results)

    def write_output(self, text):
        self.output.insert(tk.END, str(text).rstrip() + "\n\n")
        self.output.see(tk.END)

    def clear_output(self):
        self.output.delete("1.0", tk.END)


def build_parser():
    parser = argparse.ArgumentParser(description="SmartLab serial maintenance GUI")
    parser.add_argument("--port", default=DEFAULT_PORT)
    parser.add_argument("--baud", type=int, default=DEFAULT_BAUD)
    parser.add_argument("--command-timeout", type=float, default=DEFAULT_COMMAND_TIMEOUT)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    root = tk.Tk()
    SmartLabSerialGUI(root, default_port=args.port, default_baud=args.baud, command_timeout=args.command_timeout)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
