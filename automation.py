# automation.py - Selenium 自动化核心逻辑（已适配工行入口页 + Vue Element-UI 填表页）

import os
import shutil
import time
import threading
from datetime import datetime

from selenium import webdriver
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.edge.service import Service as EdgeService
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (
    TimeoutException, NoSuchElementException, WebDriverException
)

import config
from settings import AppSettings


def _log(log_fn, msg: str):
    """带时间戳的日志输出"""
    ts = datetime.now().strftime("%H:%M:%S")
    log_fn(f"[{ts}] {msg}")


def _has_chrome() -> bool:
    """检测本机是否安装了 Google Chrome"""
    if shutil.which("chrome") or shutil.which("google-chrome"):
        return True
    candidates = [
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
    ]
    return any(os.path.exists(p) for p in candidates)


def create_browser(log_fn=None):
    """创建并配置浏览器（优先 Chrome，若未安装则自动回退到 Microsoft Edge）"""
    if _has_chrome():
        try:
            options = webdriver.ChromeOptions()
            options.add_argument("--no-sandbox")
            options.add_argument("--disable-dev-shm-usage")
            options.add_argument("--disable-popup-blocking")
            options.add_argument("--start-maximized")
            options.add_experimental_option("detach", True)
            try:
                driver = webdriver.Chrome(options=options)
            except Exception:
                from webdriver_manager.chrome import ChromeDriverManager
                service = ChromeService(ChromeDriverManager().install())
                driver = webdriver.Chrome(service=service, options=options)
            driver.set_page_load_timeout(config.WAIT_PAGE_LOAD_TIMEOUT)
            if log_fn:
                _log(log_fn, "已启动 Google Chrome 浏览器")
            return driver
        except Exception as e:
            if log_fn:
                _log(log_fn, f"Chrome 启动失败（{e}），尝试使用 Microsoft Edge...")

    options = webdriver.EdgeOptions()
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-popup-blocking")
    options.add_argument("--start-maximized")
    options.add_experimental_option("detach", True)
    try:
        driver = webdriver.Edge(options=options)
    except Exception:
        from webdriver_manager.microsoft import EdgeChromiumDriverManager
        service = EdgeService(EdgeChromiumDriverManager().install())
        driver = webdriver.Edge(service=service, options=options)
    driver.set_page_load_timeout(config.WAIT_PAGE_LOAD_TIMEOUT)
    if log_fn:
        _log(log_fn, "已启动 Microsoft Edge 浏览器")
    return driver


def fill_field(driver, xpath: str, value: str, log_fn=None, label: str = "") -> bool:
    """清空并填写 Vue 表单字段"""
    if not value:
        return True
    try:
        wait = WebDriverWait(driver, config.WAIT_ELEMENT_TIMEOUT)
        el = wait.until(EC.visibility_of_element_located((By.XPATH, xpath)))
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
        el.click()
        el.send_keys(Keys.CONTROL, "a")
        el.send_keys(Keys.BACKSPACE)
        el.send_keys(value)
        return True
    except TimeoutException:
        if log_fn:
            _log(log_fn, f"警告：未找到字段 {label or xpath}，请手动填写")
        return False
    except Exception as e:
        if log_fn:
            _log(log_fn, f"警告：填写字段失败 {label or xpath}: {e}")
        return False


def _get_active_popper(driver):
    """获取当前可见且层级最高（z-index 最大）的 Element-UI 下拉弹窗"""
    poppers = [p for p in driver.find_elements(By.CSS_SELECTOR, ".el-select-dropdown") if p.is_displayed()]
    if not poppers:
        return None

    def _z(el):
        try:
            return int(el.value_of_css_property("z-index") or 0)
        except Exception:
            return 0

    return max(poppers, key=_z)


def _close_el_poppers(driver):
    """触发 Element-UI 的 v-clickoutside（mousedown + mouseup）安全关闭已展开的下拉框"""
    driver.execute_script(
        "document.body.dispatchEvent(new MouseEvent('mousedown', {bubbles: true}));"
        "document.body.dispatchEvent(new MouseEvent('mouseup', {bubbles: true}));"
    )


