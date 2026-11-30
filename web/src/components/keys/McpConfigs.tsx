import {
    CodeBlock,
    type CodeLanguage,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
} from "obp-ui";
import { useState } from "react";
import { DOCS_URL } from "~/components/navigation";

const MCP_DOCS = `${DOCS_URL}/api/mcp`;

type McpClient = {
    id: string;
    label: string;
    language: CodeLanguage;
    file: string;
    code: string;
};

function json(value: unknown): string {
    return JSON.stringify(value, null, 2);
}

export function mcpClients(origin: string, key: string): McpClient[] {
    const url = `${origin}/mcp`;
    return [
        {
            id: "claude-code",
            label: "Claude Code",
            language: "bash",
            file: "Terminal",
            code: [
                `claude mcp add --transport http minibrain ${url} \\`,
                `  --header "Authorization: Bearer ${key}"`,
            ].join("\n"),
        },
        {
            id: "cursor",
            label: "Cursor",
            language: "json",
            file: "~/.cursor/mcp.json",
            code: json({
                mcpServers: {
                    minibrain: { url, headers: { Authorization: `Bearer ${key}` } },
                },
            }),
        },
        {
            id: "claude-desktop",
            label: "Claude Desktop",
            language: "json",
            file: "claude_desktop_config.json · needs minibrain installed",
            code: json({
                mcpServers: {
                    minibrain: {
                        command: "minibrain",
                        args: ["mcp"],
                        env: { MINIBRAIN_URL: origin, MINIBRAIN_API_KEY: key },
                    },
                },
            }),
        },
        {
            id: "stdio",
            label: "Other (stdio)",
            language: "bash",
            file: "Terminal",
            code: `MINIBRAIN_URL=${origin} MINIBRAIN_API_KEY=${key} minibrain mcp`,
        },
    ];
}

export function McpConfigs({ origin, keyValue }: { origin: string; keyValue: string }) {
    const items = mcpClients(origin, keyValue);
    const [picked, setPicked] = useState(items[0]?.id ?? "claude-code");
    const item = items.find((entry) => entry.id === picked) ?? items[0];
    if (!item) {
        return null;
    }
    const title = (
        <span className="flex min-w-0 items-center gap-3">
            <Select value={item.id} onValueChange={(next) => next && setPicked(String(next))}>
                <SelectTrigger aria-label="Agent" className="h-7 w-40 shrink-0">
                    <span className="truncate text-foreground">{item.label}</span>
                </SelectTrigger>
                <SelectContent>
                    {items.map((entry) => (
                        <SelectItem key={entry.id} value={entry.id}>
                            {entry.label}
                        </SelectItem>
                    ))}
                </SelectContent>
            </Select>
            <span className="truncate font-mono">{item.file}</span>
        </span>
    );
    return (
        <div className="flex min-w-0 flex-col gap-2">
            <CodeBlock
                code={item.code}
                language={item.language}
                title={title}
                copyLabel={`Copy the ${item.label} setup`}
            />
            <p className="text-sm text-muted-foreground">
                The agent works as you, with this key&apos;s role, and every change it makes is in
                the audit log under the key. Tools and setup are in the{" "}
                <a
                    href={MCP_DOCS}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-primary hover:underline"
                >
                    MCP guide
                </a>
                .
            </p>
        </div>
    );
}
