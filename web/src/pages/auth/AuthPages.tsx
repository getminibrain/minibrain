import {
    Button,
    Card,
    CardContent,
    CardDescription,
    CardFooter,
    CardHeader,
    CardTitle,
    CodeBlock,
    Collapsible,
    CollapsibleContent,
    CollapsibleTrigger,
    Field,
    FieldGroup,
    InfoTip,
    Input,
} from "obp-ui";
import { type FormEvent, type ReactNode, useState } from "react";
import {
    type SessionInfo,
    useSetPassword,
    useSetup,
    useSignIn,
    useSignOut,
} from "~/api/authQueries";
import { signOutReason } from "~/api/client";
import { ErrorLine } from "~/components/Section";
import { BrandLockup } from "~/components/brand/BrandMark";
import { ACCOUNT_PATH, DOCS_URL } from "~/components/navigation";

const MIN_PASSWORD = 12;
const FIRST_ADMIN_DOCS = `${DOCS_URL}/install/first-admin#use-the-setup-link`;
const RECOVER_ACCESS_DOCS = `${DOCS_URL}/install/first-admin#recover-access`;
const USAGE_STATISTICS_DOCS = `${DOCS_URL}/observability/usage-statistics`;

function DocsLink({
    href,
    quiet,
    children,
}: {
    href: string;
    quiet?: boolean;
    children: ReactNode;
}) {
    return (
        <a
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            className={
                quiet
                    ? "underline-offset-2 hover:text-foreground hover:underline"
                    : "text-primary hover:underline"
            }
        >
            {children}
        </a>
    );
}

function AuthFrame({
    title,
    description,
    children,
    footer,
    note,
}: {
    title: string;
    description?: ReactNode;
    children: ReactNode;
    footer?: ReactNode;
    note?: ReactNode;
}) {
    return (
        <main className="flex min-h-dvh flex-col bg-background px-4">
            <div className="flex flex-1 flex-col items-center justify-center pt-8 pb-[10vh]">
                <div className="flex w-full max-w-sm flex-col gap-panel">
                    <BrandLockup large className="self-center" />
                    <Card>
                        <CardHeader>
                            <CardTitle>
                                <h1 className="text-xl font-semibold">{title}</h1>
                            </CardTitle>
                            {description && <CardDescription>{description}</CardDescription>}
                        </CardHeader>
                        <CardContent>{children}</CardContent>
                        {footer && (
                            <CardFooter className="border-t text-base text-muted-foreground">
                                {footer}
                            </CardFooter>
                        )}
                    </Card>
                </div>
            </div>
            {note && (
                <footer className="py-4 text-center text-base text-muted-foreground/70">
                    {note}
                </footer>
            )}
        </main>
    );
}

function InsecureNotice() {
    if (typeof window === "undefined" || window.isSecureContext) {
        return null;
    }
    return (
        <p className="rounded-md border border-warning/40 bg-warning-soft px-3 py-2">
            This page is not served over HTTPS, so your browser will not keep you signed in. Put
            minibrain behind TLS, or open it on this machine at localhost.
        </p>
    );
}

function PasswordFields({
    password,
    again,
    onPassword,
    onAgain,
}: {
    password: string;
    again: string;
    onPassword: (value: string) => void;
    onAgain: (value: string) => void;
}) {
    const mismatch = again.length > 0 && again !== password;
    return (
        <>
            <Field id="password" label="Password" hint={`At least ${MIN_PASSWORD} characters.`}>
                <Input
                    id="password"
                    type="password"
                    autoComplete="new-password"
                    value={password}
                    onChange={(event) => onPassword(event.target.value)}
                    minLength={MIN_PASSWORD}
                    required
                />
            </Field>
            <Field
                id="password-again"
                label="Password again"
                error={mismatch ? "The passwords do not match" : undefined}
            >
                <Input
                    id="password-again"
                    type="password"
                    autoComplete="new-password"
                    value={again}
                    onChange={(event) => onAgain(event.target.value)}
                    required
                />
            </Field>
        </>
    );
}

function ssoHref(): string {
    const here =
        typeof window === "undefined" ? "/" : window.location.pathname + window.location.search;
    const next = here.startsWith("/reset-password")
        ? "/"
        : here.replace(/[?&]sign_in_error=[^&]*/, "");
    return `/api/auth/oidc/start?next=${encodeURIComponent(next || "/")}`;
}

