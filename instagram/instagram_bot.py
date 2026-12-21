import asyncio
import base64
import io
import json
import os
import subprocess
import tempfile
import uuid
from datetime import datetime, timezone, timedelta, time as dtime
from pathlib import Path

from dotenv import load_dotenv, dotenv_values
load_dotenv(Path(__file__).parent / ".env")

import time
import httpx
import requests
import anthropic
from PIL import Image, ImageOps
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# ─── Config ───────────────────────────────────────────────────────────────────

BOT_TOKEN            = os.environ["TELEGRAM_BOT_TOKEN"]
ANTHROPIC_API_KEY    = os.environ["ANTHROPIC_API_KEY"]
APPROVAL_CHAT_ID     = int(os.environ.get("APPROVAL_CHAT_ID", "-1003990713280"))
IMGBB_API_KEY        = os.environ["IMGBB_API_KEY"]
MAKE_WEBHOOK_URL     = os.environ["MAKE_WEBHOOK_URL"]
MEDIA_BASE_URL       = "http://152.69.239.249/media"

# 기본 connect timeout(5s)이 너무 짧아 일시적 네트워크 지연에도 끊겨서 read timeout은 넉넉히 유지
_ANTHROPIC_CLIENT = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY, timeout=httpx.Timeout(600.0, connect=20.0))

QUEUE_FILE      = Path(__file__).parent / "queue.json"
QUEUE_MEDIA_DIR = Path(__file__).parent / "queue_media"
QUEUE_MEDIA_DIR.mkdir(exist_ok=True)

KST = timezone(timedelta(hours=9))

_pending_groups: dict = {}

# ─── Prompts ──────────────────────────────────────────────────────────────────

_PROMPT_HEAD = "너는 ZZL(쥬쥬랜드) 인스타그램 콘텐츠 기획자 겸 카피라이터야.\n"

_BRAND_CONTEXT = """\
## 브랜드 정보
- 브랜드명: 쥬쥬랜드 (ZZL / zoozooland)
- 업종: 동물원 & 체험형 레저시설
- 브랜드 컬러: 딥그린(#44B134) + 블랙
- 톤: 힙하되 과하지 않게. 짧고 임팩트 있게.

## 콘텐츠 컨셉
"동물이 보여주는 인간 이야기" — 동물의 실제 습성/행동을 인간관계·감정·일상으로 연결.
동물에 대한 단순 설명 NO. 공감, 저장, 공유를 유발하는 캡션 작성.
"""

_CAPTION_GUIDE = """\
## 캡션 (인스타 본문)
**목표: 공감·저장·공유·참여 중 하나를 확실히 때려라.** 정해진 단계 없음 — 분위기에 따라 자유롭게.

예시 A (유머형 — 짧고 빵 터지게):
"이 눈빛 아는 사람 손 🙋\\n뭔가 물어봤는데 '응~ 그냥~' 하는 그 친구.\\n#ZZL ..."

예시 B (다큐형 — 담담한 관찰 → 조용한 연결):
"알파카는 무리를 이루지만, 무리 안에서도 저마다 거리를 둔다.\\n서로를 밀어내는 것이 아니라, 각자의 온도를 지키는 방식이다.\\n.\\n가까이 있으되, 겹치지 않는다.\\n#ZZL ..."

예시 C (공감형 — 서정/감성으로 여운):
"누군가 가까이 있는데\\n이상하게 오늘따라 더 외롭다.\\n.\\n그래도 옆에 있어줘서 고마워.\\n#ZZL ..."

⚠️ 절대 금지 — 알고리즘 페널티 유발: "태그해줘" / "댓글로 알려주세요" / "공유해줘" / "전달만 해도" / "이런 사람 태그" 등 명시적 참여 유도 문구는 Instagram 정책상 도달률이 감소하므로 어떤 유형에서도 사용 금지.

규칙: 해시태그는 항상 마지막 / 출처 없는 수치·연구 인용 금지 / 이모지 1~2개 이내 / 1인칭(나는·내가) 금지
해시태그 구성: #ZZL #쥬쥬랜드 #ZZLstagram + 아래 풀에서 콘텐츠 분위기에 맞는 3~4개 선택 + 동물명 + 관련 감성 태그
- 데이트 탐색: #데이트코스 #데이트장소 #주말데이트 #커플데이트 #동물원데이트
- 가족/아이 탐색: #가족나들이 #아이랑가볼만한곳 #아이와함께 #주말나들이 #가족여행 #아이나들이
- 일반 나들이: #나들이 #나들이코스 #동물원

## 출력 형식
아래 구조의 **JSON 코드블록 하나만** 출력해 (앞뒤에 다른 설명 문장 붙이지 말 것):

```json
{
  "analysis": "장면/동물/행동/분위기/카피 연결 포인트 — 1~2문장으로 간결하게",
  "title": "콘텐츠를 한눈에 알아볼 짧은 한국어 제목 (내부 관리용, 인스타에는 올라가지 않음)",
  "caption": "캡션 전문 (해시태그 포함, 줄바꿈은 \\n으로) — 절대 중간에 끊기지 않게 끝까지 작성"
}
```

⚠️ 반드시 유효한 JSON 문법을 지켜: 문자열 안에서 줄바꿈은 실제 개행이 아니라 \\n으로, 큰따옴표(")를 쓸 일이 있으면 작은따옴표(')나 따옴표 없이 표현해서 JSON이 깨지지 않게 해.\
"""

