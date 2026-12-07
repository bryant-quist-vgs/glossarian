---
id: glossary
is_source_of_truth: true
---

# Glossary

Vocabulary of the storefront project. Terms that are specific to this project are defined
here. Payments terms are defined in the glossaries this one imports.

## Governance

```glossary
governs: ../
imports: glossary/payments_glossary.md
```

This glossary governs every document in the project. Terms are added by pull request. A
term that another project could use unchanged belongs in an imported glossary, not here.

## Definitions

### checkout worker
```glossary
aliases: checkout job
short: The background job that turns a cart into an order.
see: order-ledger
```
The background job that turns a cart into an order. It requests an
[authorization](glossary/payments_glossary.md#authorization) for the cart total and writes the result
to the [order ledger](glossary.md#order-ledger).

### order ledger
```glossary
short: The append-only record of every order and its payment state.
confusable: settlement file
```
The append-only record of every order and its payment state. It stores a
[payment token](glossary.md#payment-token), never a [PAN](glossary/payments_glossary.md#pan).

### payment token
```glossary
short: The storefront's stand-in for a card, issued by its payment provider.
```
The value the storefront stores in place of a card number. Only the payment provider can
turn it back into a [PAN](glossary/payments_glossary.md#pan).

## Confusable Pairs

| Term | Confusable with | Distinction |
|---|---|---|
| [order ledger](glossary.md#order-ledger) | settlement file | The ledger is ours and per order; a settlement file comes from the acquirer and is per batch. |

## Renames and deprecated terms

| Avoid | Use | Why |
|---|---|---|
| card token | payment token | The token may stand for a wallet, not only a card. |

## Reserved Targets

None.
