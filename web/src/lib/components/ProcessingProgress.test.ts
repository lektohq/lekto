import { render, screen } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import ProcessingProgress from './ProcessingProgress.svelte';
import { processingOf } from '#lib/testing/documents.ts';
import { nodeState } from '#lib/testing/pipeline.ts';

const PROCESSING = processingOf({
	status: 'processing',
	nodes: [
		nodeState('receive'),
		nodeState('ocr', null, 'running'),
		nodeState('pages'),
		nodeState('parse', null, 'waiting'),
		nodeState('file', null, 'skipped')
	]
});

describe('ProcessingProgress', () => {
	it('shows a segment per node, what runs, and how far it is', () => {
		render(ProcessingProgress, { processing: PROCESSING, href: '/ui/documents/d?tab=processing' });
		const bar = screen.getByRole('progressbar', { name: m.processing_progress() });
		expect([bar.getAttribute('aria-valuenow'), bar.getAttribute('aria-valuemax')]).toEqual([
			'3',
			'5'
		]);
		expect(bar.children).toHaveLength(5);
		expect(bar.children[1].className).toContain('animate-pulse');
		expect(bar.getAttribute('aria-valuetext')).toBe(
			m.doc_processing({ node: m.node_ocr(), done: 3, total: 5 })
		);
		expect(screen.getByRole('status').textContent).toContain('3');
		expect(screen.getByRole('link').getAttribute('href')).toBe('/ui/documents/d?tab=processing');
		// The bar is a few pixels tall; the link's hit area is a target's.
		expect(screen.getByRole('link').className.split(' ')).toEqual(
			expect.arrayContaining(['after:absolute', 'after:-inset-y-1.5', 'max-sm:after:-inset-y-4'])
		);
	});

	it('is a thin bar alone where it is small', () => {
		render(ProcessingProgress, { processing: PROCESSING, compact: true });
		expect(screen.getByRole('progressbar')).toBeTruthy();
		expect(screen.queryByRole('status')).toBeNull();
		expect(screen.queryByRole('link')).toBeNull();
	});
});
