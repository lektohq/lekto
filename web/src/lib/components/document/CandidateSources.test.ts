import { cleanup, render, screen } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { afterEach, describe, expect, it } from 'vitest';
import { quoted } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { candidateOf, sourceOf } from '#lib/testing/documents.ts';
import { tooltipOf } from '#lib/testing/tooltip.ts';
import CandidateSources from './CandidateSources.svelte';

afterEach(cleanup);

const candidate = candidateOf('contact-1', 'Muster Versicherung', [
	sourceOf('signal_llm', { score: 0.91, quote: 'Muster Versicherung AG' }),
	sourceOf('signal_neighbours', { votes: 2, found: 3, documents: ['d1', 'd2'] })
]);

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
