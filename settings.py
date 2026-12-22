# settings.py - 用户设置的保存与读取

import json
import os
from dataclasses import dataclass, asdict

# 设置文件保存路径（与程序在同一目录）
SETTINGS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "user_settings.json")


@dataclass
class AppSettings:
    real_name:        str = ""    # 真实姓名
    id_number:        str = ""    # 身份证号码
    phone:            str = ""    # 手机号码
    province:         str = ""    # 省行名称（下拉显示文本）
    city:             str = ""    # 分行/市名称
    district:         str = ""    # 市区/区县名称
    branch:           str = ""    # 支行/营业处名称
    target_date:      str = ""    # 抢购目标日期 YYYY-MM-DD
    target_time:      str = ""    # 抢购目标时间 HH:MM:SS
    advance_seconds:  int = 30    # 提前打开页面的秒数
    coin_index:       str = "1"   # 预约品种序号（"0"=第1项贺岁币, "1"=第2项贺岁钞）
    manual_submit:    bool = True # 仅自动填表，由用户手动完成验证码并提交


def save_settings(s: AppSettings) -> None:
    """保存设置到 JSON 文件"""
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(asdict(s), f, ensure_ascii=False, indent=2)
    except Exception as e:
        raise RuntimeError(f"保存设置失败: {e}")


def load_settings() -> AppSettings:
    """从 JSON 文件读取设置，文件不存在时返回默认值"""
    if not os.path.exists(SETTINGS_FILE):
        return AppSettings()
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        defaults = asdict(AppSettings())
        # 只读取已知字段，防止旧版本设置文件字段不匹配
        merged = {k: data.get(k, v) for k, v in defaults.items()}
        return AppSettings(**merged)
    except Exception as e:
        raise RuntimeError(f"读取设置失败: {e}")
