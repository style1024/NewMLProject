"""
信用卡帳單辨識系統 - 檔案處理與 Gemini Vision API 辨識模組
"""
import io
import json
import re
from pathlib import Path
from datetime import datetime
from typing import Any, Dict, List, Optional

from google import genai
from google.genai import types
from PIL import Image

from config import (
    GEMINI_MODEL,
    MAX_PDF_PAGES,
    SUPPORTED_EXTENSIONS,
)

# ─────────────────────────────────────────────
# Gemini 提示詞
# ─────────────────────────────────────────────

IMAGE_PROMPT = """
你是一個專業的信用卡帳單與收據分析助手。
請仔細分析這份文件的圖片，提取所有消費明細。

請以 JSON 陣列格式回傳，每筆消費一個物件，格式如下：
[
  {
    "date": "YYYY-MM-DD（依圖片顯示為準，若無年份則填目前年份）",
    "amount": 數字（純數字，不含逗號或符號），
    "merchant": "商家或店家名稱",
    "category": "消費類別（從以下擇一：餐飲、購物、交通、娛樂、醫療、住宿、教育、其他）",
    "currency": "幣別代碼（如 TWD、USD、JPY、EUR，預設 TWD）",
    "card_last4": "信用卡末四碼（若無則填空字串）",
    "notes": "備註（如有折扣、退款、分期等特殊資訊）"
  }
]

注意事項：
1. 只回傳 JSON，不要有任何其他文字或 Markdown 語法
2. 若某欄位辨識不到，填空字串 "" 或 0（金額）
3. 若為完整信用卡帳單，請列出所有消費明細
4. 若為單張收據，只列一筆
"""

TEXT_PROMPT_TEMPLATE = """
你是一個專業的信用卡帳單與收據分析助手。
請分析以下從文件提取的文字內容，找出所有消費明細。

=== 文字內容 ===
{text_content}
================

請以 JSON 陣列格式回傳，每筆消費一個物件，格式如下：
[
  {{
    "date": "YYYY-MM-DD",
    "amount": 數字（純數字）,
    "merchant": "商家名稱",
    "category": "消費類別（餐飲/購物/交通/娛樂/醫療/住宿/教育/其他）",
    "currency": "幣別代碼（如 TWD、USD，預設 TWD）",
    "card_last4": "末四碼（若無則空字串）",
    "notes": "備註"
  }}
]

注意：只回傳 JSON，不要其他文字。
"""


