import { render } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import PageImage from './PageImage.svelte';
import { settled } from '#lib/testing/time.ts';

describe('PageImage', () => {
	// A rejection left unhandled fails the run (vitest reports it as an error).
	it('keeps the placeholder when a file to be added cannot be drawn', async () => {
		const draw = vi.fn(() => Promise.reject(new Error('not an image')));
		vi.stubGlobal('createImageBitmap', draw);
		const onsize = vi.fn();
		const { container } = render(PageImage, { src: 'data:image/png;base64,AAAA', onsize });
		await vi.waitFor(() => expect(draw).toHaveBeenCalled());
		await settled(draw);
		expect(onsize).not.toHaveBeenCalled();
		expect(container.querySelector('canvas')?.getAttribute('width')).toBe('3');
	});

	it('keeps the page drawn last when the one before it comes late', async () => {
		const bitmap = (width: number) => ({ width, height: width, close: vi.fn() });
		const [before, after] = [bitmap(10), bitmap(20)];
		const slow = Promise.withResolvers<typeof before>();
		const draw = vi.fn(() => slow.promise);
		vi.stubGlobal('createImageBitmap', draw);
		vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null);
		const onsize = vi.fn();
		const view = render(PageImage, { src: 'data:image/png;base64,AAAA', onsize });
		await vi.waitFor(() => expect(draw).toHaveBeenCalledTimes(1));
		draw.mockResolvedValue(after);
		await view.rerender({ src: 'data:image/png;base64,BBBB' });
		await vi.waitFor(() => expect(onsize).toHaveBeenCalledExactlyOnceWith(20, 20));
		slow.resolve(before);
		await settled(draw);
		expect(before.close).toHaveBeenCalledOnce();
		expect(onsize).toHaveBeenCalledOnce();
		expect(view.container.querySelector('canvas')?.getAttribute('width')).toBe('20');
	});
});
