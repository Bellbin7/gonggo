import json
import os
import re
import sys
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

# 게시판별 설정. include: 제목에 이 글자가 하나라도 있어야 알립니다.
BOARDS = {
    "주택임대": {
        "url": "https://www.i-sh.co.kr/app/lay2/program/S48T1581C563/www/brd/m_247/list.do?multi_itm_seq=2",
        "include": ["모집"],
    },
    "주택분양": {
        "url": "https://www.i-sh.co.kr/app/lay2/program/S48T1581C1617/www/brd/m_244/list.do?multi_itm_seq=1",
        "include": ["모집", "분양공고", "분양 공고"],
    },
}

# 제목에 이 글자가 있으면 알리지 않습니다.
EXCLUDE = ["발표", "휴무", "당첨", "결과", "채용"]

SEEN_FILE = "seen_sh.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}


def fetch_board(name, url):
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    items = []
    for tr in soup.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 4:
            continue
        num = tds[0].get_text(strip=True)
        if not num.isdigit():
            continue
        title = tds[1].get_text(" ", strip=True)
        title = re.sub(r"^NEW\s*", "", title)  # 새 글 표시 제거
        date = tds[3].get_text(strip=True)
        a = tds[1].find("a")
        href = a.get("href", "") if a else ""
        if href and not href.startswith(("#", "javascript")):
            link = urljoin(url, href)
        else:
            link = url  # 상세 주소를 못 구하면 목록 페이지로 연결
        items.append({"id": f"{name}:{date}:{title}", "title": title, "date": date, "link": link})
    if not items:
        raise RuntimeError(f"{name}: 목록을 읽지 못했습니다. 응답 앞부분: {r.text[:300]}")
    return items


def send_telegram(text):
    r = requests.post(
        f"https://api.telegram.org/bot{os.environ['TELEGRAM_TOKEN']}/sendMessage",
        data={"chat_id": os.environ["TELEGRAM_CHAT_ID"], "text": text},
        timeout=30,
    )
    r.raise_for_status()


def wanted(title, include):
    if include and not any(k in title for k in include):
        return False
    if any(k in title for k in EXCLUDE):
        return False
    return True


def main():
    seen = set()
    if os.path.exists(SEEN_FILE):
        with open(SEEN_FILE, encoding="utf-8") as f:
            seen = set(json.load(f))

    for name, cfg in BOARDS.items():
        items = fetch_board(name, cfg["url"])
        # 이 게시판의 기록이 하나도 없으면 처음 보는 게시판: 알리지 않고 기록만 합니다.
        board_first = not any(s.startswith(f"{name}:") for s in seen)

        if board_first:
            send_telegram(f"SH {name} 게시판 알림 설정 완료. 기존 글 {len(items)}건은 알리지 않고 기록만 해 두었습니다.")
        else:
            new = [i for i in items if i["id"] not in seen]
            # 첫 페이지 전체가 새 글이면 그 사이 밀려난 글이 있을 수 있습니다.
            if len(new) == len(items):
                send_telegram(
                    f"⚠️ SH {name}: 한 번에 새 글이 {len(items)}건 이상 올라와 일부를 놓쳤을 수 있습니다. "
                    f"목록을 직접 확인해 주세요.\n{cfg['url']}"
                )
            for i in reversed(new):
                if wanted(i["title"], cfg["include"]):
                    send_telegram(f"[SH {name}]\n{i['title']}\n등록일 {i['date']}\n{i['link']}")

        seen.update(i["id"] for i in items)

    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(seen), f, ensure_ascii=False)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("오류:", e, file=sys.stderr)
        sys.exit(1)
