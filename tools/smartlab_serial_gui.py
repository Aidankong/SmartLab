#!/usr/bin/env python3
"""Tkinter GUI for SmartLab RK1126B serial maintenance."""

import argparse
import io
import json
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, scrolledtext, ttk

sys.path.insert(0, str(Path(__file__).resolve().parent))
from smartlab_serial_console import DEFAULT_BAUD, DEFAULT_COMMAND_TIMEOUT, DEFAULT_PORT, LoginRequiredError, SerialConsoleError, SerialShell
from smartlab_face_client import AnnotationQueue, FaceClientError, FaceHttpClient, FaceSerialClient

try:
    from PIL import Image, ImageTk
except ImportError:  # Pillow is optional; annotation still works without previews.
    Image = None
    ImageTk = None


DEFAULT_FACE_API_URL = "http://192.168.10.55:5000"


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


def build_face_set_parts(
    threshold="",
    poll=None,
    ha_webhook="",
    poll_interval="",
    detector_threshold="",
    min_face_size="",
    min_blur="",
    brightness_min="",
    brightness_max="",
):
    parts = ["face", "set"]
    if str(threshold).strip():
        parts.extend(["--threshold", str(threshold).strip()])
    if str(detector_threshold).strip():
        parts.extend(["--detector-threshold", str(detector_threshold).strip()])
    if str(min_face_size).strip():
        parts.extend(["--min-face-size", str(min_face_size).strip()])
    if str(min_blur).strip():
        parts.extend(["--min-blur", str(min_blur).strip()])
    if str(brightness_min).strip():
        parts.extend(["--brightness-min", str(brightness_min).strip()])
    if str(brightness_max).strip():
        parts.extend(["--brightness-max", str(brightness_max).strip()])
    if poll is not None:
        parts.extend(["--poll", "1" if bool(poll) else "0"])
    if str(poll_interval).strip():
        parts.extend(["--poll-interval", str(poll_interval).strip()])
    if str(ha_webhook).strip():
        parts.extend(["--ha-webhook", str(ha_webhook).strip()])
    return parts


def build_face_annotate_parts(event_id, action, person="", greeting=""):
    parts = ["face", "annotate", "--event-id", str(event_id), "--action", str(action)]
    if str(person).strip():
        parts.extend(["--person", str(person).strip()])
    if str(greeting).strip():
        parts.extend(["--greeting", str(greeting).strip()])
    return parts


def build_announcement_set_parts(known_text="", unknown_enabled=True, unknown_text=""):
    parts = ["face", "announcement", "set"]
    if str(known_text).strip():
        parts.extend(["--known-text", str(known_text).strip()])
    parts.extend(["--unknown-enabled", "1" if bool(unknown_enabled) else "0"])
    if str(unknown_text).strip():
        parts.extend(["--unknown-text", str(unknown_text).strip()])
    return parts


def build_person_announcement_parts(person, text):
    return ["face", "person-announcement", "set", "--person", str(person).strip(), "--text", str(text).strip()]


def build_people_rows(people):
    rows = []
    for person in people:
        name = str(person.get("name", "")).strip()
        if not name:
            continue
        rows.append(
            (
                name,
                str(person.get("sample_count", 0)),
                str(person.get("greeting", "") or ""),
                str(person.get("updated_at", "") or ""),
            )
        )
    return rows


def build_direct_annotation_item(event_id, action, existing_person="", new_person="", greeting=""):
    event_id = str(event_id).strip()
    action = str(action).strip()
    if not event_id:
        raise ValueError("missing event_id")
    if action == "create_person":
        person = str(new_person).strip()
    elif action in {"assign_existing", "reassign"}:
        person = str(existing_person).strip()
    else:
        person = str(new_person or existing_person).strip()
    item = {"event_id": event_id, "action": action}
    if action in {"assign_existing", "create_person", "reassign"}:
        if not person:
            raise ValueError("missing person")
        item["person"] = person
        text = str(greeting).strip()
        if text:
            item["greeting"] = text
    return item


