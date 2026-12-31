import { render, screen } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import ProcessingProgress from './ProcessingProgress.svelte';
import { processingOf } from '#lib/testing/documents.ts';
import { nodeState } from '#lib/testing/pipeline.ts';
import { TONE_TEXT } from '#lib/tones.ts';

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
			expect.arrayContaining(['after:absolute', 'after:-inset-y-1.5', 'max-sm:hit-area'])
		);
	});

	it('tells each segment by how its step stands: done, uncertain, failed, skipped, at work', () => {
		const nodes = [
			nodeState('receive'),
			nodeState('ocr', 'uncertain'),
			nodeState('parse', 'failed'),
			nodeState('pages', null, 'skipped'),
			nodeState('apply_rules', null, 'delegated')
		];
		render(ProcessingProgress, { processing: processingOf({ status: 'processing', nodes }) });
		const TONES = ['bg-primary', TONE_TEXT.yellow, 'bg-destructive', 'bg-muted-foreground/25'];
		const AT_WORK = 'motion-safe:animate-pulse';
		const segments = [...screen.getByRole('progressbar').children];
		expect(
			segments.map((segment) =>
				[...TONES, AT_WORK].filter((tone) => segment.classList.contains(tone))
			)
		).toEqual([...TONES, AT_WORK].map((tone) => [tone]));
	});

	it('is a thin bar alone where it is small', () => {
		render(ProcessingProgress, { processing: PROCESSING, compact: true });
		expect(screen.getByRole('progressbar')).toBeTruthy();
		expect(screen.queryByRole('status')).toBeNull();
		expect(screen.queryByRole('link')).toBeNull();
	});
});
