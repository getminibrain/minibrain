const TEXT_FIELDS = ["INPUT", "TEXTAREA", "SELECT"];
const LISTS = "[role=listbox],[role=menu]";
const OVERLAYS = `${LISTS},[role=dialog]`;

export function editsText(target: EventTarget | null): boolean {
    return (
        target instanceof HTMLElement &&
        (target.isContentEditable ||
            TEXT_FIELDS.includes(target.tagName) ||
            target.closest(LISTS) !== null)
    );
}

export function typing(target: EventTarget | null): boolean {
    return (
        target instanceof HTMLElement && (editsText(target) || target.closest(OVERLAYS) !== null)
    );
}

export function plainKey(event: KeyboardEvent): boolean {
    return !event.metaKey && !event.ctrlKey && !event.altKey;
}
