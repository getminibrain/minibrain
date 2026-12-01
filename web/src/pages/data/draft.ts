import type { DatasetSummary, MappingInfo, SourceSummary } from "~/api/client";
import type { Compiling, MappingParsed, MappingSqlInfo } from "~/api/mappingQueries";
import type { SampleRequest } from "./SampleOffer";
import { type Cleanup, NO_CLEANUP, sameCleanup } from "./cleanup";
import {
    type ApiMapping,
    type ColumnMapping,
    type ColumnRole,
    EMPTY_MAPPING,
    type MappingProposal,
    compilable,
    complete,
    fromApi,
    sameMapping,
    withRole,
} from "./mapping";
import { everythingSql, sharedColumns } from "./sql";
import type { DatasetStep, Recogniser } from "./steps";

export type MappingBody = {
    source_id?: number;
    source_ids?: number[];
    mapping?: ApiMapping;
    cleanup?: Cleanup;
    sql?: string;
    sample?: SampleRequest;
    steps?: DatasetStep[];
    recognisers?: Recogniser[];
};

type Mode = DatasetSummary["mode"];

export type Proposed = { preset: string | null; found: MappingProposal; mapping: ColumnMapping };

export type Draft = {
    mode: Mode;
    sources: string[];
    mapping: ColumnMapping;
    cleanup: Cleanup;
    sql: string;
    proposed: Proposed | null;
};

export const MODES = [
    { key: "columns", label: "Pick columns" },
    { key: "sql", label: "Write SQL" },
];

export const EMPTY_DRAFT: Draft = {
    mode: "columns",
    sources: [],
    mapping: EMPTY_MAPPING,
    cleanup: NO_CLEANUP,
    sql: "",
    proposed: null,
};

export function chosenSources(draft: Draft, sources: SourceSummary[]): SourceSummary[] {
    return draft.sources.flatMap((id) => sources.filter((item) => String(item.id) === id));
}

export function compilingOf(draft: Draft, sources: SourceSummary[]): Compiling {
    const ids =
        draft.mode === "columns" ? chosenSources(draft, sources).map((item) => item.id) : [];
    return { ids, mapping: draft.mapping, cleanup: draft.cleanup };
}

export function previewSql(
    draft: Draft,
    sources: SourceSummary[],
    compiled: MappingSqlInfo | null,
): string | null {
    if (draft.mode === "sql") {
        return draft.sql.trim() || null;
    }
    const chosen = chosenSources(draft, sources);
    if (sharedColumns(chosen).length === 0) {
        return null;
    }
    if (complete(draft.mapping)) {
        return compiled?.preview_sql ?? null;
    }
    return everythingSql(chosen.map((item) => item.table));
}

export function draftBody(draft: Draft, sources: SourceSummary[]): MappingBody | null {
    if (draft.mode === "sql") {
        return draft.sql.trim() ? { sql: draft.sql } : null;
    }
    const ids = chosenSources(draft, sources).map((item) => item.id);
    if (ids.length === 0 || !complete(draft.mapping)) {
        return null;
    }
    return {
        ...(ids.length === 1 ? { source_id: ids[0] } : { source_ids: ids }),
        mapping: compilable(draft.mapping),
        cleanup: draft.cleanup,
    };
}

export function sameDraft(left: Draft, right: Draft): boolean {
    if (left.mode !== right.mode) {
        return false;
    }
    return left.mode === "sql"
        ? left.sql === right.sql
        : left.sources.join() === right.sources.join() &&
              sameMapping(left.mapping, right.mapping) &&
              sameCleanup(left.cleanup, right.cleanup);
}

export function savedDraft(
    mapping: MappingInfo,
    mode: Mode,
    sourceIds: number[],
    sources: SourceSummary[],
): Draft {
    const columns = mode === "columns" && sourceIds.length > 0;
    const fallback = mapping.sql ? [] : [String(sources[0]?.id ?? "")].filter(Boolean);
    return {
        mode,
        sources: columns ? sourceIds.map(String) : fallback,
        mapping: columns ? fromApi(mapping.columns) : EMPTY_MAPPING,
        cleanup: columns ? { ...NO_CLEANUP, ...mapping.cleanup } : NO_CLEANUP,
        sql: mapping.sql ?? "",
        proposed: null,
    };
}

export function pickedDraft(chosen: SourceSummary[]): Draft {
    return { ...EMPTY_DRAFT, sources: chosen.map((item) => String(item.id)) };
}

export function withColumnRole(
    draft: Draft,
    sources: SourceSummary[],
    column: string,
    role: ColumnRole | null,
): Draft {
    const order = sharedColumns(chosenSources(draft, sources));
    return { ...draft, mapping: withRole(draft.mapping, column, role, order) };
}

export function sqlDraft(draft: Draft, compiledSql: string | null): Draft {
    return { ...draft, mode: "sql", sql: compiledSql ?? draft.sql };
}

export function parsedDraft(draft: Draft, parsed: MappingParsed): Draft {
    return {
        ...draft,
        mode: "columns",
        sources: (parsed.source_ids ?? []).map(String),
        mapping: fromApi(parsed.mapping),
        cleanup: { ...NO_CLEANUP, ...parsed.cleanup },
        proposed: null,
    };
}

export function proposedDraft(draft: Draft, preset: string | null, found: MappingProposal): Draft {
    const mapping = fromApi(found.mapping);
    return {
        ...draft,
        mapping: found.mapping ? mapping : draft.mapping,
        proposed: { preset, found, mapping },
    };
}