const SSO_ERRORS: Record<string, string> = {
    not_set_up: "Single sign-on is not set up on this install.",
    unreachable: "Could not reach the identity provider. Try again later.",
    misconfigured:
        "The identity provider's settings do not match this install. Ask an admin to check single sign-on.",
    expired: "The sign-in took too long or started in another browser. Try again.",
    mismatch: "The sign-in response does not match the request. Try again.",
    no_code: "The identity provider sent no sign-in code. Try again.",
    denied: "The identity provider denied the sign-in.",
    sign_in_there: "Sign in at the identity provider first, then try again.",
    unavailable: "The identity provider is unavailable right now. Try again later.",
    refused: "The identity provider refused the sign-in.",
    unverified:
        "The identity provider's answer did not verify. Ask an admin to check single sign-on.",
    turned_off: "This account is turned off. Ask an admin to turn it back on.",
};

const SSO_FAILED = "Single sign-on did not finish. Try again.";

function ssoError(): string | null {
    const query = typeof window === "undefined" ? "" : window.location.search;
    const code = new URLSearchParams(query).get("sign_in_error");
    if (code === null) {
        return null;
    }
    return Object.hasOwn(SSO_ERRORS, code) ? SSO_ERRORS[code] : SSO_FAILED;
}

function SingleSignOn({ label, divider }: { label: string; divider: string }) {
    const error = ssoError();
    return (
        <div className="flex flex-col gap-4">
            {error && <p className="text-destructive">{error}</p>}
            <Button asChild>
                <a href={ssoHref()}>{`Sign in with ${label}`}</a>
            </Button>
            <div className="flex items-center gap-3 text-sm text-muted-foreground">
                <span className="h-px flex-1 bg-border" />
                {divider}
                <span className="h-px flex-1 bg-border" />
            </div>
        </div>
    );
}

export function SignInPage({ session }: { session?: SessionInfo }) {
    const signIn = useSignIn();
    const [reason] = useState(signOutReason);
    const sso = session?.methods.oidc;
    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    const submit = (event: FormEvent) => {
        event.preventDefault();
        signIn.mutate({ email, password });
    };
    return (
        <AuthFrame
            title="Sign in"
            footer={
                <span>
                    Forgot your password? Ask an admin for a reset link. Admins{" "}
                    <DocsLink href={RECOVER_ACCESS_DOCS}>reset theirs on the server</DocsLink>.
                </span>
            }
            note={
                session?.usage_statistics && (
                    <>
                        minibrain sends anonymous usage counts, and you can turn them off.{" "}
                        <DocsLink href={USAGE_STATISTICS_DOCS} quiet>
                            Learn more
                        </DocsLink>
                    </>
                )
            }
        >
            <form onSubmit={submit}>
                <FieldGroup>
                    <InsecureNotice />
                    {reason && (
                        <p className="rounded-md border bg-secondary px-3 py-2">
                            {`${reason} Sign in again to carry on where you were.`}
                        </p>
                    )}
                    {sso && <SingleSignOn label={sso} divider="or with a password" />}
                    <Field id="email" label="Email">
                        <Input
                            id="email"
                            type="email"
                            autoComplete="username"
                            value={email}
                            onChange={(event) => setEmail(event.target.value)}
                            required
                            autoFocus={!sso}
                        />
                    </Field>
                    <Field id="password" label="Password">
                        <Input
                            id="password"
                            type="password"
                            autoComplete="current-password"
                            value={password}
                            onChange={(event) => setPassword(event.target.value)}
                            required
                        />
                    </Field>
                    <ErrorLine error={signIn.error} />
                    <Button
                        type="submit"
                        variant={sso ? "outline" : "default"}
                        disabled={signIn.isPending}
                    >
                        {signIn.isPending ? "Signing in…" : "Sign in"}
                    </Button>
                </FieldGroup>
            </form>
        </AuthFrame>
    );
}

const SETUP_TOKEN_INFO =
    "A one-time code minibrain prints in its log the first time it starts. It proves you run this server, so nobody else who can reach it creates the admin first. It works once; run minibrain admin setup-link on the server for a new one.";

function tokenFromQuery(): string {
    const query = typeof window === "undefined" ? "" : window.location.search;
    return new URLSearchParams(query).get("token")?.trim() ?? "";
}