def face_channel_label(http_available=False, serial_available=False):
    if http_available:
        return "HTTP"
    if serial_available:
        return "串口"
    return "离线"


def board_http_command(parts):
    parts = [str(part) for part in parts]
    if parts == ["status"]:
        return ("maintenance_status", [])
    if len(parts) == 3 and parts[0] == "service" and parts[1] == "status" and parts[2] in {"face", "audio", "voice", "all"}:
        return ("service_status", [parts[2]])
    if len(parts) == 3 and parts[0] == "service" and parts[1] == "restart" and parts[2] in {"face", "audio", "voice", "all"}:
        return ("service_restart", [parts[2]])
    return None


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
        self.detector_threshold_var = tk.StringVar(value="0.85")
        self.min_face_size_var = tk.StringVar(value="48")
        self.min_blur_var = tk.StringVar(value="")
        self.brightness_min_var = tk.StringVar(value="0")
        self.brightness_max_var = tk.StringVar(value="255")
        self.poll_var = tk.BooleanVar(value=False)
        self.poll_interval_var = tk.StringVar(value="1.0")
        self.ha_webhook_var = tk.StringVar(value="http://192.168.10.55:8123/api/webhook/face_detected")
        self.known_announcement_var = tk.StringVar(value="欢迎回来")
        self.unknown_announcement_enabled_var = tk.BooleanVar(value=True)
        self.unknown_announcement_var = tk.StringVar(value="注意，检测到陌生人进入实验室")
        self.face_api_var = tk.StringVar(value=DEFAULT_FACE_API_URL)
        self.face_filter_var = tk.StringVar(value="unknown")
        self.face_channel_var = tk.StringVar(value="离线")
        self.face_person_var = tk.StringVar(value="")
        self.face_new_person_var = tk.StringVar(value="")
        self.face_greeting_var = tk.StringVar(value="")
        self.face_detail_var = tk.StringVar(value="未选择人脸事件")
        self.face_events = []
        self.face_people = []
        self.face_queue = AnnotationQueue()
        self.face_photo = None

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
        tabs.add(self._face_review_tab(tabs), text="人脸管理")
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
        ttk.Label(face, text="检测阈值").grid(row=2, column=0, padx=6, pady=8)
        ttk.Entry(face, textvariable=self.detector_threshold_var, width=10).grid(row=2, column=1, padx=6, pady=8)
        ttk.Label(face, text="最小人脸").grid(row=2, column=2, padx=6, pady=8)
        ttk.Entry(face, textvariable=self.min_face_size_var, width=10).grid(row=2, column=3, padx=6, pady=8)
        ttk.Label(face, text="最小清晰度").grid(row=2, column=4, padx=6, pady=8)
        ttk.Entry(face, textvariable=self.min_blur_var, width=10).grid(row=2, column=5, padx=6, pady=8)
        ttk.Label(face, text="亮度下限").grid(row=3, column=0, padx=6, pady=8)
        ttk.Entry(face, textvariable=self.brightness_min_var, width=10).grid(row=3, column=1, padx=6, pady=8)
        ttk.Label(face, text="亮度上限").grid(row=3, column=2, padx=6, pady=8)
        ttk.Entry(face, textvariable=self.brightness_max_var, width=10).grid(row=3, column=3, padx=6, pady=8)
        ttk.Button(face, text="应用人脸参数", command=self.set_face).grid(row=1, column=5, padx=10, pady=8)

        announcement = ttk.LabelFrame(frame, text="播报文案")
        announcement.pack(fill=tk.X, pady=(10, 0))
        ttk.Label(announcement, text="默认欢迎语").grid(row=0, column=0, padx=6, pady=8, sticky=tk.W)
        ttk.Entry(announcement, textvariable=self.known_announcement_var, width=26).grid(row=0, column=1, padx=6, pady=8, sticky=tk.W)
        ttk.Checkbutton(announcement, text="播报陌生人", variable=self.unknown_announcement_enabled_var).grid(row=0, column=2, padx=6, pady=8)
        ttk.Label(announcement, text="陌生人文案").grid(row=1, column=0, padx=6, pady=8, sticky=tk.W)
        ttk.Entry(announcement, textvariable=self.unknown_announcement_var, width=48).grid(row=1, column=1, columnspan=2, padx=6, pady=8, sticky=tk.W)
        ttk.Button(announcement, text="读取播报配置", command=self.refresh_announcement_config).grid(row=0, column=3, padx=10, pady=8)
        ttk.Button(announcement, text="应用播报配置", command=self.apply_announcement_config).grid(row=1, column=3, padx=10, pady=8)
        return frame

    def _face_review_tab(self, parent):
        frame = ttk.Frame(parent, padding=10)

        toolbar = ttk.Frame(frame)
        toolbar.pack(fill=tk.X)
        ttk.Label(toolbar, text="Face HTTP").pack(side=tk.LEFT, padx=(0, 6))
        ttk.Entry(toolbar, textvariable=self.face_api_var, width=34).pack(side=tk.LEFT, padx=6)
        ttk.Label(toolbar, text="筛选").pack(side=tk.LEFT, padx=(16, 6))
        ttk.Combobox(
            toolbar,
            textvariable=self.face_filter_var,
            values=["unknown", "known", "corrected", "ignored", "deleted", "false_positive", "all"],
            width=12,
            state="readonly",
        ).pack(side=tk.LEFT, padx=6)
        ttk.Button(toolbar, text="刷新", command=self.refresh_face_events).pack(side=tk.LEFT, padx=6)
        ttk.Label(toolbar, text="通道").pack(side=tk.LEFT, padx=(16, 6))
        ttk.Label(toolbar, textvariable=self.face_channel_var).pack(side=tk.LEFT, padx=6)

        body = ttk.Frame(frame)
        body.pack(fill=tk.BOTH, expand=True, pady=(10, 8))
        lists = ttk.Frame(body)
        lists.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        events_frame = ttk.LabelFrame(lists, text="识别事件")
        events_frame.pack(fill=tk.BOTH, expand=True)
        self.face_tree = ttk.Treeview(events_frame, columns=("time", "name", "confidence", "status"), show="headings", height=9)
        for key, label, width in [
            ("time", "时间", 140),
            ("name", "人名", 100),
            ("confidence", "置信度", 80),
            ("status", "状态", 90),
        ]:
            self.face_tree.heading(key, text=label)
            self.face_tree.column(key, width=width, stretch=True)
        self.face_tree.pack(fill=tk.BOTH, expand=True)
        self.face_tree.bind("<<TreeviewSelect>>", self.on_face_selected)

        people_frame = ttk.LabelFrame(lists, text="已注册人员清单")
        people_frame.pack(fill=tk.BOTH, expand=True, pady=(8, 0))
        self.people_tree = ttk.Treeview(people_frame, columns=("name", "samples", "greeting", "updated"), show="headings", height=5)
        for key, label, width in [
            ("name", "人员", 100),
            ("samples", "样本", 55),
            ("greeting", "专属播报", 180),
            ("updated", "更新时间", 140),
        ]:
            self.people_tree.heading(key, text=label)
            self.people_tree.column(key, width=width, stretch=True)
        self.people_tree.pack(fill=tk.BOTH, expand=True)
        self.people_tree.bind("<<TreeviewSelect>>", self.on_person_selected)

        detail = ttk.LabelFrame(body, text="详情与标注", padding=8)
        detail.pack(side=tk.LEFT, fill=tk.Y, padx=(10, 0))
        self.face_image_label = ttk.Label(detail, text="选择事件后可加载缩略图", anchor=tk.CENTER)
        self.face_image_label.pack(fill=tk.X, pady=(0, 8))
        ttk.Button(detail, text="加载缩略图", command=self.load_selected_face_thumb).pack(fill=tk.X, pady=(0, 8))
        ttk.Label(detail, textvariable=self.face_detail_var, wraplength=260, justify=tk.LEFT).pack(fill=tk.X, pady=(0, 8))
        ttk.Label(detail, text="已有人员").pack(anchor=tk.W)
        self.face_people_combo = ttk.Combobox(detail, textvariable=self.face_person_var, width=26)
        self.face_people_combo.pack(fill=tk.X, pady=(2, 8))
        ttk.Label(detail, text="新建/修正为").pack(anchor=tk.W)
        ttk.Entry(detail, textvariable=self.face_new_person_var, width=28).pack(fill=tk.X, pady=(2, 8))
        ttk.Label(detail, text="专属播报").pack(anchor=tk.W)
        ttk.Entry(detail, textvariable=self.face_greeting_var, width=28).pack(fill=tk.X, pady=(2, 8))
        ttk.Button(detail, text="更新人员播报", command=self.apply_person_announcement).pack(fill=tk.X, pady=(0, 8))
        ttk.Button(detail, text="确认标为已有人员", command=lambda: self.apply_face_annotation_now("assign_existing")).pack(fill=tk.X, pady=2)
        ttk.Button(detail, text="确认新建人员", command=lambda: self.apply_face_annotation_now("create_person")).pack(fill=tk.X, pady=2)
        ttk.Separator(detail).pack(fill=tk.X, pady=8)
        ttk.Button(detail, text="加入队列：标为已有人员", command=lambda: self.queue_face_annotation("assign_existing")).pack(fill=tk.X, pady=2)
        ttk.Button(detail, text="加入队列：新建人员", command=lambda: self.queue_face_annotation("create_person")).pack(fill=tk.X, pady=2)
        ttk.Button(detail, text="保持陌生人", command=lambda: self.queue_face_annotation("keep_unknown")).pack(fill=tk.X, pady=2)
        ttk.Button(detail, text="删除样本", command=lambda: self.queue_face_annotation("delete_event")).pack(fill=tk.X, pady=2)

        queue_frame = ttk.LabelFrame(frame, text="待提交队列", padding=8)
        queue_frame.pack(fill=tk.X)
        self.face_queue_tree = ttk.Treeview(queue_frame, columns=("event", "action", "person"), show="headings", height=4)
        for key, label, width in [("event", "事件", 180), ("action", "动作", 130), ("person", "人员", 120)]:
            self.face_queue_tree.heading(key, text=label)
            self.face_queue_tree.column(key, width=width, stretch=True)
        self.face_queue_tree.pack(side=tk.LEFT, fill=tk.X, expand=True)
        buttons = ttk.Frame(queue_frame)
        buttons.pack(side=tk.LEFT, padx=(10, 0))
        ttk.Button(buttons, text="标为非人脸", command=lambda: self.apply_face_annotation_now("mark_false_positive")).pack(fill=tk.X, pady=2)
        ttk.Button(buttons, text="队列：非人脸", command=lambda: self.queue_face_annotation("mark_false_positive")).pack(fill=tk.X, pady=2)
        ttk.Button(buttons, text="移除选中", command=self.remove_selected_face_queue_item).pack(fill=tk.X, pady=2)
        ttk.Button(buttons, text="清空", command=self.clear_face_queue).pack(fill=tk.X, pady=2)
        ttk.Button(buttons, text="一键同步", command=self.apply_face_queue).pack(fill=tk.X, pady=2)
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
        if self.command_running:
            messagebox.showinfo("正在执行", "上一条串口命令还没有结束。")
            return
        shell = self.shell
        http_command = None if shell is not None else board_http_command(parts)
        if shell is None and http_command is None:
            messagebox.showwarning("未连接", "请先连接串口。")
            return
        self.command_running = True
        self.busy_var.set("执行中...")

        def worker():
            try:
                if shell is not None:
                    payload = shell.run_json(parts)
                    self.results.put(("ok", parts, payload, summarize))
                    return
                method, args = http_command
                client = FaceHttpClient(self.face_api_var.get().strip())
                if method == "maintenance_status":
                    payload = client.maintenance_status()
                elif method == "service_status":
                    payload = client.service_status(args[0])
                elif method == "service_restart":
                    payload = client.restart_service(args[0])
                else:
                    raise FaceClientError("unsupported HTTP maintenance command")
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
                threshold=self.threshold_var.get(),
                detector_threshold=self.detector_threshold_var.get(),
                min_face_size=self.min_face_size_var.get(),
                min_blur=self.min_blur_var.get(),
                brightness_min=self.brightness_min_var.get(),
                brightness_max=self.brightness_max_var.get(),
                poll=self.poll_var.get(),
                ha_webhook=self.ha_webhook_var.get(),
                poll_interval=self.poll_interval_var.get(),
            )
        )

    def face_clients_with_fallback(self):
        base_url = self.face_api_var.get().strip()
        return FaceHttpClient(base_url), FaceSerialClient(self.shell) if self.shell is not None else None

    def refresh_announcement_config(self):
        if self.command_running:
            messagebox.showinfo("正在执行", "上一条命令还没有结束。")
            return
        self.command_running = True
        self.busy_var.set("读取播报配置...")

        def worker():
            http_client, serial_client = self.face_clients_with_fallback()
            try:
                payload = http_client.get_announcement_config()
                self.results.put(("announcement_config", "HTTP", payload, None))
            except Exception as http_exc:
                if serial_client is None:
                    self.results.put(("face_error", "HTTP", http_exc, None))
                    return
                try:
                    payload = serial_client.get_announcement_config()
                    self.results.put(("announcement_config", "串口", payload, None))
                except Exception as serial_exc:
                    self.results.put(("face_error", "串口", serial_exc, None))

        threading.Thread(target=worker, daemon=True).start()

    def apply_announcement_config(self):
        if self.command_running:
            messagebox.showinfo("正在执行", "上一条命令还没有结束。")
            return
        self.command_running = True
        self.busy_var.set("应用播报配置...")
        known_text = self.known_announcement_var.get()
        unknown_enabled = self.unknown_announcement_enabled_var.get()
        unknown_text = self.unknown_announcement_var.get()

        def worker():
            http_client, serial_client = self.face_clients_with_fallback()
            try:
                payload = http_client.set_announcement_config(known_text, unknown_enabled, unknown_text)
                self.results.put(("announcement_config", "HTTP", payload, None))
            except Exception as http_exc:
                if serial_client is None:
                    self.results.put(("face_error", "HTTP", http_exc, None))
                    return
                try:
                    payload = serial_client.set_announcement_config(known_text, unknown_enabled, unknown_text)
                    self.results.put(("announcement_config", "串口", payload, None))
                except Exception as serial_exc:
                    self.results.put(("face_error", "串口", serial_exc, None))

        threading.Thread(target=worker, daemon=True).start()

    def selected_face_event(self):
        selected = self.face_tree.selection()
        if not selected:
            return None
        event_id = selected[0]
        for event in self.face_events:
            if str(event.get("event_id")) == event_id:
                return event
        return None

    def selected_or_entered_person(self):
        event = self.selected_face_event()
        person = self.face_new_person_var.get().strip() or self.face_person_var.get().strip()
        if not person and event and event.get("classification") != "unknown":
            person = str(event.get("name", "")).strip()
        return person

    def face_serial_client(self):
        shell = self.require_shell()
        return FaceSerialClient(shell) if shell is not None else None

    def refresh_face_events(self):
        if self.command_running:
            messagebox.showinfo("正在执行", "上一条命令还没有结束。")
            return
        self.command_running = True
        self.busy_var.set("刷新人脸...")
        status = self.face_filter_var.get().strip() or "unknown"
        base_url = self.face_api_var.get().strip()

        def worker():
            try:
                client = FaceHttpClient(base_url)
                events = client.list_events(status=status, limit=50)
                people = client.list_people()
                self.results.put(("face_events", "HTTP", events, people))
            except Exception as http_exc:
                if self.shell is None:
                    self.results.put(("face_error", "HTTP", http_exc, None))
                    return
                try:
                    client = FaceSerialClient(self.shell)
                    events = client.list_events(status=status, limit=20)
                    people = client.list_people()
                    self.results.put(("face_events", "串口", events, people))
                except Exception as serial_exc:
                    self.results.put(("face_error", "串口", serial_exc, None))

        threading.Thread(target=worker, daemon=True).start()

    def populate_face_events(self, events_payload, people_payload, channel):
        self.face_channel_var.set(channel)
        self.face_events = list(events_payload.get("events", []))
        self.face_people = list(people_payload.get("people", []))
        names = [person.get("name", "") for person in self.face_people if person.get("name")]
        self.face_people_combo.configure(values=names)
        for item in self.face_tree.get_children():
            self.face_tree.delete(item)
        for item in self.people_tree.get_children():
            self.people_tree.delete(item)
        for event in self.face_events:
            confidence = event.get("confidence", "")
            if isinstance(confidence, (int, float)):
                confidence = f"{confidence:.3f}"
            self.face_tree.insert(
                "",
                tk.END,
                iid=str(event.get("event_id")),
                values=(
                    event.get("timestamp", ""),
                    event.get("name", ""),
                    confidence,
                    event.get("classification", ""),
                ),
            )
        for name, sample_count, greeting, updated_at in build_people_rows(self.face_people):
            self.people_tree.insert("", tk.END, iid=name, values=(name, sample_count, greeting, updated_at))
        self.write_output(f"人脸事件已刷新：{len(self.face_events)} 条，通道 {channel}。")

    def on_person_selected(self, _event=None):
        selected = self.people_tree.selection()
        if not selected:
            return
        name = selected[0]
        person_info = next((person for person in self.face_people if person.get("name") == name), {})
        self.face_person_var.set(name)
        self.face_new_person_var.set("")
        self.face_greeting_var.set(person_info.get("greeting", ""))
        self.write_output(f"已选择注册人员：{name}")

    def on_face_selected(self, _event=None):
        event = self.selected_face_event()
        if not event:
            self.face_detail_var.set("未选择人脸事件")
            self.face_image_label.configure(text="选择事件后可加载缩略图", image="")
            return
        quality = event.get("quality", {})
        person_name = str(event.get("name", "") or "")
        person_info = next((person for person in self.face_people if person.get("name") == person_name), {})
        self.face_greeting_var.set(person_info.get("greeting", ""))
        self.face_detail_var.set(
            "\n".join(
                [
                    f"事件: {event.get('event_id', '')}",
                    f"状态: {event.get('classification', '')}",
                    f"人名: {event.get('name', '')}",
                    f"置信度: {event.get('confidence', '')}",
                    f"人脸尺寸: {quality.get('face_width', '-')} x {quality.get('face_height', '-')}",
                ]
            )
        )

        self.face_detail_var.set(
            self.face_detail_var.get()
            + f"\n检测置信度: {event.get('detector_confidence', '')}"
            + f"\n清晰度: {quality.get('blur_score', '-')}"
            + f"\n亮度: {quality.get('brightness', '-')}"
        )

    def load_selected_face_thumb(self):
        event = self.selected_face_event()
        if not event:
            messagebox.showwarning("未选择事件", "请先选择一条人脸事件。")
            return
        if self.command_running:
            messagebox.showinfo("正在执行", "上一条命令还没有结束。")
            return
        self.command_running = True
        self.busy_var.set("加载缩略图...")
        event_id = event["event_id"]
        base_url = self.face_api_var.get().strip()

        def worker():
            try:
                image_bytes = FaceHttpClient(base_url).get_thumb(event_id)
                self.results.put(("face_thumb", "HTTP", event_id, image_bytes))
            except Exception as http_exc:
                if self.shell is None:
                    self.results.put(("face_error", "HTTP", http_exc, None))
                    return
                try:
                    image_bytes = FaceSerialClient(self.shell).get_thumb(event_id)
                    self.results.put(("face_thumb", "串口", event_id, image_bytes))
                except Exception as serial_exc:
                    self.results.put(("face_error", "串口", serial_exc, None))

        threading.Thread(target=worker, daemon=True).start()

    def show_face_thumb(self, image_bytes, channel):
        self.face_channel_var.set(channel)
        if Image is None or ImageTk is None:
            self.face_image_label.configure(text="已加载缩略图；当前未安装 Pillow，不能内嵌预览。", image="")
            return
        image = Image.open(io.BytesIO(image_bytes))
        image.thumbnail((240, 180))
        self.face_photo = ImageTk.PhotoImage(image)
        self.face_image_label.configure(image=self.face_photo, text="")

    def queue_face_annotation(self, action):
        event = self.selected_face_event()
        if not event:
            messagebox.showwarning("未选择事件", "请先选择一条人脸事件。")
            return
        try:
            item = build_direct_annotation_item(
                event["event_id"],
                action,
                existing_person=self.face_person_var.get(),
                new_person=self.face_new_person_var.get(),
                greeting=self.face_greeting_var.get(),
            )
        except ValueError:
            messagebox.showwarning("缺少人员", "请选择已有人员或输入新人员名称。")
            return
        self.face_queue.add(item)
        self.refresh_face_queue()

    def apply_face_annotation_now(self, action):
        event = self.selected_face_event()
        if not event:
            messagebox.showwarning("未选择事件", "请先选择一条人脸事件。")
            return
        try:
            item = build_direct_annotation_item(
                event["event_id"],
                action,
                existing_person=self.face_person_var.get(),
                new_person=self.face_new_person_var.get(),
                greeting=self.face_greeting_var.get(),
            )
        except ValueError:
            messagebox.showwarning("缺少人员", "请选择已有人员或输入新人员名称。")
            return
        if self.command_running:
            messagebox.showinfo("正在执行", "上一条命令还没有结束。")
            return
        self.command_running = True
        self.busy_var.set("确认人脸标注...")
        base_url = self.face_api_var.get().strip()

        def worker():
            try:
                payload = FaceHttpClient(base_url).apply_annotations([item])
                self.results.put(("face_direct_apply", "HTTP", payload, None))
            except Exception as http_exc:
                if self.shell is None:
                    self.results.put(("face_error", "HTTP", http_exc, None))
                    return
                try:
                    payload = FaceSerialClient(self.shell).apply_annotations([item])
                    self.results.put(("face_direct_apply", "串口", payload, None))
                except Exception as serial_exc:
                    self.results.put(("face_error", "串口", serial_exc, None))

        threading.Thread(target=worker, daemon=True).start()

    def apply_person_announcement(self):
        person = self.selected_or_entered_person()
        if not person:
            messagebox.showwarning("缺少人员", "请选择已有人员或输入人员名称。")
            return
        if self.command_running:
            messagebox.showinfo("正在执行", "上一条命令还没有结束。")
            return
        self.command_running = True
        self.busy_var.set("更新人员播报...")
        greeting = self.face_greeting_var.get()

        def worker():
            http_client, serial_client = self.face_clients_with_fallback()
            try:
                payload = http_client.set_person_announcement(person, greeting)
                self.results.put(("person_announcement", "HTTP", payload, None))
            except Exception as http_exc:
                if serial_client is None:
                    self.results.put(("face_error", "HTTP", http_exc, None))
                    return
                try:
                    payload = serial_client.set_person_announcement(person, greeting)
                    self.results.put(("person_announcement", "串口", payload, None))
                except Exception as serial_exc:
                    self.results.put(("face_error", "串口", serial_exc, None))

        threading.Thread(target=worker, daemon=True).start()

    def refresh_face_queue(self):
        for item in self.face_queue_tree.get_children():
            self.face_queue_tree.delete(item)
        for item in self.face_queue.items:
            event_id = str(item.get("event_id"))
            self.face_queue_tree.insert("", tk.END, iid=event_id, values=(event_id, item.get("action", ""), item.get("person", "")))

    def remove_selected_face_queue_item(self):
        selected = set(self.face_queue_tree.selection())
        if selected:
            self.face_queue.remove_event_ids(selected)
            self.refresh_face_queue()

    def clear_face_queue(self):
        self.face_queue.clear()
        self.refresh_face_queue()

    def apply_face_queue(self):
        if not self.face_queue.items:
            messagebox.showinfo("没有待提交项", "请先添加人脸标注。")
            return
        if self.command_running:
            messagebox.showinfo("正在执行", "上一条命令还没有结束。")
            return
        self.command_running = True
        self.busy_var.set("同步人脸标注...")
        items = list(self.face_queue.items)
        base_url = self.face_api_var.get().strip()

        def worker():
            try:
                payload = FaceHttpClient(base_url).apply_annotations(items)
                self.results.put(("face_apply", "HTTP", payload, None))
            except Exception as http_exc:
                if self.shell is None:
                    self.results.put(("face_error", "HTTP", http_exc, None))
                    return
                try:
                    payload = FaceSerialClient(self.shell).apply_annotations(items)
                    self.results.put(("face_apply", "串口", payload, None))
                except Exception as serial_exc:
                    self.results.put(("face_error", "串口", serial_exc, None))

        threading.Thread(target=worker, daemon=True).start()

    def _drain_results(self):
        try:
            while True:
                item = self.results.get_nowait()
                kind = item[0]
                self.command_running = False
                self.busy_var.set("")
                if kind == "face_events":
                    _kind, channel, events, people = item
                    self.populate_face_events(events, people, channel)
                elif kind == "face_apply":
                    _kind, channel, payload, _unused = item
                    self.face_channel_var.set(channel)
                    applied = {result.get("event_id") for result in payload.get("results", []) if result.get("status") == "applied"}
                    self.face_queue.remove_event_ids(applied)
                    self.refresh_face_queue()
                    self.write_output(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
                    self.refresh_face_events()
                elif kind == "face_direct_apply":
                    _kind, channel, payload, _unused = item
                    self.face_channel_var.set(channel)
                    self.write_output(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
                    if payload.get("ok"):
                        messagebox.showinfo("标注完成", "人脸标注已同步到 1126B。")
                    self.refresh_face_events()
                elif kind == "face_thumb":
                    _kind, channel, _event_id, image_bytes = item
                    self.show_face_thumb(image_bytes, channel)
                elif kind == "announcement_config":
                    _kind, channel, payload, _unused = item
                    self.face_channel_var.set(channel)
                    config = payload.get("config", {})
                    if "known_spoken_text" in config:
                        self.known_announcement_var.set(config.get("known_spoken_text", ""))
                    if "unknown_spoken_enabled" in config:
                        self.unknown_announcement_enabled_var.set(bool(config.get("unknown_spoken_enabled")))
                    if "unknown_spoken_text" in config:
                        self.unknown_announcement_var.set(config.get("unknown_spoken_text", ""))
                    self.write_output(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
                elif kind == "person_announcement":
                    _kind, channel, payload, _unused = item
                    self.face_channel_var.set(channel)
                    self.write_output(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
                    self.refresh_face_events()
                elif kind == "face_error":
                    _kind, channel, value, _unused = item
                    self.face_channel_var.set(face_channel_label(channel == "HTTP", self.shell is not None))
                    self.write_output(f"人脸管理失败 ({channel}): {value}")
                    messagebox.showerror("人脸管理失败", str(value))
                else:
                    _kind, parts, value, summarize = item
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
