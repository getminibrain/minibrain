import {
    Button,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
} from "obp-ui";
import { useEffect, useState, useSyncExternalStore } from "react";
import { checkSignedIn, idleEndsAt, lastActivity, onIdleEnd, stayActive } from "~/api/client";

const WARN_MS = 60_000;
const QUIET_MS = 30_000;
const TICK_MS = 1_000;
const LONGEST_SLEEP_MS = 3_600_000;

function secondsLeft(endsAt: number, now: number): number {
    return Math.max(0, Math.ceil((endsAt - now) / 1000));
}

function useNow(endsAt: number | null): number {
    const [now, setNow] = useState(() => Date.now());
    const near = endsAt !== null && endsAt - now <= WARN_MS + TICK_MS;
    useEffect(() => {
        if (endsAt === null) {
            return;
        }
        if (!near) {
            const timer = window.setTimeout(
                () => setNow(Date.now()),
                Math.min(endsAt - WARN_MS - Date.now(), LONGEST_SLEEP_MS),
            );
            return () => window.clearTimeout(timer);
        }
        const timer = window.setInterval(() => setNow(Date.now()), TICK_MS);
        return () => window.clearInterval(timer);
    }, [endsAt, near]);
    return now;
}

export function IdleWarning() {
    const endsAt = useSyncExternalStore(onIdleEnd, idleEndsAt, () => null);
    const now = useNow(endsAt);
    const ended = endsAt !== null && endsAt <= now;
    useEffect(() => {
        if (ended) {
            void checkSignedIn();
        }
    }, [ended]);
    const warned = endsAt !== null && !ended && endsAt - now <= WARN_MS;
    const open = warned && now - lastActivity() >= QUIET_MS;
    return (
        <Dialog
            open={open}
            onOpenChange={(next) => {
                if (!next) {
                    void stayActive();
                }
            }}
        >
            <DialogContent className="sm:max-w-md">
                <DialogHeader>
                    <DialogTitle>Still there?</DialogTitle>
                    <DialogDescription>
                        {`Nothing has happened here for a while, so you will be signed out in ${secondsLeft(endsAt ?? now, now)} seconds.`}
                    </DialogDescription>
                </DialogHeader>
                <DialogFooter>
                    <Button onClick={() => void stayActive()}>Stay signed in</Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}
