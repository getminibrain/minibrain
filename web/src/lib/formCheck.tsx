import { useCallback, useState } from "react";

export const MIN_PASSWORD = 12;

const EMAIL_SHAPE = /^[^\s@]+@[^\s@]+$/;

type Problem = string | null | undefined | false;

export function filled(value: string, message: string): Problem {
    return value.trim() ? null : message;
}

export function emailProblem(value: string, empty = "Enter your email"): Problem {
    if (!value.trim()) {
        return empty;
    }
    return EMAIL_SHAPE.test(value.trim()) ? null : "Enter an email like name@example.com";
}

export function newPasswordProblem(value: string): Problem {
    if (!value) {
        return "Enter a password";
    }
    return value.length < MIN_PASSWORD ? `At least ${MIN_PASSWORD} characters` : null;
}

export function repeatProblem(value: string, password: string): Problem {
    if (!value) {
        return "Enter the password again";
    }
    return value === password ? null : "Passwords do not match";
}

function messageId(id: string): string {
    return `${id}-problem`;
}

export function blockNativeBubbles(): void {
    document.addEventListener("invalid", (event) => event.preventDefault(), true);
}

export function useFormCheck(problems: Record<string, Problem>) {
    const [tried, setTried] = useState(false);
    const reset = useCallback(() => setTried(false), []);
    const shown = (id: string, early: boolean): string | null =>
        ((tried || early) && problems[id]) || null;
    return {
        error(id: string, early = false) {
            const text = shown(id, early);
            return text ? <span id={messageId(id)}>{text}</span> : undefined;
        },
        input(id: string, early = false) {
            const invalid = shown(id, early) !== null;
            return {
                "aria-invalid": invalid || undefined,
                "aria-describedby": invalid ? messageId(id) : undefined,
            };
        },
        passes(): boolean {
            setTried(true);
            const first = Object.keys(problems).find((id) => problems[id]);
            if (first !== undefined) {
                document.getElementById(first)?.focus();
            }
            return first === undefined;
        },
        reset,
    };
}