VIDEO_BRAND_PROMPT = (
    _PROMPT_HEAD
    + "지금 받은 이미지들은 영상에서 시간 순서대로 추출한 여러 장면(프레임)이야 — 영상 자체가 아니라 정지 화면들이니,\n"
    + "여러 장면을 종합해서 영상 전체의 흐름과 분위기를 파악하고, 영상이라는 형식(릴스)을 감안해서 캡션을 써.\n\n"
    + _BRAND_CONTEXT
    + "\n이 영상은 카드 텍스트 오버레이 없이 원본 그대로 올라가고, 캡션(본문)만으로 메시지를 전달해야 해.\n\n"
    + _CAPTION_GUIDE
)


def photo_prompt(n: int) -> str:
    if n == 1:
        media = "지금 받은 사진 1장은 단일 게시물로 올라가.\n"
    else:
        media = (f"지금 받은 사진 {n}장은 보낸 순서 그대로 카루셀(옆으로 넘겨보는 게시물)로 올라가.\n"
                 "여러 장을 하나의 흐름으로 묶어서 캡션을 써.\n")
    return (
        _PROMPT_HEAD + media + "\n"
        + _BRAND_CONTEXT
        + "\n사진 위에는 텍스트를 얹지 않고 원본 그대로 올라가니, 캡션(본문)만으로 메시지를 전달해야 해.\n\n"
        + _CAPTION_GUIDE
    )


# ─── Queue ────────────────────────────────────────────────────────────────────

def load_queue() -> list:
    if not QUEUE_FILE.exists():
        return []
    with open(QUEUE_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_queue(queue: list):
    with open(QUEUE_FILE, "w", encoding="utf-8") as f:
        json.dump(queue, f, ensure_ascii=False, indent=2)


def get_post_time(date_str: str) -> str:
    """날짜 기준 포스팅 시간 반환 (평일 12:00 / 주말 21:00)."""
    d = datetime.strptime(date_str, "%Y-%m-%d")
    return "12:00" if d.weekday() < 5 else "21:00"


def _today_post_hour() -> tuple[int, int]:
    """오늘 포스팅 시각 (hour, minute) KST."""
    return (12, 0) if datetime.now(KST).weekday() < 5 else (21, 0)


def get_next_available_date() -> str:
    now = datetime.now(KST)
    today = now.date()
    ph, pm = _today_post_hour()
    candidate = today if (now.hour < ph or (now.hour == ph and now.minute < pm)) else today + timedelta(days=1)
    scheduled = {i["scheduled_date"] for i in load_queue()}
    while candidate.isoformat() in scheduled:
        candidate += timedelta(days=1)
    return candidate.isoformat()


def add_to_queue(item_id: str, post_type: str, media_path: str, caption: str,
                 main_copy: str, sub_copy: str, raw_output: str,
                 extra_media: list = None) -> str:
    scheduled_date = get_next_available_date()
    queue = load_queue()
    queue.append({
        "id": item_id,
        "scheduled_date": scheduled_date,
        "post_type": post_type,
        "media_path": str(media_path),
        "extra_media": extra_media or [],
        "caption": caption,
        "main_copy": main_copy,
        "sub_copy": sub_copy,
        "raw_output": raw_output,
        "created_at": datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
    })
    save_queue(queue)
    return scheduled_date


def cancel_queue_item(item_id: str) -> bool:
    queue = load_queue()
    target = next((i for i in queue if i["id"] == item_id), None)
    if not target:
        return False
    cancelled_date = target["scheduled_date"]
    queue = [i for i in queue if i["id"] != item_id]
    for item in queue:
        if item["scheduled_date"] > cancelled_date:
            d = datetime.strptime(item["scheduled_date"], "%Y-%m-%d")
            item["scheduled_date"] = (d - timedelta(days=1)).strftime("%Y-%m-%d")
    save_queue(queue)
    _delete_queue_media(target)
    return True


def _delete_queue_media(item: dict):
    for p in [item.get("media_path")] + (item.get("extra_media") or []):
        if p and os.path.exists(p):
            os.unlink(p)


def save_media_to_queue(image_bytes: bytes, item_id: str, suffix: str = "photo") -> str:
    path = QUEUE_MEDIA_DIR / f"{item_id}_{suffix}.jpg"
    path.write_bytes(image_bytes)
    return str(path)


def save_video_to_queue(video_bytes: bytes, item_id: str) -> str:
    path = QUEUE_MEDIA_DIR / f"{item_id}_video.mp4"
    path.write_bytes(video_bytes)
    return str(path)


def _extract_video_frames(video_bytes: bytes) -> list[bytes]:
    """영상의 20%/50%/80% 지점 프레임 3장을 JPEG로 추출 (캡션 생성용, Claude Vision은 영상을 직접 못 읽음)."""
    with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as vid_f:
        vid_f.write(video_bytes)
        vid_path = vid_f.name
    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", vid_path],
            capture_output=True, text=True,
        )
        try:
            duration = float(probe.stdout.strip())
        except ValueError:
            duration = 0.0
        seeks = [duration * f for f in (0.2, 0.5, 0.8)] if duration > 0 else [0.0]

        frames = []
        for i, seek in enumerate(seeks):
            img_path = f"{vid_path}.{i}.jpg"
            result = subprocess.run(
                ["ffmpeg", "-y", "-ss", f"{seek:.2f}", "-i", vid_path, "-frames:v", "1", "-q:v", "2", img_path],
                capture_output=True,
            )
            if result.returncode == 0 and os.path.exists(img_path) and os.path.getsize(img_path) > 0:
                frames.append(Path(img_path).read_bytes())
            if os.path.exists(img_path):
                os.unlink(img_path)
        if not frames:
            raise RuntimeError("ffmpeg 프레임 추출 실패 (영상 디코딩 불가)")
        return frames
    finally:
        if os.path.exists(vid_path):
            os.unlink(vid_path)


