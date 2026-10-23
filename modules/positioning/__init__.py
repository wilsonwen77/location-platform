"""positioning 模組：由觀測（§5.4）算出位置估算的內部 domain/application/ports。

不對外開 HTTP（/v1/positions/latest 於 T08C）；tenant/site 由情境與 RLS 決定、不採信 body。
來源勝出＋品質分數/band＋explanation＋simulated；is_latest 切換為純決策（落庫/單一交易＋每 asset 鎖於 T08C）。
不寫真機 SQL adapter（讀 active profile、寫 position_estimates、is_latest 切換＝T08C）。
"""
