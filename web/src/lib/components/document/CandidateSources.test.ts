import { cleanup, render, screen } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { afterEach, describe, expect, it } from 'vitest';
import type { Candidate } from '#lib/candidates.ts';
import { quoted } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { tooltipOf } from '#lib/testing/tooltip.ts';
import CandidateSources from './CandidateSources.svelte';

afterEach(cleanup);

/** What a signal says about the candidate, with the fields every signal carries. */
const source = (said: Partial<Candidate['sources'][number]>): Candidate['sources'][number] => ({
	signal: 'signal_llm',
	names: true,
	named_in_text: false,
	recipient: false,
	...said
});

const candidate: Candidate = {
	value: 'contact-1',
	label: 'Muster Versicherung',
	contradicted: false,
	sources: [
		source({ score: 0.91, quote: 'Muster Versicherung AG' }),
		source({ signal: 'signal_neighbours', votes: 2, found: 3, documents: ['d1', 'd2'] })
	]
};

describe('what the signals said about a value, as chips', () => {
	it('says a passage and a note as the tooltip of a chip that stays text', async () => {
		const user = userEvent.setup();
		render(CandidateSources, { candidate });
		const model = screen.getByText(m.candidate_llm());
		expect(await tooltipOf(user, model)).toBe(quoted('Muster Versicherung AG'));
		// The tooltip makes no control of a chip: the documents' numbers are the only buttons,
		// and the first stop of Tab.
		const numbers = [1, 2].map((number) =>
			screen.getByRole('button', { name: m.candidate_document({ number }) })
		);
		expect(screen.getAllByRole('button')).toEqual(numbers);
		expect(model.closest('button')).toBeNull();
		await user.tab();
		expect(document.activeElement).toBe(numbers[0]);
	});
});
