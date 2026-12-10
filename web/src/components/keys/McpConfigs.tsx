import {
    CodeBlock,
    type CodeLanguage,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    type SoftwareId,
    SoftwareLogo,
} from "obp-ui";
import { type ReactNode, useState } from "react";
import { DOCS_URL } from "~/components/navigation";

const MCP_DOCS = `${DOCS_URL}/api/mcp`;

type Agent = {
    id: string;
    label: string;
    logo: SoftwareId;
    language: CodeLanguage;
    file: string;
    code: string;
};

function json(value: unknown): string {
    return JSON.stringify(value, null, 2);
}

function toml(origin: string, key: string): string {
    return [
        "[mcp_servers.minibrain]",
        'command = "minibrain"',
        'args = ["mcp"]',
        `env = { MINIBRAIN_URL = "${origin}", MINIBRAIN_API_KEY = "${key}" }`,
    ].join("\n");
}

function gooseYaml(origin: string, key: string): string {
    return [
        "extensions:",
        "  minibrain:",
        "    name: minibrain",
        "    type: stdio",
        "    enabled: true",
        "    cmd: minibrain",
        "    args: [mcp]",
        "    envs:",
        `      MINIBRAIN_URL: ${origin}`,
        `      MINIBRAIN_API_KEY: ${key}`,
        "    timeout: 300",
    ].join("\n");
}

export function agents(origin: string, key: string): Agent[] {
    const url = `${origin}/mcp`;
    const bearer = { Authorization: `Bearer ${key}` };
    const stdio = {
        command: "minibrain",
        args: ["mcp"],
        env: { MINIBRAIN_URL: origin, MINIBRAIN_API_KEY: key },
    };
    return [
        {
            id: "claude-code",
            label: "Claude Code",
            logo: "claude",
            language: "bash",
            file: "Terminal",
            code: [
                `claude mcp add --transport http minibrain ${url} \\`,
                `  --header "Authorization: Bearer ${key}"`,
            ].join("\n"),
        },
        {
            id: "claude-desktop",
            label: "Claude Desktop",
            logo: "claude",
            language: "json",
            file: "claude_desktop_config.json · needs minibrain installed",
            code: json({ mcpServers: { minibrain: stdio } }),
        },
        {
            id: "cursor",
            label: "Cursor",
            logo: "cursor",
            language: "json",
            file: "~/.cursor/mcp.json",
            code: json({ mcpServers: { minibrain: { url, headers: bearer } } }),
        },
        {
            id: "vscode",
            label: "VS Code",
            logo: "vscode",
            language: "json",
            file: ".vscode/mcp.json",
            code: json({ servers: { minibrain: { type: "http", url, headers: bearer } } }),
        },
        {
            id: "windsurf",
            label: "Windsurf",
            logo: "windsurf",
            language: "json",
            file: "~/.codeium/windsurf/mcp_config.json",
            code: json({ mcpServers: { minibrain: { serverUrl: url, headers: bearer } } }),
        },
        {
            id: "codex",
            label: "Codex CLI",
            logo: "codex",
            language: "text",
            file: "~/.codex/config.toml · needs minibrain installed",
            code: toml(origin, key),
        },
        {
            id: "gemini",
            label: "Gemini CLI",
            logo: "gemini",
            language: "json",
            file: "~/.gemini/settings.json",
            code: json({ mcpServers: { minibrain: { httpUrl: url, headers: bearer } } }),
        },
        {
            id: "zed",
            label: "Zed",
            logo: "zed",
            language: "json",
            file: "~/.config/zed/settings.json · needs minibrain installed",
            code: json({ context_servers: { minibrain: { source: "custom", ...stdio } } }),
        },
        {
            id: "goose",
            label: "Goose",
            logo: "goose",
            language: "yaml",
            file: "~/.config/goose/config.yaml · needs minibrain installed",
            code: gooseYaml(origin, key),
        },
    ];
}

function AgentSelect({
    items,
    value,
    onChange,
}: {
    items: Agent[];
    value: Agent;
    onChange: (id: string) => void;
}) {
    return (
        <Select value={value.id} onValueChange={(next) => next && onChange(String(next))}>
            <SelectTrigger aria-label="Agent" className="h-7 w-44 shrink-0">
                <span className="flex min-w-0 items-center gap-2 text-foreground">
                    <SoftwareLogo id={value.logo} className="size-4 shrink-0" />
                    <span className="truncate">{value.label}</span>
                </span>
            </SelectTrigger>
            <SelectContent>
                {items.map((entry) => (
                    <SelectItem
                        key={entry.id}
                        value={entry.id}
                        icon={<SoftwareLogo id={entry.logo} className="size-4" />}
                    >
                        {entry.label}
                    </SelectItem>
                ))}
            </SelectContent>
        </Select>
    );
}

export function McpConfigs({
    origin,
    keyValue,
    keyAction,
}: {
    origin: string;
    keyValue: string;
    keyAction?: (agent: { id: string; label: string }) => ReactNode;
}) {
    const items = agents(origin, keyValue);
    const [picked, setPicked] = useState(items[0]?.id ?? "claude-code");
    const item = items.find((entry) => entry.id === picked) ?? items[0];
    if (!item) {
        return null;
    }
    const title = (
        <span className="flex min-w-0 items-center gap-3">
            <AgentSelect items={items} value={item} onChange={setPicked} />
            <span className="truncate font-mono">{item.file}</span>
        </span>
    );
    return (
        <div className="flex min-w-0 flex-col gap-2">
            {keyAction?.({ id: item.id, label: item.label })}
            <CodeBlock
                code={item.code}
                language={item.language}
                title={title}
                copyLabel={`Copy the ${item.label} setup`}
            />
            <p className="text-sm text-muted-foreground">
                The agent works as you, with the key&apos;s role. Every change is audited under the
                key.{" "}
                <a
                    href={MCP_DOCS}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-primary hover:underline"
                >
                    MCP guide
                </a>
            </p>
        </div>
    );
}