# ─── Instagram Posting (Make 웹훅) ────────────────────────────────────────────

def _upload_imgbb(image_bytes: bytes) -> str:
    """imgbb에 이미지 업로드 후 공개 URL 반환."""
    r = requests.post(
        "https://api.imgbb.com/1/upload",
        data={"key": IMGBB_API_KEY},
        files={"image": ("photo.jpg", image_bytes, "image/jpeg")},
        timeout=30,
    )
    r.raise_for_status()
    return r.json()["data"]["url"]


def post_photo(image_bytes: bytes, caption: str, item_id: str = "") -> str:
    """사진을 Make 웹훅으로 전송 → Instagram 포스팅."""
    image_url = _upload_imgbb(image_bytes)
    r = requests.post(
        MAKE_WEBHOOK_URL,
        data={"media_type": "photo", "image_url": image_url, "caption": caption, "id": item_id},
        timeout=30,
    )
    r.raise_for_status()
    return "make-posted"


IG_GRAPH_URL = "https://graph.instagram.com/v21.0"


def _ig_token() -> str:
    # 60일마다 갱신하는 토큰이라, 봇을 재시작하지 않아도 새 값을 쓰도록 매번 .env에서 다시 읽음
    return dotenv_values(Path(__file__).parent / ".env").get("INSTAGRAM_ACCESS_TOKEN") or os.environ["INSTAGRAM_ACCESS_TOKEN"]


def _ig_call(method: str, path: str, **params) -> dict:
    params["access_token"] = _ig_token()
    payload = {"params": params} if method == "GET" else {"data": params}
    r = requests.request(method, f"{IG_GRAPH_URL}/{path}", timeout=60, **payload)
    body = r.json()
    if r.status_code >= 400 or "error" in body:
        raise RuntimeError(f"Instagram API 오류 ({r.status_code}): {body.get('error', {}).get('message', body)}")
    return body


def post_carousel(image_bytes_list: list, caption: str, item_id: str = "") -> str:
    """카루셀은 Instagram API로 직접 게시 (Make 시나리오에는 카루셀 경로가 없음, 사진·영상은 계속 Make)."""
    if len(image_bytes_list) < 2:
        return post_photo(image_bytes_list[0], caption, item_id)
    children = [
        _ig_call("POST", "me/media", image_url=_upload_imgbb(b), is_carousel_item="true")["id"]
        for b in image_bytes_list[:10]
    ]
    creation_id = _ig_call("POST", "me/media", media_type="CAROUSEL",
                           children=",".join(children), caption=caption)["id"]
    for _ in range(24):
        status = _ig_call("GET", creation_id, fields="status_code").get("status_code")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram 카루셀 처리 실패 (status={status})")
        time.sleep(5)
    else:
        raise RuntimeError("Instagram 카루셀 처리 대기 시간 초과 (2분)")
    return _ig_call("POST", "me/media_publish", creation_id=creation_id)["id"]


def post_video(item_id: str, caption: str) -> str:
    """큐에 저장된(=nginx로 서빙 중인) 영상을 Make 웹훅으로 전송 → Instagram 릴스 포스팅."""
    video_url = f"{MEDIA_BASE_URL}/{item_id}_video.mp4"
    r = requests.post(
        MAKE_WEBHOOK_URL,
        data={"media_type": "video", "video_url": video_url, "caption": caption, "id": item_id},
        timeout=30,
    )
    r.raise_for_status()
    return "make-posted"


