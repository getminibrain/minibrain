const CONFIG_TERM =
    /\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+(?:=[^\s,;)]*[^\s,;).])?|\b[\w-]+\.ya?ml\b|\b[a-z_]+: (?:true|false)\b|\b(?:auth|catalogue|connections|limits|logging|metrics|policy|prices|storage)(?:\.[a-z_]+)+|\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b/g;

type Part = { at: number; text: string; term: boolean };

export function configParts(text: string): Part[] {
    const parts: Part[] = [];
    let from = 0;
    for (const found of text.matchAll(CONFIG_TERM)) {
        const at = found.index;
        if (at > from) {
            parts.push({ at: from, text: text.slice(from, at), term: false });
        }
        parts.push({ at, text: found[0], term: true });
        from = at + found[0].length;
    }
    if (from < text.length) {
        parts.push({ at: from, text: text.slice(from), term: false });
    }
    return parts;
}

export function ConfigText({ text }: { text: string }) {
    return (
        <>
            {configParts(text).map((part) =>
                part.term ? (
                    <span key={part.at} className="font-mono">
                        {part.text}
                    </span>
                ) : (
                    part.text
                ),
            )}
        </>
    );
}
