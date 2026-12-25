// The little of Node the Playwright files use.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-e2e.md`.
declare const process: { env: Record<string, string | undefined> };
declare const Buffer: { from(text: string): Uint8Array };