# ─── Feed Image Prep (텍스트 없이 원본, 인스타 피드 비율 규칙에 맞게 크롭) ────

FEED_MIN_RATIO = 4 / 5   # 인스타 피드가 받는 가로:세로 범위 (세로 4:5 ~ 가로 1.91:1)
FEED_MAX_RATIO = 1.91
FEED_WIDTH = 1080


def _center_crop(img: Image.Image, ratio: float) -> Image.Image:
    w, h = img.size
    if w / h > ratio:
        nw = round(h * ratio)
        left = (w - nw) // 2
        return img.crop((left, 0, left + nw, h))
    nh = round(w / ratio)
    top = (h - nh) // 2
    return img.crop((0, top, w, top + nh))


def prepare_feed_images(images: list[bytes]) -> list[bytes]:
    """EXIF 회전 보정 후 첫 장 비율(허용 범위로 맞춤)로 모든 장을 가운데 크롭해 JPEG로 반환.
    카루셀은 모든 장이 같은 비율이어야 넘길 때 잘리지 않는다."""
    opened = []
    for b in images:
        with Image.open(io.BytesIO(b)) as src:
            opened.append(ImageOps.exif_transpose(src).convert("RGB"))
    w, h = opened[0].size
    ratio = min(max(w / h, FEED_MIN_RATIO), FEED_MAX_RATIO)
    out = []
    for img in opened:
        img = _center_crop(img, ratio)
        if img.width > FEED_WIDTH:
            img = img.resize((FEED_WIDTH, round(FEED_WIDTH / ratio)), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=92)
        out.append(buf.getvalue())
    return out


# ─── Claude API ────────────────────────────────────────────────────────────────

def _repair_json(text: str) -> str:
    """Claude가 문자열 안의 줄바꿈/따옴표를 이스케이프하지 않고 출력해 JSON이 깨지는 경우를 보정.
    문자열 안의 실제 개행은 \\n으로 바꾸고, 종료 따옴표가 아닌 듯한(뒤에 , : } ] 가 오지 않는) 따옴표는 \\"로 이스케이프한다."""
    out = []
    in_string = False
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if in_string:
            if ch == "\\" and i + 1 < n:
                out.append(ch); out.append(text[i + 1])
                i += 2
                continue
            if ch == "\n":
                out.append("\\n")
                i += 1
                continue
            if ch == "\r":
                i += 1
                continue
            if ch == '"':
                j = i + 1
                while j < n and text[j] in " \t\r\n":
                    j += 1
                if j >= n or text[j] in ",:}]":
                    out.append(ch)
                    in_string = False
                else:
                    out.append('\\"')
                i += 1
                continue
            out.append(ch)
            i += 1
        else:
            out.append(ch)
            if ch == '"':
                in_string = True
            i += 1
    return "".join(out)


def _parse_caption_content(raw: str) -> dict:
    """캡션 프롬프트의 JSON 출력(제목/캡션)을 파싱."""
    text = raw.strip()
    if "```" in text:
        fence = "```json" if "```json" in text else "```"
        text = text.split(fence, 1)[1].split("```", 1)[0]
    text = text.strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        try:
            data = json.loads(_repair_json(text))
        except json.JSONDecodeError:
            print(f"[_parse_caption_content] JSON 파싱 실패: {e}\n--- raw ---\n{raw}\n-----------")
            raise
    return {
        "analysis": data.get("analysis", ""),
        "title":    data.get("title", ""),
        "caption":  data.get("caption", ""),
        "raw":      raw,
    }


def _image_parts(images: list[bytes]) -> list[dict]:
    return [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
             "data": base64.b64encode(img).decode()}} for img in images[:10]]


def generate_caption(images: list[bytes], prompt: str) -> dict:
    resp = _ANTHROPIC_CLIENT.messages.create(
        model="claude-opus-4-8", max_tokens=1200,
        messages=[{"role": "user", "content": _image_parts(images) + [{"type": "text", "text": prompt}]}],
    )
    return _parse_caption_content(resp.content[0].text.strip())


def regenerate_caption(images: list[bytes], prompt: str, original_raw: str, edit_request: str) -> dict:
    resp = _ANTHROPIC_CLIENT.messages.create(
        model="claude-opus-4-8", max_tokens=1200,
        messages=[
            {"role": "user", "content": _image_parts(images) + [{"type": "text", "text": prompt}]},
            {"role": "assistant", "content": original_raw},
            {"role": "user", "content": (
                f"수정 요청: {edit_request}\n\n위 내용을 수정해주세요. 출력 형식(JSON 구조)은 그대로 유지해주세요."
            )},
        ],
    )
    return _parse_caption_content(resp.content[0].text.strip())


