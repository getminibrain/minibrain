---
title: Feedback
description: Rate and correct a model's answers, review them on the Feedback page, and train the next version on the accepted ones.
sidebar:
  order: 3
---

Feedback is how a model gets better on the answers it gets wrong. People mark answers right or wrong, in the
Playground or from your app. A reviewer accepts, edits or rejects each one. The accepted answers join the data of the
model's next version. Feedback is collected for custom models only.

<img class="docs-shot dark:sl-hidden" data-path="/feedback" src="../assets/screenshots/feedback-review-light.webp" alt="Review feedback on Card support: the input, the model's answer charged_twice marked wrong, the suggested answer refund_missing and the sender's comment, then Accept as charged_twice (model) or payment_pending (often confused), Other…, Accept, Edit answer, Reject and Skip, each with its key">
<img class="docs-shot light:sl-hidden" data-path="/feedback" src="../assets/screenshots/feedback-review-dark.webp" alt="Review feedback on Card support: the input, the model's answer charged_twice marked wrong, the suggested answer refund_missing and the sender's comment, then Accept as charged_twice (model) or payment_pending (often confused), Other…, Accept, Edit answer, Reject and Skip, each with its key">

| Step | Where | Who |
|---|---|---|
| Rate or correct an answer | **Playground**, or `POST /v1/feedback` from an app | Any role; an API key that covers the model |
| Label rows without answers | **Feedback › Label rows** ([Labelling](labelling.md)) | Builder |
| Review | **Feedback** | Builder |
| Train on accepted feedback | The model's **Train** page | Builder |

## Rate or correct an answer in the Playground

1. Open **Playground** and pick a custom model, or **Use › Playground** on the model.
2. Under an answer, click the thumbs-up (**Right answer**) or thumbs-down (**Wrong answer**).
3. To give the right answer, click **Correct it**. For a label model, click one of the
   [suggested labels](#suggested-labels), press 1, 2 or 3, or search them all with **Other…** (O). For any other
   model, type the answer and click **Send correction**.

A correction counts as a thumbs-down. "Correction sent for review" confirms it. Rating the same answer again replaces
your own feedback still waiting for review; feedback from others or from apps stays beside it.

Through `POST /api/models/{name}/feedback`, only people who may read kept requests (Builders and Admins, and for a
model that answers from documents in access groups only those who read every one of them) rate an app's kept answer
by its response ID alone. Others send the input and the answer they rate, and get 422 when either is blank.

## Send feedback from an app

Apps send ratings and corrections with `POST /v1/feedback` and the `id` of the answer they received
([Send feedback on an answer](../api/chat-completions.md#send-feedback-on-an-answer)). The model's **Use › Connect**
dialog has a ready call under "Rate answers from your app; corrections become training data".

- The app sends the user's message as `input`, unless the model keeps request inputs and answers. The switch is
  **Keep request inputs and answers** on the model's **Settings** tab
  ([Request logs](../operate/policies.md#request-logs)).
- **Monitoring › Requests** marks rated requests in its **Feedback** column; a request's details list its feedback,
  with **Open review** for Builders.

:::caution
Through a standalone gateway, feedback sent while the coordinator is unreachable gets a 503 and is not stored: send
it again.
:::

## Review feedback

1. Open **Feedback**. **To review** comes first; filter by **Model**, **Status** and **Assigned to**, or search the
   inputs, answers and comments.
2. Click a row, or **Review next**, to open **Review feedback**: the input, the model's answer marked right or wrong,
   the suggested answer, the sender's comment, who sent it, which version answered, and other feedback on the same
   input.
3. Decide with a button or its key. The next item opens; Esc returns to the list.

| Action | Key | Does |
|---|---|---|
| **Accept as** a suggested label | 1, 2, 3 | Label models: accepts that label ([Suggested labels](#suggested-labels)) |
| **Other…** | O | Label models: search every label; the one you pick is accepted |
| **Accept** | A | Takes the suggested answer as right |
| **Edit answer** | E | Opens **Right answer** (with **Pick a known answer** for label models); **Accept edited answer** saves it |
| **Reject** | R | Keeps the feedback out of training data |
| **Skip** | S | Leaves it to review and opens the next |
| **Previous** | K | Goes back one |

The suggested answer is the correction when there is one, or the model's own answer when it was marked right. An
accepted or rejected item can be opened and decided again. Keys work while the cursor is not in a text field.

**To review** puts first what needs a person most:

| Note | Means |
|---|---|
| People disagree | Feedback on the same input points to different answers |
| Answers disagree | A reference model labelled the row and its answers differed ([Labelling](labelling.md)) |
| No right answer given | Marked wrong without a correction |

**Assign to me** puts your name on an item and **Unassign** takes it off; **Assigned to › Me** or **No one** filters
the list. Assignment only says who is looking: any Builder can still review. Decisions and assignments are in the
[audit log](../operate/audit.md) and the model's **Activity** tab.

### Suggested labels

For a label model, a reviewer confirms a label rather than hunting for one among dozens. **Accept as** shows up to
three, on keys 1, 2 and 3, each with where it comes from:

| Note | The label |
|---|---|
| model | The model's own answer |
| reference | A reference model's answer for the same input, when one [labelled](labelling.md) it |
| often confused | The label the latest evaluation most often mixes up with the model's answer, from its confusion counts. Without a model's answer, the reference model's answer is used |

A label from two places shows once, as "model, reference". Without a scored evaluation there is no "often confused".
When none of these is a label, one is still shown: the answer sent with the feedback ("suggested"), else the label
most common in the latest evaluation ("most common"), else the first label. **Other…** (O) searches every label, so a
model with 150 labels takes a few letters.

The same suggestions appear in the Playground under **Correct it** and **Save as test example**, and on a failure mode
([Failure modes](monitoring.md#failure-modes)). The reference model's answer shows only to Builders.
`POST /api/models/{name}/suggested-labels` returns the list; each item of `GET /api/feedback/{feedback_id}` carries it
as `suggested_labels`.

## Save a test example

A test example is a conversation with the answer it should get, kept for scoring and never trained on. Use one for an
answer the model must keep getting right.

1. In the Playground, click **Save as test example** under an answer, or **…** in the page header for the whole chat.
2. Check **Expected answer**: it starts as the model's answer. For a label model, pick a suggested label or search
   them with **Other…**.
3. Click **Save test example**.

It joins the model's golden set: every version is scored on it, and no version trained from now on trains on it. Only
plain messages can be saved, without tool calls. The model's **Evaluation** tab lists them under **Test examples**,
where **Add test examples** adds more by hand, from a file or from the dataset
([The golden set](evaluation.md#the-golden-set)).

## Train the next version

Accepted feedback is added to the data of every run you start afterwards.

1. On **Feedback**, a line per model counts what no version has trained on, such as "Support triage: 12 accepted
   answers since v1", with **Train v2**. **Train** in the model's header opens the same page.
2. The **Data** row on the Train page says "This run adds 12 accepted feedback rows to" the dataset version.
3. Start the run ([Start a run](training.md#start-a-run)).

- An accepted answer for an input the dataset already has replaces that row's answer. The count leaves out answers
  the dataset already agrees with.
- When several accepted answers share an input, the one reviewed last wins.
- The new version is scored on the held-out rows and test examples, and compared with the live one. Deploy it when it
  meets the [deploy rule](evaluation.md#the-deploy-rule).

The model's **Overview** shows **Feedback waiting**: how many items are to review and how many are accepted.
