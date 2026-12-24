import { fireEvent, render } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import DocumentThumb from './DocumentThumb.svelte';

describe('DocumentThumb', () => {
	it('shows the preview of a document with page images', () => {
		const { container } = render(DocumentThumb, { id: 'doc-1', pages: 2 });
		expect(container.querySelector('img')?.getAttribute('src')).toBe(
			'/api/v1/documents/doc-1/preview'
		);
	});

	it('asks for no preview while there are no page images', () => {
		const { container } = render(DocumentThumb, { id: 'doc-1', pages: null });
		expect(container.querySelector('img')).toBeNull();
		expect(container.querySelector('svg')).not.toBeNull();
	});

	it('asks for the preview of the next document after one failed to load', async () => {
		const { container, rerender } = render(DocumentThumb, { id: 'doc-1', pages: 1 });
		await fireEvent.error(container.querySelector('img')!);
		expect(container.querySelector('img')).toBeNull();
		await rerender({ id: 'doc-2', pages: 1 });
		expect(container.querySelector('img')?.getAttribute('src')).toBe(
			'/api/v1/documents/doc-2/preview'
		);
	});
});