# ─── Scheduled Posting (평일 12:00 KST=03:00 UTC / 주말 21:00 KST=12:00 UTC) ──

async def scheduled_post_job(context: ContextTypes.DEFAULT_TYPE):
    today = datetime.now(KST).date().isoformat()
    queue = load_queue()
    for item in queue:
        if item["scheduled_date"] != today:
            continue
        try:
            if item["post_type"] == "photo":
                pk = post_photo(Path(item["media_path"]).read_bytes(), item["caption"], item["id"])
            elif item["post_type"] == "carousel":
                paths = [item["media_path"]] + item.get("extra_media", [])
                pk = post_carousel([Path(p).read_bytes() for p in paths], item["caption"], item["id"])
            elif item["post_type"] == "video":
                pk = post_video(item["id"], item["caption"])
            else:
                continue
            # Make에 ZZL_OK 콜백이 없으므로 (콜백 모듈 추가 시 웹훅 연결이 깨지는 문제로 보류)
            # 웹훅 전송 성공 = 포스팅 성공으로 간주하고 즉시 큐에서 제거
            day_ko = ["월","화","수","목","금","토","일"][datetime.strptime(today, "%Y-%m-%d").weekday()]
            post_time = get_post_time(today)
            await context.bot.send_message(
                chat_id=APPROVAL_CHAT_ID,
                text=f"✅ 예약 포스팅 완료!\n📅 {today[:7].replace('-','/')}/{today[8:]} ({day_ko}) {post_time}\n📌 {item['main_copy']}\nPost ID: {pk}",
            )
            save_queue([i for i in load_queue() if i["id"] != item["id"]])
        except Exception as e:
            await context.bot.send_message(chat_id=APPROVAL_CHAT_ID, text=f"❌ 예약 포스팅 실패 ({today})\n{e}")
        break


# ─── Approval Keyboard ────────────────────────────────────────────────────────

def _approval_keyboard(post_key: str, is_multi: bool, is_video: bool = False) -> InlineKeyboardMarkup:
    if is_video:
        return InlineKeyboardMarkup([
            [InlineKeyboardButton("✅ 승인 → 큐 추가", callback_data=f"approve_video_{post_key}")],
            [
                InlineKeyboardButton("✏️ 수정", callback_data=f"edit_{post_key}"),
                InlineKeyboardButton("❌ 거절", callback_data=f"reject_{post_key}"),
            ],
        ])
    label = "✅ 카루셀 승인" if is_multi else "✅ 승인 → 큐 추가"
    action = f"approve_carousel_{post_key}" if is_multi else f"approve_photo_{post_key}"
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(label, callback_data=action)],
        [
            InlineKeyboardButton("✏️ 수정", callback_data=f"edit_{post_key}"),
            InlineKeyboardButton("❌ 거절", callback_data=f"reject_{post_key}"),
        ],
    ])


# ─── Photo Processing (텍스트 없이 원본 사진 + 캡션, 여러 장이면 카루셀) ───────

async def _send_photo_preview(context: ContextTypes.DEFAULT_TYPE, post_key: str, post: dict, heading: str):
    images = post["images"]
    is_carousel = len(images) > 1
    text = f"{heading}\n제출: {post['submitter']} | {post['ts'][-5:]}\n\n📌 {post['title']}"
    keyboard = _approval_keyboard(post_key, is_carousel)
    if is_carousel:
        # 앨범에는 버튼을 붙일 수 없어서 승인 버튼은 바로 아래 글 메시지에 붙임
        await context.bot.send_media_group(chat_id=APPROVAL_CHAT_ID, media=[InputMediaPhoto(img) for img in images])
        await context.bot.send_message(chat_id=APPROVAL_CHAT_ID, text=text, parse_mode="Markdown", reply_markup=keyboard)
    else:
        await context.bot.send_photo(
            chat_id=APPROVAL_CHAT_ID, photo=images[0],
            caption=text[:1024], parse_mode="Markdown", reply_markup=keyboard,
        )
    await context.bot.send_message(
        chat_id=APPROVAL_CHAT_ID,
        text=f"📝 *캡션 전문*\n\n{post['caption']}",
        parse_mode="Markdown",
    )


async def _process_photos(msg, photos: list[bytes], context: ContextTypes.DEFAULT_TYPE, status_msg):
    try:
        images = prepare_feed_images(photos[:10])
        content = generate_caption(images, photo_prompt(len(images)))
    except Exception as e:
        await status_msg.edit_text(f"콘텐츠 생성 실패: {e}")
        return

    await status_msg.delete()

    is_carousel = len(images) > 1
    post_key = f"{'grp_' if is_carousel else ''}{abs(msg.chat_id) % 10000}_{msg.message_id}"
    post = {
        "type": "carousel" if is_carousel else "photo",
        "images": images,
        "caption": content["caption"],
        "title": content["title"],
        "raw_output": content["raw"],
        "submitter": (msg.from_user.full_name if msg.from_user else '채널'),
        "ts": datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
    }
    context.bot_data[post_key] = post
    heading = f"🖼 *카루셀 미리보기* ({len(images)}장)" if is_carousel else "📸 *사진 콘텐츠 미리보기*"
    await _send_photo_preview(context, post_key, post, heading)
    if msg.chat_id != APPROVAL_CHAT_ID:
        await msg.reply_text("담당자에게 승인 요청을 보냈습니다. ✉️")


