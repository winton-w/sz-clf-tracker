import json
import os
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

TARGET_URL = "http://clf.zfcjj.suzhou.gov.cn/xsinfo.aspx"
DATA_FILE = "data.json"
DISTRICTS = ["姑苏区", "工业园区", "高新区", "吴中区", "相城区", "吴江区"]


class TableParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self._in_cell = False
        self._current_row = []
        self._current_cell = []

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._current_row = []
        elif tag in ("td", "th"):
            self._in_cell = True
            self._current_cell = []

    def handle_data(self, data):
        if self._in_cell:
            self._current_cell.append(data.strip())

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self._in_cell = False
            self._current_row.append("".join(self._current_cell).strip())
        elif tag == "tr" and self._current_row:
            self.rows.append(self._current_row)


def fetch_html():
    req = urllib.request.Request(
        TARGET_URL,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/128.0.0.0 Safari/537.36"
            )
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read()
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("gb18030", errors="replace")


def parse_districts(html):
    parser = TableParser()
    parser.feed(html)

    result = {}
    for row in parser.rows:
        if len(row) < 5:
            continue
        region_text = row[0]
        matched = next((d for d in DISTRICTS if d in region_text), None)
        if not matched:
            continue

        # 原网页列顺序通常为：区域 | 总计套数 | 总计面积 | 住宅套数 | 住宅面积
        # 跳过前两个总计数值，只取第 3、4 个纯住宅数值
        nums = re.findall(r"\d+(?:\.\d+)?", " ".join(row[1:]))
        if len(nums) >= 4:
            result[matched] = {
                "count": int(float(nums[2])),
                "area": round(float(nums[3]), 2),
            }
    return result


def main():
    tz_cn = timezone(timedelta(hours=8))
    now = datetime.now(tz_cn)
    today = now.strftime("%Y-%m-%d")

    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    else:
        data = {}

    # 如果今天的数据已被手动锁定，则跳过自动覆盖
    if today in data and data[today].get("locked"):
        print(f"[{today}] 数据已手动锁定，跳过自动更新。")
        return

    html = fetch_html()
    districts_data = parse_districts(html)

    if not districts_data:
        raise RuntimeError("未能从页面解析到各区域住宅数据，请检查网页结构或网络访问状态。")

    # 仅汇总各区住宅数据
    total_count = sum(v["count"] for v in districts_data.values())
    total_area = round(sum(v["area"] for v in districts_data.values()), 2)

    data[today] = {
        "date": today,
        "updatedAt": now.strftime("%Y-%m-%d %H:%M:%S"),
        "totalCount": total_count,
        "totalArea": total_area,
        "districts": districts_data,
        "locked": False,
    }

    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print(f"[{today}] 住宅数据更新成功：六区合计 {total_count} 套，{total_area} ㎡")


if __name__ == "__main__":
    main()