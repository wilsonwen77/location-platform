"""背景 Worker 進入點 shell。

PLATFORM-T01 只建立可匯入的空殼。定位融合與 outbox 發佈由
PLATFORM-T08 與 PLATFORM-T13 施工。
"""


def app_name() -> str:
    return "location-worker"
