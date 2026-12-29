# Docs style

How every page under `docs/` reads. Unpublished. The other files in this folder hold the internals per section; this
one is the voice and the shape. `docs/build/deployments.md` is the reference page: when in doubt, read it.

## Voice

Plain, exact and short, like a good man page that a newcomer can still follow.

- Say what a thing is in one sentence, then how to use it. No preamble, no recap, no "In this guide".
- Present tense, active voice. Steps are imperative: "Click **Deploy**", "Run `minibrain serve`".
- One fact per sentence. A paragraph is at most four lines.
- Short is the goal; telegraphic is not. Every sentence has a subject and a verb a newcomer finds on first read. No
  dangling openers ("Turned on again, new files…"), no "it", "each" or "those" whose owner is a sentence away, and no
  chain of colons and semicolons where two sentences would do.
- State defaults and limits as numbers: "15 idle minutes", "1 replica", "32,000 characters".
- Define a term the first time a page uses it, in a few plain words: "LoRA, a small adapter trained on top of the
  base". Then use the term. The usual ones: LoRA, QLoRA, DPO, GRPO, adapter, few-shot examples, grader, judge model,
  golden set, KV cache, presigned link, embedding model, BM25, MCP, SBOM, SIEM.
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
- UI labels in bold, exactly as the UI writes them: **Deploy**, **Settings › Compute**. Paths, commands, flags,
  keys, file names, API names and values in code: `minibrain serve`, `--pool`, `support-triage@2`.
- Roles as the UI names them: Viewer, Builder, Admin.
- Sentence-case headings. Task headings start with a verb: "Deploy a version", "Roll back".

## Conventions

Settled once, the same on every page:

- **UI paths.** One bold run: **Settings › Compute › GPU sharing**, never `**Settings** › **Compute**`. Break the
  bold only where the path passes through something that is not a label: "**Evaluations** › a version ›
  **Fields**", or the pool's menu in "**Infrastructure › Machines** › the pool's menu › **Pool settings › Used
  for**". A path that starts with **Settings** is the install's Settings; for a model's own tab write "under
  **Deployment** on the model's **Settings** tab".
- **Roles.** Capital letter wherever the word names the role or someone who holds it: "an Admin", "Builders", "the
  Viewer role". Lower case only in "the first admin" and "admin account", and in text quoted from the UI or the CLI.
  Say who may do a thing in a sentence or a `Needs:` line, never as a tag such as "(Admin)" or "Admin-only".
- **Needs.** The main task of a page opens with `Needs:` on its own line, and so does any other task whose needs
  differ. Name the lowest role that works: "the Builder role" covers Admins.
- **API keys in examples.** Read the key from the environment: `$MINIBRAIN_API_KEY` in a shell,
  `os.environ["MINIBRAIN_API_KEY"]` in Python, `process.env.MINIBRAIN_API_KEY` in JavaScript. Write a key out only
  where a variable cannot go, such as the `export` line or an agent's config file, and then as `mb_…` with the
  ellipsis character: never `mb_...`, a made-up key, or `YOUR_KEY` (the UI's own placeholder, named only where the
  page is about that screen).
- **Example names.** A custom model is `support-triage` (**Support triage**), a base model `qwen3-0.6b`, an upstream
  route `support-gpt`, a model that answers from documents `handbook`. A pool is `gpu-a10` and a machine `gpu-01`.
  The install is at `http://127.0.0.1:8000` on one machine and `https://minibrain.example.com` otherwise; hosts of
  your own are `db.internal`, `minio.internal` and the like. Another name only when the page's own demo has one.
- **API paths.** As the API reference writes them, parameter names included: `/api/models/{name}/versions/{number}`,
  never `<name>` or `{slug}`.
- **Scores.** As the UI prints them, with one decimal: `v1 94.0%`, `+38.7 pts vs v0`.
- **Pointers.** A topic owned by another page is one line, "Topic: [Page](page.md)", or a link in brackets at the
  end of the sentence.

## Where a page goes

