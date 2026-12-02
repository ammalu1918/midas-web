---
description: "Interview me about a request until every decision is settled (before /sdlc-propose)"
agent: sdlc-lead
---
Grill me about this request before we write a proposal:

$ARGUMENTS

Load the `grilling` skill and follow it. When a term is resolved or a hard-to-reverse decision is
made, load `domain-modeling` and record it in GLOSSARY.md or docs/adr/ (create them lazily). Do not
write code or OpenSpec files. When the design tree is empty and I confirm, write a brief of at most
30 lines (goal, decisions, out of scope, open risks) and tell me to run `/sdlc-propose` in this
session to turn it into a change.
