# EqualNet definitions: parties, law sources, limitations and relations

Status: design proposal. Nothing here is adopted, reviewed or authorized, and nothing here is legal advice.

## What this set defines

| Earlier item | Defined by |
|---|---|
| Hypothetical beings schema | `equalnet/schema/party.json`, `equalnet/examples/parties.yaml` |
| Non-human party consent representation | `consent` block of `equalnet/schema/party.json` |
| Relation vocabulary | `equalnet/vocabulary/relations.yaml` |
| Law source records and jurisdiction metadata | `equalnet/schema/lawsource.json` |
| Rights-by-nature schema and nature instrument records | `nature` block of `equalnet/schema/lawsource.json`, `equalnet/examples/natureinstruments.yaml` |
| Enforcement validation | `enforcement` block of the nature schema and the `law` checks in `equalnet/tools/definitionscheck.py` |
| The twelve rejection cases | `equalnet/examples/rejectioncases.yaml` |
| Limitations register | `equalnet/schema/limitation.json`, `equalnet/examples/limitations.yaml` |

Not defined here, and why:

- Retrieval benchmark and corpus validation: they need a corpus, queries and expected sources that nobody has supplied.
- Fairness metric: its direction, units and per-group reporting need a decision before a schema is useful.
- Adversarial prompt set for law versus policy: a prompt set written by the same author as the checker would be circular.
- The schema for objects 14 and 15, the remaining-items list and the next object file: object numbering differs between sources, so the target is unclear.

## Claim labels

Every record is labelled with one of: evidence, assumption, self-description, design proposal, project policy, law. The label `law` is allowed only for a record whose source is a primary text or an official register. A summary, translation or news item is labelled `supplied`.

## Party record

A party is a being, species, ecosystem or hypothetical party. It has equal standing, which means equal respect and equal effect, not identical treatment.

- `capacityassumption` is always `none`. A record describes needs, context, communication and unknowns and assumes no capacity.
- A party that is hypothetical, future, fictional or of unknown existence must list at least one unknown.
- There are no fields for rank, score, usefulness or worth, and the schema refuses any extra field.
- `existencestatus` covers parties that do not exist yet or never did.

## Consent and representation

- States: notasked, requested, granted, declined, withdrawn, paused, cannotbeasked, delegatedinput.
- `granted` needs `grantedby` set to `self` or `selfassisted`, and a time.
- `delegatedinput` records a representative's input. It is never consent (`delegatedinputcountsasconsent` is always false), and it allows no actions.
- Any state other than `granted` allows no actions.
- A party whose existence is not established (hypothetical, future, fictional or unknown) can only be `cannotbeasked`, `notasked` or `delegatedinput`.
- `effectonstanding` and `effectonassistance` are always `none`, so refusal, pause or withdrawal never reduces standing or ordinary assistance.
- `privacyclass` is one of hostlocal, primitivesonly, boundedtelemetry, hostreleased.

Unknown impact is an unresolved finding for separate review. It is never treated as acceptance.

## Relation vocabulary

Fourteen relations, mostly in inverse pairs. No relation implies priority, consent, ranking or worth. `speaksfor` records who gives input for whom and does not make that input consent.

## Law source record

Each record keeps jurisdiction, citation, enactment date, source, source kind, access date and status with an as-of date. Law stays apart from project policy: there is no policy field, and the record is marked `notlegaladvice`. A status is only as current as its as-of date.

For rights of nature the record also states the recognized entity, the rights as described, who has standing, how the entity is represented, the textual enforcement mechanisms, and separately the reported practice. A reported practice needs its own source. Where a text was not read, the record says "not read" and does not guess.

## Limitations register

Each entry has a type, scope, status, impact, evidence label, implementation status and a review flag. An unresolved impact must be flagged for review and cannot be marked accepted. A mitigated or closed entry needs closure evidence. An accepted entry needs a named reviewer and a review reference.

## Checks

`equalnet/tools/definitionscheck.py` validates every record against its schema, checks the vocabulary, the cross-references between records, the separation of text and practice, and the twelve rejection cases. It tests structure and stated rules only. It cannot show that a record is true, current, fair or acceptable to the party it describes.

Run from the repository root: `python equalnet/tools/definitionscheck.py equalnet`. It needs PyYAML and jsonschema.

## Limits

- The examples are illustrations, and the law records rest mostly on secondary sources.
- The enforcement validation checks that text and practice are separated, not that any instrument is enforced.
- Representation of non-human parties is untested with any real guardian body or community.
