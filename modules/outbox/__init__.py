"""PLATFORM-T13 outbox 模組：對齊 migration 0006 outbox 表與凍結 EventEnvelope 契約。

本模組只做「接線」：
- domain 由 modules/audit/domain.py 之 build_envelope 提供（zero-duplication）。
- 本模組新增 ports.OutboxRepository / ExternalDispatcher 與 application.OutboxPublisher。

紅線：publisher 對 event_type 以 `safety.sos` 開頭之 envelope 拒絕外送（ForbiddenExternalDispatch），
真實對外派遣 / SOS 最終決策不經本層（紅線 → Wilson）。
"""
