import {
    IconArrowLeft,
    IconBook,
    IconHelp,
    IconInfoCircle,
    IconLogout,
    IconMessageDots,
    IconSettings,
    IconSparkles,
    IconSunMoon,
} from "@tabler/icons-react";
import { Navigate, Outlet, useRouter, useRouterState } from "@tanstack/react-router";
import { Badge, ToastProvider, type UILinkProps, UIProvider } from "obp-ui";
import {
    AccountAvatar,
    AccountButton,
    AccountMenu,
    AccountMenuHeader,
    type AccountMenuItem,
    AppShell,
    NavItem,
    Rail,
    SectionLabel,
} from "obp-ui/shell";
import { type MouseEvent, type ReactNode, useEffect, useState } from "react";
import { usePerson, useSession, useSignOut } from "~/api/authQueries";
import { FEEDBACK_LABEL, FeedbackDialog } from "~/components/FeedbackDialog";
import { IdleWarning } from "~/components/IdleWarning";
import { CollapsedNotificationBell, NotificationBell } from "~/components/Notifications";
import { SettingsSearch } from "~/components/SettingsSearch";
import { WhatsNewDialog } from "~/components/WhatsNewDialog";
import { BrandLockup, BrandMark } from "~/components/brand/BrandMark";
import { TeardownToasts } from "~/components/models/TeardownToasts";
import {
    ACCOUNT_PATH,
    DOCS_URL,
    WHATS_NEW_HASH,
    isSettingsPath,
    isUnder,
    openWithoutRole,
    sectionsFor,
    settingsSectionsFor,
} from "~/components/navigation";
import { ROLE_LABELS, initialOf } from "~/lib/access";
import { appPageToReturnTo, rememberAppPage } from "~/lib/lastAppPage";
import { API_REFERENCE_PATH } from "~/lib/modelLinks";
import {
    NoAccessPage,
    SessionUnknownPage,
    SetPasswordPage,
    SetupPage,
    SignInPage,
} from "~/pages/auth/AuthPages";

const SECTION_LABEL = "pl-3.5 text-xs uppercase tracking-wide";

const SET_PASSWORD_PATH = "/reset-password";
const SETUP_PATH = "/setup";

function hereWith(hash: string, router: ReturnType<typeof useRouter>): string {
    const here = router.history.location;
    return `${here.pathname}${here.search}${hash}`;
}

function KitLink({ href, onClick, ...rest }: UILinkProps) {
    const router = useRouter();
    const follow = (event: MouseEvent<HTMLAnchorElement>) => {
        onClick?.(event);
        const modified = event.metaKey || event.ctrlKey || event.shiftKey || event.altKey;
        if (event.defaultPrevented || modified || event.button !== 0 || rest.target === "_blank") {
            return;
        }
        event.preventDefault();
        router.history.push(href.startsWith("#") ? hereWith(href, router) : href);
    };
    return <a href={href} onClick={follow} {...rest} />;
}

function Navigation({ pathname }: { pathname: string }) {
    const sections = sectionsFor(usePerson()?.role);
    return (
        <>
            {sections.map((section) => (
                <div key={section.label ?? section.items[0].path} className="flex flex-col">
                    {section.label && (
                        <SectionLabel tone="subtle" className={SECTION_LABEL}>
                            {section.label}
                        </SectionLabel>
                    )}
                    {section.items.map((entry) => (
                        <NavItem
                            key={entry.path}
                            icon={entry.icon}
                            label={entry.label}
                            href={entry.path}
                            active={isUnder(pathname, entry)}
                            iconStyle="plain"
                        />
                    ))}
                </div>
            ))}
        </>
    );
}

function SettingsNavigation({ pathname }: { pathname: string }) {
    const sections = settingsSectionsFor(usePerson()?.role);
    return (
        <>
            <SettingsSearch />
            <NavItem
                icon={IconArrowLeft}
                label="Back"
                href={appPageToReturnTo()}
                active={false}
                iconStyle="plain"
            />
            {sections.map((section) => (
                <div key={section.label} className="flex flex-col">
                    <SectionLabel tone="subtle" className={SECTION_LABEL}>
                        {section.label}
                    </SectionLabel>
                    {section.items.map((entry) => (
                        <NavItem
                            key={entry.path}
                            icon={entry.icon}
                            label={entry.label}
                            href={entry.path}
                            active={pathname === entry.path}
                            iconStyle="plain"
                        />
                    ))}
                </div>
            ))}
        </>
    );
}

function useWhatsNewOpen(): [boolean, (open: boolean) => void] {
    const router = useRouter();
    const open = useRouterState({ select: (state) => state.location.hash === WHATS_NEW_HASH });
    const change = (next: boolean) => {
        if (next && !open) {
            router.history.push(hereWith(`#${WHATS_NEW_HASH}`, router));
        } else if (!next && open) {
            router.history.replace(hereWith("", router));
        }
    };
    return [open, change];
}

function openInNewTab(url: string) {
    window.open(url, "_blank", "noopener,noreferrer");
}