def select_el_dropdown(
    driver,
    placeholder: str,
    keyword: str,
    log_fn=None,
    pick_first_if_empty: bool = False,
    fallback_first_available: bool = False,
) -> bool:
    """
    选择 Element-UI 的 el-select 下拉框。
    - 优先精确匹配非禁用项（排除「额度为0」的 is-disabled 项）
    - 其次模糊包含匹配非禁用项
    - 若 fallback_first_available=True 且目标项已约满，自动改选同级第一个有额度的项（用于同区支行兜底）
    - 若 pick_first_if_empty=True 且 keyword 为空，自动选第一个可用项（如兑换日期）
    """
    if not keyword and not pick_first_if_empty:
        return True

    xpath = f'//input[@placeholder="{placeholder}"]'
    try:
        _close_el_poppers(driver)
        time.sleep(0.1)
        wait = WebDriverWait(driver, config.WAIT_ELEMENT_TIMEOUT)
        inp = wait.until(EC.presence_of_element_located((By.XPATH, xpath)))
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", inp)
        time.sleep(0.1)
        driver.execute_script("arguments[0].click();", inp)

        # 等待下拉选项渲染（最多 6 秒；若 0.8s 内未弹出则补点一次）
        deadline = time.time() + 6.0
        retried_click = False
        items = []
        t0 = time.time()
        while time.time() < deadline:
            popper = _get_active_popper(driver)
            if popper is not None:
                cand = [el for el in popper.find_elements(By.CSS_SELECTOR, ".el-select-dropdown__item") if el.is_displayed()]
                if cand:
                    items = cand
                    break
            if not retried_click and (time.time() - t0) > 0.8:
                driver.execute_script("arguments[0].click();", inp)
                retried_click = True
            time.sleep(0.12)

        if not items:
            if log_fn:
                _log(log_fn, f"警告：下拉框「{placeholder}」未加载出选项，请手动选择")
            return False

        def is_disabled(el):
            cls = el.get_attribute("class") or ""
            return "is-disabled" in cls or "额度为0" in (el.text or "")

        available = [el for el in items if not is_disabled(el)]
        disabled_match = None
        chosen = None

        if keyword:
            for el in available:
                if el.text.strip() == keyword:
                    chosen = el
                    break
            if chosen is None:
                for el in available:
                    if keyword in el.text:
                        chosen = el
                        break
            if chosen is None:
                for el in items:
                    if keyword in el.text and is_disabled(el):
                        disabled_match = el.text.strip()
                        break
            if chosen is None and fallback_first_available and available:
                chosen = available[0]
                if log_fn:
                    _log(log_fn, f"提示：原选「{keyword}」无可用额度，自动改选同区可用网点 → {chosen.text.strip()}")
        elif pick_first_if_empty and available:
            chosen = available[0]

        if chosen is not None:
            chosen_text = chosen.text.strip()
            driver.execute_script("arguments[0].click();", chosen)
            if log_fn:
                _log(log_fn, f"已选择「{placeholder}」→ {chosen_text}")
            return True

        _close_el_poppers(driver)
        if disabled_match:
            if log_fn:
                _log(log_fn, f"提示：「{disabled_match}」已约满（额度为0），请在浏览器中手动改选其他有额度的选项！")
        else:
            if log_fn:
                _log(log_fn, f'警告：「{placeholder}」未找到包含"{keyword}"的可用选项，请手动选择')
        return False

    except TimeoutException:
        if log_fn:
            _log(log_fn, f"警告：未找到下拉框「{placeholder}」，请手动选择")
        return False
    except Exception as e:
        if log_fn:
            _log(log_fn, f"警告：选择下拉框「{placeholder}」失败: {e}")
        return False


def check_agreement(driver, log_fn=None):
    """勾选「我已阅读纪念币/钞预约兑换服务须知并同意相关内容」"""
    try:
        cb = WebDriverWait(driver, 5).until(
            EC.presence_of_element_located((By.XPATH, config.CHECKBOX_AGREE))
        )
        cls = cb.get_attribute("class") or ""
        if "is-checked" not in cls:
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", cb)
            inner = cb.find_element(By.CSS_SELECTOR, ".el-checkbox__inner")
            driver.execute_script("arguments[0].click();", inner)
            if log_fn:
                _log(log_fn, "已勾选服务须知同意框")
    except Exception as e:
        if log_fn:
            _log(log_fn, f"提示：未能自动勾选服务须知（请手动勾选）: {e}")


def click_submit(driver, log_fn=None) -> bool:
    """点击「确认预约」按钮"""
    try:
        wait = WebDriverWait(driver, 10)
        btn = wait.until(EC.presence_of_element_located((By.XPATH, config.BTN_SUBMIT)))
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
        time.sleep(0.1)
        driver.execute_script("arguments[0].click();", btn)
        return True
    except (TimeoutException, NoSuchElementException):
        return False
    except Exception as e:
        if log_fn:
            _log(log_fn, f"点击「确认预约」失败: {e}")
        return False


