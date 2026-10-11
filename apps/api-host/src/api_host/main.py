"""API host 進入點 shell。

PLATFORM-T01 只建立可匯入的空殼。FastAPI 0.143.0 app、/health/ready、
模組掛載與認證由 PLATFORM-T02 與 PLATFORM-T04 施工。
"""


def app_name() -> str:
    return "location-api-host"
