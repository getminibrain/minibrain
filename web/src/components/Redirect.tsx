import { type RouteComponent, useParams, useRouter, useRouterState } from "@tanstack/react-router";
import { useEffect } from "react";
import { type Role, usePerson } from "~/api/authQueries";
import { decoded } from "~/lib/scrollToHash";

type Params = Record<string, string | undefined>;

export function Redirect({ to }: { to: string }) {
    const router = useRouter();
    useEffect(() => {
        router.history.replace(to);
    }, [router, to]);
    return null;
}

export function redirectTo(target: (params: Params) => string): RouteComponent {
    return function RedirectRoute() {
        const params = useParams({ strict: false }) as Params;
        return <Redirect to={target(params)} />;
    };
}

export function redirectByAnchor(
    target: (anchor: string, role: Role | null | undefined) => string,
): RouteComponent {
    return function AnchorRedirect() {
        const hash = useRouterState({ select: (state) => state.location.hash });
        const role = usePerson()?.role;
        return <Redirect to={target(decoded(hash), role)} />;
    };
}