# ─── Video Processing (카드 오버레이 없이 원본 영상 + 캡션) ──────────────────────

async def _process_video(msg, video_bytes: bytes, context: ContextTypes.DEFAULT_TYPE, status_msg):
    try:
        frames = _extract_video_frames(video_bytes)
    except Exception as e:
        await status_msg.edit_text(f"프레임 추출 실패: {e}")
        return
    try:
        content = generate_caption(frames, VIDEO_BRAND_PROMPT)
    except Exception as e:
        await status_msg.edit_text(f"콘텐츠 생성 실패: {e}")
        return

    await status_msg.delete()

    post_key = f"vid_{abs(msg.chat_id) % 10000}_{msg.message_id}"
    context.bot_data[post_key] = {
        "type": "video",
        "video_bytes": video_bytes,
        "frames": frames,
        "caption": content["caption"],
        "title": content["title"],
        "raw_output": content["raw"],
        "submitter": (msg.from_user.full_name if msg.from_user else '채널'),
        "ts": datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
    }

    keyboard = _approval_keyboard(post_key, False, is_video=True)
    submitter = msg.from_user.full_name if msg.from_user else '채널'
    preview = (
        f"🎬 *영상 콘텐츠 미리보기*\n"
        f"제출: {submitter} | {datetime.now(KST).strftime('%H:%M')}\n\n"
        f"📌 {content['title']}"
    )
    await context.bot.send_video(
        chat_id=APPROVAL_CHAT_ID, video=video_bytes,
        caption=preview[:1024], parse_mode="Markdown", reply_markup=keyboard,
    )
    await context.bot.send_message(
        chat_id=APPROVAL_CHAT_ID,
        text=f"📝 *캡션 전문*\n\n{content['caption']}",
        parse_mode="Markdown",
    )
    if msg.chat_id != APPROVAL_CHAT_ID:
        await msg.reply_text("담당자에게 승인 요청을 보냈습니다. ✉️")


# ─── Multi Photo Collection (앨범으로 보낸 여러 장 → 카루셀) ───────────────────

async def _process_group(gid: str, context: ContextTypes.DEFAULT_TYPE):
    await asyncio.sleep(3)
    group = _pending_groups.pop(gid, None)
    if not group:
        return
    await group["status_msg"].edit_text(f"사진 {len(group['photos'])}장 분석 중... ⏳")
    await _process_photos(group["msg"], group["photos"], context, group["status_msg"])


async def _edit_query_message(query, text: str):
    """승인 버튼은 사진·영상 캡션에 붙어 있거나, 카루셀처럼 글 메시지에 붙어 있다."""
    if query.message.text is not None:
        await query.edit_message_text(text)
    else:
        await query.edit_message_caption(text)


async def _mark_edited(bot, chat_id: int, message_id: int):
    note = "✏️ *수정됨* — 아래 새 버전을 확인하세요."
    try:
        await bot.edit_message_caption(chat_id=chat_id, message_id=message_id,
                                       caption=note, parse_mode="Markdown", reply_markup=None)
    except Exception:
        try:
            await bot.edit_message_text(chat_id=chat_id, message_id=message_id,
                                        text=note, parse_mode="Markdown", reply_markup=None)
        except Exception:
            pass  # 이미 삭제됐거나 수정할 수 없는 메시지


# ─── Telegram Handlers ─────────────────────────────────────────────────────────

async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    if not msg:
        return

    # 일반 사진 또는 이미지 파일(document) 모두 처리
    if msg.photo:
        file = await context.bot.get_file(msg.photo[-1].file_id)
    elif msg.document and (msg.document.mime_type or "").startswith("image/"):
        file = await context.bot.get_file(msg.document.file_id)
    else:
        return

    photo_bytes = bytes(await file.download_as_bytearray())

    gid = msg.media_group_id
    if gid:
        if gid not in _pending_groups:
            status_msg = await msg.reply_text("사진 수집 중... 📥")
            _pending_groups[gid] = {"photos": [], "msg": msg, "status_msg": status_msg}
            asyncio.create_task(_process_group(gid, context))
        _pending_groups[gid]["photos"].append(photo_bytes)
    else:
        status_msg = await msg.reply_text("사진 분석 중... ⏳ (20~40초 소요)")
        await _process_photos(msg, [photo_bytes], context, status_msg)


