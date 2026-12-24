import { afterEach, describe, expect, it, vi } from 'vitest';
import { ask, messageIn, tell } from './worker-messages.ts';

afterEach(() => vi.useRealTimers());

describe('the app and its service worker', () => {
	it('hears the answer to what it asked', async () => {
		const worker = {
			postMessage: (message: unknown, [port]: Transferable[]) => {
				expect(message).toEqual({ type: 'version' });
				(port as MessagePort).postMessage({ version: '1' });
			}
		};
		expect(await ask(worker, { type: 'version' })).toEqual({ version: '1' });
	});

	it('takes silence and a listener that is gone for no answer', async () => {
		vi.useFakeTimers();
		const asked = ask({ postMessage: () => {} }, { type: 'version' }, 1000);
		await vi.advanceTimersByTimeAsync(1000);
		expect(await asked).toBeNull();
		const gone = {
			postMessage: () => {
				throw new Error('gone');
			}
		};
		expect(await ask(gone, { type: 'version' })).toBeNull();
	});

	it('tells without waiting, and reads no message where there is none', () => {
		const postMessage = vi.fn();
		tell({ postMessage }, { type: 'skip-waiting' });
		expect(postMessage).toHaveBeenCalledWith({ type: 'skip-waiting' }, []);
		expect(messageIn({ type: 'open', url: '/ui' })).toEqual({ type: 'open', url: '/ui' });
		expect([messageIn(null), messageIn('open')]).toEqual([{}, {}]);
	});
});
