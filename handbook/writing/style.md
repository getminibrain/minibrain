# Docs style

How every page under `docs/` reads. Unpublished. The other files in this folder hold the internals per section; this
one is the voice and the shape. `docs/guides/deployments.md` is the reference page: when in doubt, read it.

## Voice

Plain, exact and short, like a good man page that a newcomer can still follow.

- Say what a thing is in one sentence, then how to use it. No preamble, no recap, no "In this guide".
- Present tense, active voice. Steps are imperative: "Click **Deploy**", "Run `minibrain serve`".
- One fact per sentence. A paragraph is at most four lines.
- State defaults and limits as numbers: "15 idle minutes", "1 replica", "32,000 characters".
- Define a term the first time a page uses it, in a few plain words: "LoRA, a small adapter trained on top of the
  base". Then use the term.
- No filler or selling: never "simply", "just", "easily", "seamlessly", "powerful", "robust", "note that", "please".
- No "you can" chains. "`NAME@N` calls version N", not "you can call version N by using `NAME@N`".
- Don't narrate the UI. Name the control, the action and the one result that tells you it worked. Status texts,
  tooltips and edge-case messages go in only when the reader needs them to act.
- Edge cases go last, in **Limits** or a short list, or they go. A page explains the common path well, not every
  path.
- Say it once. Link to the page that owns a topic instead of repeating it.

## Words

- minibrain, lower case, is a platform: never "app" (that is the customer's software). The web interface is the
  "UI".
- "Models", never "minibrains", and never "small models" only: minibrain trains and runs models of any size.
- Usage statistics are on by default; never write "no telemetry".
- British spelling, as the UI: licence, behaviour, optimisation, catalogue.
- UI labels in bold, exactly as the UI writes them: **Deploy**, **Settings › Deployment**. Paths, commands, flags,
  keys, file names, API names and values in code: `minibrain serve`, `--pool`, `support-triage@2`.
- Roles as the UI names them: Viewer, Builder, Admin.
- Sentence-case headings. Task headings start with a verb: "Deploy a version", "Roll back".

## Shape

```
---
title: Deployments
description: One line, under 120 characters, on what the page lets you do.
sidebar:
  order: 8
---

One or two sentences: what it is and when to use it.

<screenshot of the main screen, when the page has one>

## Task, verb first

Needs: the role and anything that must exist first, in one line.

1. One action per step.
2. ...

The one result that tells you it worked.

## How it works        (optional, short)
## Reference           (tables: option, default, what it does)
## Limits              (optional)
## Troubleshooting     (optional: symptom, then the fix)
```

- Lead with the task most readers came for. Concepts after tasks, reference tables last.
- Commands and code are copy-pasteable and complete. Show output when it tells the reader something.
- Prefer a table to a list of three or more parallel facts (option, default, effect).
- End with links only when they are the obvious next step; never a "Summary".
- Wrap at 120 characters.

## Screenshots

- A page about a screen shows that screen near the top, light and dark as a pair:

  ```html
  <img class="dark:sl-hidden" src="../assets/screenshots/NAME-light.webp" alt="...">
  <img class="light:sl-hidden" src="../assets/screenshots/NAME-dark.webp" alt="...">
  ```

- Alt text says what the screen shows, in one sentence, with the values on it.
- Screenshots come from `pnpm --dir web screenshots NAME` (`web/scripts/docs-screenshots.mjs`): a fresh install with
  demo data, fake serving and fake jobs. Add a screen there; never paste a manual capture.

## Checks

- Keep every heading that `handbook/product.md`, `README.md` or another page links to, or update the links in the
  same commit. `uv run python scripts/check_product.py` fails on a broken anchor.
- Every claim is true of the code on `main`: read the code before you write a number, a label or a default.
