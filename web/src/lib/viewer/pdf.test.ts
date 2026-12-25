import { beforeEach, expect, it, vi } from 'vitest';
import { calls, fakeApi, pdfWorker } from '#lib/testing/api.ts';
import { settled } from '#lib/testing/time.ts';

/** PDF.js replaced: the workers it started, and per file its worker and how it is given back. */
const started = vi.hoisted(() => [] as { port: object | null; destroy: () => void }[]);
const files = vi.hoisted(() => [] as { worker: unknown; back: PromiseWithResolvers<void> }[]);
vi.mock('pdfjs-dist/legacy/build/pdf.mjs', () => ({
	GlobalWorkerOptions: { workerSrc: '' },
	PDFWorker: class {
		port: object | null = {};
		destroy = vi.fn();
		constructor() {
			started.push(this);
		}
	},
	getDocument: ({ worker }: { worker: unknown }) => {
		const back = Promise.withResolvers<void>();
		files.push({ worker, back });
		return { promise: Promise.resolve({ numPages: 1 }), destroy: () => back.promise };
	}
}));
vi.mock('pdfjs-dist/legacy/build/pdf.worker.min.mjs?url', () => ({ default: 'worker.js' }));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

let api: ReturnType<typeof fakeApi>;

beforeEach(() => {
	vi.resetModules();
	started.length = files.length = 0;
	api = fakeApi(pdfWorker);
	vi.stubGlobal('fetch', api);
});

/** Opens a file: how to close it, and what its worker answers to that. */
async function open() {
	const { pdfReader } = await import('./pdf.ts');
	const file = (await pdfReader())(new Uint8Array());
	const { back } = files.at(-1)!;
	return {
		close: file.close,
		answer: async () => (back.resolve(), settled()),
		fail: async () => (back.reject(new Error('Worker was destroyed')), settled())
	};
}
/** Which worker read each file, by the order they started in. */
const readers = () => files.map(({ worker }) => started.indexOf(worker as never));
const ended = () => started.map(({ destroy }) => vi.mocked(destroy).mock.calls.length);

it('reads one file after the other with one worker, whose own file it asks for once', async () => {
	for (let file = 0; file < 3; file++) {
		const { close, answer } = await open();
		close();
		await answer();
	}
	expect(readers()).toEqual([0, 0, 0]);
	expect(ended()).toEqual([0]);
	expect(calls(api)).toEqual(['GET /worker.js']);
});

it('gives a worker no other file before it gave the last one back', async () => {
	const first = await open();
	await open();
	expect(readers()).toEqual([0, 1]);
	// It hangs over the first one, which nobody looks at any more.
	first.close();
	await settled();
	await open();
	expect(readers()).toEqual([0, 1, 2]);
	await first.answer();
	await open();
	expect(readers()).toEqual([0, 1, 2, 0]);
});

it('keeps one worker only, however many were at work', async () => {
	const [first, second] = [await open(), await open()];
	for (const file of [first, second]) {
		file.close();
		await file.answer();
	}
	expect(ended()).toEqual([0, 1]);
	await open();
	expect(readers()).toEqual([0, 1, 0]);
});

it('ends a worker that fails to give a file back, or that never started', async () => {
	const first = await open();
	first.close();
	await first.fail();
	const second = await open();
	started[1].port = null;
	second.close();
	await second.answer();
	await open();
	expect(readers()).toEqual([0, 1, 2]);
	expect(ended()).toEqual([1, 1, 0]);
});
