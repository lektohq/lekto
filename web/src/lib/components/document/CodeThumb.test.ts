import { fireEvent, render } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import type { CodeFacts } from '#lib/facts.ts';
import CodeThumb from './CodeThumb.svelte';

const box = { x: 0.6, y: 0.7, width: 0.2, height: 0.2 };
const code: CodeFacts = {
	format: 'QR Code',
	text: 'https://muster.example',
	places: [{ page: 1, boxes: [box] }],
	giro: null,
	identifiers: [],
	fields: []
};

describe('CodeThumb', () => {
	it.each([
		['upright', 1000, 1414],
		['on its side', 1414, 1000]
	])('centres the whole code in the square on a page %s', async (_name, width, height) => {
		const { container } = render(CodeThumb, { documentId: 'doc-1', code, size: 64 });
		const image = container.querySelector('img')!;
		Object.defineProperties(image, {
			naturalWidth: { value: width },
			naturalHeight: { value: height }
		});
		await fireEvent.load(image);
		const [shown, left, top] = ['width', 'left', 'top'].map((name) =>
			parseFloat(image.style.getPropertyValue(name))
		);
		expect(left + (box.x + box.width / 2) * shown).toBeCloseTo(32);
		expect(top + ((box.y + box.height / 2) * shown * height) / width).toBeCloseTo(32);
		// With some room around it.
		expect(box.width * shown).toBeLessThan(64);
		expect((box.height * shown * height) / width).toBeLessThan(64);
	});

	it('is cut from the page the code stands on first', () => {
		const places = [3, 4].map((page) => ({ page, boxes: [box] }));
		const { container } = render(CodeThumb, { documentId: 'doc-1', code: { ...code, places } });
		expect(container.querySelector('img')?.getAttribute('src')).toBe(
			'/api/v1/documents/doc-1/pages/3'
		);
	});
});