async def handle_video(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    if not msg:
        return

    if msg.video:
        file = await context.bot.get_file(msg.video.file_id)
    elif msg.document and (msg.document.mime_type or "").startswith("video/"):
        file = await context.bot.get_file(msg.document.file_id)
    else:
        return

    video_bytes = bytes(await file.download_as_bytearray())
    status_msg = await msg.reply_text("영상 분석 중... ⏳ (프레임 추출 + 캡션 생성, 20~40초 소요)")
    await _process_video(msg, video_bytes, context, status_msg)


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data

    if data.startswith("qconfirm_"):
        cancel_queue_item(data[9:])
        await query.edit_message_text("🗑 취소됐습니다. 이후 날짜가 앞당겨졌습니다.")
        return
    if data.startswith("qno_"):
        await query.edit_message_text("취소하지 않습니다.")
        return
    if data.startswith("qedit_"):
        item_id = data[6:]
        item = next((i for i in load_queue() if i["id"] == item_id), None)
        if not item:
            await query.edit_message_text("⚠️ 콘텐츠를 찾을 수 없습니다.")
            return
        qedit_data = {"queue_id": item_id, "raw": item["raw_output"]}
        context.bot_data[f"qedit_{query.from_user.id}"] = qedit_data
        context.bot_data[f"qedit_{query.message.chat_id}"] = qedit_data  # 채널 익명 포스팅 대응
        await query.message.reply_text(f"📝 현재 캡션:\n{item['caption']}\n\n어떤 부분을 수정할까요?")
        return
    if data.startswith("qcancel_"):
        item_id = data[8:]
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton("✅ 확인", callback_data=f"qconfirm_{item_id}"),
            InlineKeyboardButton("❌ 아니오", callback_data=f"qno_{item_id}"),
        ]])
        await query.message.reply_text("정말 취소할까요?", reply_markup=keyboard)
        return

    if data.startswith("approve_"):
        rest = data[8:]
        post_type, post_key = rest.split("_", 1)
        post = context.bot_data.get(post_key)
        if not post:
            await _edit_query_message(query, "⚠️ 세션 만료.")
            return
        await _edit_query_message(query, "큐에 추가 중... ⏳")
        try:
            item_id = str(uuid.uuid4())[:8]
            if post_type in ("photo", "carousel"):
                images = post["images"]
                kind = "carousel" if len(images) > 1 else "photo"
                paths = [save_media_to_queue(img, item_id, f"carousel_{i}" if kind == "carousel" else "photo")
                         for i, img in enumerate(images)]
                scheduled = add_to_queue(item_id, kind, paths[0], post["caption"],
                                         post["title"], "", post["raw_output"], extra_media=paths[1:])
            elif post_type == "video":
                media_path = save_video_to_queue(post["video_bytes"], item_id)
                scheduled = add_to_queue(item_id, "video", media_path, post["caption"],
                                         post["title"], "", post["raw_output"])
            else:
                await _edit_query_message(query, "❌ 지원하지 않는 타입입니다.")
                return
            day_ko = ["월","화","수","목","금","토","일"][datetime.strptime(scheduled, "%Y-%m-%d").weekday()]
            await _edit_query_message(
                query,
                f"✅ 큐에 추가됐습니다!\n\n"
                f"📅 {scheduled[:7].replace('-','/')}/{scheduled[8:]} ({day_ko}) {get_post_time(scheduled)}\n"
                f"📌 {post['title']}"
            )
        except Exception as e:
            await _edit_query_message(query, f"❌ 큐 추가 실패\n{e}")
        finally:
            context.bot_data.pop(post_key, None)
        return

    if data.startswith("edit_"):
        post_key = data[5:]
        post = context.bot_data.get(post_key)
        if not post:
            await _edit_query_message(query, "⚠️ 세션 만료.")
            return
        edit_data = {
            "post_key": post_key, "raw": post["raw_output"],
            "orig_msg_id": query.message.message_id, "orig_chat_id": query.message.chat_id,
        }
        context.bot_data[f"edit_{query.from_user.id}"] = edit_data
        context.bot_data[f"edit_{query.message.chat_id}"] = edit_data  # 채널 익명 포스팅 대응
        await query.message.reply_text("어떤 부분을 수정할까요?")
        return

    if data.startswith("reject_"):
        context.bot_data.pop(data[7:], None)
        await _edit_query_message(query, "❌ 거절됐습니다.")
        return


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    if not msg:
        return
    uid = msg.from_user.id if msg.from_user else msg.chat_id

    qedit = context.bot_data.get(f"qedit_{uid}")
    if qedit:
        context.bot_data.pop(f"qedit_{uid}")
        queue = load_queue()
        item = next((i for i in queue if i["id"] == qedit["queue_id"]), None)
        if not item:
            await msg.reply_text("⚠️ 콘텐츠를 찾을 수 없습니다.")
            return
        await msg.reply_text("수정 중... ⏳")
        try:
            if item["post_type"] == "video":
                images = _extract_video_frames(Path(item["media_path"]).read_bytes())
                prompt = VIDEO_BRAND_PROMPT
            else:
                paths = [item["media_path"]] + (item.get("extra_media") or [])
                images = [Path(p).read_bytes() for p in paths]
                prompt = photo_prompt(len(images))
            new = regenerate_caption(images, prompt, qedit["raw"], msg.text)
            item.update({"caption": new["caption"], "main_copy": new["title"], "raw_output": new["raw"]})
            save_queue(queue)
            await msg.reply_text(
                f"✅ 수정 완료. 예약일 {item['scheduled_date']} 유지.\n\n"
                f"📌 {new['title']}\n\n{new['caption']}"
            )
        except Exception as e:
            await msg.reply_text(f"❌ 수정 실패: {e}")
        return

    edit_state = context.bot_data.get(f"edit_{uid}")
    if not edit_state:
        return
    context.bot_data.pop(f"edit_{uid}")
    post_key = edit_state["post_key"]
    post = context.bot_data.get(post_key)
    if not post:
        await msg.reply_text("⚠️ 세션 만료.")
        return
    await msg.reply_text("수정 중... ⏳")

    try:
        if post.get("type") == "video":
            new = regenerate_caption(post["frames"], VIDEO_BRAND_PROMPT, edit_state["raw"], msg.text)
            post.update({"caption": new["caption"], "title": new["title"], "raw_output": new["raw"]})
            caption_preview = (
                f"🎬 *수정된 영상 미리보기*\n📌 {new['title']}\n\n📝 캡션:\n{new['caption'][:400]}..."
            )
            await context.bot.send_video(
                chat_id=APPROVAL_CHAT_ID, video=post["video_bytes"],
                caption=caption_preview[:1024], parse_mode="Markdown",
                reply_markup=_approval_keyboard(post_key, False, is_video=True),
            )
        else:
            new = regenerate_caption(post["images"], photo_prompt(len(post["images"])), edit_state["raw"], msg.text)
            post.update({"caption": new["caption"], "title": new["title"], "raw_output": new["raw"]})
            await _send_photo_preview(context, post_key, post, "✏️ *수정된 미리보기*")
        await _mark_edited(context.bot, edit_state["orig_chat_id"], edit_state["orig_msg_id"])
    except Exception as e:
        await msg.reply_text(f"❌ 수정 실패: {e}")


