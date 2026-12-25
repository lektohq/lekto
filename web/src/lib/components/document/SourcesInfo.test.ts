import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import type { Candidate } from '#lib/candidates.ts';
import { m } from '#lib/paraglide/messages.js';
import { candidateOf, sourceOf } from '#lib/testing/documents.ts';
import SourcesInfo from './SourcesInfo.svelte';

const [tax, home] = ['Steuer', 'Haus'].map((name) =>
	candidateOf(name, name, [sourceOf('signal_llm')])
);
const matched = candidateOf('c1', 'Muster Bank', [sourceOf('signal_llm', { score: 0.91 })]);

/** Opens the info of `candidates` and tells which of `texts` it says. */
async function said(candidates: Candidate[], texts: string[]) {
	render(SourcesInfo, { candidates, id: 'sources' });
	await userEvent.click(screen.getByRole('button', { name: m.sources_details() }));
	await screen.findAllByText(m.candidate_llm(), { exact: false });
	return texts.filter((text) => screen.queryByText(text));
}

describe('where a checked value comes from', () => {
	it('names each of several values, one alone by its field', async () => {
		expect(await said([tax, home], ['Steuer', 'Haus'])).toEqual(['Steuer', 'Haus']);
	});

	it('names no value that stands alone', async () => {
		expect(await said([tax], ['Steuer'])).toEqual([]);
	});

	it('explains the share only of a name matched with one Lekto knows', async () => {
		expect(await said([matched], [m.candidate_llm_note()])).toEqual([m.candidate_llm_note()]);
	});

	it('explains no share where there is none', async () => {
		expect(await said([tax], [m.candidate_llm_note()])).toEqual([]);
	});
});