One folder per section of the website's navigation: `get-started`, `install` (Install and run), `build`, `api` (Use the
API), `operate` (security, observability, troubleshooting) and `reference`. Sub-groups such as Presets or Security live
only in the site's navigation (`src/data/docs-nav.mjs` in getminibrain.com): a new page is added there too, and a moved
page gets a redirect in the site's `public/_redirects`. The site builds `/docs` from the latest release, so both land
there once the release that holds the page is out ([Releasing](../releasing.md) step 8).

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
## Troubleshooting     (optional: problems with their IDs, see Troubleshooting)
```

- Lead with the task most readers came for. Concepts after tasks, reference tables last.
- A sentence that ends with a colon is followed by what it introduces: the list, the table or the code, never an
  image.
- An API page opens with what the endpoint or field does and when to use it, then the call in curl and in Python,
  then "The answer:" and its JSON. `## Request` and `## Response` tables follow, then the page's own topics, then
  `## Errors` (status, when, do), which ends with the link to the overview's errors.
- An install page opens with what it installs and where it fits, then `Needs:`, then the commands with the line that
  tells you it worked, then options as tables, then upgrade and troubleshooting where the page has them.
- Commands and code are copy-pasteable and complete. Show output when it tells the reader something.
- Prefer a table to a list of three or more parallel facts (option, default, effect).
- End with links only when they are the obvious next step; never a "Summary".
- Wrap at 120 characters.

## Skimming

A reader sees in seconds whether a page is for them, finds their part and skips the rest.

- A page over about 1,200 words has `:::note[At a glance]` after its first paragraph: at most three short lines,
  such as the main action and the key limit or default. It never repeats the first paragraph. Leave it out where a
  table or numbered steps at the top already route the reader, as on CLI, Docker Compose and Your first model.
- A fact that changes what the reader does (data loss, a security consequence, something that cannot be undone, a
  path not yet tested) is a `:::caution` aside beside the step it belongs to, and a shortcut is a `:::tip`. At most
  three a page.
- A choice between paths is cards, as on Requirements and First admin: a `<div class="docs-cards not-content">` of
  `<a class="docs-card" data-icon="…">` links, with `docs-cards-3` for three columns. A new icon is a Tabler SVG
  added to `public/icons` and `src/styles/docs.css` in getminibrain.com.
- Parallel facts with no bold lead become a table with a label column; a long list of mixed facts is split under
  `###` headings.
- Headings stop at `###`: "On this page" lists `##` and `###` only.

## Troubleshooting

A problem list is one entry per problem, in the same shape on every page: the Troubleshooting page
(`docs/operate/troubleshooting.md`), a page's own `## Troubleshooting` and the quickstarts' `## If something goes
wrong`.

``````
### MB-INS-04

The setup link is lost, or

```text
This setup link was used or replaced. Run minibrain admin setup-link on the server for a new one.
```

**Cause:** The link works once, and a new one voids the old.