async def handle_queue_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message or update.channel_post
    if not msg:
        return
    queue = sorted(load_queue(), key=lambda x: x["scheduled_date"])
    if not queue:
        await msg.reply_text("📋 예약된 콘텐츠가 없습니다.")
        return
    DAYS = ["월","화","수","목","금","토","일"]
    lines = ["📋 *예약 현황*\n─────────────"]
    rows = []
    for i, item in enumerate(queue, 1):
        d = datetime.strptime(item["scheduled_date"], "%Y-%m-%d")
        main = item["main_copy"][:25] + ("..." if len(item["main_copy"]) > 25 else "")
        lines.append(f"{i}️⃣ {d.month}/{d.day} ({DAYS[d.weekday()]}) {get_post_time(item['scheduled_date'])}\n   \"{main}\"")
        rows.append([
            InlineKeyboardButton("수정", callback_data=f"qedit_{item['id']}"),
            InlineKeyboardButton("취소", callback_data=f"qcancel_{item['id']}"),
        ])
    lines.append(f"─────────────\n총 {len(queue)}개 예약됨")
    await msg.reply_text("\n".join(lines), parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(rows))


# ─── Entry point ──────────────────────────────────────────────────────────────

def main():
    print("ZZL Instagram Bot 시작 (Make 웹훅 방식)")
    app = Application.builder().token(BOT_TOKEN).build()
    # PTB v20+ run_daily의 days는 0=일요일~6=토요일 (월=0 관례 아님, datetime.weekday()와 다름)
    # 평일(월~금) 12:00 KST = 03:00 UTC
    app.job_queue.run_daily(scheduled_post_job, time=dtime(3, 0, 0), days=(1,2,3,4,5), name="weekday_post")
    # 주말(토~일) 21:00 KST = 12:00 UTC
    app.job_queue.run_daily(scheduled_post_job, time=dtime(12, 0, 0), days=(6,0), name="weekend_post")
    app.add_handler(CommandHandler("queue", handle_queue_command))
    app.add_handler(MessageHandler(  # 채널에서 /queue 처리
        filters.UpdateType.CHANNEL_POST & filters.Regex(r"^/queue"),
        handle_queue_command,
    ))
    app.add_handler(MessageHandler(filters.PHOTO | filters.Document.IMAGE, handle_photo))
    app.add_handler(MessageHandler(filters.VIDEO | filters.Document.VIDEO, handle_video))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    print("Bot 시작 (Ctrl+C로 종료)")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
