"""bindings 模組：裝置識別碼（§4.3）與資產↔裝置綁定（§4.4）的內部 domain/application/ports。

不對外開 HTTP（/v1/bindings 於 T06C 接線）；tenant/site 由 DB 情境與 RLS 決定、不採信 body。
識別碼查找雜湊的 HMAC 金鑰由呼叫端注入，domain 不內嵌金鑰。
"""
