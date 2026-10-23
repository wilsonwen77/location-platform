"""ingestion 模組：觀測批次匯入的內部 domain/application/ports（§5.1 observation_batches／§5.2 observations）。

不對外開 HTTP（/v1/observations:batch 於 T07C 接線）；tenant/installation 由 DB 情境與 RLS 決定、不採信 body。
封套硬失敗整批不進；逐筆軟失敗部分接受；payload_sha256 規範化雜湊支撐冪等判定
（同 id 異 hash→INGEST_IDEMPOTENCY_CONFLICT）。綁定解析（T06）回填 observations.asset_id。
"""
