"""民防 demo 資料門 adapters：外部免費資料源→標準介面（去識別/聚合在此完成）。

- population_grid：WorldPop/GHSL 網格人口（P1 真資料主力；免費下載、不需帳號）。
- road_congestion：TDX 國道即時路況（選配、需金鑰）＋快照/mock fallback（無金鑰）。
- synthetic_source：合成人口＋零壅塞 fallback（旗標 off 或無真資料時）。

純民防綠區；只輸出聚合格點/路段等級，無真人個資/個體定位/身分回連。
"""
