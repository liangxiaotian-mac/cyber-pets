from __future__ import annotations

from http.client import IncompleteRead
import json
import re
import subprocess
import tempfile
import webbrowser
from dataclasses import dataclass
from datetime import datetime
from html import unescape
from pathlib import Path
from typing import Optional, Tuple
from urllib import error, request
from urllib.parse import quote_plus, urlparse


@dataclass
class SystemActionResult:
    ok: bool
    message: str


class SystemActions:
    def __init__(self) -> None:
        self.desktop = Path.home() / "Desktop"

    def parse(self, text: str) -> Optional[Tuple[str, dict]]:
        normalized = text.strip()
        if not normalized:
            return None
        if self._looks_like_status_question(normalized):
            return None
        info_action = self._parse_basic_info_action(normalized)
        if info_action:
            return info_action

        # 先处理“开浏览器自己查天气”这类明确浏览器意图
        browser_weather_url = self._extract_browser_weather_url(normalized)
        if browser_weather_url:
            return "open_url", {"url": browser_weather_url}

        # 在桌面创建文件夹 XXX
        m = re.search(r"(?:在)?桌面.*(?:创建|新建).*(?:文件夹|目录)\s*[:：]?\s*([^\n/\\]+)", normalized)
        if m:
            return "create_folder", {"name": m.group(1).strip()}

        # 写个word XXX 内容：YYY
        m = re.search(r"(?:写|创建).*(?:word|文档)\s*[:：]?\s*([^\n]+?)(?:\s+内容\s*[:：]\s*(.+))?$", normalized, re.IGNORECASE)
        if m:
            title = m.group(1).strip()
            content = (m.group(2) or "").strip()
            if not content:
                content = "由 Cyber Pets 自动生成。"
            return "write_doc", {"title": title, "content": content}

        # 在桌面创建文件 / 写日记
        m = re.search(r"(?:帮我|请|麻烦|给我|你帮我).*(?:写|创建|新建).*(?:日记|日志|文件)", normalized, re.IGNORECASE)
        if m:
            content_match = re.search(r"内容\s*[:：]\s*(.+)$", normalized)
            content = content_match.group(1).strip() if content_match else ""
            return "write_note", {"title": self._today_diary_title(), "content": content}

        # 改日记名为今日日期
        if re.search(r"(改|修改|重命名).*(日记|日志).*(今天|日期)", normalized):
            return "rename_latest_diary_to_date", {}

        # 备忘录 / 待办
        m = re.search(r"(?:帮我|请|麻烦|给我|你帮我).*(?:备忘录|待办|todo|to-do)\s*[:：]?\s*(.+)$", normalized, re.IGNORECASE)
        if m:
            return "add_todo", {"content": m.group(1).strip()}
        m = re.search(r"(?:明天要做|待办是|记一下)\s*[:：]?\s*(.+)$", normalized)
        if m:
            return "add_todo", {"content": m.group(1).strip()}
        m = re.search(r"(?:提醒我|记得提醒我|别忘了提醒我)\s*(.+)$", normalized)
        if m:
            return "add_todo", {"content": m.group(1).strip()}
        m = re.search(r"(?:提醒|记得)\s*(我)?\s*(明天|后天|今晚|今天)\s*(.+)$", normalized)
        if m:
            when = m.group(2).strip()
            content = m.group(3).strip()
            return "add_todo", {"content": f"{when} {content}"}

        # 打开浏览器访问 URL / 打开 google
        m = re.search(r"(?:打开|访问).*(google|https?://[^\s]+)", normalized, re.IGNORECASE)
        if m:
            target = m.group(1).strip()
            q = self._extract_search_query(normalized)
            if q:
                return "open_url", {"url": f"https://www.google.com/search?q={quote_plus(q)}"}
            mapped = self._map_site_to_url(target)
            if mapped:
                target = mapped
            return "open_url", {"url": target}

        # 上下文续接短句：那百度呢？/baidu呢？
        site_url = self._extract_site_url(normalized)
        if site_url:
            return "open_url", {"url": site_url}

        # 联网查天气
        if self._is_weather_query(normalized):
            location = self._extract_weather_location(normalized)
            return "weather_query", {"location": location}

        # 地点解析：Takehiracho是哪里 / XXX 在哪
        place = self._extract_place_query(normalized)
        if place:
            return "lookup_place", {"query": place}

        # 清除记忆
        if re.search(r"(清除|删除|忘掉|重置).*(记忆|聊天记录|对话)", normalized):
            return "clear_memory", {}

        # 通用查找问题：帮我查查xxx / 搜索xxx
        knowledge = self._extract_knowledge_query(normalized)
        if knowledge:
            return "knowledge_query", {"query": knowledge}

        return None

    def execute(self, action: str, args: dict) -> SystemActionResult:
        if action == "create_folder":
            return self.create_desktop_folder(args["name"])
        if action == "write_doc":
            return self.write_word_doc(args["title"], args["content"])
        if action == "write_note":
            return self.write_note(args["title"], args.get("content", ""))
        if action == "rename_latest_diary_to_date":
            return self.rename_latest_diary_to_date()
        if action == "add_todo":
            return self.add_todo(args.get("content", ""))
        if action == "open_url":
            return self.open_url(args["url"])
        if action == "weather_query":
            return self.query_weather(args.get("location"))
        if action == "lookup_place":
            return self.lookup_place(args.get("query", ""))
        if action == "get_time":
            return self.get_time()
        if action == "get_year":
            return self.get_year()
        if action == "get_period":
            return self.get_period()
        if action == "get_date":
            return self.get_date()
        if action == "get_location":
            return self.get_location()
        if action == "knowledge_query":
            return self.lookup_google_summary(args.get("query", ""))
        return SystemActionResult(False, f"不支持的系统动作: {action}")

    def create_desktop_folder(self, name: str) -> SystemActionResult:
        safe_name = self._safe_filename(name)
        path = self.desktop / safe_name
        path.mkdir(parents=True, exist_ok=True)
        return SystemActionResult(True, f"已在桌面创建文件夹: {path}")

    def write_word_doc(self, title: str, content: str) -> SystemActionResult:
        safe_title = self._safe_filename(title)
        output_path = self.desktop / f"{safe_title}.docx"
        with tempfile.TemporaryDirectory() as tmpdir:
            txt = Path(tmpdir) / "draft.txt"
            txt.write_text(content, encoding="utf-8")
            # macOS 自带 textutil，可直接转 docx
            proc = subprocess.run(
                ["textutil", "-convert", "docx", str(txt), "-output", str(output_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode == 0 and output_path.exists():
                return SystemActionResult(True, f"已创建 Word 文档: {output_path}")

        fallback = self.desktop / f"{safe_title}.txt"
        fallback.write_text(content, encoding="utf-8")
        return SystemActionResult(
            False,
            f"未能生成 .docx，已回退为文本文件: {fallback}",
        )

    def write_note(self, title: str, content: str) -> SystemActionResult:
        safe_title = self._safe_filename(title)
        output_path = self.desktop / f"{safe_title}.txt"
        if not content:
            content = self._default_diary_content()
        output_path.write_text(content, encoding="utf-8")
        return SystemActionResult(True, f"已创建文本日记: {output_path}")

    def rename_latest_diary_to_date(self) -> SystemActionResult:
        candidates = sorted(self.desktop.glob("*日记*.txt"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not candidates:
            return SystemActionResult(False, "桌面上没有找到可重命名的日记文件（*日记*.txt）")
        latest = candidates[0]
        new_name = f"{datetime.now().strftime('%Y-%m-%d')}.txt"
        target = self.desktop / new_name
        latest.rename(target)
        return SystemActionResult(True, f"已重命名: {latest.name} -> {target.name}")

    def add_todo(self, content: str) -> SystemActionResult:
        text = content.strip()
        if not text:
            return SystemActionResult(False, "待办内容为空")
        todo_file = self.desktop / "cyber_pets_todo.md"
        line = f"- [{datetime.now().strftime('%Y-%m-%d %H:%M')}] {text}\n"
        with todo_file.open("a", encoding="utf-8") as f:
            f.write(line)
        return SystemActionResult(True, f"已添加待办: {text}（文件: {todo_file}）")

    def open_url(self, url: str) -> SystemActionResult:
        parsed = urlparse(url)
        if not parsed.scheme:
            url = f"https://{url}"
            parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            return SystemActionResult(False, "仅支持 http/https 链接")
        webbrowser.open(url, new=2)
        return SystemActionResult(True, f"已在浏览器打开: {url}")

    def query_weather(self, location: Optional[str]) -> SystemActionResult:
        loc = (location or "").strip()
        path = quote_plus(loc) if loc else ""
        url = f"https://wttr.in/{path}?format=j1"
        try:
            req = request.Request(url=url, method="GET", headers={"User-Agent": "cyber-pets/0.1"})
            with request.urlopen(req, timeout=8) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except (error.URLError, error.HTTPError, ValueError, OSError, TimeoutError, IncompleteRead):
            # 天气 API 失败时自动降级：打开网页搜索，避免“无响应感”
            query = f"{loc}天气" if loc else "今天 天气"
            search_url = f"https://www.google.com/search?q={quote_plus(query)}"
            self.open_url(search_url)
            return SystemActionResult(
                True,
                f"天气接口暂时不可用，已帮你打开浏览器搜索：{query}",
            )

        current = (payload.get("current_condition") or [{}])[0]
        desc = ((current.get("weatherDesc") or [{}])[0].get("value") or "未知").strip()
        temp = str(current.get("temp_C", ""))
        feels = str(current.get("FeelsLikeC", ""))
        humidity = str(current.get("humidity", ""))
        area = self._extract_area_name(payload)
        message = f"{area}当前天气：{desc}，温度 {temp}°C，体感 {feels}°C，湿度 {humidity}%"
        return SystemActionResult(True, message)

    def lookup_place(self, query: str) -> SystemActionResult:
        q = query.strip()
        if not q:
            return SystemActionResult(False, "地点为空，无法查询。")

        # 优先使用 OSM Nominatim
        api = (
            "https://nominatim.openstreetmap.org/search"
            f"?q={quote_plus(q)}&format=json&limit=1&accept-language=zh-CN"
        )
        try:
            req = request.Request(
                url=api,
                method="GET",
                headers={"User-Agent": "cyber-pets/0.1 (local assistant)"},
            )
            with request.urlopen(req, timeout=8) as resp:
                items = json.loads(resp.read().decode("utf-8"))
            if items:
                item = items[0]
                display = str(item.get("display_name", "")).strip()
                lat = str(item.get("lat", "")).strip()
                lon = str(item.get("lon", "")).strip()
                if display:
                    return SystemActionResult(True, f"{q} 在：{display}（坐标 {lat}, {lon}）")
        except (error.URLError, error.HTTPError, ValueError, OSError, TimeoutError, IncompleteRead):
            pass

        # 兜底：打开地图搜索
        map_url = f"https://www.google.com/maps/search/{quote_plus(q)}"
        self.open_url(map_url)
        return SystemActionResult(True, f"暂时无法直接解析地点，已帮你打开地图搜索：{q}")

    def lookup_google_summary(self, query: str) -> SystemActionResult:
        q = query.strip()
        if not q:
            return SystemActionResult(False, "查询内容为空。")

        search_url = f"https://www.google.com/search?q={quote_plus(q)}"
        try:
            req = request.Request(
                url=search_url,
                method="GET",
                headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X) AppleWebKit/537.36 Chrome/121.0 Safari/537.36"},
            )
            with request.urlopen(req, timeout=8) as resp:
                html = resp.read().decode("utf-8", errors="ignore")
            snippets = self._extract_google_snippets(html)
            if snippets:
                summary = "；".join(snippets[:2])
                return SystemActionResult(True, f"我帮你查了「{q}」：{summary}")
        except (error.URLError, error.HTTPError, OSError, TimeoutError, IncompleteRead):
            pass

        self.open_url(search_url)
        return SystemActionResult(True, f"我暂时没抓到稳定摘要，已帮你打开浏览器搜索：{q}")

    @staticmethod
    def get_time() -> SystemActionResult:
        now = datetime.now()
        return SystemActionResult(True, f"现在时间是 {now.strftime('%H:%M')}。")

    @staticmethod
    def get_year() -> SystemActionResult:
        return SystemActionResult(True, f"今天是 {datetime.now().year} 年。")

    @staticmethod
    def get_period() -> SystemActionResult:
        hour = datetime.now().hour
        if hour < 6:
            period = "凌晨"
        elif hour < 12:
            period = "上午"
        elif hour < 18:
            period = "下午"
        else:
            period = "晚上"
        return SystemActionResult(True, f"现在是{period}。")

    @staticmethod
    def get_date() -> SystemActionResult:
        now = datetime.now()
        return SystemActionResult(True, f"今天是 {now.strftime('%Y-%m-%d')}。")

    def get_location(self) -> SystemActionResult:
        loc = self._get_current_location_name()
        if loc:
            return SystemActionResult(True, f"你当前大致位置是：{loc}。")
        return SystemActionResult(False, "暂时无法定位到当前地区。")

    @staticmethod
    def _safe_filename(name: str) -> str:
        cleaned = re.sub(r'[<>:"/\\|?*]+', "_", name).strip().rstrip(".")
        return cleaned or "cyber_pets_output"

    def _extract_site_url(self, text: str) -> Optional[str]:
        # 支持短句续接，不要求必须有“打开/访问”动词
        token = re.sub(r"[，。！？,.!?\s]+", "", text.lower())
        if token in {"百度", "baidu", "google", "谷歌", "bing", "必应", "知乎", "zhihu"}:
            return self._map_site_to_url(token)

        # 宽松匹配，适配“那百度呢”“访问baidu”
        for key in ("百度", "baidu", "google", "谷歌", "bing", "必应", "知乎", "zhihu"):
            if key in token:
                mapped = self._map_site_to_url(key)
                if mapped:
                    return mapped
        return None

    @staticmethod
    def _extract_search_query(text: str) -> Optional[str]:
        # 例如：访问google，查一下今天的天气
        m = re.search(r"(?:查|搜索|搜)\s*(?:一下)?\s*([^，。！？]+)", text)
        if not m:
            return None
        query = m.group(1).strip()
        return query if query else None

    def _extract_browser_weather_url(self, text: str) -> Optional[str]:
        normalized = text.lower()
        wants_browser = any(k in normalized for k in ("浏览器", "browser", "谷歌浏览器", "google浏览器"))
        wants_weather = "天气" in text
        if not wants_browser:
            return None
        if wants_weather:
            loc = self._extract_weather_location(text)
            query = f"{loc}天气" if loc else "今天 天气"
            return f"https://www.google.com/search?q={quote_plus(query)}"
        if any(k in normalized for k in ("自己查", "自己看", "我自己查")):
            return "https://www.google.com"
        return None

    @staticmethod
    def _extract_knowledge_query(text: str) -> Optional[str]:
        patterns = [
            r"(?:帮我|请|麻烦|你帮我)?(?:查查|查一下|查询|搜索|搜一下)\s*[:：]?\s*(.+)$",
            r"(.+?)\s*(?:是什么|是啥|什么意思)\??$",
            r"(?:你知道|你了解)\s*(.+?)\s*吗[？?]?$",
            r"(?:说说|讲讲|介绍一下)\s*(.+)$",
        ]
        for p in patterns:
            m = re.search(p, text, re.IGNORECASE)
            if not m:
                continue
            q = m.group(1).strip("？?。.! ")
            if len(q) < 2:
                continue
            blocked = ("天气", "几点", "哪年", "在哪", "位置")
            if any(k in q for k in blocked):
                continue
            return q
        return None

    @staticmethod
    def _extract_google_snippets(html: str) -> list:
        candidates = []
        patterns = [
            r'<div class="VwiC3b[^"]*">(.*?)</div>',
            r'<span class="aCOpRe[^"]*">(.*?)</span>',
        ]
        for pattern in patterns:
            for raw in re.findall(pattern, html, flags=re.S):
                text = re.sub(r"<[^>]+>", " ", raw)
                text = unescape(re.sub(r"\s+", " ", text)).strip()
                if len(text) >= 20 and text not in candidates:
                    candidates.append(text)
                if len(candidates) >= 3:
                    return candidates
        return candidates

    def _parse_basic_info_action(self, text: str) -> Optional[Tuple[str, dict]]:
        if any(k in text for k in ("现在几点", "现在时间", "几点了")):
            return "get_time", {}
        if any(k in text for k in ("哪一年", "今年是哪年", "现在是哪年", "今年几几年")):
            return "get_year", {}
        if any(k in text for k in ("上午还是下午", "现在是上午吗", "现在是下午吗", "现在是晚上吗")):
            return "get_period", {}
        if any(k in text for k in ("今天几号", "今天几月几号", "今天日期", "今天星期")):
            return "get_date", {}
        if any(k in text for k in ("我们在哪", "我在哪", "现在在哪", "当前位置")):
            return "get_location", {}
        return None

    @staticmethod
    def _extract_place_query(text: str) -> Optional[str]:
        # 例如：Takehiracho是哪里 / XXX在哪 / 查一下XXX是哪里
        m = re.search(r"(?:查一下|查查|帮我查)?\s*([A-Za-z0-9\u4e00-\u9fa5\-\s]{2,40})\s*(?:是哪里|在哪|在哪里)\??", text, re.IGNORECASE)
        if not m:
            return None
        place = m.group(1).strip()
        blocked = {"我", "你", "这里", "那里"}
        if not place or place in blocked:
            return None
        return place

    @staticmethod
    def _today_diary_title() -> str:
        return f"{datetime.now().strftime('%Y-%m-%d')}-日记"

    @staticmethod
    def _looks_like_status_question(text: str) -> bool:
        return any(k in text for k in ("在哪", "写好了", "找不到", "没有找到", "是.doc", "还是.txt"))

    @staticmethod
    def _is_weather_query(text: str) -> bool:
        return "天气" in text and any(k in text for k in ("查", "查询", "看看", "怎么样", "如何", "预报"))

    @staticmethod
    def _extract_weather_location(text: str) -> Optional[str]:
        m = re.search(r"([A-Za-z\u4e00-\u9fa5]{2,20})的天气", text)
        if not m:
            return None
        loc = m.group(1).strip()
        blocked = {"今天", "今日", "现在"}
        return None if loc in blocked else loc

    @staticmethod
    def _extract_area_name(payload: dict) -> str:
        nearest = (payload.get("nearest_area") or [{}])[0]
        area = ((nearest.get("areaName") or [{}])[0].get("value", "") or "").strip()
        region = ((nearest.get("region") or [{}])[0].get("value", "") or "").strip()
        country = ((nearest.get("country") or [{}])[0].get("value", "") or "").strip()
        parts = [p for p in (area, region, country) if p]
        return " / ".join(parts) if parts else "你所在地区"

    def _get_current_location_name(self) -> Optional[str]:
        try:
            req = request.Request(url="https://wttr.in/?format=j1", method="GET", headers={"User-Agent": "cyber-pets/0.1"})
            with request.urlopen(req, timeout=6) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            name = self._extract_area_name(payload)
            return None if name == "你所在地区" else name
        except (error.URLError, error.HTTPError, ValueError, OSError, TimeoutError, IncompleteRead):
            return None

    @staticmethod
    def _map_site_to_url(target: str) -> Optional[str]:
        key = target.strip().lower()
        mapping = {
            "google": "https://www.google.com",
            "谷歌": "https://www.google.com",
            "baidu": "https://www.baidu.com",
            "百度": "https://www.baidu.com",
            "bing": "https://www.bing.com",
            "必应": "https://www.bing.com",
            "zhihu": "https://www.zhihu.com",
            "知乎": "https://www.zhihu.com",
        }
        return mapping.get(key)

    @staticmethod
    def _default_diary_content() -> str:
        return (
            "今日小日记\n"
            "今天是值得记录的一天。\n"
            "我完成了一些事情，也给自己留了一点休息时间。\n"
            "明天继续稳稳地往前走。"
        )