def wait_until_target(target_dt: datetime, log_fn, stop_event: threading.Event) -> bool:
    """
    精确等待到目标时间。
    - 距目标 >5 秒：每秒更新一次倒计时
    - 距目标 ≤5 秒：毫秒级忙等待
    """
    while True:
        if stop_event.is_set():
            return False

        remaining = (target_dt - datetime.now()).total_seconds()
        if remaining <= 0:
            return True
        elif remaining > 5:
            mins = int(remaining) // 60
            secs = int(remaining) % 60
            _log(log_fn, f"等待开抢时间... 剩余 {mins:02d}:{secs:02d}")
            time.sleep(1)
        else:
            target_ts = target_dt.timestamp()
            while time.time() < target_ts:
                if stop_event.is_set():
                    return False
                time.sleep(0.001)
            return True


def enter_booking_form(driver, coin_index: str, log_fn, stop_event: threading.Event) -> bool:
    """
    在工行入口页（roccentryPC.html）点击对应品种的 #goBooking 按钮进入填表页（ICBCCOINWEBPC）。
    若页面按钮尚未激活，则每 100ms 轮询等待激活并立刻点击（最多等待 30 秒）。
    """
    if "ICBCCOINWEBPC" in (driver.current_url or ""):
        return True

    selector = f'#goBooking[index="{coin_index}"]'
    _log(log_fn, f"正在点击入口页第 {int(coin_index) + 1} 项的「确认预约」入口...")
    deadline = time.time() + 30.0
    clicked = False

    while time.time() < deadline:
        if stop_event.is_set():
            return False
        if "ICBCCOINWEBPC" in (driver.current_url or ""):
            return True

        btns = driver.find_elements(By.CSS_SELECTOR, selector)
        if btns:
            btn = btns[0]
            txt = (btn.text or "").strip()
            if btn.is_displayed() or txt:
                driver.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
                driver.execute_script("arguments[0].click();", btn)
                clicked = True
                time.sleep(0.3)
                if "ICBCCOINWEBPC" in (driver.current_url or ""):
                    return True
        time.sleep(0.1)

    if not clicked:
        _log(log_fn, "提示：入口按钮尚未自动激活，请在浏览器中手动点击对应品种的「确认预约」")
    return "ICBCCOINWEBPC" in (driver.current_url or "")