function AdminForm({ linkToken }: { linkToken: string }) {
    const setup = useSetup();
    const [token, setToken] = useState(linkToken);
    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    const [again, setAgain] = useState("");
    const submit = (event: FormEvent) => {
        event.preventDefault();
        if (password === again) {
            setup.mutate({ token: token.trim(), email, password });
        }
    };
    return (
        <form onSubmit={submit}>
            <FieldGroup>
                {!linkToken && (
                    <Field
                        id="setup-token"
                        label={
                            <span className="flex items-center gap-1.5">
                                Setup token
                                <InfoTip label="What is the setup token?">
                                    {SETUP_TOKEN_INFO}
                                </InfoTip>
                            </span>
                        }
                        hint="The part after token= in the setup link."
                    >
                        <Input
                            id="setup-token"
                            className="font-mono"
                            autoComplete="off"
                            spellCheck={false}
                            value={token}
                            onChange={(event) => setToken(event.target.value)}
                            required
                            autoFocus
                        />
                    </Field>
                )}
                <Field id="admin-email" label="Email">
                    <Input
                        id="admin-email"
                        type="email"
                        autoComplete="username"
                        value={email}
                        onChange={(event) => setEmail(event.target.value)}
                        required
                        autoFocus={Boolean(linkToken)}
                    />
                </Field>
                <PasswordFields
                    password={password}
                    again={again}
                    onPassword={setPassword}
                    onAgain={setAgain}
                />
                <ErrorLine error={setup.error} />
                <Button
                    type="submit"
                    className="w-fit"
                    disabled={setup.isPending || password !== again}
                >
                    {setup.isPending ? "Creating…" : "Create admin account"}
                </Button>
            </FieldGroup>
        </form>
    );
}

function LostLink() {
    return (
        <Collapsible className="flex w-full flex-col gap-2">
            <CollapsibleTrigger className="self-start text-sm font-normal text-muted-foreground">
                Lost the link?
            </CollapsibleTrigger>
            <CollapsibleContent className="flex flex-col gap-2">
                <span>Run this on the server for a new one:</span>
                <CodeBlock
                    code="minibrain admin setup-link"
                    language="bash"
                    copyLabel="Copy the command"
                />
                <span>
                    Running in Docker or Compose?{" "}
                    <DocsLink href={FIRST_ADMIN_DOCS}>See the docs</DocsLink> for its command.
                </span>
            </CollapsibleContent>
        </Collapsible>
    );
}

export function SetupPage() {
    const [linkToken] = useState(tokenFromQuery);
    return (
        <AuthFrame
            title="Welcome"
            description={
                linkToken
                    ? "Create the admin account to get started."
                    : "Create the admin account to get started, with the setup token minibrain printed in its log when it started."
            }
            footer={<LostLink />}
        >
            <div className="flex flex-col gap-5">
                <InsecureNotice />
                <AdminForm linkToken={linkToken} />
            </div>
        </AuthFrame>
    );
}

function tokenFromHash(): string {
    const hash = typeof window === "undefined" ? "" : window.location.hash;
    return new URLSearchParams(hash.replace(/^#/, "")).get("token") ?? "";
}

export function SetPasswordPage({ onDone }: { onDone: () => void }) {
    const setPassword = useSetPassword();
    const [token] = useState(tokenFromHash);
    const [password, setPasswordValue] = useState("");
    const [again, setAgain] = useState("");
    const submit = (event: FormEvent) => {
        event.preventDefault();
        if (password === again) {
            setPassword.mutate({ token, password }, { onSuccess: onDone });
        }
    };
    if (!token) {
        return (
            <AuthFrame title="Choose a password">
                <p className="text-base">
                    This link is incomplete. Open the full link the admin sent you, or ask for a new
                    one.
                </p>
            </AuthFrame>
        );
    }
    return (
        <AuthFrame
            title="Choose a password"
            description="This link works once. After you save, you are signed in."
        >
            <form onSubmit={submit}>
                <FieldGroup>
                    <InsecureNotice />
                    <PasswordFields
                        password={password}
                        again={again}
                        onPassword={setPasswordValue}
                        onAgain={setAgain}
                    />
                    <ErrorLine error={setPassword.error} />
                    <Button type="submit" disabled={setPassword.isPending || password !== again}>
                        {setPassword.isPending ? "Saving…" : "Save password"}
                    </Button>
                </FieldGroup>
            </form>
        </AuthFrame>
    );
}

export function NoAccessPage({ session }: { session: SessionInfo }) {
    const signOut = useSignOut();
    const person = session.person;
    return (
        <AuthFrame
            title="Ask an admin for access"
            description={`You are signed in as ${person?.email ?? person?.name ?? "someone"}, but you do not have a role in minibrain yet.`}
        >
            <div className="flex flex-col gap-4">
                <p className="text-base">
                    An admin can give you one under Settings, Accounts. Then reload this page.
                </p>
                <div className="flex flex-wrap gap-3">
                    <Button asChild variant="outline">
                        <a href={ACCOUNT_PATH}>Your account</a>
                    </Button>
                    <Button
                        variant="outline"
                        onClick={() => signOut.mutate()}
                        disabled={signOut.isPending}
                    >
                        Sign out
                    </Button>
                </div>
            </div>
        </AuthFrame>
    );
}
