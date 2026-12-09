import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "./client";
import type { components } from "./schema";

export type InstallInfo = components["schemas"]["InstallInfo"];

export const INSTALL_KEY = ["system", "install"] as const;

export function useInstallInfo() {
    return useQuery({
        queryKey: INSTALL_KEY,
        queryFn: () => unwrap(api.GET("/api/system/install")),
    });
}