def run_purchase(settings: AppSettings, log_fn, stop_event: threading.Event):
    """
    完整工行两步预约流程（运行于子线程）：
    1. 提前打开工行预约入口页（roccentryPC.html）
    2. 精确等待到开抢时间（如 22:30:00）
    3. 自动点击所选品种的「确认预约」进入填表页（ICBCCOINWEBPC）
    4. 自动填写姓名、身份证号、手机号、省/市/区/网点、兑换日期，并勾选服务须知
    5. 若勾选「仅自动填表」，交由用户核对并手动点击「确认预约」完成验证码；否则自动点击「确认预约」弹出验证码框
    """
    try:
        # ── 1. 解析目标时间 ─────────────────────────────
        try:
            target_str = f"{settings.target_date} {settings.target_time}"
            target_dt = datetime.strptime(target_str, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            _log(log_fn, "错误：日期/时间格式不正确，请使用 YYYY-MM-DD 和 HH:MM:SS 格式")
            return

        now = datetime.now()
        advance = max(10, settings.advance_seconds)
        remaining_now = (target_dt - now).total_seconds()
        seconds_to_open = remaining_now - advance

        # ── 2. 等待打开浏览器的时机 ──────────────────────
        if seconds_to_open > 0:
            _log(log_fn, f"将在 {seconds_to_open:.0f} 秒后打开浏览器（提前 {advance} 秒）")
            while True:
                if stop_event.is_set():
                    _log(log_fn, "已停止")
                    return
                remaining_total = (target_dt - datetime.now()).total_seconds()
                if remaining_total <= advance:
                    break
                mins = int(remaining_total) // 60
                secs = int(remaining_total) % 60
                _log(log_fn, f"等待开始... 距开抢时间还有 {mins:02d}:{secs:02d}")
                time.sleep(min(1.0, remaining_total - advance))

        if stop_event.is_set():
            _log(log_fn, "已停止")
            return

        # ── 3. 启动浏览器并打开入口页 ────────────────────
        _log(log_fn, "正在启动浏览器，请稍候...")
        try:
            driver = create_browser(log_fn)
        except Exception as e:
            _log(log_fn, f"错误：无法启动浏览器 - {e}")
            _log(log_fn, "请确认已安装 Google Chrome 或 Microsoft Edge 浏览器")
            return

        _log(log_fn, "正在打开工行纪念币预约入口页...")
        try:
            driver.get(config.COIN_PAGE_URL)
        except WebDriverException as e:
            _log(log_fn, f"警告：主地址打开失败，尝试备用地址... ({e})")
            try:
                driver.get(config.COIN_PAGE_URL_BACKUP)
            except Exception as e2:
                _log(log_fn, f"错误：无法打开页面 - {e2}")
                return

        _log(log_fn, "入口页已打开，等待开抢时刻自动进入填表页...")

        if stop_event.is_set():
            _log(log_fn, "已停止")
            return

        # ── 4. 精确等待到开抢时间 ────────────────────────
        if datetime.now() < target_dt:
            reached = wait_until_target(target_dt, log_fn, stop_event)
            if not reached:
                _log(log_fn, "已停止")
                return
        else:
            _log(log_fn, "已到达或超过设定时间，立即尝试进入预约填表页...")

        # ── 5. 点击入口页的「确认预约」进入填表页 ────────
        entered = enter_booking_form(driver, settings.coin_index or "1", log_fn, stop_event)
        if not entered:
            _log(log_fn, "未能自动跳转填表页，请在浏览器中手动点击入口进入")
            return

        _log(log_fn, "已进入预约填表页！正在等待表单加载...")
        try:
            WebDriverWait(driver, config.WAIT_ELEMENT_TIMEOUT).until(
                EC.visibility_of_element_located((By.XPATH, config.FIELD_NAME))
            )
        except TimeoutException:
            _log(log_fn, "警告：表单加载较慢（可能排队拥堵），请查看浏览器页面")
            return

        if stop_event.is_set():
            _log(log_fn, "已停止")
            return

        # ── 6. 填写个人信息 ──────────────────────────────
        _log(log_fn, "正在填写姓名、证件号、手机号...")
        fill_field(driver, config.FIELD_NAME, settings.real_name, log_fn, "客户姓名")
        fill_field(driver, config.FIELD_IDENT_NO, settings.id_number, log_fn, "证件号码")
        fill_field(driver, config.FIELD_MOBILE, settings.phone, log_fn, "手机号码")

        # ── 7. 选择兑换网点（Element-UI 四级联动） ───────
        ok = True
        if settings.province:
            ok = select_el_dropdown(driver, config.SELECT_PROVINCE_PH, settings.province, log_fn)
            time.sleep(0.5)

        if ok and settings.city:
            ok = select_el_dropdown(driver, config.SELECT_CITY_PH, settings.city, log_fn)
            time.sleep(0.5)

        if ok and settings.district:
            ok = select_el_dropdown(driver, config.SELECT_DISTRICT_PH, settings.district, log_fn)
            time.sleep(0.6)

        if ok and settings.branch:
            select_el_dropdown(
                driver, config.SELECT_BRANCH_PH, settings.branch, log_fn,
                fallback_first_available=True,
            )
            time.sleep(0.4)

        # ── 8. 自动选择首个可用兑换时间并勾选同意须知 ────
        select_el_dropdown(driver, config.SELECT_EXCHANGE_DATE_PH, "", log_fn, pick_first_if_empty=True)
        check_agreement(driver, log_fn)

        if stop_event.is_set():
            _log(log_fn, "已停止")
            return

        # ── 9. 提交或交由用户手动确认 ────────────────────
        if settings.manual_submit:
            _log(log_fn, ">>> 表单已全部填完！（手动提交模式）<<<")
            _log(log_fn, "请核对网点并点击「确认预约」，然后手动完成短信/图形验证码！")
            return

        _log(log_fn, ">>> 正在点击「确认预约」弹出验证码... <<<")
        if click_submit(driver, log_fn):
            _log(log_fn, "已点击「确认预约」！请立即在浏览器中完成图形/短信验证码并确认！")
        else:
            _log(log_fn, "未找到「确认预约」按钮，请在浏览器中手动点击！")

    except Exception as e:
        _log(log_fn, f"发生意外错误: {e}")
    finally:
        # 始终保持浏览器打开供用户操作验证码与查看结果
        pass
