# Changelog

What changed in each minibrain release, newest first. To move to a new version, see
[Upgrades](https://getminibrain.com/docs/install/upgrades).

## Unreleased

- Settings is five groups of smaller pages: **Your account** (Profile, Preferences), **Install** (Compute, Observability, This install), **Access** (Accounts, Sign-in), **Models and data** (Models, Reference models, Connections, Data, Storage) and **Security** (Network, Encryption, Audit log, Request logs). Profile holds your name, password and sessions; Preferences holds the theme and the notifications you get, grouped as Building, Running and The install. Compute holds what was General: compute prices, GPU sharing and resource alerts, with the pools and machines this install sees; the install name moved to This install. The Security page is gone: each of its settings sits on the page of what it governs, such as folder sources under Data, OpenTelemetry under Observability and SIEM export under Audit log. Links to the old Security, General and Your account pages open the page that replaced them, and Builders can now read Connections and Reference models.
- minibrain runs as three kinds of process you can place apart: the coordinator (the UI, `/api`, the database and files, downloads and imports), gateways (`/v1`) and a worker on each GPU machine, which starts every engine and every training or scoring job there. `minibrain serve` still runs all three on one machine behind one address; `minibrain coordinator`, `minibrain gateway` and `minibrain worker` run one each. What was called main is the coordinator everywhere: commands, the UI, metrics, alerts and settings, which an upgrade renames for you. `minibrain serve --no-worker` is gone: run `minibrain coordinator` ([Architecture](https://getminibrain.com/docs/reference/architecture)).
- The Architecture page of the docs has an interactive diagram: pick one machine or distributed, click a part to see what it does, or stop it to see what keeps working.
- Engines and jobs take whole GPUs: each waits for an idle GPU rather than squeezing beside another model. **GPU sharing** under Settings › Compute › GPUs lets them share a GPU when the model fits in what is left, so you can train beside a live model on one GPU.
- Zones: start workers and gateways with `--zone`, and a model's copies spread across zones while each gateway sends calls to its own zone first.
- A gateway stops waiting for an engine that sends nothing for 60 seconds, before or during an answer, and moves on to another copy, so a stuck engine never holds a caller.
- Engines reach the coordinator only through their worker, and listen on ports 8300 to 8399 (`minibrain worker --engine-ports`): open those from the gateways to the GPU machines. The coordinator reaches engines only through a gateway, so a coordinator you run on its own needs `MINIBRAIN_GATEWAY_URL` for the Playground, **Test** and stopping models.
- A worker checks in every 10 seconds with its machine, its engines and a request for work, and a job never delays it.
- A general ability score makes way for your own jobs: it runs after them, steps aside when a job has waited 30 seconds, and carries on from the rows it already answered. On a Mac it used to hold the GPU for over an hour and keep a training run waiting.
- `minibrain serve` stops at once on Ctrl+C or SIGTERM, even while a job runs, and leaves no process behind.
- On a Mac, Add model and Discover count a 16-bit model's weights twice, as scoring there runs in 32-bit, so they warn before you download a model that does not fit.
- A full fine-tune trained on a Mac or a CPU is saved in its base's 16-bit precision, not at twice the size.
- A file uploaded as the Data page loads opens New dataset with that file as its source; it could open with no source picked.
- Scrubbing personal data never puts one person's real value in place of another's: a fake that matches a value the scrub found is drawn again.
- Security: an engine can no longer reach coordinator routes outside its own through its worker with an encoded `..` in the path.
- General ability warns when a version drops more than 5 points below its base, not 2: with 200 questions a set a score moves by about 2 points by chance. Ticking the deploy rule's general ability check starts it at 5 too.
- Health warns about a disk only when its free space is under **Free disk below** in Settings › Compute, 20 GB by default (it was 10 GB, or 10% of the disk, so a 1 TB disk with 74 GB free was flagged). With large models, raise it above the largest one.
- `best_of` other than 1 on `/v1/chat/completions` is a 400, as on text completions, instead of being ignored; citations list their `page` in the API reference.
- `minibrain backup` and `minibrain restore` start with a line naming the release and the home folder, and in a terminal show a progress bar with the share done, the size and the speed; piped or from cron they print no progress. A restore of a backup made without the master key lists the secrets that do not open once, with the reason, where the key goes and where it was on the install that made the backup, instead of one long line per secret. The backup summary no longer repeats the home folder.
- `MINIBRAIN_HOME` set to an empty value stops every command with "MINIBRAIN_HOME is set but empty"; before, it meant the current folder, so `MINIBRAIN_HOME=$UNSET minibrain restore …` restored into wherever you stood.
- A failed or cancelled version says why on its page: a box under the header names the step that stopped ("Scoring failed"), the reason in full, **View logs** and **Retry**; before, the reason of a prompt-only version showed only on hovering **Failed**. **Retry** moved from the **Training** section into that box.
- A model's page shows work in progress at the right of its tabs, in the tabs' text size and linked to the job: a version training or being scored ("Training v4 · 40% · about 3 min"), a base model's own download, import or repair, and a custom model's base on its way. The deployment state stays beside the name and no longer shares the line with it.
- A custom model whose base is still downloading or importing says so: its page, at the right of the tabs, and its row in **Models** read "Downloading Qwen3 0.6B 4%", linked to the download job; before, only the tooltip on the greyed-out **Train** button did. **Deploy** is greyed out with the same reason until the base is here, and after a cancelled or failed download both tooltips name that ("Base download cancelled.") instead of "Waits for … to download". The model's **Overview** no longer says "All healthy" beside a notice that names a problem, and the buttons in those notices sit in the middle, not at the top.
- **Infrastructure › Machines** fits every column, **Running** and the row menu included, in a 1280-pixel window: the **Machine** column starts narrower and stops growing at 320 pixels, and a long name is cut with the full name on hover. The table still scrolls sideways when the window is narrower or you widen a column; column widths you dragged before are reset once.
- Discover, **Add model** and deploys judge whether a model fits by its largest single GPU, since minibrain runs each model on one GPU: a machine with four 80 GB GPUs runs a model that fits in 80 GB, not one that needs 320 GB. A model larger than any one GPU says "Larger than any one GPU on" the pool, and the XL size filter no longer says multi-GPU.
- **Check for updates** and **Check every day** under Settings › Models › Model catalogue read the catalogue on getminibrain.com (`https://getminibrain.com/catalog.json`) by default; before, they refused with an error on every install without `MINIBRAIN_CATALOG_URL`, which still names another address. They follow the Network policy and `MINIBRAIN_OFFLINE=1` like usage statistics, and **This install › Network** lists the address. When it cannot be reached, the check says so calmly and the catalogue bundled with the release stays in use. Each catalogue entry names the oldest release that runs it (`min_version`), and a check leaves out entries for a newer release and says how many. `GET /api/catalog` returns `catalog_refusal` and `catalog_check`.
- A deploy rule threshold must name a metric the model's graders produce. One on any other name, a typo or a latency such as `latency_p95_ms`, is refused with the metrics you can pick, in the UI, the API (`PUT /api/models/{name}/promotion`, `POST /api/models`) and a model file, where nothing is created; before, it silently failed every version. A threshold already on such a metric shows a warning with the metrics to pick, its check on each version says so, and **Save** waits until it is fixed.
- Small fixes: Health names a disk with its mount in brackets, "The coordinator's disk (/) has only 73 GB free"; **Free up space** no longer suggests deleting a demo upload (**Remove demo data** takes those out) or an upload an index reads; **Reference models** shows **Open security settings** once; and the SIEM and OpenTelemetry fields under **Security** are disabled while their export is Off, saying why and keeping the values, as **Allowed hosts** is while **Network** is Open.
- Environment variables, config files and keys in Settings and the audit log read in a monospaced font, such as `MINIBRAIN_TELEMETRY=0`, `minibrain.yaml` and `auth.oidc`, so they can be typed exactly as shown.
- **Monitoring › Requests** names each model as **Overview** does, by its name and version ("Travel desk v1"), with the API name (`travel-desk@1`) on hover and to copy in the request's details.
- **Monitoring**'s **Tokens** chart draws one line per model, like **Error rate** and **Latency**, instead of stacked bars.
- Settings show a number's unit beside its field instead of in its label: **Session lifetime** reads "hours" by the value, and the same goes for **Log retention**, **API key expiry**, **Audit log retention**, **Sign-in idle timeout**, the resource alerts and the training form's **Length** and **Score every**. A value out of range names the unit ("cannot be more than 2160 hours"), and `GET /api/policies` returns each policy's `unit`.
- Home's **Evaluated** step counts every scored version, v0 included, and says "N versions scored"; it counted only trained versions, so it read "0 of 2 scored" beside v0 scores in the **Models** table.
- A version nothing has scored yet shows **Not scored** as its deploy rule status on **Evaluations**, its version page, the versions compare and **Rebases**, instead of **Passes**, and `rule.scored` and `passes_rule` say so over MCP. It still deploys under the default rule from the model's **Deploy** dialog, which says "Nothing measures this version yet"; **Evaluations** no longer offers it a one-click **Deploy**. `promotion.scored` on a version says whether it has a score.
- Home's **Connected** step counts each API key for your models once; a key for every model was counted once per model. A long model name wraps in Home's **Models** table instead of pushing **Next step** off the page, and when Home cannot load its steps it says so instead of showing zeros.
- **Evaluations**: a long model name wraps instead of pushing **Deploy rule**, **Status** and **Deploy** off the page, and with no models yet the page links to **Add model**.
- The Playground opens on a live model when you have not picked one, and a Playground that cannot load its models says so with **Try again**.
- A machine's sheet under **Infrastructure › Machines** says how it joined: with the pool's join token, or approved by whom and when, read from the audit log; admins open the approval there with **View in audit log**. `GET /api/compute/pools` returns it as `approval` on each machine.
- Seven `/api` routes nothing used are gone: `GET /api/datasets/{slug}` (use `GET /api/datasets`), `GET /api/sources/{source_id}` (`GET /api/sources`), `POST /api/sources/{source_id}/query` (`POST /api/query`), `DELETE /api/jobs/{job_id}` (`POST /api/jobs/delete`), `PUT /api/models/{name}/instructions` (`instructions` on `POST /api/models/{name}/versions`), `DELETE /api/models/{name}/index/sources/{source_id}/files/{file_name}` and `POST /api/models/{name}/versions/{number}/test` (`POST /api/playground/chat/completions`).
- A chat assistant whose data has turned out to be labels, such as a model added with **No data yet** that got its
  dataset later, shows the label proposal again above its model page's tabs: **Restrict answers** makes it a
  classifier on those labels and scores a prompt-only version with them, **Keep free text** dismisses it. It had gone
  missing when the model page was redesigned.
- Suggested labels: for a model that answers with labels, **Review feedback** shows **Accept as** with up to three labels on keys 1, 2 and 3: the model's answer, a reference model's answer for the same input, and the label the latest evaluation most often confuses with the model's answer, each with a short note on where it comes from. A number accepts that label and opens the next item; **Other…** (O) searches every label of the model. The Playground's **Correct it** and **Save as test example**, and **Save as test example** on a failure mode, offer the same choice instead of a long list. `GET /api/feedback/{feedback_id}` returns them as `suggested_labels`, and `POST /api/models/{name}/suggested-labels` returns them for an input and an answer. **Pick a known answer** under **Edit answer**, and the expected label in **Add test examples**, search once a model has more than 50 labels.
- The coordinator copies a SQLite database on its own before it migrates it on start, and says where in one line: `backups/` in the home folder, the last three kept. Only the database: migrations leave artifacts as they are. When the copy fails, nothing is migrated and the coordinator stops with the reason; `MINIBRAIN_UPGRADE_BACKUP=0` skips it once you have copied the database yourself. With Postgres the coordinator copies nothing and says to use the database's own backups.
- Workers, gateways and engines must run the coordinator's minibrain release. The coordinator turns one on another release away when it joins and on every call after, naming both releases: a worker stops, a gateway or engine keeps serving what it has and logs why. Upgrade them right after the coordinator. Other library differences are still only flagged.
- **Upgrades** explains rolling back step by step: put the database copy the coordinator took before migrating back in place, one command, and run the release you had.
- Training lays out every example exactly as the API serves the same conversation, on every engine. Before, the training text was cut where the prompt and the full conversation first differed, so some bases trained on another layout than they served: Gemma 4 lost the empty thought its prompt opens, Mistral 7B v0.3 and Mistral Nemo lost the instructions, and DeepSeek-R1 distills and OLMo 3 Think lost the opened thought, so their answers could come back as reasoning. Retrain versions on those bases to get the served layout.
- A rebase checks the new base's chat template first and skips trained models, with the reason, when the template has none, fails on instructions, examples or earlier turns, or drops the answer. Versions with instructions only are still rebuilt.
- `tool_choice: none` no longer shows the tools to SGLang and vLLM, so the prompt is the same on every engine.
- Phi-3.5 mini stops at the end of its answer (`<|end|>`); before, it kept generating past it.
- The setup link keeps working until an admin exists. Someone who signs in through single sign-on with no role, or a
  lower one, before the first admin is created no longer uses it up, so `minibrain admin create` is no longer the
  only way in; `minibrain admin setup-link` refuses only once an admin exists.
- Light mode: a selected row's highlight is paler, so status colours and links on it read at 4.5:1 or more; the
  selected sidebar item and tabs are a little paler with it.
- Tool calls from Qwen3.5, Qwen3.6, Qwen3.8, Qwen3 Coder, Granite 4.2 and Nemotron 3.5, which write them as XML
  (`<function=...>` with `<parameter=...>`), and from GLM-4.5 to GLM-5.2 (`<arg_key>` and `<arg_value>`) come back as
  OpenAI `tool_calls` on `/v1/chat/completions`, streamed too. Each argument takes the type your tool's `parameters`
  give it. Before, these calls came back as text in `content`, or the request was refused.
- `reasoning_effort` turns thinking on and off for Qwen3.5 and later, Granite 4.2 and GLM-4.7 to GLM-5.2, whose
  templates open the thinking in the prompt; the thought comes back in `reasoning_content`, never in the answer. `low`
  and `medium` shorten it where the template takes an effort (Qwen3.8, Granite 4.2). Before, Qwen3.8, Granite 4.2
  and GLM-5.2 refused `none`, and an effort could leave the thought in the answer. With `tool_choice` `required` or a
  named function, these models call at once without thinking first.
- A custom model that answers with labels on a base that reasons, such as a DeepSeek-R1 distill, gets its label back
  and scored. Before, the label was read as reasoning, and the answer came back empty.
- With SGLang, Hermes-format calls use SGLang's `qwen` parser, as SGLang 1.0 no longer accepts `qwen25`.
- The catalogue adds Gemma 4 E2B, E4B, 26B A4B and 31B (Apache 2.0) as text models: they train and serve on text, and
  their image and audio encoders load but stay as they are. Gemma 4 replaces Gemma 2 9B and 27B as the newer version.
- LoRA on a base that loads with image or audio encoders, such as Gemma 4 or Gemma 3 from 4B, trains the linear
  layers of its language model only, and the memory plan counts every parameter the base loads.
- The catalogue's **Tools** and **Reasoning** follow what minibrain reads: Tools now on Qwen3.5, Qwen3.6, Qwen3.8,
  Qwen3 Coder Next, Granite 4.2 and GLM-4.5 to GLM-5.2, and Reasoning on Qwen3, Qwen3.5 and later, Granite 4.2,
  GLM-5.2 and SmolLM3. Qwen3 Coder's Tools, claimed before minibrain read its calls, is now right.
- The CUDA image carries flash-linear-attention 0.6.0 and causal-conv1d 1.7.0, so the linear-attention layers of
  Qwen3.5, Qwen3.6, Qwen3.8 and Qwen3 Coder Next train and answer on their fast kernels. causal-conv1d is compiled
  for the image's PyTorch during the build. Not yet checked on a GPU.
- **Add model** no longer asks for test examples: it takes the base, the dataset or **No data yet**, the output the
  task needs, the instructions and the name. Test examples are added on the model's **Evaluation** tab, under **What
  it's tested on › Add test examples**, as before. `POST /api/test-examples/read` is gone; `POST /api/models` still
  takes `test_examples` and `test_examples_text`, and needs neither.
- A model can start with no data at all. Its v0 is the base with its instructions and output format, shows **Not
  scored** on the version page and in its version picker, the Versions tab, Evaluations, Models and Home, and queues
  no scoring job. It deploys as it is, with "Nothing measures this version yet" in the deploy dialog, unless the
  deploy rule has a threshold, a required target or a general ability check; the refusal then says to add test
  examples or pick a dataset. The model's Overview suggests that once. Adding test examples, or picking the model's first dataset on its **Data**
  page, scores v0 at once, so v1 has a baseline.
- The MCP server's `add_model` tool no longer needs a `dataset`: left out, the model starts with no data, as in **Add
  model**, and its v0 reads `"score": "Not scored"` in `get_model`, `get_version` and the tools that list versions.
- Config as code covers Text-to-SQL: a model file takes `task: sql` with a `database` that names a PostgreSQL or MySQL
  connection (`connection: Warehouse`) or the demo shop (`demo: shop`). `minibrain run` creates the model on it, a new
  `database` switches it and reads its tables again, and **Download minibrain.yaml** writes it, so the file round-trips.
  A connection that does not exist or is not a database, or an unknown demo, is refused with the reason. The Answer
  task, an index and retrieval are still refused, now saying to add the model in the UI, and a model with no data yet
  does not export, saying to pick a dataset first.
- **Label rows** sends the answers people corrected as examples with every row, so the reference model answers the
  way your reviewers do: up to the 10 most recently reviewed suggestions fixed before accepting and accepted
  thumbs-down corrections, never test examples. The dialog says how many it sends, the estimate counts them, and
  `GET /api/models/{name}/labelling` returns the count as `plan.corrections`.
- The Answer preset has demo data: **Demo HR policies**, five short Markdown policies of an invented bicycle maker,
  added on a fresh install with the other demo data as the source `demo_hr_policies.jsonl`. An Answer model's **Index
  › Add source › Demo documents** reads them in one click, and the dialog opens on it while the index has no source;
  `POST /api/models/{name}/index/demo-documents` does the same. `MINIBRAIN_DEMO_DATA=0` leaves them out, **Remove demo
  data** keeps them while an index reads them, and **Data › Add › Demo data** adds them again.
- A data source an index reads as a table can no longer be deleted; the refusal names the model whose index reads it.
- **Home** drops its **Add model** button; the **From data to an app** strip and **Models** still add one.
- A machine's **Actions** in **Infrastructure** say its state with a coloured dot (taking work, draining, drained or
  offline) and list **Drain** or **Undrain** and **Remove from pool** as rows, each with an icon, what it does and its
  button; Remove is red, and while it is blocked the row says why.
- The model's **Index** tab is redesigned. It opens on the index's state and one line from its sources to its answers:
  sources, documents, chunks and what each request gets. Sources are cards with their share of the documents, their
  files, who may read them and how many of their files could not be read. **How it answers** picks retrieval from
  three cards and says in a sentence what a request gets. **Try a search** marks the question's words in each chunk
  and shows how well it matched, and **Documents** shows each file's type and source. `POST
  /api/models/{name}/index/search` returns the `terms` it looked for.
- With single sign-on set up and no account that has a password, the sign-in page shows only **Sign in with** the
  provider, without the email and password form, and **Settings › Accounts** shows Passwords as Hidden. The form
  comes back once an account has a password; `minibrain admin create` on the server adds a local admin to get in
  when single sign-on does not. `GET /api/auth/session` says so in `methods.local`.
- An install set up for single sign-on only, with a group or `auth.admins` naming the admins, says at each start with
  no accounts yet how the first admin gets in: sign in with the provider as someone in the admin group or listed in
  `auth.admins`, or add a local admin with `minibrain admin create`. `minibrain admin setup-link` says the same
  instead of refusing with a fixed message.
- The audit log records what the identity provider decides. A failed single sign-on is `auth.sign_in_failed` with
  its reason, such as the provider denied it or the ID token did not verify, and never a token. A single sign-on or
  proxy person whose role changes because their groups changed at the provider, such as Builder to Viewer, gets an
  `account.provider_role` event with the role before and after. A sign-in with no mapped role shows **No role** in
  the Result column, and one whose email was not marked verified says it was left out. Failed single sign-ons count
  toward the 30 attempts per address in 5 minutes.
- Docs: Microsoft Entra ID single sign-on, with minibrain roles mapped from Entra app roles (`groups_claim: roles`)
  instead of group object IDs. **Settings › Accounts › Sign-in and roles** names the claim roles come from.
- Single sign-on can take the provider's email without `email_verified`: `trust_email: true` under `auth.oidc`, for
  providers such as Microsoft Entra ID that may not mark emails verified. It is off by default, so unverified emails are
  still left out. **Settings › Accounts › Sign-in and roles** says which applies, and the first start after the value
  changes records `auth.trust_email` in the audit log.
- Personal data checks and the scrub step find national phone numbers with groups of up to 8 digits
  (`0151 12345678`), 10-digit US numbers written without separators (`4155550123`) and numbers dialled with `00`
  (`0049 151 12345678`, `004915112345678`). A US-shaped run right after a word such as order, invoice or ID is read as
  that reference, and a run whose area code does not exist, a date with a time and a decimal are not flagged. A number
  after `+` or one that starts with 0 is no longer taken for a card number. IBANs in capitals are checked like
  lower-case ones: a known country, its length and the checksum.
- Rating an answer in the Playground, or sending a failure mode to review, no longer replaces feedback an app sent
  for the same answer with its API key; both wait for review.
- The Train page's instruction token count no longer fails with an error 500 on a base whose `tokenizer.json` has
  no `added_tokens`, and is not asked again three times. GGUF bases are counted when llama-cpp-python is on the coordinator.
  When a count cannot be made the page shows "–" with the reason on hover, and
  `POST /api/models/{name}/instructions/tokens` answers `tokens: null` with a `reason`.
- **Demo data on a new install.** The first start adds the small demo datasets to a **Demo** folder under **Data**,
  each saved as version 1: travel intents, Banking77, CLINC150, invoice fields, reply drafts and shop questions. They
  are ordinary sources and datasets with a **Demo** badge in the Data tree, the dataset pickers, **Add model**, the
  Models list and a model's data line. They ship with minibrain, so offline installs get them too; a set over the row
  limit in `minibrain.yaml` is left out. `MINIBRAIN_DEMO_DATA=0` on the first start leaves them all out. **Add model**
  no longer has a separate Demo data group; **Data › Add › Demo data** still adds a set on request.
- **Remove demo data**, on the Demo folder and under **Settings › Data**, deletes the demo sources and datasets that
  nothing uses and lists what stays: a demo dataset a model uses keeps going, named with the model, until that model
  is deleted. Removed demo data never comes back on its own, and the removal is audited. `GET
  /api/demo-data/removal`, `DELETE /api/demo-data`.
- Long lists no longer stop quietly at a limit. **Settings › Accounts** loads people 50 at a time as you scroll,
  with **Search by name or email** and sorting by person, sign-in source or last sign-in across every account. An
  index's **Documents** does the same, most recently synced first, with a search by title, location or source,
  instead of stopping at the 200 newest. **Recent** in the Playground loads 100 chats at a time with **Show more**
  instead of hiding everything past the newest 500. The notifications inbox keeps everything that needs action
  however many others arrived, and says "Showing the newest 50 of 73" past 50. A model's **Activity** says "Showing
  the latest 200 of 1,240 events" when there are more. A version's **Started**, **Duration** and **Logs** come from
  its own run even after 50 newer jobs. A picker with more than 50 choices, such as a model's dataset or an index's
  data source, opens a search. `GET /api/accounts` and `GET /api/models/{name}/index/documents` take `q`, `limit`
  and `cursor`; they and `GET /api/playground/sessions` return a page with `next_cursor` and `total`. Versions carry
  `run`, and `GET /api/notifications` returns `total`.
- Light mode reads better: the sidebar's section titles, the sign-in page's footer, links in a selected row and grey
  details on a hovered row pass WCAG AA, and the lines for a third or fourth version, the p50 latency line and the
  storage legend's colours stand out at 3:1 or more on white.
- **A training run's compute**: the job page's **Compute** panel names where it runs (pool, machine and GPU, such as
  "rack · gpu-01 · GPU 2"), the elapsed time, the time left and finish time from the step rate, and its GPU-hours and
  cost so far with the estimated total, at the pool's price from **Settings › Compute › Compute prices**; without a
  price, GPU-hours. **GPU memory** charts what the run uses against the planner's estimate, "31.2 GB of 34.0 GB
  planned", in amber above it. A finished run shows its total time, GPU-hours and cost. The version's **Training**
  panel shows the same beside the loss chart. `GET /api/jobs/{job_id}/usage`.
- A resumed or retried run's GPU-hours, in the **Training** list too, count every attempt; time paused is left out.
- Pages and panels that wait for data show a grey outline of what is coming instead of "Loading…": the rows, facts,
  charts and cards in their place and at their size, so nothing moves when the data arrives. It appears only when
  loading takes longer than 300 ms and stays still when the system asks for reduced motion. Home's step strip, the
  model page's About and Versions, and Monitoring's summary no longer show zeros or "No versions yet" before their data.
- **Eval first.** **Add model** leads with **Test examples**: paste or drop 20 to 50 inputs with the answer each
  should get, and pick **Dataset › No data yet** to start without data. They become the model's golden set; v0 is
  scored on them at once, and **Output** is suggested from their answers. `POST /api/models` takes `test_examples` or
  `test_examples_text` without a `dataset`.
- **Golden set**: every version is scored on the model's test examples on top of the held-out rows, and no version
  trained after one joins trains on its input. **What it's tested on › Add test examples** writes one, imports a file
  (JSON Lines, JSON, CSV or TSV), picks rows from the dataset or opens the Playground. Each version records the golden
  set it was scored on, and **Score them again** re-scores the versions scored on an older one.
- **Target score** under **How it's scored**, such as 85% label accuracy: when v0 meets it the model says no
  training is needed and offers **Deploy v0**, otherwise it names the gap. The deploy rule requires it unless
  **Deploy only versions that meet it** is off, the model's Overview shows it, and a finished run's notification says
  "target 90% met". `PUT /api/models/{name}/target`; `target.min_score` in `minibrain.yaml`.
- **The headline**: one line per scored version against the target, the live version (or v0) and the best reference
  model, with cost per 1M tokens and p50 latency beside, at the top of the version page, on Evaluations and on the
  model card. The version page's Evaluation table adds the reference model as a column.
- `minibrain worker` says what it does as it starts, one line per step on stderr: connecting to the coordinator, the pool and
  host it joined, its GPUs with their memory, the engines it has, and ready and waiting for jobs; then each job it
  starts and how it ended, and each engine it starts or stops. While the coordinator does not answer it says so once and keeps
  trying. A refused join token says to check `MINIBRAIN_JOIN_TOKEN`, a withdrawn approval says to ask again, and an
  address that is not the coordinator says to check `--coordinator`.
- Two workers on one machine in different pools, such as `local` and `local-2` on one Mac, are a **Shared machine**
  warning in Health and on both machines, a notification for admins, and a warning from the worker that joined
  second: both pools counted the machine's whole GPU and memory, so placement could overcommit it. The warning says
  to run one worker per machine, or to give each worker its own GPUs.
- `minibrain worker --gpus device=0,1` runs a worker on those NVIDIA GPUs only, like `CUDA_VISIBLE_DEVICES`, so one
  machine can be split between pools. The machine's sheet lists its **Visible GPUs** and names each GPU by its id.
- Two workers with one machine name joining one pool at the same moment no longer fail with an error 500: The coordinator
  refuses the second, which stops with "another worker named gpu-01 joined pool local at the same moment".
- **Pause** and **Resume** on the selection bar of **Training** and **Jobs**: tick runs to pause or resume them
  together, each audited, with a notice that sums up what happened. `POST /api/jobs/pause` and
  `POST /api/jobs/resume` take `{"ids": [...]}`, and the MCP server has `pause_job` and `resume_job` for Builder keys.
- A training run retried after a crash, a restarted worker or out of memory goes back to the machine that holds its
  checkpoint and continues from there, instead of starting from step 1 wherever a worker was free. It waits up to 5
  minutes for that machine, when the machine is online in a pool still used for training, then runs anywhere. The
  job page says "waiting for gpu-01, where its checkpoint is; any machine in 4 min", and `GET /api/jobs/{job_id}`
  adds `checkpoint_until`.
- Upgrades drop the jobs table's unused `waiting` column: why a queued job waits is worked out when the page asks.
- A model whose rows went to a provider outside your network says so: **Data sent to OpenAI** under its name on
  **Models** and on its page. Hover it for each reference model run and teacher labelling run that sent rows,
  with the rows, the date and the job. Runs to an address marked **Inside your network** do not count, and removing a
  run keeps it listed: the list comes from the audit log. `GET /api/models` returns it as `data_sent`.
- The API docs say what a call to a pinned version of a model that is not live, such as `support-triage@2`, gets
  while its engine starts: a 503 with `Retry-After: 10` after up to 5 seconds, as for a live model whose engine is
  starting, never a hang or an error 500.
- The Playground and the **Test** buttons run on 8 threads of their own, so a busy Playground slows neither your
  apps' `/v1` calls nor the rest of the UI. A ninth Playground chat gets "The Playground is answering 8 calls, as many
  as it takes at once; try again in 5 s"; a Test waits its turn.
- Undeploying or deleting a model after **Switch base** waits for the engine of the old base, where its live
  version still ran, to unload it before its files go; now covered by tests for both orders.

- **What's new** in the menu under your name opens a dialog with up to five highlights of the release you run, read
  from the changelog that ships inside it, so it works offline; **Read all release notes** opens the full changelog.
  `GET /api/system/whats-new`.
- After an upgrade, admins get one notification the first time the coordinator starts on the new release: "minibrain is updated
  to v0.1.3: see what's new", which opens **What's new**. It comes once per release and never on a fresh install,
  clears like any finished notification and mutes under **Updates**.
- **What's new** ends with one quiet line asking for a GitHub star, with a link to the repository. Nothing pops up to
  ask, and the menu has no star item.
- The installer and the first `minibrain serve` of an install, under the setup link, end with one line: "Thanks for
  trying minibrain. Ideas or problems: https://github.com/getminibrain/minibrain/discussions".
- New GitHub issues start from a short **Bug report** or **Feature request** form that asks for the version;
  questions and ideas go to GitHub Discussions.
- Notifications: opening the bell counts as seeing them, so there is no Mark read. Finished ones clear with **✕** or
  **Clear all**, for you alone; what needs action leaves by itself once fixed and cannot be cleared.
- Claude on Amazon Bedrock is a reference model: give the region, a Claude model ID (picked from a list or typed, such
  as `anthropic.claude-opus-5-5`), and a Bedrock API key or an access key, which signs each request with AWS Signature
  Version 4 through `botocore`. An **Endpoint** sends the calls to a VPC endpoint or an on-premises endpoint instead
  of `bedrock-mantle.<region>.api.aws`. It labels rows as a teacher, is scored beside your versions at your Bedrock
  list price, and answers upstream routes, whose OpenAI-style calls, tool calls and streams minibrain translates to
  the Messages API and back. The credentials are write-only and sealed, the Network policy and `MINIBRAIN_OFFLINE=1`
  apply, and the host shows under **Settings › This install › Network**.
- **Inside your network**: an admin can mark a reference model's private endpoint, and the Score and Label rows
  dialogs then say the rows stay inside your network instead of leaving this install. Runs keep the mark they were
  sent with and show **Data stayed inside your network**.
- Anthropic requests no longer carry `temperature`, which API version `2026-10-21` refuses: rows asked 3 times when
  labelling were refused one by one.
- **Data** › **Add** › **HTTPS JSON** reads the rows of an `https://` URL that answers with JSON: the list at a JSON
  path such as `data.items`, with an optional header such as `Authorization`, stored encrypted and never returned. One
  `GET` a read, within 30 seconds, up to 64 MB and the row limit; no paging and no incremental sync. Changes are
  tracked by a SHA-256 of the response, and dataset versions copy the rows. The host must pass the Network policy
  (Offline refuses it) and shows under **Settings** › **This install** › **Network**. `POST /api/sources/https`,
  `PUT /api/sources/{source_id}/https`.
- A script can send rows on a schedule: an API key on all models with Builder MCP access may now upload to
  `POST /api/sources`, and `name_taken=replace` replaces the file in place. The data guide has a `curl`, Python, cron
  and Airflow recipe under **Send rows from a script**.
- The search index reads PDF and Word (`.docx`) files from uploads, server folders and buckets, on this install, with
  `pypdf` and `python-docx`. A PDF chunk keeps its page and citations name it: "Leave policy.pdf, p. 4" in the
  Playground and `page` in `/v1` `citations`. Word headings start new sections. A scanned PDF says "No text in this
  PDF: scanned pages need OCR, which minibrain does not do yet."; an encrypted, damaged or too large file (over 15 MB
  or 2,000 pages) fails on its own with its reason, and the rest of the sync goes on.
- **Forgot password?** on the sign-in page opens a small note beside the card: your admin can send you a link to set a
  new password.
- The sign-in and password pages no longer carry the usage statistics line; the setup page, the start line of
  `minibrain serve` and **Settings › This install › Usage statistics** still do. Their foot now links to
  the docs.
- The name in the logo sits level with the icon; it sat a little low.
- The sidebar header holds the logo, the bell and the collapse button; the version moved to **What's new** in your menu.
- **Infrastructure › Setup** draws the coordinator, the gateway and the pools as columns. the coordinator's card names its machine, database,
  where files go and whether it runs the background loops; each pool's card says whether it serves or trains, with its
  machines online, GPUs and engines, so a large fleet is still one card per pool. The table of where each kind of file
  is kept moved to **Infrastructure › Storage › Locations**, without the sizes **What's using it** already shows.
- The notifications panel is quieter: no **All** and **Needs action** tabs (what needs action is already first), plain
  icons, and each action link reaches the right edge of its row.
- When a source's columns change, the dataset says how, instead of failing with DuckDB's error. Each version records
  its sources' columns and types; the dataset page and the editor compare them with the latest version's and show
  one note: "The source changed since v1: text is gone and body is new. Use body as the input?" **Use body** reads the
  new column in its place (the same type, and a similar name or the same values). A column the dataset reads that is
  gone blocks the next version with that sentence; a column whose type changed warns ("category was text, now whole
  numbers: labels may not match earlier versions"); a new column is only listed. The compare page lists the source
  columns added, removed or retyped between two versions, and a query that names a missing column says which ("no
  table the query reads has a column called body") in the preview, the saved version and the training data step.
  `POST /api/datasets/{slug}/schema`, `POST /api/datasets/{slug}/schema/swap`.
- **Send feedback** in the menu under your name, to request a feature or report a problem: say what you are trying to do, pick Feature
  request or Problem, add your role or company, and tick **Reply to me at …** if you want an answer; your email is
  sent only then. The coordinator sends just those fields and the minibrain version to `https://getminibrain.com/feedback`.
  Offline, under the Offline network policy or an Allowlist without `getminibrain.com`, nothing is sent and the
  dialog gives `hello@getminibrain.com` and GitHub Discussions instead. **Settings › This install › Network** lists
  the destination; `MINIBRAIN_FEEDBACK_URL` points it elsewhere. `GET /api/product-feedback`,
  `POST /api/product-feedback`.
- An engine that freezes is noticed, stopped and started again. Every engine marks a file every 5 seconds; the
  machine that started it stops it after 2 minutes without a mark, and the model reads **Stopped responding** with
  the engine's log, instead of "live, but no engine is running it" with no reason for as long as the frozen
  process stayed.
- The models list always says what is deployed. A deployed model's status starts with its serving state, the live
  version and the pool ("Deployed · v3 on local", "Starting · v3", "Waiting for a machine · v3"); training, scoring or
  a failed version shows on a line under it instead of replacing it.
- A model whose engine is not running reads **Down** with the reason, in red, everywhere: the models list, its version
  row, the model's header and Versions tab, and Health ("Fast Orchid v3 is down: stopped responding", before "is live,
  but no engine is running it"). The red status and Health's link open the model's **Monitoring** tab, where the
  reason, the engine's log and **Retry** are. A version marked live is green only while an engine answers for it.
- Health shows a problem's whole sentence on as many lines as it needs, and no longer links a model's page to itself.
- Notifications: a bell beside the sidebar's collapse button shows a dot while you have unread notifications and opens
  them, what needs action first and the rest by day, with **Needs action** and **Mark all read**. What needs action stays until it is fixed: The coordinator
  short of resources, a disk nearly full, a machine offline, a live model that is not serving or a failed engine, a
  version that beats live but its deploy rule blocks, an API key about to expire and answers waiting for review.
  How your own runs ended goes to you alone: "Fast Orchid v7: 91.2%, +3.1 vs live" with **Deploy v7**, a failed run
  with its reason, scoring done, a deploy or rollback once it serves, an export or download ready. Nothing is sent
  when a run starts or makes progress. Admins get platform health, Viewers never do; mute any kind under
  **Settings** › **Preferences**. Notifications are kept 30 days. `GET /api/notifications`,
  `POST /api/notifications/read`, `GET /api/notifications/categories`, `PUT /api/notifications/categories/{category}`.
- Resource alerts replace the sidebar's busy line, and only the coordinator's own machine raises one: "minibrain is short of
  resources: CPU 98% for 7 min on coordinator-01. The UI and API may be slow. Using it: training Fast Orchid v6." It fires
  when CPU or memory stays at 90% for 5 minutes, the disk under the home folder has under 10 GB free, or the coordinator's own
  `GET /api` p95 stays over a second, and clears itself once the coordinator recovers. Busy training and serving machines raise
  nothing. Set the thresholds under **Settings** › **General** › **Resource alerts**, or as the policies
  `main_busy_percent`, `main_busy_minutes`, `main_disk_free_gb` and `main_api_p95_ms`. **Home** › **Health** shows it
  too, `/metrics` exports `minibrain_main_cpu_utilization_ratio`, `minibrain_main_memory_utilization_ratio`,
  `minibrain_main_disk_free_bytes` and `minibrain_main_api_duration_p95_seconds`, and the alert rules add
  `MinibrainMainBusy` and `MinibrainMainSlow`.

- A machine's sheet in **Infrastructure** charts the last hour: CPU and GPU busy, and memory in use, with peaks and a
  readout on hover. Macs now report how busy their GPU is.
- Train and serve the model behind your own retrieval (LangChain, LlamaIndex, Elasticsearch, a vector database). A
  dataset's **Context** columns now lay their values below the input as numbered sources, the same `Sources:` block the
  built-in index uses: `[1] title`, then the text, a blank line between them. A column can hold one passage, a list of
  texts, or a list of objects with a `title` and a `text`; columns named `passages`, `contexts`, `documents` or
  `chunks` are proposed as Context. It replaces the `name: value` lines; a dataset saved before keeps them until its
  columns are picked again.
- The version page of a version whose data carries passages shows its **Prompt layout**: the system prompt minibrain
  adds, the user message with placeholder passages, how many passages a message carried in training, a
  `POST /v1/chat/completions` body to copy and a note when the layout changed since the version before. It is built
  from the version's own data with the trainer's code. `GET /api/models/{name}/versions/{number}/prompt-layout`.
- Citations are scored on those passages like on index chunks: **Citation support** and **Cited** show in Evaluations,
  and **Answers and their sources** lists each question's passages with their citation checks. Scoring no longer waits
  for an index when every row carries its own passages.
- A call whose last user message carries numbered passages under `Sources:` gets `citations` back for them, and the
  model's index is not searched for that call. A new guide, [Your own RAG](https://getminibrain.com/docs/guides/your-own-rag),
  covers when to use it, the data, the version page, the call and the scores.
- Usage statistics: The coordinator sends anonymous usage counts to `https://getminibrain.com/usage` at most once a day, over
  HTTPS: the version, the operating system, the engines and accelerators in use, how many models, versions, datasets,
  machines and requests there are in ranges such as `10-99`, which features were used, and a random install id.
  Never prompts, answers, data, names, addresses or keys. They are on by default and off with `MINIBRAIN_TELEMETRY=0`,
  `telemetry: false` in `minibrain.yaml`, the new switch under **Settings › This install › Usage statistics** (the
  `usage_statistics` policy), `MINIBRAIN_OFFLINE=1` or the Offline network policy; under Allowlist they go only when
  `getminibrain.com` is listed. `minibrain serve` prints one line saying so at each start, This install shows the last
  payload in full and lists the destination under Network, and a failed send is dropped until the next day.
  [Every field](https://getminibrain.com/docs/observability/usage-statistics).
- A queued job says where it will run and why it waits. Its page lists, under **Where it can start**, each pool used
  for training (or only the pool it was pinned to) with its online machines, the free GPU memory against what the job
  needs, the jobs ahead and the reason: "Would start here next", "Waiting for a GPU · 1 job ahead", "No worker online"
  or "Needs 14 GB, 6.0 GB free (live model Fast Orchid v3 holds 8.0 GB)". The progress panel and the version page's
  Training panel show the line for the closest pool, the version page with a link to the job.
  `GET /api/jobs/{job_id}` returns it as `wait` and no longer returns `waiting`, the claim's last note about one
  machine.
- **Pause** a training run from its version's Training panel or its job page: it saves a checkpoint at the current
  step, stops and frees its GPU, and the version shows Paused. **Resume** queues it on the machine that holds the
  checkpoint and it continues from that step; if that machine has left its pool, Resume says so. A retry after a
  crash, a restarted worker or a worker that stopped responding now continues from the last checkpoint on that machine
  instead of step 1, and the job page and the version say "Resumed from step N". Checkpoints are saved every 50 steps
  and at least every 10 minutes. `POST /api/jobs/{job_id}/pause` and `POST /api/jobs/{job_id}/resume` are audited like
  cancel; jobs have a `paused` status.
- The Train page picks the method from cards that say what each method does and needs, instead of a dropdown wider
  than the page.
- A live version can be deleted like a live model: from its menu, its page, the Versions tab or the models list, the
  dialog names the model and API name that stop answering and the button reads "Undeploy and delete vN". The version
  goes once no engine serves it. `DELETE /api/models/{name}/versions/{number}` takes `undeploy=true`; without it a live
  version still answers 409. A live base format can be deleted from the models list the same way, and a delete that
  stays blocked (the baseline v0, a dataset a job uses, a source datasets read, a reference score still running)
  says why under the menu item or on the button.
- Evaluations: a model's row shows its avatar and names its measure under its name, then its live version and, while
  collapsed, its latest candidate; opening it lists each version once, the live one marked. The score column reads
  **Score** with only the number, queued versions say Queued instead of Training, Failed is an outlined badge like the
  other statuses, and **Deploy vN** has its own column instead of covering the status on hover. A search by model
  name and a **Filters** menu for status and model sit above the table.
- The models list keeps running versions in view, and a model's status names the running version before queued ones,
  with how many more are busy.
- Deleting versions no longer reports an error when a version is removed at once, and a failed version can be compared
  with a scored one from the versions list.
- Infrastructure: the machines total reads as All pools with how many machines are online, pool names are plain text in
  their own rows, the Models view separates a replica's state from its engine, flags Transformers serving on a Mac as
  slow, and names the workers it leaves out. Setup drops the coordinator's process devices and in-process models, and the
  diagram shows the coordinator's address. Disk bars show other files first, then minibrain, then free space.
- A source that can't be read shows one note and keeps its saved columns and facts on screen instead of three errors.
- A button that is working shows a spinner in place of its label and keeps its size, instead of only turning grey
  or changing its label to "Saving…". A button in a list spins only on the row it was pressed in.
- On an NVIDIA machine, the Train page's memory gauge shows the GPU memory live models hold, named with their
  version, before the run's own memory. When the run fits the GPU but not beside them, it says so before you start:
  "Waits until Fast Orchid v3 stops serving, or undeploy it", or that it runs a slower plan in the memory they leave.
  `GET /api/models/{name}/training-plan` returns them per machine as `live_models`.
- The judge pickers, under Settings › Models › Judge model and on a model's **How it's scored**, end with
  **Recommended, not downloaded**: Qwen3.5 9B, Qwen3 14B, phi 4 and Qwen3 8B, those that fit a machine of the install
  and are not on it yet. Picking one opens it in Discover to download. `GET /api/settings/judge` lists them as
  `recommended`.
- Settings › General no longer shows the default training recipe and dataset splits, which no setting changed, and
  `GET /api/settings` is gone. The Train page's parameters link to the docs that list them, and General is for admins
  only, as everything left on it is.
- Jobs filters by kind, and Training by method, in a menu of checkboxes beside the status filter, as the other
  filters do, instead of tabs and a single-choice menu. `?kind=` and `?method=` take several values separated by
  commas, and `GET /api/jobs/facets` counts training jobs by method.
- Feedback filters by status in the same kind of menu, beside Model and Assigned to, instead of tabs. It still opens
  on **To review**; `?status=` takes several statuses, and `?status=all` shows every one.
- A finished job's log opens at its last line, and two buttons above the log jump to the first and last lines.
- The sidebar logo paints with the page's first frame: the mark is drawn inline instead of decoded from an image.
- Adding a model no longer flashes "A model called … already exists" under the name just before the model opens.
- Settings › Security disables **Allowed hosts** unless Network is Allowlist, says why, and keeps the list.
- The dataset editor builds in three tabs beside the preview, in order: Query (Pick columns or Write SQL, the source,
  the columns, the rows to keep), Steps and Details. The title bar keeps only Run, Cancel and Save, and Steps no longer
  cover the preview.
- Transcripts show the system prompt once above the examples and fit about twice as many examples on screen.
- A trained version's page lists what changed from the version it is compared with as the two biggest changes plus
  **+N more**, which opens a table of every setting before and after. The method and the rows added from feedback
  are named, and a version trained on the CPU says CPU-hours instead of GPU-hours.
- GPU jobs on a Mac take turns on the Metal GPU, even across workers in different pools, so two trainings no longer
  share it and hang or move to the CPU. A job that waits says so. When a run does move to the CPU, the version and job
  pages say so and why.
- A version that is already live no longer shows a Deploy button, and the Evaluation table and By label box no
  longer leave empty space under their last row.
- Infrastructure's Total counts a machine once when it is in more than one pool, so two workers on one Mac no longer
  add up to two GPUs and twice its memory.
- When a dataset version's rows are missing from storage, its pages say so and how to fix it instead of "Something
  went wrong on the server".
- Personal data checks and the scrub step find national phone numbers written in one run of digits, such as
  `07700900123`, `0612345678` and `015112345678`, IBANs in lower case such as `gb82west12345698765432`, and a value
  written right after another one. Order numbers, timestamps and codes are still left alone.
- Dataset SQL can no longer read the server's settings or DuckDB's catalog, which showed server paths:
  `duckdb_settings()`, `current_setting()`, the other `duckdb_*` and `pragma_*` functions, file readers, logging and
  checkpoint functions are refused. Only DuckDB's own functions for shaping data are allowed, and in `FROM` only
  `range`, `generate_series`, `unnest`, `json_each` and `json_tree`.
- `POST /v1/feedback` takes a `response_id` only from the key that made the response. Another key on the same model
  gets the answer it would get for an unknown ID, and can no longer replace that response's feedback or reuse its
  kept input and answer.
- Every build fails on a known high or critical vulnerability that has a fix, in the Python and web dependencies and,
  at release, in each Docker image, operating system packages included. Each release carries the image reports,
  `minibrain-image-{cpu,cuda}-{amd64,arm64}.vulns.json`, signed; the images take the operating system's security
  updates when they are built ([Supply chain](https://getminibrain.com/docs/security/supply-chain#known-vulnerabilities)).
- Outside contributions: [CONTRIBUTING.md](https://github.com/getminibrain/minibrain/blob/main/CONTRIBUTING.md) says
  how, and a first pull request asks its author to sign the contributor licence agreement by a comment.
- `THIRD_PARTY_NOTICES.md` now lists every Python and web dependency with its version and licence, followed by each
  licence text with its copyright lines. The wheel carries it as `minibrain/THIRD_PARTY_NOTICES.md` next to the
  changelog, and so does the Docker image.
- No model downloads before its licence is accepted. **Try with demo data** names the base it downloads, Qwen3 0.6B,
  with its licence and **Read it** under the button, and a model's **Index** tab does the same for a missing
  embedding model before **Sync** downloads it. `POST /api/models/demo` and `POST /api/models/{name}/index/sync` take
  `"accept_license": true` and refuse a download without it; before, both downloaded without asking and recorded the
  admin as having accepted the licence. A synced catalogue entry without a licence now fails the sync.
- A key scoped to some models that asks the Playground (`POST /api/playground/chat/completions`) for another model
  is refused with "This API key does not cover" before anything else is looked up. Before, it learned whether that
  model's version existed, was being undeployed or could not run.
- An API key with MCP access stays within its own models and document labels on `/api` and `/mcp`, as on `/v1`:
  before, it acted with its creator's full reach there, so an agent could read every model and search every document.
  Keys now reach only the `/api` routes MCP tools and `minibrain run` call. Adding a model, listing datasets and
  `minibrain run` need a key on **All models**; a key that cannot read every document in a model's index no longer
  sees the answers that model was scored on.
- When a model's engine fails, its page says why, in the header and above every tab: out of memory, stopped by the
  system, weights missing, could not fetch weights, port in use, can't run here, did not start in time or crashed,
  with what to do, the engine's last lines, **View engine log** and **Retry**. Health and the machine's sheet under
  Infrastructure say the same, and a live model with no running engine says so plainly instead of reading as live.
- Personal data checks and the scrub step find phone numbers in many more formats, such as `(415) 555-2671`,
  `+14155552671` and `+33 1 42 68 53 00`, and find an IBAN whole instead of leaving part of it behind as a card number.
- The scrub step keeps nothing it did not read: a chat's system prompt and extra message fields leave the saved rows.
- A dataset's rows and a model's training rows preview after the dataset's steps, so scrubbed personal data no longer
  shows there.
- The diagnostics zip also hides connection passwords, reference model keys, collector headers, the master key and
  anything shaped like an API key.
- A scored SQL query is refused when it holds comments, quotes or brackets that databases read differently, which
  could hide a second statement or `pg_sleep()` from the check.

- The installer puts `minibrain` on the `PATH` of new terminals and prints a start command that works in the
  current one, instead of finishing with a `minibrain serve` that the terminal cannot find.
- `minibrain` on its own, or `minibrain help`, lists every command by task with the docs link, instead of an error.
  `serve`, `worker` and `gateway` start with one line naming the version, the address or pool and the home folder,
  in place of the web server's start-up messages; a worker also says when the coordinator accepts it.
- New installs that keep their data in Postgres set up their database again instead of stopping partway.
- Busy models answer 503 with Retry-After instead of slowing the app, and a model still starting says when to try again.
- On machines with NVIDIA GPUs, each model's engine and each training or scoring job gets its own GPU, or a share
  sized to its model, so they no longer run out of memory side by side; a job with no room waits and says why. A
  live model alone on a GPU keeps almost all of it for long and parallel chats, leaving room to train its next
  version beside it, and a training run that needs more than it was given stops itself instead of the live model.
- The documentation moves to [getminibrain.com/docs](https://getminibrain.com/docs), rewritten as one short page per
  topic: getting started, install and run, guides, the API, security, observability and reference.
- Home follows your path from data to requests with live counts and the next step, lists your models with their state,
  score and traffic, and puts running jobs first.
- The sidebar shows the installed version above the user menu, and both link to this changelog from **What's new**.
- The logo is one drawing in the sidebar and on the sign-in pages, the same as on getminibrain.com.
- Dark mode is a little lighter, with borders you can see.
- Health on Home shows every check, not only problems: serving, machines, memory and disk of this machine (with the
  fullest other one), training and the audit log. Memory names the loaded models holding it and turns amber when it
  runs short on a Mac or a machine without a GPU.
- A live model's page has an **Undeploy** button next to **Deploy**.
- A model asks you to train again only when there is a reason, and says which: new answers from feedback or new data.
- A model's overview shows its latest activity above its versions.
- Every usage bar looks the same, the one Train uses, including on Infrastructure › Storage.
- The user menu groups Settings and Theme, then the API reference, docs and What's new, then Sign out.
- In the Playground, Enter sends and Shift+Enter starts a new line.
- Plainer words: **Invalid answers** on Evaluations, and the Playground and Train say what a model answers with
  instead of "its contract".
- Engines answer only gateways: a call without the token for its pool gets 401. Upgrade standalone gateways
  (`minibrain gateway`) together with the engines, or their requests to upgraded engines fail.
- Only live models keep a model loaded in memory. A model you only tried in the Playground or scored is unloaded
  after 15 minutes without requests; before, every model with a version stayed loaded until restart.
- **Train** waits for its estimate before it can be clicked; a click while the estimate loaded used to do nothing.
- **Create model** waits until the dataset's answers are read, so a quick click no longer makes a free-text model
  instead of one with the suggested labels.
- A Compose layout for one GPU host runs the coordinator, a standalone gateway and a GPU worker in their own containers, with
  Postgres as an option: `deploy/compose/compose.yaml`. The one-container `compose.yaml` stays as it was.
- A Helm chart runs minibrain on Kubernetes: one the coordinator on SQLite or several on Postgres, gateways behind an Ingress,
  and a worker StatefulSet with GPUs per pool, with example values for Postgres and for air-gapped clusters.
- Prometheus alert rules, each with a runbook in the docs, for the coordinator or a gateway down, a live model without a
  replica, errors, latency, disks, offline machines, the job queue and the audit chain. `/metrics` adds
  `minibrain_problems`, which counts what Health shows.
- An MCP server, at `/mcp` and as `minibrain mcp`, lets Claude Code, Claude Desktop, Cursor and other agents list,
  add, train, compare, deploy and call your models with an API key that an admin gives MCP access; every change is
  audited under the key ([MCP server](https://getminibrain.com/docs/api/mcp)).
- Home's Health rows grow with their text: a problem that wraps onto a second line no longer runs into the row
  below.
- Chart axes never repeat a label, such as "1 ms" twice on a model's Monitoring › Latency: ticks fall on round
  steps (1, 2, 2.5 or 5 times a power of ten, memory in whole GB or MB) and show the decimals the step needs. An
  error rate with no errors reads 0% to 100% instead of up to 200%.
- Deploys close together on a model's Monitoring charts share one label, such as "v1, v2, v3 deployed", instead of
  printing over each other, and a label near the edge stays inside the chart. A label with no room is left out and
  the tooltip still names it. The loss chart labels its epoch lines the same way, every second or third one when
  they are close, and now past 10 epochs too.
- **Train vN** opens the new version as soon as it exists. Before, the button kept spinning for seconds while every
  panel on the page reloaded, and meanwhile read the next number, such as a disabled **Train v4** just after v3 was
  created.
- `THIRD_PARTY_NOTICES.md` moved from the repository to each GitHub release; the wheel and image still carry it.
- **What's new** on a pre-release, such as `0.3.0rc1`, shows the changes waiting for the next stable release, read from
  the changelog it ships with; before, it said the notes were not in the changelog.
- [Verify a release](https://getminibrain.com/docs/install/verify-release#verify-the-wheel-from-pypi) shows how to
  check the wheel and sdist on PyPI: each carries an attestation from minibrain's release workflow, checked with
  `pypi-attestations verify pypi`, and they are the same files as the GitHub release's. Each release's notes add the
  PyPI install and verify commands.
- Document labels are now **access groups**. An admin gives an account its groups under Settings › Accounts, and the groups an identity provider sends count too; a document with no group is open to everyone, admins read every document, and search, the Playground, `/v1` and MCP read as the caller. A Builder gives a key only groups they are in, and a key loses a group its creator leaves. The API fields are `access_groups` ([Who sees which documents](https://getminibrain.com/docs/guides/answer#who-sees-which-documents)).
- The Index tab is a summary and its documents: **Try a search**, **Add source** and **Sync** sit at the top, the settings open from pencils, and **Add source** picks a kind from cards with defaults filled in. Removing a source removes its documents at once, a sync removes files deleted from a folder, and the documents refresh while a sync runs.
- Creating an API key ends in **Connect**, with the key shown once, the API snippets and an **Agent (MCP)** tab with the setup for Claude Code, Claude Desktop, Cursor, VS Code, Windsurf, Codex CLI, Gemini CLI, Zed and Goose. **Create key** asks less and explains in tooltips.
- An agent on MCP is told which key a missing tool needs, such as a Builder key to deploy, and that an admin downloads base models in Discover. The new [MCP quickstart](https://getminibrain.com/docs/get-started/mcp-quickstart) goes from install to a deployed model, and [MCP tools](https://getminibrain.com/docs/reference/mcp-tools) lists every tool.
- **Folder sources** under Settings › Security is a list, one folder a row, and refuses a path that is not a full path.

## 0.1.2 - 2026-11-20

- The Docker image and the Compose file download models by default. Air-gapped installs set `MINIBRAIN_OFFLINE=1`.
- Playground settings are grouped by what they change, with a count of changed values, presets in one row with a menu,
  and a summary of exactly what the request sends. Numbers you have not set read **Default**.
- With no model to answer, the Playground stays open read-only and offers to download one.
- The user menu links to the docs and names the installed version. People signed in through single sign-on see why
  there is no **Sign out**.
- A new logo, and sign-in and setup pages centred under it.
- New guides: your first model, training, adding machines and upgrades.

## 0.1.1 - 2026-11-20

The first release built around the full journey: data in, a scored baseline, training, deployment on your own
machines and calls from your apps.

### Data

- A data catalogue with folders, sources and datasets. Sources come from uploads, server folders, S3, databases and
  Iceberg or Delta Lake tables.
- A dataset is a DuckDB SQL query over your sources, written in an editor with completion, examples and a live
  preview beside it.
- Quality checks list each finding with its rows and offer one-click fixes.
- Every save is a new dataset version. Train on as few as 10 rows; under 100, the check warns that scores will be
  rough.

### Models

- Add a model from the base catalogue or import your own, with the memory and disk it needs on each pool.
- Every model starts as version 0, a scored baseline, with an output of labels, JSON or free text.
- A Train page with Fast, Balanced and Best presets or your own parameters. Each run plans its memory (LoRA or QLoRA,
  gradient checkpointing, 8-bit optimisers) and shows loss and learning rate live.
- The Evaluation tab shows scores by version, where a model fails, what it is tested on and how it is scored.
- Export any version as a merged model in safetensors, with its model card.

### Serving and the API

- Deploy to a compute pool of your choosing; moving a live deployment hands over once the new pool is ready.
- The OpenAI-compatible API gains `/v1/completions`, tool calling, reasoning on or off at an effort, sampling
  parameters on every engine, and a vLLM engine.
- A Playground with settings, presets, streaming, reasoning, tool calls and the code for each request.
- **Connect** creates an API key, fills it into code for your language, sends a test request and shows when the first
  request arrives. API keys can cover every model.

### Machines

- Add machines to a pool with a join token per pool; drain, undrain and remove them.
- Machines report live GPU memory, load and disk, and Infrastructure shows what runs where.
- Storage shows what is using the disk and what can be freed.

### Security and administration

- The audit log gets filters, an event panel and export; its hash chain is checked hourly and nightly, and breaks are
  kept until an admin acknowledges them.
- Provision the whole install from `minibrain.yaml`, locked in the UI.
- Sessions end after a working day idle or a week in total, and the sign-in page says why.
- A **Your account** page to rename yourself, change your password and sign out other sessions.

## 0.1.0 - 2026-11-04

The first release.

- Data sources from uploads, server folders, S3, databases, Iceberg and Delta Lake tables, and datasets as SQL queries
  over them, copied as a snapshot for each training run.
- Discover and compare open models, with licence filters, and add them as base models.
- Train and score versions against a baseline, with a model card, a validation report and an AI-BOM per version.
- An OpenAI-compatible API with structured output, a feedback endpoint and a review queue, and ready-made configs for
  curl, Python, JavaScript, LangChain, LlamaIndex, LiteLLM and more.
- Accounts with Viewer, Builder and Admin roles, single sign-on through OIDC or a trusted proxy, and the first admin
  from a one-time setup link.
- Encryption at rest, each file under its own key, with a local master key, AWS KMS, HashiCorp Vault or a PKCS#11
  HSM.
- A hash-chained audit log with SIEM export over syslog.
- Prometheus metrics, OpenTelemetry export and JSON logs.
- Signed releases: an installer, a wheel and Docker images, each with a Sigstore signature, SBOMs and SLSA provenance.
