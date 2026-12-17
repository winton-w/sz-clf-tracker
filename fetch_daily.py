import json
import os
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

TARGET_URL = "http://clf.zfcjj.suzhou.gov.cn/xsinfo.aspx"
# 固定读写脚本同目录下的 data.json，避免在别的目录执行时路径错乱
DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.json")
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
    current_region = None

    for row in parser.rows:
        if not row:
            continue

        # 去掉空白字符，兼容“姑 苏 区”这类带空格的写法
        first_cell = re.sub(r"\s+", "", row[0])

        # 识别当前行是否开启了一个新区域（或市区合计）
        matched = next((d for d in DISTRICTS if d in first_cell), None)
        if matched:
            current_region = matched
        elif "市区合计" in first_cell or "合计" in first_cell:
            current_region = None  # 跳过市区合计行，避免重复计入

        # 只提取“其中：住宅”这一行的数据
        row_text = " ".join(row)
        if current_region and "住宅" in row_text:
            nums = re.findall(r"\d+(?:\.\d+)?", row_text)
            if len(nums) >= 2:
                result[current_region] = {
                    "count": int(float(nums[0])),
                    "area": round(float(nums[1]), 2),
                }
                current_region = None  # 该区住宅已提取，重置状态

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
    for k, v in districts_data.items():
        print(f"  - {k}: {v['count']} 套, {v['area']} ㎡")


if __name__ == "__main__":
    main()