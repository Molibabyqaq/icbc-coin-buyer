# config.py - 工行纪念币抢购助手 - 选择器和常量配置（已适配工行 Vue / Element-UI 真实页面）

# 纪念币预约入口页面地址
COIN_PAGE_URL = "https://static.jnb.icbc.com.cn/ICBC/ICBCCOIN/roccentryPC.html"

# 备用地址（主地址无法访问时使用）
COIN_PAGE_URL_BACKUP = "https://www.icbc.com.cn/ICBC/ICBCCOIN/coinorder.htm"

# 预约品种列表（与工行入口页 #goBooking 的 index 一一对应）
COIN_OPTIONS = [
    ("0", "第1项（2027年贺岁币 - 22:00）"),
    ("1", "第2项（2027年贺岁钞 - 22:30）"),
]

# 表单输入框选择器（工行页面 id/name 动态随机，必须按 placeholder 定位）
FIELD_NAME          = '//input[@placeholder="请输入客户姓名"]'
FIELD_IDENT_NO      = '//input[@placeholder="请输入证件号码"]'
FIELD_MOBILE        = '//input[@placeholder="请输入正确的手机号码"]'
FIELD_QUANTITY      = '//input[@placeholder="请输入预约数量"]'

# Element-UI 下拉框触发输入框（按 placeholder 定位）
SELECT_PROVINCE_PH      = "请选择省份"
SELECT_CITY_PH          = "请选择城市"
SELECT_DISTRICT_PH      = "请选择区县"
SELECT_BRANCH_PH        = "请选择网点"
SELECT_EXCHANGE_DATE_PH = "请选择兑换时间"

# 服务须知勾选框
CHECKBOX_AGREE = '//label[contains(@class,"el-checkbox")]'

# 提交按钮（确认预约）
BTN_SUBMIT = (
    '//div[contains(@class,"mybutton") and contains(normalize-space(.),"确认预约")] | '
    '//*[normalize-space(text())="确认预约"] | '
    '//button[contains(text(),"确定")] | '
    '//button[contains(text(),"提交")]'
)

# 等待超时设置（秒）
WAIT_ELEMENT_TIMEOUT   = 20   # 等待页面元素出现的超时
WAIT_PAGE_LOAD_TIMEOUT = 45   # 页面加载超时
