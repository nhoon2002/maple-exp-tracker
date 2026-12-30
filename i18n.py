"""English and Korean text for the overlays. The English text is the key, so untranslated text still
shows in English. Only what's on screen is translated: saved files and settings stay in English."""
import sys

CHOICES = (("auto", "System default"), ("en", "English"), ("ko", "한국어"))

KO = {
    # overlay
    "NOT STARTED": "측정 전",
    "WAITING FOR EXP": "경험치 대기 중",
    "ENDED": "종료",
    "idle": "쉬는 중",
    "reading EXP…": "경험치 읽는 중…",
    "Next level in": "레벨업까지",
    "Window": "구간",
    "Gained": "획득",
    "/min": "/분",
    "/hr": "/시간",
    "1m": "1분",
    "5m": "5분",
    "10m": "10분",
    "30m": "30분",
    "1h": "1시간",
    "Session": "전체",
    "peak {rate}/min": "최고 {rate}/분",
    "press Start session to begin": "측정 시작을 누르세요",
    "starts with your first EXP": "첫 경험치를 얻으면 시작돼요",
    "rate graph fills in every 30s": "그래프는 30초마다 채워져요",
    "{unit}/min · last {n} min": "{unit}/분 · 최근 {n}분",
    "{h}h+": "{h}시간+",
    "{h}h {m}m": "{h}시간 {m}분",
    "{m}m {s}s": "{m}분 {s}초",
    "{s}s": "{s}초",
    # overlay: problems
    "MapleStory window not found": "메이플스토리 창을 찾을 수 없어요",
    "capture failed (Screen Recording permission?)": "화면을 읽을 수 없어요 (화면 녹음 권한 확인)",
    "can't see the game's EXP bar": "경험치 바가 보이지 않아요",
    "unreadable": "경험치를 읽을 수 없어요",
    "unrecognised digit": "숫자를 읽을 수 없어요",
    "no brackets found": "경험치를 찾을 수 없어요",
    "only one bracket found": "경험치를 찾을 수 없어요",
    "too many glyphs": "경험치를 읽을 수 없어요",
    "no glyphs": "경험치를 읽을 수 없어요",
    "parse failed": "경험치를 읽을 수 없어요",
    # buttons and menu
    "Start session": "측정 시작",
    "End session": "측정 종료",
    "Update": "업데이트",
    "Update available: {version}": "업데이트 있음: {version}",
    "Hide stats": "통계 숨기기",
    "Show stats": "통계 보기",
    "Show as % of level": "경험치를 %로 보기",
    "Overlay position": "오버레이 위치",
    "Top right": "오른쪽 위",
    "Top left (under minimap)": "왼쪽 위 (미니맵 아래)",
    "Top center": "가운데 위",
    "Bottom right": "오른쪽 아래",
    "Opacity": "불투명도",
    "System default": "시스템 설정에 따름",
    "Set spot label…": "사냥터 이름 입력…",
    "Restart session (don't save)": "처음부터 다시 측정 (저장 안 함)",
    "Show summary when a session ends": "측정 종료 시 결과 창 보기",
    "Open sessions folder": "기록 폴더 열기",
    "Check for updates…": "업데이트 확인…",
    "Quit EXP Tracker": "EXP Tracker 종료",
    # windows and messages
    "OK": "확인",
    "Cancel": "취소",
    "Quit": "종료",
    "EXP Tracker is running": "EXP Tracker가 실행 중이에요",
    "Don't show this at startup": "시작할 때 보지 않기",
    "Click into MapleStory to see the overlay. It hides while another app is in front.":
        "메이플스토리 창을 클릭하면 오버레이가 보여요. 다른 앱을 쓰는 동안에는 숨겨져요.",
    "Open MapleStory in windowed mode and click into the game. The overlay appears on the game window.":
        "메이플스토리를 창 모드로 켜고 게임 화면을 클릭하세요. 게임 창 위에 오버레이가 나타나요.",
    "You're up to date": "최신 버전이에요",
    "EXP Tracker {version} is the latest version.": "최신 버전을 사용하고 있어요 ({version}).",
    "Couldn't check for updates": "업데이트를 확인하지 못했어요",
    "GitHub couldn't be reached. Check your internet connection and try again.":
        "GitHub에 연결할 수 없어요. 인터넷 연결을 확인하고 다시 시도하세요.",
    "EXP Tracker {version} is available": "EXP Tracker {version} 버전이 나왔어요",
    "You have {version}.": "현재 버전: {version}",
    "What's new:": "새로운 기능:",
    "Download opens the release page. Quit EXP Tracker before you replace it in Applications. "
    "Your sessions and settings are kept.":
        "다운로드를 누르면 다운로드 페이지가 열려요. EXP Tracker를 종료한 다음 응용 프로그램 폴더의 앱을 "
        "새 버전으로 바꾸세요. 측정 기록과 설정은 그대로 유지돼요.",
    "Download": "다운로드",
    "Later": "나중에",
    "Skip this version": "이 버전 건너뛰기",
    "Farming spot label": "사냥터 이름",
    "Shown on the overlay and saved with the session.": "오버레이에 표시되고 측정 기록에 함께 저장돼요.",
    "Session ended": "측정 종료",
    "No EXP was gained, so nothing was saved.": "얻은 경험치가 없어서 저장하지 않았어요.",
    "Session saved": "측정 결과 저장됨",
    "Duration: {total}  (active {active})": "측정 시간: {total}  (사냥 {active})",
    "EXP gained: {exp}": "획득 경험치: {exp}",
    "Average: {per_min}/min · {per_hr}/hr": "평균: {per_min}/분 · {per_hr}/시간",
    "({pct}/hr)": "({pct}/시간)",
    "Best 5 min: {rate}/min": "최고 5분: {rate}/분",
    "Level-ups: {ups}   Deaths: {deaths}": "레벨업: {ups}   사망: {deaths}",
    "Saved to sessions/{name}.json and sessions/summary.csv":
        "sessions/{name}.json과 sessions/summary.csv에 저장했어요",
    "Don't show this again": "다시 보지 않기",
    "EXP Tracker needs Screen Recording permission": "화면 녹음 권한이 필요해요",
    "It reads the EXP number from the MapleStory window.": "메이플스토리 창에서 경험치를 읽는 데 사용해요.",
    "In System Settings → Privacy & Security → Screen & System Audio Recording, turn on {name}, "
    "then open EXP Tracker again.":
        "시스템 설정 → 개인정보 보호 및 보안 → 화면 및 시스템 오디오 녹음에서 {name}을(를) 켠 다음 "
        "EXP Tracker를 다시 여세요.",
    "Already on? After an update, select it there, remove it with the − button, then open EXP Tracker again.":
        "이미 켜져 있나요? 업데이트한 뒤라면 목록에서 선택해 − 버튼으로 지우고 EXP Tracker를 다시 여세요.",
    "Open System Settings": "시스템 설정 열기",
    "Move EXP Tracker to your Applications folder": "EXP Tracker를 응용 프로그램 폴더로 옮기세요",
    "It isn't running from Applications, so macOS may close it without warning.":
        "응용 프로그램 폴더 밖에서 실행 중이라 macOS가 앱을 갑자기 종료할 수 있어요.",
    "Quit, drag EXP Tracker into Applications in Finder, then open it from there.":
        "앱을 종료하고 Finder에서 EXP Tracker를 응용 프로그램 폴더로 드래그한 다음, 그곳에서 여세요.",
    "Open anyway": "그냥 열기",
}

language = "en"


def pick(preferred):
    """The first of the user's languages that we have; English if none."""
    for tag in preferred:
        lang = str(tag).replace("_", "-").split("-")[0].lower()
        if lang in ("en", "ko"):
            return lang
    return "en"


def system_languages():
    try:
        if sys.platform == "darwin":
            from Foundation import NSLocale
            return list(NSLocale.preferredLanguages())
        if sys.platform == "win32":
            import ctypes
            # the display language; the low 10 bits are the language without the region
            return ["ko" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x12 else "en"]
    except Exception as e:  # never a reason not to start
        print(f"system language not found: {e}", file=sys.stderr)
    return []


def use(setting, system=None):
    """Switch to the language in the settings: 'en', 'ko', or anything else to follow the system."""
    global language
    language = setting if setting in ("en", "ko") else pick(system_languages() if system is None else system)


def T(text, **values):
    """`text` in the current language, with {placeholders} filled in."""
    if language == "ko":
        text = KO.get(text, text)
    return text.format(**values) if values else text
