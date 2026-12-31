import { describe, expect, it, onTestFinished, vi } from 'vitest';
import { setAppBadge } from '#lib/app-badge.ts';
import { turn } from '#lib/testing/time.ts';

describe('the number on the app’s icon', () => {
	it('is set and cleared, and a browser that refuses it disturbs nothing', async () => {
		const unhandled = vi.fn();
		process.on('unhandledRejection', unhandled);
		onTestFinished(() => void process.off('unhandledRejection', unhandled));
		const asked: string[] = [];
		const refuse = (what: string) => {
			asked.push(what);
			return Promise.reject(new DOMException('no badge here', 'NotAllowedError'));
		};
		vi.stubGlobal('navigator', {
			setAppBadge: (count: number) => refuse(`set ${count}`),
			clearAppBadge: () => refuse('clear')
		});
		setAppBadge(3);
		setAppBadge(0);
		setAppBadge(null);
		expect(asked).toEqual(['set 3', 'clear', 'clear']);
		await turn();
		expect(unhandled).not.toHaveBeenCalled();
	});
});
