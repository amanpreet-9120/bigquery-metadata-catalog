# Populating a catalog so it stays worth reading

Notes from building this one and running it against a live project. The
measurements referred to are in the repository's own evaluation
([eval/](../eval)), which is run with `python3 -m eval.run`.

## Keep the form people fill in short

The business-context aspect here has six fields: owner, domain, grain, refresh
cadence, certified, and notes for agents. That is a deliberate ceiling, not a
starting point.

A long form does not get filled in, and a half-filled catalog is worse than an
empty one, because people check it twice, find nothing, and stop looking. Every
field you add has to earn its place against the chance that it makes the others
go unanswered.

The test to apply to a candidate field is not "would this be nice to know".
It is "does its absence let a wrong answer through that nobody would catch".

## Let descriptions live on the tables and columns

Descriptions belong on the BigQuery objects themselves. This catalog reads them
from `INFORMATION_SCHEMA` and collects them; it does not own them.

That matters beyond tidiness. A description written on the table also reaches
Gemini in BigQuery, Looker, and anything else that reads table metadata. A
description written into a catalog of your own reaches your catalog.

## Use an aspect type as a schema, not as tags

An aspect type is a blueprint with typed fields and required ones enforced,
which is what makes the result searchable and comparable across tables. Free
tags give you a pile of notes that nobody can query.

The aspect in this repo is
[knowledge_catalog/business_context_aspect.json](../knowledge_catalog/business_context_aspect.json).
`refresh_cadence` is an enum rather than a string for exactly this reason: six
teams writing "daily", "Daily", "every day" and "nightly" is six values and no
facts.

## Draft with the machine, approve with a person

Most of the context already exists, in wikis, dbt models, code comments, ticket
threads and the heads of three people. It is just not in the catalog.

Knowledge Catalog supports human-in-the-loop review of AI-generated
descriptions, and agents can extract business context from documents, code
repositories and chat. Generating a first draft and having an owner approve it
is far more likely to finish than asking owners to write from nothing.

What a person must still decide: grain, certification, and whether the table
should be used at all. Those are judgements, not summaries.

## Verified queries are the highest-value thing most people skip

A verified query is a question somebody has already answered against a table,
stored with the SQL that answered it. Google positions these as guardrails
against hallucinated joins and wrong tables.

This repository measures whether they help. On fifteen questions with an
offline word-matching selector:

| What the agent can see | Right |
|---|---|
| Table and column names only | 9 of 15 |
| Plus descriptions | 8 |
| Plus owner, grain, certification | 8 |
| Plus verified queries | 9 |

Verified queries recovered one question and broke none. That is a real effect
and a modest one. They did not rescue the six questions that are pulled to an
aggregated view by its own description, because a verified query adds a table's
vocabulary; it does not remove another table's.

Two things to be careful about.

**Do not let the verified queries be your test questions.** If they are, the
selector matches a question to a copy of itself, the score goes up, and the
measurement means nothing. The ones here were written from each table's stated
purpose and its own columns, before looking at which questions failed, and were
not revised afterwards to improve the number. A test asserts they are not
restatements of the evaluation set.

**A verified query is a leak path.** Its SQL names columns, so a query that
selects a policy-tagged column hands an unauthorised caller the column name and
a worked example of how to use it, defeating the column filtering entirely.
This repo drops such a query whole rather than redacting it, because a verified
query with a column edited out is no longer verified. See
[mcp_server/filtering.py](../mcp_server/filtering.py).

## Order the work by usage, not by the alphabet

`INFORMATION_SCHEMA.JOBS` tells you which tables are actually queried, how
often and by whom. Documenting the twenty tables people really use beats
documenting the first twenty tables of a thousand.

It also gives a certification signal that maintains itself, which matters
because the usual reason a catalog dies is that nobody updates it.

## What the gaps list is for

[`meta.catalog_gaps`](../sql/04_catalog.sql) is not a report. It is a to-do
list addressed to a named owner: this table has no description, these columns
have none, nobody owns this.

A catalog that only describes what is documented is a catalog of the easy half.
The useful output is the list of what is missing and who should fix it.
