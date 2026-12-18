import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { formatList } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { namedThing, type PresetEntry } from '#lib/presets.ts';
import PresetCatalog from './PresetCatalog.svelte';

const ENTRY: PresetEntry = {
	path: 'de/rechnung.yaml',
	name: 'Rechnung',
	language: 'de',
	kind: 'document_type',
	description: 'Rechnungen und Quittungen.',
	things: [
		{ kind: 'document_type', name: 'Rechnung' },
		{ kind: 'document_type_group', name: 'Finanzen' },
		{ kind: 'field', name: 'Betrag' },
		{ kind: 'field', name: 'Fällig am' },
		{ kind: 'field', name: 'Rechnungsnummer' }
	],
	placeholders: [{ kind: 'contact', name: 'Finanzamt' }],
	exists: false
};

describe('the catalog of presets', () => {
	it('says in one line what a preset brings along, several of a kind by count', async () => {
		render(PresetCatalog, { entries: [ENTRY] });

		const along = m.preset_along({
			things: formatList([
				namedThing({ kind: 'document_type_group', name: 'Finanzen' }),
				m.preset_count_things({ count: '3', kinds: m.master_fields() })
			])
		});
		const assigns = m.preset_assigns({
			things: namedThing({ kind: 'contact', name: 'Finanzamt' })
		});
		expect(screen.getByText(`${along} · ${assigns}`)).toBeTruthy();

		// The whole row chooses it.
		const choice = screen.getByRole('checkbox', { name: /Rechnung/ });
		await userEvent.click(screen.getByText(ENTRY.description ?? ''));
		expect(choice).toHaveProperty('checked', true);
	});
});
