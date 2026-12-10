import { IconSend } from "@tabler/icons-react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
    Button,
    CheckboxField,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    Input,
    Label,
    RadioGroup,
    RadioGroupItem,
    Textarea,
    useToast,
} from "obp-ui";
import { type FormEvent, useState } from "react";
import { api, succeed, unwrap } from "~/api/client";
import type { components } from "~/api/schema";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
import { SkeletonFields } from "~/components/Skeletons";
import { count } from "~/lib/format";

type Kind = components["schemas"]["ProductFeedbackRequest"]["kind"];
type Info = components["schemas"]["ProductFeedbackInfo"];

const MAX_TEXT = 4000;
const MAX_ROLE = 200;
const TITLE = "Request a feature or report a problem";
const SENT = "Sent. Thank you — we read every one.";
const KINDS: { key: Kind; label: string }[] = [
    { key: "feature", label: "Feature request" },
    { key: "problem", label: "Problem" },
];

function useFeedbackInfo(open: boolean) {
    return useQuery({
        queryKey: ["product-feedback"],
        queryFn: () => unwrap(api.GET("/api/product-feedback")),
        enabled: open,
    });
}

function Elsewhere({ info }: { info: Info }) {
    return (
        <div className="flex flex-col gap-3">
            <p>{`This install does not send messages out: ${info.reason ?? "the network policy blocks it"}.`}</p>
            <p>
                {"Write to "}
                <a
                    href={`mailto:${info.contact_email}`}
                    className="font-mono text-primary hover:underline"
                >
                    {info.contact_email}
                </a>
                {", or start a discussion on "}
                <a
                    href={info.discussions}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-primary hover:underline"
                >
                    GitHub Discussions
                </a>
                .
            </p>
        </div>
    );
}

function KindChoice({ value, onChange }: { value: Kind; onChange: (kind: Kind) => void }) {
    return (
        <RadioGroup
            value={value}
            onValueChange={(next) => onChange(next as Kind)}
            aria-label="Kind"
            className="flex flex-wrap gap-6"
        >
            {KINDS.map((kind) => (
                <Label
                    key={kind.key}
                    htmlFor={`feedback-${kind.key}`}
                    className="flex cursor-pointer items-center gap-2 font-normal"
                >
                    <RadioGroupItem value={kind.key} id={`feedback-${kind.key}`} />
                    {kind.label}
                </Label>
            ))}
        </RadioGroup>
    );
}

function FeedbackForm({ info, onDone }: { info: Info; onDone: () => void }) {
    const toast = useToast();
    const [kind, setKind] = useState<Kind>("feature");
    const [text, setText] = useState("");
    const [reply, setReply] = useState(false);
    const [role, setRole] = useState("");
    const send = useMutation({
        mutationFn: () =>
            succeed(
                api.POST("/api/product-feedback", {
                    body: {
                        kind,
                        text,
                        reply: reply && Boolean(info.email),
                        role: role.trim() || null,
                    },
                }),
            ),
        onSuccess: () => {
            toast({ title: SENT, tone: "success" });
            onDone();
        },
    });
    const submit = (event: FormEvent) => {
        event.preventDefault();
        if (text.trim()) {
            send.mutate();
        }
    };
    return (
        <form noValidate onSubmit={submit} className="flex flex-col gap-6">
            <FormRows labels="narrow">
                <FormRow>
                    <KindChoice value={kind} onChange={setKind} />
                </FormRow>
                <FormRow id="feedback-text" label="What are you trying to do?" align="start">
                    <FormControl
                        width="full"
                        hint={`${count(text.length)} of ${count(MAX_TEXT)} characters`}
                    >
                        <Textarea
                            id="feedback-text"
                            rows={7}
                            maxLength={MAX_TEXT}
                            value={text}
                            required
                            onChange={(event) => setText(event.target.value)}
                        />
                    </FormControl>
                </FormRow>
                <FormRow id="feedback-role" label="Your role or company" align="start">
                    <FormControl width="full" hint="Optional.">
                        <Input
                            id="feedback-role"
                            maxLength={MAX_ROLE}
                            value={role}
                            onChange={(event) => setRole(event.target.value)}
                        />
                    </FormControl>
                </FormRow>
                {info.email && (
                    <FormRow>
                        <CheckboxField
                            id="feedback-reply"
                            label={`Reply to me at ${info.email}`}
                            description="Your email is sent only when this is ticked."
                            checked={reply}
                            onCheckedChange={(checked) => setReply(checked === true)}
                        />
                    </FormRow>
                )}
            </FormRows>
            <ErrorLine error={send.error} />
            <DialogFooter>
                <Button type="button" variant="outline" onClick={onDone}>
                    Cancel
                </Button>
                <Button type="submit" disabled={!text.trim()} loading={send.isPending}>
                    <IconSend />
                    Send
                </Button>
            </DialogFooter>
        </form>
    );
}

export function FeedbackDialog({
    open,
    onOpenChange,
}: {
    open: boolean;
    onOpenChange: (open: boolean) => void;
}) {
    const info = useFeedbackInfo(open);
    const close = () => onOpenChange(false);
    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-xl">
                <DialogHeader>
                    <DialogTitle>{TITLE}</DialogTitle>
                    <DialogDescription>
                        It goes to the people who build minibrain, with what you type here and your
                        minibrain version, nothing else.
                    </DialogDescription>
                </DialogHeader>
                {info.error ? (
                    <ErrorLine error={info.error} />
                ) : !info.data ? (
                    <SkeletonFields label="Loading the form" fields={["area", "input"]} />
                ) : info.data.can_send ? (
                    <FeedbackForm key={String(open)} info={info.data} onDone={close} />
                ) : (
                    <>
                        <Elsewhere info={info.data} />
                        <DialogFooter>
                            <Button variant="outline" onClick={close}>
                                Close
                            </Button>
                        </DialogFooter>
                    </>
                )}
            </DialogContent>
        </Dialog>
    );
}

export const FEEDBACK_LABEL = "Send feedback";
