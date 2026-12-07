# Checkout guide

The [checkout worker](glossary.md#checkout-worker) asks for an
[authorization](glossary/payments_glossary.md#authorization) and records the answer in the
[order ledger](glossary.md#order-ledger). The acquirer carries the request as an
[authorization request](glossary/iso8583_glossary.md#authorization-request). A later
[chargeback](glossary/payments_glossary.md#chargeback) is recorded against the same order.
