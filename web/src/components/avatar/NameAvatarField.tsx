import { IconDice5 } from "@tabler/icons-react";
import { Button, Input, Kbd, Tooltip, TooltipContent, TooltipTrigger } from "obp-ui";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { generateName } from "~/lib/avatarNames";
import { PickerDialog, isTyping } from "./AvatarPicker";
import { AvatarTile } from "./AvatarTile";
import "./avatarPicker.css";
import { type AvatarChoice, TWO_LETTERS, randomTone, sameChoice } from "./avatarSvg";

export type Identity = { name: string; avatar: AvatarChoice };

type NameTaken = (name: string) => boolean;

export function newIdentity(taken: NameTaken): Identity {
    return {
        name: generateName(taken),
        avatar: { style: "initials", seed: TWO_LETTERS, tone: randomTone() },
    };
}

const SHUFFLE = "Shuffle the name";

export function NameAvatarField({
    id,
    value,
    onChange,
    taken,
    error,
    children,
}: {
    id: string;
    value: Identity;
    onChange: (next: Identity) => void;
    taken: NameTaken;
    error?: string;
    children?: ReactNode;
}) {
    const [picking, setPicking] = useState(false);
    const [dealt, setDealt] = useState(0);
    const display = value.name.trim() || "Untitled model";
    const latest = useRef({ value, taken, onChange });
    latest.current = { value, taken, onChange };
    const shuffle = () => {
        const { value: current, taken: isTaken, onChange: emit } = latest.current;
        const previous = current.name.trim().toLowerCase();
        emit({
            name: generateName((name) => isTaken(name) || name.toLowerCase() === previous),
            avatar: current.avatar,
        });
        setDealt((count) => count + 1);
    };
    const shuffleRef = useRef(shuffle);
    shuffleRef.current = shuffle;
    useEffect(() => {
        if (picking) {
            return;
        }
        const onKey = (event: KeyboardEvent) => {
            if (
                event.key.toLowerCase() === "r" &&
                !event.metaKey &&
                !event.ctrlKey &&
                !event.altKey &&
                !isTyping(event.target) &&
                !document.querySelector("[role=dialog]")
            ) {
                event.preventDefault();
                shuffleRef.current();
            }
        };
        window.addEventListener("keydown", onKey);
        return () => window.removeEventListener("keydown", onKey);
    }, [picking]);
    const applyAvatar = (avatar: AvatarChoice) => {
        if (sameChoice(avatar, value.avatar)) {
            return;
        }
        onChange({ ...value, avatar });
    };
    return (
        <div className="flex items-start gap-2">
            <Tooltip>
                <TooltipTrigger asChild>
                    <button
                        type="button"
                        aria-label="Change avatar"
                        aria-haspopup="dialog"
                        onClick={() => setPicking(true)}
                        className="shrink-0 rounded-md outline-none hover:ring-1 hover:ring-input focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 focus-visible:ring-offset-background"
                    >
                        <AvatarTile
                            key={`avatar-${dealt}`}
                            choice={value.avatar}
                            name={display}
                            size="md"
                            className="avatar-fade"
                        />
                    </button>
                </TooltipTrigger>
                <TooltipContent>Change avatar</TooltipContent>
            </Tooltip>
            <div className="flex min-w-0 flex-1 flex-col gap-1.5">
                <div className="relative">
                    <Input
                        key={`name-${dealt}`}
                        id={id}
                        required
                        value={value.name}
                        autoComplete="off"
                        spellCheck={false}
                        aria-invalid={Boolean(error)}
                        onChange={(event) => onChange({ ...value, name: event.target.value })}
                        className="avatar-fade pr-8"
                    />
                    <Tooltip>
                        <TooltipTrigger asChild>
                            <Button
                                type="button"
                                variant="ghost"
                                size="icon-xs"
                                aria-label={SHUFFLE}
                                onClick={shuffle}
                                className="absolute top-1 right-1 text-muted-foreground"
                            >
                                <IconDice5 aria-hidden="true" className="size-4" />
                            </Button>
                        </TooltipTrigger>
                        <TooltipContent>
                            <span className="flex items-center gap-2">
                                {SHUFFLE}
                                <Kbd>R</Kbd>
                            </span>
                        </TooltipContent>
                    </Tooltip>
                </div>
                {error && <p className="text-sm text-destructive">{error}</p>}
                {children}
            </div>
            <PickerDialog
                open={picking}
                onOpenChange={setPicking}
                name={display}
                value={value.avatar}
                onUse={applyAvatar}
            />
        </div>
    );
}
