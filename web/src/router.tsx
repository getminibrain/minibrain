import {
    type AnyRoute,
    type RouteComponent,
    createRootRoute,
    createRoute,
    createRouter,
    lazyRouteComponent,
} from "@tanstack/react-router";
import type { Role } from "./api/authQueries";
import { CrashPage, NotFoundPage } from "./components/ErrorState";
import { NeedsRole } from "./components/NeedsRole";
import { redirectByAnchor, redirectTo } from "./components/Redirect";
import { Shell } from "./components/Shell";
import { allows } from "./lib/access";
import {
    API_KEYS_PATH,
    API_REFERENCE_PATH,
    JOBS_PATH,
    MANAGEMENT_REFERENCE_PATH,
    modelPageHref,
} from "./lib/modelLinks";
import { NOTIFICATIONS_ANCHOR, OLD_SETTINGS_PATHS, SETTINGS_PATHS } from "./lib/settingsPaths";
import { ApiKeysPage } from "./pages/ApiKeysPage";
import { DataPage } from "./pages/DataPage";
import { EvaluationsPage } from "./pages/EvaluationsPage";
import { FeedbackPage } from "./pages/FeedbackPage";
import { HomePage } from "./pages/HomePage";
import { InfrastructurePage } from "./pages/InfrastructurePage";
import { DiscoverPage, ModelsPage } from "./pages/ModelsPage";
import { MonitorPage } from "./pages/MonitorPage";
import { PlaygroundPage } from "./pages/PlaygroundPage";
import { DatasetComparePage } from "./pages/data/ComparePage";
import { JobPage } from "./pages/jobs/JobPage";
import { JobsPage } from "./pages/jobs/JobsPage";
import { AddModelPage } from "./pages/models/AddModelPage";
import { DiscoverComparePage } from "./pages/models/DiscoverCompare";
import { ModelCardPage } from "./pages/models/ModelCardPage";
import {
    ModelComparePage,
    ModelPage,
    ModelVersionPage,
    OldModelLink,
} from "./pages/models/detail/ModelPage";
import { TrainPage } from "./pages/models/detail/train/TrainPage";
import { RebasePage } from "./pages/rebases/RebasePage";
import { RebasesPage } from "./pages/rebases/RebasesPage";
import { AccountsSettingsPage } from "./pages/settings/AccountsSettingsPage";
import { AuditLogPage } from "./pages/settings/AuditLogPage";
import { ComputeSettingsPage } from "./pages/settings/ComputeSettingsPage";
import { ConnectionsSettingsPage } from "./pages/settings/ConnectionsSettingsPage";
import { DataSettingsPage } from "./pages/settings/DataSettingsPage";
import { EncryptionSettingsPage } from "./pages/settings/EncryptionSettings";
import { InstallSettingsPage } from "./pages/settings/InstallSettingsPage";
import { ModelsSettingsPage } from "./pages/settings/ModelsSettingsPage";
import { NetworkSettingsPage } from "./pages/settings/NetworkSettingsPage";
import { ObservabilitySettingsPage } from "./pages/settings/ObservabilitySettingsPage";
import { ReferenceModelsSettingsPage } from "./pages/settings/ReferenceModelsSettingsPage";
import { RequestLogsSettingsPage } from "./pages/settings/RequestLogsSettingsPage";
import { SignInSettingsPage } from "./pages/settings/SignInSettingsPage";
import { StorageSettingsPage } from "./pages/settings/StorageSettingsPage";
import { PreferencesPage, ProfilePage } from "./pages/settings/YourAccountPage";
import {
    movedFromAccount,
    movedFromGeneral,
    movedFromSecurity,
} from "./pages/settings/settingsIndex";
import { TrainingItemPage, TrainingListPage } from "./pages/training/TrainingPages";

const rootRoute = createRootRoute({ component: Shell });

const ApiReferencePage = lazyRouteComponent(
    () => import("./pages/developers/ApiReferencePage"),
    "ApiReferencePage",
);

function globalPage(path: string, component: RouteComponent): AnyRoute {
    return createRoute({ getParentRoute: () => rootRoute, path, component });
}

function guarded(role: Role, Component: RouteComponent): RouteComponent {
    return function Guarded() {
        return (
            <NeedsRole role={role}>
                <Component />
            </NeedsRole>
        );
    };
}

