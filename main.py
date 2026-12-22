#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
工行纪念币抢购助手 v1.0
面向无编程基础用户的简易纪念币自动预约工具
"""

import calendar
import os
import queue
import threading
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
from datetime import datetime, date

import config
import settings as smod
from settings import AppSettings, save_settings, load_settings
import automation


# ────────────────────────────────────────────────────────────────
# 全局变量
# ────────────────────────────────────────────────────────────────
log_queue   = queue.Queue()   # 子线程→主线程的日志队列
stop_event  = threading.Event()
worker_thread = None


# ────────────────────────────────────────────────────────────────
# 辅助函数
# ────────────────────────────────────────────────────────────────

def enqueue_log(msg: str):
    """供子线程调用，将日志放入队列"""
    log_queue.put(msg)


def append_log(text_widget: scrolledtext.ScrolledText, msg: str):
    """在日志框末尾追加一行"""
    text_widget.configure(state="normal")
    text_widget.insert(tk.END, msg + "\n")
    text_widget.see(tk.END)
    text_widget.configure(state="disabled")


def poll_log_queue(root: tk.Tk, log_widget: scrolledtext.ScrolledText):
    """每 100ms 从队列读取日志并显示，运行在主线程"""
    while not log_queue.empty():
        msg = log_queue.get_nowait()
        append_log(log_widget, msg)
    root.after(100, poll_log_queue, root, log_widget)


def collect_settings(fields: dict) -> AppSettings:
    """从 GUI 字段收集当前设置"""
    adv_raw = fields["advance_seconds"].get().strip()
    try:
        advance_seconds = int(adv_raw) if adv_raw else 30
    except ValueError:
        raise ValueError("提前准备秒数请填写整数（例如 30）")
    if advance_seconds < 10:
        raise ValueError("提前准备秒数不能小于 10 秒")

    return AppSettings(
        real_name       = fields["real_name"].get().strip(),
        id_number       = fields["id_number"].get().strip(),
        phone           = fields["phone"].get().strip(),
        province        = fields["province"].get().strip(),
        city            = fields["city"].get().strip(),
        district        = fields["district"].get().strip(),
        branch          = fields["branch"].get().strip(),
        target_date     = fields["target_date"].get().strip(),
        target_time     = fields["target_time"].get().strip(),
        advance_seconds = advance_seconds,
        coin_index      = fields["coin_index"].get(),
        manual_submit   = bool(fields["manual_submit"].get()),
    )


def apply_settings_to_gui(s: AppSettings, fields: dict):
    """把 AppSettings 数据写入 GUI 字段"""
    for key in ("real_name", "id_number", "phone",
                "province", "city", "district", "branch"):
        fields[key].delete(0, tk.END)
        fields[key].insert(0, getattr(s, key))
    if s.target_date:
        fields["target_date"].set(s.target_date)
    if s.target_time:
        fields["target_time"].set(s.target_time)
    fields["advance_seconds"].delete(0, tk.END)
    fields["advance_seconds"].insert(0, str(s.advance_seconds))
    fields["coin_index"].set(s.coin_index if s.coin_index in ("0", "1") else "1")
    fields["manual_submit"].set(bool(s.manual_submit))


def validate_settings(s: AppSettings) -> str:
    """
    验证必填项，返回错误信息字符串；
    无错误返回空字符串。
    """
    if not s.real_name:
        return "请填写真实姓名"
    if not s.id_number or len(s.id_number) not in (15, 18):
        return "请填写正确的身份证号码（15位或18位）"
    if not s.phone or not s.phone.isdigit() or len(s.phone) != 11:
        return "请填写正确的手机号码（11位数字）"
    if not s.target_date:
        return "请填写抢购日期"
    if not s.target_time:
        return "请填写抢购时间"
    try:
        datetime.strptime(f"{s.target_date} {s.target_time}", "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return "日期格式应为 2026-03-10，时间格式应为 10:00:00"
    return ""


# ────────────────────────────────────────────────────────────────
# 日期 / 时间选择器控件
# ────────────────────────────────────────────────────────────────

class CalendarPopup(tk.Toplevel):
    """弹出式月历日期选择器"""

    def __init__(self, parent, initial_date: date, on_select, anchor_widget=None):
        super().__init__(parent)
        self.title("选择日期")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self._on_select = on_select
        self._selected = initial_date
        self._year = initial_date.year
        self._month = initial_date.month

        container = ttk.Frame(self, padding=8)
        container.pack(fill="both", expand=True)

        # 顶部年月导航
        nav = ttk.Frame(container)
        nav.pack(fill="x", pady=(0, 6))
        ttk.Button(nav, text="◀", width=3, command=self._prev_month).pack(side="left")
        self._lbl_ym = ttk.Label(nav, text="", font=("Microsoft YaHei", 10, "bold"), anchor="center")
        self._lbl_ym.pack(side="left", expand=True, fill="x")
        ttk.Button(nav, text="▶", width=3, command=self._next_month).pack(side="right")

        # 日期网格容器
        self._grid_frame = ttk.Frame(container)
        self._grid_frame.pack()

        # 底部“今天”快捷按钮
        footer = ttk.Frame(container)
        footer.pack(fill="x", pady=(6, 0))
        ttk.Button(footer, text="今天", width=8, command=self._pick_today).pack(side="right")

        self._render()

        # 定位在按钮附近
        self.update_idletasks()
        if anchor_widget is not None:
            x = anchor_widget.winfo_rootx()
            y = anchor_widget.winfo_rooty() + anchor_widget.winfo_height() + 2
            self.geometry(f"+{x}+{y}")

        self.bind("<Escape>", lambda _e: self.destroy())

    def _prev_month(self):
        if self._month == 1:
            self._year -= 1
            self._month = 12
        else:
            self._month -= 1
        self._render()

    def _next_month(self):
        if self._month == 12:
            self._year += 1
            self._month = 1
        else:
            self._month += 1
        self._render()

    def _pick_today(self):
        self._choose(date.today())

    def _choose(self, d: date):
        self._on_select(d)
        self.destroy()

    def _render(self):
        for w in self._grid_frame.winfo_children():
            w.destroy()

        self._lbl_ym.config(text=f"{self._year}年 {self._month:02d}月")
        today = date.today()

        weekdays = ("一", "二", "三", "四", "五", "六", "日")
        for c, wd in enumerate(weekdays):
            fg = "#c0392b" if c >= 5 else "#555555"
            tk.Label(
                self._grid_frame, text=wd, width=4,
                font=("Microsoft YaHei", 9, "bold"), fg=fg
            ).grid(row=0, column=c, padx=1, pady=2)

        weeks = calendar.Calendar(firstweekday=0).monthdayscalendar(self._year, self._month)
        for r, week in enumerate(weeks, start=1):
            for c, day_num in enumerate(week):
                if day_num == 0:
                    tk.Label(self._grid_frame, text="", width=4).grid(row=r, column=c, padx=1, pady=1)
                    continue
                d = date(self._year, self._month, day_num)
                is_sel = (d == self._selected)
                is_today = (d == today)
                bg = "#0078d7" if is_sel else ("#e6f2ff" if is_today else "#f5f5f5")
                fg = "white" if is_sel else ("#005a9e" if is_today else "#222222")
                btn = tk.Button(
                    self._grid_frame,
                    text=str(day_num),
                    width=4,
                    relief="flat",
                    bg=bg,
                    fg=fg,
                    activebackground="#005a9e",
                    activeforeground="white",
                    font=("Microsoft YaHei", 9, "bold" if (is_sel or is_today) else "normal"),
                    cursor="hand2",
                    command=lambda chosen=d: self._choose(chosen),
                )
                btn.grid(row=r, column=c, padx=1, pady=1)


class DatePicker(ttk.Frame):
    """年/月/日下拉 + 弹出日历选择器"""

    def __init__(self, parent, initial: str = "", font=("Microsoft YaHei", 10)):
        super().__init__(parent)
        today = date.today()
        years = [str(y) for y in range(today.year - 1, today.year + 4)]
        months = [f"{m:02d}" for m in range(1, 13)]

        self.year_var = tk.StringVar()
        self.month_var = tk.StringVar()
        self.day_var = tk.StringVar()

        self.cb_year = ttk.Combobox(self, textvariable=self.year_var, values=years,
                                    width=5, state="readonly", font=font)
        self.cb_month = ttk.Combobox(self, textvariable=self.month_var, values=months,
                                     width=3, state="readonly", font=font)
        self.cb_day = ttk.Combobox(self, textvariable=self.day_var, values=[],
                                   width=3, state="readonly", font=font)
        self.btn_cal = ttk.Button(self, text="📅 日历", width=7, command=self._open_calendar)

        self.cb_year.pack(side="left")
        ttk.Label(self, text="年", font=font).pack(side="left", padx=(2, 4))
        self.cb_month.pack(side="left")
        ttk.Label(self, text="月", font=font).pack(side="left", padx=(2, 4))
        self.cb_day.pack(side="left")
        ttk.Label(self, text="日", font=font).pack(side="left", padx=(2, 6))
        self.btn_cal.pack(side="left")

        self.cb_year.bind("<<ComboboxSelected>>", self._sync_days)
        self.cb_month.bind("<<ComboboxSelected>>", self._sync_days)

        self.set(initial or today.strftime("%Y-%m-%d"))

    def _sync_days(self, _event=None):
        try:
            y = int(self.year_var.get())
            m = int(self.month_var.get())
        except ValueError:
            return
        max_day = calendar.monthrange(y, m)[1]
        days = [f"{d:02d}" for d in range(1, max_day + 1)]
        self.cb_day["values"] = days
        try:
            cur = int(self.day_var.get())
        except ValueError:
            cur = 1
        if cur > max_day:
            self.day_var.set(f"{max_day:02d}")
        elif cur < 1:
            self.day_var.set("01")

    def _open_calendar(self):
        try:
            d = datetime.strptime(self.get(), "%Y-%m-%d").date()
        except ValueError:
            d = date.today()
        CalendarPopup(self.winfo_toplevel(), d, self._on_calendar_pick, anchor_widget=self.btn_cal)

    def _on_calendar_pick(self, d: date):
        self.set(d.strftime("%Y-%m-%d"))

    def get(self) -> str:
        return f"{self.year_var.get()}-{self.month_var.get()}-{self.day_var.get()}"

    def set(self, value: str):
        try:
            d = datetime.strptime(value.strip(), "%Y-%m-%d").date()
        except ValueError:
            d = date.today()
        y_str = str(d.year)
        if y_str not in self.cb_year["values"]:
            self.cb_year["values"] = sorted(set(list(self.cb_year["values"]) + [y_str]))
        self.year_var.set(y_str)
        self.month_var.set(f"{d.month:02d}")
        self._sync_days()
        self.day_var.set(f"{d.day:02d}")


class TimePicker(ttk.Frame):
    """时 / 分 / 秒下拉 + 常用时间快捷按钮"""

    def __init__(self, parent, initial: str = "22:00:00", font=("Microsoft YaHei", 10)):
        super().__init__(parent)
        hours = [f"{h:02d}" for h in range(24)]
        mins_secs = [f"{i:02d}" for i in range(60)]

        self.hour_var = tk.StringVar()
        self.min_var = tk.StringVar()
        self.sec_var = tk.StringVar()

        self.cb_hour = ttk.Combobox(self, textvariable=self.hour_var, values=hours,
                                    width=3, state="readonly", font=font)
        self.cb_min = ttk.Combobox(self, textvariable=self.min_var, values=mins_secs,
                                   width=3, state="readonly", font=font)
        self.cb_sec = ttk.Combobox(self, textvariable=self.sec_var, values=mins_secs,
                                   width=3, state="readonly", font=font)

        self.cb_hour.pack(side="left")
        ttk.Label(self, text="时", font=font).pack(side="left", padx=(2, 4))
        self.cb_min.pack(side="left")
        ttk.Label(self, text="分", font=font).pack(side="left", padx=(2, 4))
        self.cb_sec.pack(side="left")
        ttk.Label(self, text="秒", font=font).pack(side="left", padx=(2, 8))

        for preset in ("22:00", "22:30", "10:00"):
            ttk.Button(
                self, text=preset, width=5,
                command=lambda t=f"{preset}:00": self.set(t)
            ).pack(side="left", padx=2)

        self.set(initial or "22:30:00")

    def get(self) -> str:
        return f"{self.hour_var.get()}:{self.min_var.get()}:{self.sec_var.get()}"

    def set(self, value: str):
        cleaned = value.strip().replace("：", ":")
        if len(cleaned) == 5 and cleaned.count(":") == 1:
            cleaned += ":00"
        try:
            dt = datetime.strptime(cleaned, "%H:%M:%S")
            self.hour_var.set(f"{dt.hour:02d}")
            self.min_var.set(f"{dt.minute:02d}")
            self.sec_var.set(f"{dt.second:02d}")
        except ValueError:
            self.hour_var.set("22")
            self.min_var.set("30")
            self.sec_var.set("00")


# ────────────────────────────────────────────────────────────────
# 主窗口
# ────────────────────────────────────────────────────────────────

def build_gui():
    root = tk.Tk()
    root.title("工行纪念币抢购助手  v1.0")
    root.resizable(False, False)

    # 字体（Windows 下 Microsoft YaHei 渲染中文最佳）
    FONT   = ("Microsoft YaHei", 10)
    FONT_B = ("Microsoft YaHei", 10, "bold")
    FONT_S = ("Microsoft YaHei",  9)
    FONT_L = ("Consolas",  9)

    PAD = {"padx": 8, "pady": 4}

    # ── 主容器 ──────────────────────────────────────────────────
    main_frame = ttk.Frame(root, padding=10)
    main_frame.pack(fill="both", expand=True)

    fields = {}  # 存储所有 Entry 控件，key=字段名

    # ── 1. 个人信息区 ────────────────────────────────────────────
    info_frame = ttk.LabelFrame(main_frame, text="  个人信息  ", padding=8)
    info_frame.grid(row=0, column=0, sticky="ew", **PAD)
    info_frame.columnconfigure(1, weight=1)

    info_rows = [
        ("real_name", "真实姓名：",   False),
        ("id_number", "身份证号：",   False),
        ("phone",     "手机号码：",   False),
    ]
    for r, (key, label, secret) in enumerate(info_rows):
        ttk.Label(info_frame, text=label, font=FONT).grid(
            row=r, column=0, sticky="w", padx=4, pady=3)
        e = ttk.Entry(info_frame, width=28, font=FONT,
                      show="*" if secret else "")
        e.grid(row=r, column=1, sticky="ew", padx=4, pady=3)
        fields[key] = e

    # ── 2. 兑换网点区 ────────────────────────────────────────────
    branch_frame = ttk.LabelFrame(main_frame, text="  兑换网点（可选，留空则不选择）  ", padding=8)
    branch_frame.grid(row=1, column=0, sticky="ew", **PAD)
    branch_frame.columnconfigure(1, weight=1)

    branch_rows = [
        ("province", "省行：",   "例：北京市 / 广东省"),
        ("city",     "分行：",   "例：北京市 / 广州市"),
        ("district", "市区：",   "例：海淀区 / 天河区（含部分名称即可）"),
        ("branch",   "支行：",   "例：中关村支行（含部分名称即可）"),
    ]
    for r, (key, label, placeholder) in enumerate(branch_rows):
        ttk.Label(branch_frame, text=label, font=FONT).grid(
            row=r, column=0, sticky="w", padx=4, pady=3)
        e = ttk.Entry(branch_frame, width=28, font=FONT)
        e.grid(row=r, column=1, sticky="ew", padx=4, pady=3)
        ttk.Label(branch_frame, text=placeholder, font=FONT_S,
                  foreground="gray").grid(row=r, column=2, sticky="w", padx=4)
        fields[key] = e

    # ── 3. 抢购时间与品种区 ──────────────────────────────────────
    time_frame = ttk.LabelFrame(main_frame, text="  抢购时间与品种  ", padding=8)
    time_frame.grid(row=2, column=0, sticky="ew", **PAD)
    time_frame.columnconfigure(1, weight=1)

    ttk.Label(time_frame, text="预约品种：", font=FONT).grid(
        row=0, column=0, sticky="w", padx=4, pady=3)
    coin_var = tk.StringVar(value="1")
    coin_radio_frame = ttk.Frame(time_frame)
    coin_radio_frame.grid(row=0, column=1, columnspan=2, sticky="w", padx=4, pady=3)
    for idx_val, idx_label in config.COIN_OPTIONS:
        ttk.Radiobutton(
            coin_radio_frame, text=idx_label, value=idx_val, variable=coin_var
        ).pack(side="left", padx=(0, 10))
    fields["coin_index"] = coin_var

    today_str = datetime.now().strftime("%Y-%m-%d")

    ttk.Label(time_frame, text="抢购日期：", font=FONT).grid(
        row=1, column=0, sticky="w", padx=4, pady=3)
    date_picker = DatePicker(time_frame, initial=today_str, font=FONT)
    date_picker.grid(row=1, column=1, columnspan=2, sticky="w", padx=4, pady=3)
    fields["target_date"] = date_picker

    ttk.Label(time_frame, text="抢购时间：", font=FONT).grid(
        row=2, column=0, sticky="w", padx=4, pady=3)
    time_picker = TimePicker(time_frame, initial="22:30:00", font=FONT)
    time_picker.grid(row=2, column=1, columnspan=2, sticky="w", padx=4, pady=3)
    fields["target_time"] = time_picker

    ttk.Label(time_frame, text="提前准备秒数：", font=FONT).grid(
        row=3, column=0, sticky="w", padx=4, pady=3)
    adv_spin = ttk.Spinbox(time_frame, from_=10, to=600, increment=5, width=8, font=FONT)
    adv_spin.delete(0, tk.END)
    adv_spin.insert(0, "30")
    adv_spin.grid(row=3, column=1, sticky="w", padx=4, pady=3)
    ttk.Label(time_frame, text="秒（建议 30～60 秒，提前打开入口页等待）", font=FONT_S,
              foreground="gray").grid(row=3, column=2, sticky="w", padx=4)
    fields["advance_seconds"] = adv_spin

    manual_submit_var = tk.BooleanVar(value=True)
    chk_manual = ttk.Checkbutton(
        time_frame,
        text="仅自动填表（填完后由我手动点「确认预约」并完成验证码，推荐）",
        variable=manual_submit_var,
    )
    chk_manual.grid(row=4, column=0, columnspan=3, sticky="w", padx=4, pady=(6, 2))
    fields["manual_submit"] = manual_submit_var

    # ── 4. 按钮区 ────────────────────────────────────────────────
    btn_frame = ttk.Frame(main_frame)
    btn_frame.grid(row=3, column=0, sticky="ew", **PAD)

    status_label = ttk.Label(btn_frame, text="状态：就绪", font=FONT_B, foreground="green")
    status_label.pack(side="right", padx=10)

    def set_status(msg: str, color: str = "green"):
        status_label.config(text=f"状态：{msg}", foreground=color)

    def on_save():
        try:
            s = collect_settings(fields)
            save_settings(s)
            messagebox.showinfo("保存成功", "设置已保存！\n下次启动程序会自动加载。")
        except Exception as ex:
            messagebox.showerror("保存失败", str(ex))

    def on_load():
        try:
            s = load_settings()
            apply_settings_to_gui(s, fields)
            messagebox.showinfo("加载成功", "设置已加载！")
        except Exception as ex:
            messagebox.showerror("加载失败", str(ex))

    def on_start():
        global worker_thread
        if worker_thread and worker_thread.is_alive():
            messagebox.showwarning("提示", '程序正在运行中，请先点击"停止"')
            return

        try:
            s = collect_settings(fields)
        except ValueError as ex:
            messagebox.showerror("参数错误", str(ex))
            return

        err = validate_settings(s)
        if err:
            messagebox.showerror("信息不完整", err)
            return

        stop_event.clear()
        set_status("运行中...", "blue")
        btn_start.config(state="disabled")
        btn_stop.config(state="normal")
        append_log(log_widget, f"\n{'='*50}")
        append_log(log_widget, f"启动抢购 - 目标时间: {s.target_date} {s.target_time}")
        append_log(log_widget, f"{'='*50}")

        worker_thread = threading.Thread(
            target=_worker,
            args=(s,),
            daemon=True
        )
        worker_thread.start()

    def _worker(s: AppSettings):
        try:
            automation.run_purchase(s, enqueue_log, stop_event)
        finally:
            # 完成后恢复按钮状态（在主线程）
            root.after(0, _on_worker_done)

    def _on_worker_done():
        btn_start.config(state="normal")
        btn_stop.config(state="disabled")
        if stop_event.is_set():
            set_status("已停止", "orange")
        else:
            set_status("完成", "green")

    def on_stop():
        stop_event.set()
        set_status("正在停止...", "orange")
        append_log(log_widget, "[系统] 正在停止，请等待...")

    def on_clear_log():
        log_widget.configure(state="normal")
        log_widget.delete(1.0, tk.END)
        log_widget.configure(state="disabled")

    btn_save  = ttk.Button(btn_frame, text="💾 保存设置", command=on_save,  width=12)
    btn_load  = ttk.Button(btn_frame, text="📂 加载设置", command=on_load,  width=12)
    btn_start = ttk.Button(btn_frame, text="▶ 开始抢购",  command=on_start, width=12)
    btn_stop  = ttk.Button(btn_frame, text="■ 停止",      command=on_stop,  width=8,
                           state="disabled")
    btn_clear = ttk.Button(btn_frame, text="清除日志",    command=on_clear_log, width=10)

    for b in (btn_save, btn_load, btn_start, btn_stop, btn_clear):
        b.pack(side="left", padx=4, pady=4)

    # ── 5. 日志区 ────────────────────────────────────────────────
    log_frame = ttk.LabelFrame(main_frame, text="  运行日志  ", padding=8)
    log_frame.grid(row=4, column=0, sticky="nsew", **PAD)
    main_frame.rowconfigure(4, weight=1)
    main_frame.columnconfigure(0, weight=1)

    log_widget = scrolledtext.ScrolledText(
        log_frame,
        height=14, width=64,
        font=FONT_L,
        state="disabled",
        wrap="word",
        background="#1e1e1e",
        foreground="#d4d4d4",
        insertbackground="white",
    )
    log_widget.pack(fill="both", expand=True)

    # ── 6. 底部提示 ──────────────────────────────────────────────
    tip_text = (
        "提示：程序将在指定时间前自动打开工行纪念币预约页面并填写信息。\n"
        "勾选「仅自动填表」时，填完后由您在浏览器中手动完成验证码并点击提交；取消勾选则到点自动尝试提交。"
    )
    ttk.Label(main_frame, text=tip_text, font=FONT_S, foreground="gray",
              wraplength=500, justify="left").grid(row=5, column=0, sticky="w", padx=8, pady=4)

    # ── 启动时加载设置（仅在已保存过配置文件时覆盖默认值） ────────
    if os.path.exists(smod.SETTINGS_FILE):
        try:
            s = load_settings()
            apply_settings_to_gui(s, fields)
        except Exception:
            pass

    # ── 启动日志轮询 ─────────────────────────────────────────────
    root.after(100, poll_log_queue, root, log_widget)

    # ── 关闭窗口时停止线程 ───────────────────────────────────────
    def on_close():
        stop_event.set()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    root.mainloop()


# ────────────────────────────────────────────────────────────────
# 入口
# ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    build_gui()
