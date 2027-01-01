/** The fault-finding script for the pages: see try-faults.mjs. */
export interface Fault {
    start: number;
    end: number;
    before: string;
    after: string;
    line: number;
    lastLine: number;
}
export function faultsIn(source: string, fileName?: string): Fault[];
export function testsOf(file: string, project: string): string[];
