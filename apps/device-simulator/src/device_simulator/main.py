"""裝置模擬器進入點 shell。

PLATFORM-T01 只建立可匯入的空殼。情境腳本由 PLATFORM-T07 施工。
模擬器輸出一律標記為 simulated，不得當成真實硬體或實體手機證據。
"""


def app_name() -> str:
    return "location-device-simulator"