class FileProcessor:
    """處理各種格式的帳單檔案，並呼叫 Gemini Vision API 提取消費記錄。"""

    def __init__(self, api_key: str, pdf_password: str = ""):
        self.client = genai.Client(api_key=api_key)
        self.model = GEMINI_MODEL
        self.pdf_password = pdf_password

    # ── 公開方法 ──────────────────────────────

    def process_file(self, filepath: str) -> List[Dict[str, Any]]:
        """依副檔名選擇處理方式，回傳消費記錄列表。"""
        path = Path(filepath)
        ext = path.suffix.lower()

        try:
            if ext in SUPPORTED_EXTENSIONS["images"]:
                return self._process_image(filepath)
            if ext in SUPPORTED_EXTENSIONS["pdf"]:
                return self._process_pdf(filepath)
            if ext in SUPPORTED_EXTENSIONS["word"]:
                return self._process_docx(filepath)
            if ext in SUPPORTED_EXTENSIONS["excel"]:
                return self._process_excel(filepath)
        except (PermissionError, OSError) as exc:
            if self._is_file_locked_error(exc):
                raise ValueError("檔案正在被其他程式使用中，請關閉後再試一次。") from exc
            raise

        raise ValueError(f"不支援的檔案格式：{ext}")

    # ── 各格式處理 ────────────────────────────

    def _process_image(self, filepath: str) -> List[Dict[str, Any]]:
        """直接將圖片送給 Gemini Vision。"""
        img = Image.open(filepath)
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGB")
        content = [
            types.Part.from_text(text=IMAGE_PROMPT),
            self._image_to_part(img),
        ]
        response = self.client.models.generate_content(
            model=self.model,
            contents=content,
        )
        return self._parse_response(response.text)

    def _process_pdf(self, filepath: str) -> List[Dict[str, Any]]:
        """將 PDF 每一頁轉為圖片後一次送給 Gemini Vision（最多 MAX_PDF_PAGES 頁）。"""
        import fitz  # PyMuPDF

        doc = fitz.open(filepath)
        if doc.needs_pass:
            if not self.pdf_password:
                doc.close()
                raise ValueError("PDF 檔案已加密，請在設定中輸入密碼後再試一次。")
            if not doc.authenticate(self.pdf_password):
                doc.close()
                raise ValueError("PDF 密碼錯誤，請在設定中更新後再試一次。")
        page_count = min(len(doc), MAX_PDF_PAGES)
        images: List[Image.Image] = []

        for page_num in range(page_count):
            page = doc[page_num]
            mat = fitz.Matrix(2.0, 2.0)  # 2× 縮放，約 144 DPI，品質與速度平衡
            pix = page.get_pixmap(matrix=mat)
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            images.append(img)

        doc.close()

        if not images:
            return []

        # 一次傳入所有頁面圖片，讓 Gemini 跨頁理解帳單
        content = [types.Part.from_text(text=IMAGE_PROMPT)]
        content.extend(self._image_to_part(img) for img in images)
        response = self.client.models.generate_content(
            model=self.model,
            contents=content,
        )
        return self._parse_response(response.text)

    def _process_docx(self, filepath: str) -> List[Dict[str, Any]]:
        """從 Word 文件提取文字與表格後送給 Gemini。"""
        from docx import Document

        doc = Document(filepath)
        parts: List[str] = []

        # 段落文字
        for para in doc.paragraphs:
            stripped = para.text.strip()
            if stripped:
                parts.append(stripped)

        # 表格（以 | 分隔儲存格）
        for table in doc.tables:
            for row in table.rows:
                row_text = " | ".join(cell.text.strip() for cell in row.cells)
                if row_text.strip():
                    parts.append(row_text)

        full_text = "\n".join(parts)
        if not full_text.strip():
            raise ValueError("無法從 Word 文件中提取文字，請確認文件不是掃描圖片格式")

        prompt = TEXT_PROMPT_TEMPLATE.format(text_content=full_text)
        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
        )
        return self._parse_response(response.text)

    def _process_excel(self, filepath: str) -> List[Dict[str, Any]]:
        """從 Excel（Spend1）讀取消費明細並轉為記錄列表。"""
        from openpyxl import load_workbook

        wb = load_workbook(filepath, data_only=True)
        sheet_name = "Spend1" if "Spend1" in wb.sheetnames else wb.sheetnames[0]
        ws = wb[sheet_name]

        header_row = self._find_excel_header_row(ws)
        if header_row is None:
            raise ValueError("找不到消費明細標題列，請確認 Excel 格式是否正確。")

        col_map = self._build_excel_column_map(ws[header_row])
        if not col_map:
            raise ValueError("Excel 欄位不完整，請確認包含日期與金額欄位。")

        records: List[Dict[str, Any]] = []
        for row in ws.iter_rows(min_row=header_row + 1, values_only=True):
            rec = self._excel_row_to_record(row, col_map)
            if rec:
                records.append(rec)
        return records

    def _image_to_part(self, img: Image.Image) -> types.Part:
        """將 PIL 影像轉為 GenAI SDK 可用的圖片 Part。"""
        with io.BytesIO() as buffer:
            img.save(buffer, format="PNG")
            data = buffer.getvalue()
        return types.Part.from_bytes(data=data, mime_type="image/png")

    def _find_excel_header_row(self, ws) -> Optional[int]:
        for row in ws.iter_rows(min_row=1, max_row=10):
            values = [str(cell.value).strip() for cell in row if cell.value is not None]
            if not values:
                continue
            if "日期" in values and "金額" in values:
                return row[0].row
        # Fallback: scan first 20 rows by cell values
        for r_idx in range(1, 21):
            row_vals = [ws.cell(row=r_idx, column=c).value for c in range(1, 10)]
            row_vals = [str(v).strip() for v in row_vals if v is not None]
            if "日期" in row_vals and "金額" in row_vals:
                return r_idx
        return None

    def _build_excel_column_map(self, header_cells) -> Dict[str, int]:
        col_map: Dict[str, int] = {}
        for idx, cell in enumerate(header_cells):
            value = str(cell).strip() if cell is not None else ""
            if value == "日期":
                col_map["date"] = idx
            elif value == "消費類型":
                col_map["category"] = idx
            elif value == "摘要":
                col_map["summary"] = idx
            elif value == "消費方式":
                col_map["pay_method"] = idx
            elif value == "分期數":
                col_map["installments"] = idx
            elif value == "金額":
                col_map["amount"] = idx
        if "date" not in col_map or "amount" not in col_map:
            return {}
        return col_map

    def _excel_row_to_record(self, row, col_map: Dict[str, int]) -> Optional[Dict[str, Any]]:
        def get_value(key: str):
            idx = col_map.get(key)
            return row[idx] if idx is not None and idx < len(row) else None

        date_value = get_value("date")
        amount_value = get_value("amount")
        if date_value in (None, "") and amount_value in (None, ""):
            return None

        date_str = ""
        if isinstance(date_value, datetime):
            date_str = date_value.strftime("%Y-%m-%d")
        elif date_value:
            date_str = str(date_value)

        amount = 0.0
        try:
            amount = float(str(amount_value).replace(",", ""))
        except (ValueError, TypeError):
            amount = 0.0

        summary = str(get_value("summary") or "").strip()
        pay_method = str(get_value("pay_method") or "").strip()
        installments = str(get_value("installments") or "").strip()

        notes_parts = [summary] if summary else []
        if pay_method:
            notes_parts.append(f"消費方式: {pay_method}")
        if installments:
            notes_parts.append(f"分期數: {installments}")

        return {
            "date": date_str,
            "amount": amount,
            "merchant": "",
            "category": str(get_value("category") or "其他"),
            "currency": "TWD",
            "card_last4": "",
            "notes": " / ".join(notes_parts),
        }

    def _is_file_locked_error(self, exc: OSError) -> bool:
        """判斷是否為檔案被占用/無法存取的錯誤。"""
        winerror = getattr(exc, "winerror", None)
        if winerror in (32, 33):
            return True
        return exc.errno in (13,)

    # ── 回應解析 ──────────────────────────────

    def _parse_response(self, text: str) -> List[Dict[str, Any]]:
        """將 Gemini 的回應文字解析為結構化列表。"""
        text = text.strip()

        # 移除可能的 Markdown 代碼塊
        text = re.sub(r"```(?:json)?\s*", "", text)
        text = re.sub(r"```\s*$", "", text, flags=re.MULTILINE).strip()

        # 嘗試直接解析
        try:
            data = json.loads(text)
            if isinstance(data, list):
                return [self._normalize(r) for r in data]
            if isinstance(data, dict):
                return [self._normalize(data)]
        except json.JSONDecodeError:
            pass

        # 嘗試從文字中擷取 JSON 陣列
        match = re.search(r"\[.*\]", text, re.DOTALL)
        if match:
            try:
                data = json.loads(match.group())
                return [self._normalize(r) for r in data]
            except json.JSONDecodeError:
                pass

        return []

    def _normalize(self, raw: Dict) -> Dict[str, Any]:
        """標準化單筆記錄格式，確保欄位完整且型別正確。"""
        amount_raw = raw.get("amount", 0)
        try:
            amount = float(str(amount_raw).replace(",", ""))
        except (ValueError, TypeError):
            amount = 0.0

        return {
            "date":      str(raw.get("date") or ""),
            "amount":    amount,
            "merchant":  str(raw.get("merchant") or ""),
            "category":  str(raw.get("category") or "其他"),
            "currency":  str(raw.get("currency") or "TWD"),
            "card_last4": str(raw.get("card_last4") or ""),
            "notes":     str(raw.get("notes") or ""),
        }
