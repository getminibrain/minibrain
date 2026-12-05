---
title: Feedback
description: Rate and correct a model's answers in the Playground or from an app, review them on the Feedback page, and train the next version with the accepted ones.
sidebar:
  order: 10
---

Feedback is how a model gets better on the answers it gets wrong. People mark answers right or wrong, in the
Playground or from your app; a reviewer accepts, edits or rejects each one; and the accepted answers join the data of
the model's next version. Feedback is collected for custom models, not for base models.

| Step | Where | Who |
|---|---|---|
| Rate or correct an answer | **Playground**, or `POST /v1/feedback` from an app | Any role; an API key that covers the model |
| Label rows without answers | **Feedback › Label rows**, with a reference model ([Labelling](labelling.md)) | Builder |
| Review it | **Feedback** in the sidebar | Builder |
| Save a test example | **Playground**, or the model's **Evaluation** tab | Builder |
| Train with accepted feedback | The model's **Train** page | Builder |

## Rate or correct an answer in the Playground

Open **Playground** in the sidebar and pick a custom model, or click **Use** › **Playground** in the model's header.
Under each answer:

- The thumbs-up (**Right answer**) and thumbs-down (**Wrong answer**) rate it.
- **Correct it** opens a **Right answer** field. For a model that answers with labels it shows two or three
  [suggested labels](#suggested-labels) and **Other…**: click one, or press 1, 2 or 3, and the correction is sent;
  **Other…** (or O) searches every label of the model. For any other model, type the answer and click **Send
  correction**. A correction counts as a thumbs-down.

A notice confirms it, such as "Correction sent for review", and the feedback waits on the Feedback page. Rating the
same answer again replaces your own feedback that still waits for review; feedback an app sent with its API key, or
someone else's, stays as it was and waits beside yours.

## Send feedback from an app

Apps send the same ratings and corrections with `POST /v1/feedback`, using the `id` of the answer they received:
[Send feedback on an answer](../api/chat-completions.md#send-feedback-on-an-answer). The model's **Use** ›
**API Connect** dialog has a ready call under "Rate answers from your app; corrections become training data".

- The app sends the user's message as `input`, unless the model keeps request inputs and answers. That switch is
  **Keep request inputs and answers** under **Request content** on the model's **Settings** tab
  ([Request logs](../security/policies.md#request-logs)).
- **Monitoring** › **Requests** marks rated requests in its **Feedback** column, and a request's details list its
  feedback, with **Open review** for Builders.
- Through a standalone gateway, feedback sent while the coordinator is down gets a 503 and is not stored: send it again.

## Review feedback

**Feedback** lists what came in, **To review** first. Search the inputs, answers and comments, or filter by
**Model**, **Status** (**To review**, **Accepted**, **Rejected**, any mix of them, or **Any status**) and **Assigned
to**. Each row shows the **Input**, the **Model's answer** and the **Suggested answer**, with the words that differ
marked.

**To review** puts first what needs a person most:

| Status note | Means |
|---|---|
| People disagree | Feedback on the same input points to different answers |
| Answers disagree | A reference model labelled the row and its answers differed when asked again ([Labelling](labelling.md)) |
| No right answer given | The answer was marked wrong without a correction |

Click a row, or **Review next**, to open **Review feedback**. It shows the input, the model's answer with
**Marked right** or **Marked wrong**, the suggested answer, the sender's comment, who sent it and which version
answered, and other feedback on the same input.

| Action | Key | Does |
|---|---|---|
| **Accept as** a suggested label | 1, 2, 3 | For a model that answers with labels: accepts that label as the right one ([Suggested labels](#suggested-labels)) |
| **Other…** | O | For a model that answers with labels: searches every label; the one you pick is accepted |
| **Accept** | A | Takes the suggested answer as the right one. With no suggested answer, use **Edit answer** |
| **Edit answer** | E | Opens **Right answer**, with **Pick a known answer** for a model that answers with labels (a search past 50 labels). **Accept edited answer** saves it |
| **Reject** | R | Keeps the feedback out of the training data |
| **Skip** | S | Leaves it to review and opens the next one |
| **Previous** | K | Goes back one |

The suggested answer is the correction when there is one, or the model's own answer when it was marked right. After
a decision the next item opens, and a counter says how many are left. Esc returns to the list. An accepted or
rejected item can be opened and decided again. The keys work while the cursor is not in a text field.

<img class="dark:sl-hidden" src="../assets/screenshots/feedback-review-light.webp" alt="Review feedback on Travel desk: the input, the model's answer book_flight marked wrong, the suggested answer lost_luggage and the sender's comment, then Accept as book_flight (model) or book_hotel (often confused), Other…, Accept, Edit answer, Reject and Skip, each with its key">
<img class="light:sl-hidden" src="../assets/screenshots/feedback-review-dark.webp" alt="Review feedback on Travel desk: the input, the model's answer book_flight marked wrong, the suggested answer lost_luggage and the sender's comment, then Accept as book_flight (model) or book_hotel (often confused), Other…, Accept, Edit answer, Reject and Skip, each with its key">

### Suggested labels

For a model that answers with labels, a reviewer confirms a label rather than looking for one among dozens or
hundreds. **Accept as** shows up to three labels, on keys 1, 2 and 3, each with a short note on where it comes from:

| Note | The label |
|---|---|
| model | The model's own answer |
| reference | A reference model's answer for the same input, when one [labelled](labelling.md) it |
| often confused | The label the model's latest evaluation most often mixes up with the model's answer, from its confusion counts on the held-out rows and the golden set. Without a model's answer, the reference model's answer is used |

A label that comes from two places is shown once, as "model, reference". Without a scored evaluation there is no
"often confused" label. When none of these is one of the labels, one label is still shown: the answer sent with the
feedback ("suggested"), else the label most common in the latest evaluation ("most common"), else the first label.

**Other…** (or O) searches every label of the model, so a model with 77 or 150 labels takes a few letters to find the
one you want. Pressing a number or picking a label accepts it, and the next item opens.

The same suggestions and **Other…** appear in the Playground under **Correct it** and **Save as test example**, and in
**Save as test example** on a failure mode ([Failure modes](monitoring.md#failure-modes)). The reference model's
answer is shown only to people who can read data rows (the Builder role). `POST /api/models/{name}/suggested-labels`
returns the same list for an input and an answer; each item of `GET /api/feedback/{feedback_id}` carries it as
`suggested_labels`.

### Share the work

**Assign to me** on an item puts your name on it, and **Unassign** takes it off. In the list, **Assigned to** filters
by **Me** or **No one**, and the column picker adds an **Assigned to** column. Assignment only says who is looking at
an item: anyone with the Builder role can still review it.

Accepting, editing, rejecting and assigning are recorded in the [audit log](../security/audit.md) and on the model's
**Activity** tab.

## Save a test example

A test example is a conversation with the answer it should get, kept for scoring instead of training. Use one for an
answer the model must keep getting right.

1. In the Playground, click **Save as test example** under an answer. The **…** menu in the page header saves the
   whole chat the same way.
2. Check the **Expected answer**. It starts as the model's answer: fix it if the model got it wrong. For a model
   that answers with labels, pick one of the [suggested labels](#suggested-labels) (or press 1, 2 or 3), or search
   them all with **Other…** (O).
3. Click **Save test example**.

It joins the model's golden set: every version is scored on it, and no version trained from now on trains on it.
Only conversations of plain messages can be saved, without tool calls. The model's **Evaluation** tab lists test
examples under **What it's tested on**, where **Add test examples** adds them by hand, from a file or from the dataset,
and each row can be removed ([The golden set](evaluation.md#the-golden-set)).

## Train the next version

Accepted feedback is added to the data of every run you start afterwards.

1. On **Feedback**, a line per model counts what no version has trained on yet, such as "Support triage: 12 accepted
   answers since v1", with a **Train v2** button. **Train** in the model's header opens the same page.
2. On the Train page, the **Data** row says how much the run adds: "This run adds 12 accepted feedback rows to" the
   dataset version you picked.
3. Start the run as usual ([Train a version](training.md#start-a-run)).

- An accepted answer for an input the dataset already has replaces that row's answer. The count leaves out accepted
  answers the dataset already agrees with.
- When several accepted answers share an input, the one reviewed last is used.
- The new version is scored on the held-out rows, test examples included, and compared with the live one. Deploy it
  when it meets the [deploy rule](evaluation.md#the-deploy-rule).

The model's **Overview** shows **Feedback waiting** under **Current setup**, with how many items are to review and
how many are accepted.