**Fix:** `minibrain admin setup-link` ([First admin](../install/first-admin.md#use-the-setup-link)).
``````

- **The heading is the ID and nothing else.** That makes the ID the anchor, on GitHub and on the site:
  `…/docs/operate/troubleshooting#mb-ins-04`.
- **A symptom is a short plain title:** the first paragraph, in the reader's words, with no full stop.
- **An exact message is a `text` block,** as the terminal, the UI or the API prints it: one message per line, `…` for
  the part that varies, no quotes or backticks around it. Never a message as a long title.
- **Give both** when the message needs its place ("From `minibrain gateway`", "HTTP 401", "Under the loss chart") or
  shows beside a symptom ("No score yet, or").
- **Then the labelled lines.** `**Cause:**` when the fix does not already say why, any other fact under its own label
  (`**Shown as:**`, `**Level:**`), and `**Fix:**` last. The fix starts with what to do and links to the page that owns
  the detail. A script the fix needs follows it, inside the entry.
- An entry ends at the next heading, so a sentence that belongs to no problem goes above the first entry.

getminibrain.com draws the ID as a chip that links to itself, the message as a mono block and Fix as the marked line,
keeps IDs out of "On this page" and gives titles and messages a heading's weight in search
(`src/lib/remarkProblems.ts` and `src/styles/docs.css` there). On GitHub the same Markdown reads as a heading, a code
block and labelled lines.

### Problem IDs

`MB-<AREA>-<NN>`: the area, then the next free number in it, two digits at least.

| Area | Covers |
|---|---|
| `INS` | Installing, upgrading and starting: the installer, the first start, the setup link, the database |
| `SIGN` | Signing in: passwords, lockouts, links, single sign-on |
| `MACH` | Machines, workers, gateways and GPUs |
| `DL` | Downloading and importing models |
| `TRAIN` | Training runs and datasets |
| `EVAL` | Scores, graders and the deploy rule |
| `SERVE` | Deployments, engines and the `/v1` API |
| `MCP` | Agents over MCP |
| `AUDIT` | The audit log and its SIEM |

- **Permanent.** Support replies and issues cite an ID, so it never changes and is never reused. Reword, move or
  extend a problem and keep its ID. Never renumber to tidy the order: a new problem takes the next number, wherever
  its entry sits on the page.
- **One problem, one ID.** A page that repeats a problem another page has uses that problem's ID, in its own words for
  its own place: `MB-MACH-04` is "A machine reads **Offline**" on Troubleshooting and `gpu-01 is offline` on Machine
  health and Monitoring. Search `docs/` for the message before taking a new number.
- **The index is the register.** `docs/operate/troubleshooting.md` opens with every ID and its title, one table per
  area, each ID linked to its entry: on that page, or on the page that owns the problem. A new problem adds its row
  there in the same commit, whichever page it is on. The next free number is one more than the area's last row.
- **A row's title** is the problem's title, or its message in backticks, cut with `…` to fit one line: about 70
  characters.
- **A problem that can no longer happen** loses its entry and keeps its row, without a link, as "Retired in 0.4: …",
  so its number is never taken again.
- **A new area** is a short upper-case code, its table in the index and its row in the table above.
- In prose, cite a problem as a link: `[MB-INS-04](../operate/troubleshooting.md#mb-ins-04)`.

## Screenshots

- A page about a screen shows that screen near the top, light and dark as a pair:

  ```html
  <img class="docs-shot dark:sl-hidden" data-path="/api-keys" src="../assets/screenshots/NAME-light.webp" alt="...">
  <img class="docs-shot light:sl-hidden" data-path="/api-keys" src="../assets/screenshots/NAME-dark.webp" alt="...">
  ```

  `docs-shot` sets it in the website's window frame, and `data-path` is the page's address in the frame's bar, without
  its query. Leave `data-path` out for Home.
- Every screenshot is the whole window at 1280 by 800, sidebar included, never a crop: the text is the same size on
  every page and the reader sees where they are. A panel further down is scrolled to the top.
- In a step, the script draws a green outline and a large cursor on the one thing to click: `show` returns it. A
  screenshot that only shows a screen has neither.
- The quickstart's screenshots are one run on the demo model, in the script's `QUICKSTART`, so the address, the name and
  the scores match its steps.

- Alt text says what the screen shows, in one sentence, with the values on it. Check it against the image itself: a
  column cut off by the viewport, or a section below the fold, is not on the screen.
- In a walkthrough the screenshot sits with the step that opens the screen, before the sentence that says what
  happens next.
- A screen that changes makes its screenshots stale: regenerate them in the commit that changes the UI.
- Screenshots come from `pnpm --dir web screenshots NAME` (`web/scripts/docs-screenshots.mjs`): a fresh install with
  demo data, fake serving and fake jobs. Add a screen there; never paste a manual capture.

## Checks

- Keep every heading that `handbook/product.md`, `README.md` or another page links to, or update the links in the
  same commit. `uv run python scripts/check_product.py` fails on a broken anchor.
- Every claim is true of the code on `main`: read the code before you write a number, a label or a default. Where a
  thing sits on a screen ("under the model's name") is a claim too.
- Frontmatter must parse as YAML: the site build needs it. Wrap a title or description that holds `: ` in double
  quotes, or reword it to drop the colon. `scripts/check_product.py` fails on a page whose frontmatter does not
  parse.
- A sentence must not wrap so that a line starts with `1.` or `- `: Markdown reads it as a list.
