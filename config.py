"""
信用卡帳單辨識系統 - 應用程式設定
"""
from pathlib import Path

# 應用程式根目錄
APP_DIR = Path(__file__).parent

# 資料儲存路徑
DATA_FILE = APP_DIR / "records.json"

# API Key 儲存路徑（本機檔案，僅供個人使用）
API_KEY_FILE = APP_DIR / ".api_key"

# PDF 密碼儲存路徑（本機檔案，僅供個人使用）
PDF_PASSWORD_FILE = APP_DIR / ".pdf_password"

# PDF 密碼環境變數（優先度最高）
PDF_PASSWORD_ENV = "PDF_PASSWORD"

# 支援的檔案副檔名
SUPPORTED_EXTENSIONS = {
    "images": [".jpg", ".jpeg", ".png", ".bmp", ".gif", ".tiff", ".webp"],
    "pdf":    [".pdf"],
    "word":   [".docx"],
    "excel":  [".xlsx", ".xlsm"],
}

# 所有支援的副檔名（攤平）
ALL_EXTENSIONS = (
    SUPPORTED_EXTENSIONS["images"]
    + SUPPORTED_EXTENSIONS["pdf"]
    + SUPPORTED_EXTENSIONS["word"]
    + SUPPORTED_EXTENSIONS["excel"]
)

# 消費類別選項
CATEGORIES = ["餐飲", "購物", "交通", "娛樂", "醫療", "住宿", "教育", "其他"]

# 常見幣別
CURRENCIES = ["TWD", "USD", "JPY", "EUR", "CNY", "HKD", "GBP", "KRW", "其他"]

# Gemini 模型（支援多模態視覺）
GEMINI_MODEL = "models/gemini-2.5-flash"

# PDF 最大處理頁數（避免過多 API 呼叫）
MAX_PDF_PAGES = 10
