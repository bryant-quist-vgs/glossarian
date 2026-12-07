---
id: glossary
is_source_of_truth: true
---

# Glossary

Card-payments vocabulary that does not depend on any one project.

## Governance

```glossary
governs: .
imports: iso8583_glossary.md
```

This glossary governs its own directory, so the file can be dropped into the glossary
directory of any repository, beside the glossary it imports.
A project that imports it may link to its terms from every document the project's own
glossary governs.

## Definitions

### PAN
```glossary
aliases: primary account number, card number
short: The number that identifies a payment card account.
```
The primary account number: the 12 to 19 digit number that identifies a payment card
account. It is cardholder data.

### authorization
```glossary
aliases: auth
short: The issuer's approval to charge a card a stated amount.
see: authorization-request
```
The issuer's approval to charge a card a stated amount. It reserves funds; it does not move
them. It is asked for with an
[authorization request](iso8583_glossary.md#authorization-request).

### chargeback
```glossary
short: A reversal of a card payment that the issuer forces on the merchant.
```
A reversal of a card payment that the issuer forces on the merchant, usually after the
cardholder disputes it.

## Confusable Pairs

| Term | Confusable with | Distinction |
|---|---|---|
| [authorization](payments_glossary.md#authorization) | [chargeback](payments_glossary.md#chargeback) | An authorization precedes a payment; a chargeback undoes one. |

## Renames and deprecated terms

None yet.

## Reserved Targets

None.
