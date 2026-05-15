"""
信用卡帳單辨識系統 - 記帳資料管理模組
負責 JSON 資料的讀取、寫入、匯出。
"""
import csv
import json
from datetime import datetime
from typing import Any, Dict, List

from config import DATA_FILE


class DataManager:
    """管理記帳記錄的 JSON 儲存。"""

    def __init__(self):
        self._ensure_file()

    # ── 讀寫 ──────────────────────────────────

    def load_records(self) -> List[Dict[str, Any]]:
        """載入所有歷史記錄。"""
        try:
            text = DATA_FILE.read_text(encoding="utf-8")
            data = json.loads(text)
            return data if isinstance(data, list) else []
        except (FileNotFoundError, json.JSONDecodeError):
            return []

    def save_records(self, records: List[Dict[str, Any]]) -> None:
        """完整覆寫所有記錄。"""
        DATA_FILE.write_text(
            json.dumps(records, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def append_records(self, new_records: List[Dict[str, Any]]) -> int:
        """將新記錄追加到現有資料末尾，並加入儲存時間戳記，回傳新增筆數。"""
        existing = self.load_records()
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for record in new_records:
            record["saved_at"] = timestamp
        existing.extend(new_records)
        self.save_records(existing)
        return len(new_records)

    # ── 匯出 ──────────────────────────────────

    def export_csv(self, filepath: str) -> int:
        """將所有記錄匯出為 CSV（UTF-8 with BOM，相容 Excel 繁體中文）。回傳匯出筆數。"""
        records = self.load_records()
        if not records:
            return 0

        fieldnames = [
            "date", "amount", "merchant", "category",
            "currency", "card_last4", "notes", "saved_at",
        ]
        header_map = {
            "date": "消費日期",
            "amount": "消費金額",
            "merchant": "商家名稱",
            "category": "消費類別",
            "currency": "幣別",
            "card_last4": "信用卡末四碼",
            "notes": "備註",
            "saved_at": "儲存時間",
        }

        with open(filepath, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            # 寫入中文標題列
            writer.writerow(header_map)
            writer.writerows(records)

        return len(records)

    # ── 私有 ──────────────────────────────────

    def _ensure_file(self) -> None:
        """若資料檔案不存在則建立空陣列。"""
        if not DATA_FILE.exists():
            DATA_FILE.write_text("[]", encoding="utf-8")
