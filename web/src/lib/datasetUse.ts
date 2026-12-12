export function datasetDeleteNote(names: string[]): string {
    if (names.length === 0) {
        return "The query goes; the sources it reads stay.";
    }
    return names.length > 1
        ? "These models keep their trained versions and need a new dataset before they train again. The sources it reads stay."
        : "This model keeps its trained versions and needs a new dataset before it trains again. The sources it reads stay.";
}