const routeTree = rootRoute.addChildren([
    globalPage("/", HomePage),
    globalPage("/models", ModelsPage),
    globalPage("/discover", DiscoverPage),
    globalPage("/discover/compare", DiscoverComparePage),
    globalPage("/discover/$id", DiscoverPage),
    globalPage("/models/new", guarded("builder", AddModelPage)),
    globalPage("/models/base/$key", OldModelLink),
    globalPage("/models/custom/$slug", OldModelLink),
    globalPage("/models/custom/$slug/versions/$number/card", OldModelLink),
    globalPage("/models/$name", ModelPage),
    globalPage("/models/$name/compare", ModelComparePage),
    globalPage("/models/$name/train", guarded("builder", TrainPage)),
    globalPage("/models/$name/versions/$number", ModelVersionPage),
    globalPage("/models/$name/versions/$number/card", ModelCardPage),
    globalPage("/models/$name/$tab", ModelPage),
    globalPage("/rebases", RebasesPage),
    globalPage("/rebases/$id", RebasePage),
    globalPage("/playground", PlaygroundPage),
    globalPage("/data", guarded("builder", DataPage)),
    globalPage("/data/datasets/$slug/compare/$range", guarded("builder", DatasetComparePage)),
    globalPage("/data/$", guarded("builder", DataPage)),
    globalPage("/training", TrainingListPage),
    globalPage("/training/$id", TrainingItemPage),
    globalPage(JOBS_PATH, JobsPage),
    globalPage("/jobs/$id", JobPage),
    globalPage("/evaluations", EvaluationsPage),
    globalPage("/feedback", guarded("builder", FeedbackPage)),
    globalPage(
        "/deployments",
        redirectTo(() => "/models"),
    ),
    globalPage(
        "/deployments/$slug",
        redirectTo(({ slug }) => modelPageHref(slug ?? "", "api")),
    ),
    globalPage(
        "/pipelines",
        redirectTo(() => "/"),
    ),
    globalPage("/infrastructure", InfrastructurePage),
    globalPage("/infrastructure/machines", InfrastructurePage),
    globalPage("/infrastructure/storage", InfrastructurePage),
    globalPage("/infrastructure/setup", InfrastructurePage),
    globalPage(API_KEYS_PATH, guarded("builder", ApiKeysPage)),
    globalPage("/monitor", MonitorPage),
    globalPage(
        "/monitor/jobs",
        redirectTo(() => JOBS_PATH),
    ),
    globalPage("/monitor/requests", MonitorPage),
    globalPage(API_REFERENCE_PATH, ApiReferencePage),
    globalPage(MANAGEMENT_REFERENCE_PATH, ApiReferencePage),
    globalPage(SETTINGS_PATHS.profile, ProfilePage),
    globalPage(SETTINGS_PATHS.preferences, PreferencesPage),
    globalPage(SETTINGS_PATHS.compute, guarded("admin", ComputeSettingsPage)),
    globalPage(SETTINGS_PATHS.observability, guarded("admin", ObservabilitySettingsPage)),
    globalPage(SETTINGS_PATHS.install, guarded("admin", InstallSettingsPage)),
    globalPage(SETTINGS_PATHS.accounts, guarded("admin", AccountsSettingsPage)),
    globalPage(SETTINGS_PATHS.signIn, guarded("admin", SignInSettingsPage)),
    globalPage(SETTINGS_PATHS.models, guarded("admin", ModelsSettingsPage)),
    globalPage(SETTINGS_PATHS.referenceModels, guarded("builder", ReferenceModelsSettingsPage)),
    globalPage(SETTINGS_PATHS.connections, guarded("builder", ConnectionsSettingsPage)),
    globalPage(SETTINGS_PATHS.data, guarded("admin", DataSettingsPage)),
    globalPage(SETTINGS_PATHS.storage, guarded("admin", StorageSettingsPage)),
    globalPage(SETTINGS_PATHS.network, guarded("admin", NetworkSettingsPage)),
    globalPage(SETTINGS_PATHS.encryption, guarded("admin", EncryptionSettingsPage)),
    globalPage(SETTINGS_PATHS.audit, guarded("admin", AuditLogPage)),
    globalPage(SETTINGS_PATHS.requestLogs, guarded("admin", RequestLogsSettingsPage)),
    globalPage(OLD_SETTINGS_PATHS.security, redirectByAnchor(movedFromSecurity)),
    globalPage(
        OLD_SETTINGS_PATHS.account,
        redirectByAnchor((anchor) => movedFromAccount(anchor)),
    ),
    globalPage(
        OLD_SETTINGS_PATHS.sessions,
        redirectByAnchor((anchor) => movedFromAccount(anchor)),
    ),
    globalPage(
        OLD_SETTINGS_PATHS.appearance,
        redirectByAnchor((anchor) => movedFromAccount(anchor, SETTINGS_PATHS.preferences)),
    ),
    globalPage(
        OLD_SETTINGS_PATHS.notifications,
        redirectByAnchor((anchor) => movedFromAccount(anchor || NOTIFICATIONS_ANCHOR)),
    ),
    globalPage(
        OLD_SETTINGS_PATHS.general,
        redirectByAnchor((anchor, role) =>
            allows(role, "admin") ? movedFromGeneral(anchor) : SETTINGS_PATHS.profile,
        ),
    ),
]);

export const router = createRouter({
    routeTree,
    defaultPreload: "intent",
    defaultNotFoundComponent: NotFoundPage,
    defaultErrorComponent: CrashPage,
});

declare module "@tanstack/react-router" {
    interface Register {
        router: typeof router;
    }
}