function Account() {
    const session = useSession();
    const signOut = useSignOut();
    const [feedback, setFeedback] = useState(false);
    const [whatsNew, setWhatsNew] = useWhatsNewOpen();
    const person = session.data?.person;
    const version = session.data?.version;
    const signsOut = person != null && person.source !== "proxy";
    const name = person?.name || person?.email || "";
    const sub = person?.role ? ROLE_LABELS[person.role] : "No role";
    const items: AccountMenuItem[] = [
        { icon: <IconSettings />, label: "Settings", href: ACCOUNT_PATH },
        { kind: "theme", icon: <IconSunMoon />, label: "Theme" },
        ...(person?.role
            ? [
                  {
                      icon: <IconBook />,
                      label: "API reference",
                      href: API_REFERENCE_PATH,
                      separatorBefore: true,
                  },
              ]
            : []),
        {
            icon: <IconHelp />,
            label: "Docs",
            separatorBefore: !person?.role,
            onSelect: () => openInNewTab(DOCS_URL),
        },
        {
            icon: <IconSparkles />,
            label: <WhatsNewLabel version={version} />,
            onSelect: () => setWhatsNew(true),
        },
        ...(person?.role
            ? [
                  {
                      icon: <IconMessageDots />,
                      label: FEEDBACK_LABEL,
                      onSelect: () => setFeedback(true),
                  },
              ]
            : []),
        signsOut
            ? {
                  icon: <IconLogout />,
                  label: "Sign out",
                  separatorBefore: true,
                  disabled: signOut.isPending,
                  onSelect: () => signOut.mutate(),
              }
            : {
                  kind: "note",
                  icon: <IconInfoCircle />,
                  label: "Signed in through your organisation",
                  separatorBefore: true,
              },
    ];
    return (
        <>
            <AccountMenu
                trigger={
                    <AccountButton tone="muted" initial={initialOf(name)} name={name} sub={sub} />
                }
                header={
                    <AccountMenuHeader
                        avatar={<AccountAvatar tone="muted" initial={initialOf(name)} />}
                        name={name}
                        badge={<Badge variant="neutral">{sub}</Badge>}
                        detail={person?.name ? person.email : undefined}
                    />
                }
                items={items}
                spacing="comfortable"
            />
            <FeedbackDialog open={feedback} onOpenChange={setFeedback} />
            <WhatsNewDialog open={whatsNew} onOpenChange={setWhatsNew} version={version} />
        </>
    );
}

function WhatsNewLabel({ version }: { version: string | null | undefined }) {
    return (
        <span className="flex w-full items-center justify-between gap-3">
            What's new
            {version && <span className="text-sm text-faint tabular-nums">{`v${version}`}</span>}
        </span>
    );
}

function ShellRail({ footer, children }: { footer?: ReactNode; children?: ReactNode }) {
    return (
        <Rail
            brand={<BrandLockup className="ml-1" />}
            brandCollapsed={<BrandMark size={20} />}
            brandHref="/"
            brandLabel="Home"
            brandAside={<NotificationBell />}
            brandAsideAt="end"
            toggleIcon="panel"
            togglePlacement="header"
            footer={footer}
        >
            <CollapsedNotificationBell />
            {children}
        </Rail>
    );
}

function Gate({ pathname, children }: { pathname: string; children: ReactNode }) {
    const router = useRouter();
    const session = useSession();
    const info = session.data;
    if (pathname === SET_PASSWORD_PATH) {
        return <SetPasswordPage onDone={() => router.history.replace("/")} />;
    }
    if (session.isPending) {
        return null;
    }
    if (!info) {
        return <SessionUnknownPage error={session.error} onRetry={() => session.refetch()} />;
    }
    if (!info.person) {
        return info.setup ? <SetupPage /> : <SignInPage session={info} />;
    }
    if (info.person && pathname === SETUP_PATH) {
        return <Navigate to="/" replace />;
    }
    if (info.person.role == null && !openWithoutRole(pathname)) {
        return <NoAccessPage session={info} />;
    }
    return children;
}

export function Shell() {
    const router = useRouter();
    const pathname = useRouterState({ select: (state) => state.location.pathname });
    const href = useRouterState({ select: (state) => state.location.href });
    const settings = isSettingsPath(pathname);
    useEffect(() => {
        if (!settings) {
            rememberAppPage(href);
        }
    }, [settings, href]);
    const rail = (
        <ShellRail footer={<Account />}>
            {settings ? (
                <SettingsNavigation pathname={pathname} />
            ) : (
                <Navigation pathname={pathname} />
            )}
        </ShellRail>
    );
    return (
        <UIProvider
            Link={KitLink}
            navigate={(href) => router.history.push(href)}
            pathname={pathname}
            paths={{ home: () => "/", settings: () => ACCOUNT_PATH }}
        >
            <ToastProvider>
                <Gate pathname={pathname}>
                    <AppShell rail={rail}>
                        <Outlet />
                    </AppShell>
                    <TeardownToasts />
                    <IdleWarning />
                </Gate>
            </ToastProvider>
        </UIProvider>
    );
}
