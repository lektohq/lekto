import { render, screen } from '@testing-library/svelte';
import { createRawSnippet } from 'svelte';
import { describe, expect, it, vi } from 'vitest';
import { PHASE_LABELS, phasesOf, type Step } from '#lib/steps.ts';
import { nodeState, stepsAt } from '#lib/testing/pipeline.ts';
import { TONE_DOT, WAITING_DOT } from '#lib/tones.ts';
import ProcessingTimeline from './ProcessingTimeline.svelte';

const LOOKS = { ...TONE_DOT, waiting: WAITING_DOT };

/** The look of the dot of each phase, and whether the line after it is dashed. */
function line(states: Parameters<typeof stepsAt>[1]): string[] {
	const view = render(ProcessingTimeline, {
		groups: phasesOf(
			stepsAt(
				states.map((state) => state.node),
				states
			)
		),
		run: 1,
		selected: null,
		summaryOf: () => null,
		durationOf: () => null,
		phaseDuration: () => null,
		onhighlight: vi.fn(),
		ontoggle: vi.fn(),
		details: createRawSnippet<[Step]>(() => ({ render: () => '<p></p>' }))
	});
	const found = (['read', 'decide', 'file'] as const).map((phase) => {
		const title = screen.getByRole('heading', { name: PHASE_LABELS[phase]() });
		const rail = title.closest('.grid')!.firstElementChild!;
		const [dot, after] = rail.children;
		const look = Object.entries(LOOKS).find(([, look]) =>
			look.split(' ').every((name) => dot.classList.contains(name))
		);
		return `${look?.[0]}${after?.classList.contains('border-dashed') ? ' - -' : ''}`;
	});
	view.unmount();
	return found;
}

describe('the line of a run', () => {
	it('is red at the phase where a step failed, yellow where one is uncertain', () => {
		expect(
			line([nodeState('ocr'), nodeState('judge', 'uncertain'), nodeState('apply_rules', 'failed')])
		).toEqual(['green', 'yellow', 'red']);
	});

	it('is dashed from the first phase on that is still ahead', () => {
		expect(
			line([
				nodeState('ocr'),
				nodeState('judge', null, 'waiting'),
				nodeState('apply_rules', null, 'waiting')
			])
		).toEqual(['green', 'waiting - -', 'waiting']);
	});

	it('takes a phase for ahead of which a part waits, and all after it', () => {
		expect(
			line([
				nodeState('ocr'),
				nodeState('judge'),
				nodeState('fields', null, 'waiting'),
				nodeState('apply_rules')
			])
		).toEqual(['green', 'waiting - -', 'waiting']);
	});
});
