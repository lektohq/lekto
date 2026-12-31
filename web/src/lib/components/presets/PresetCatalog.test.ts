import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { formatList, getLocale } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { namedThing, type PresetEntry } from '#lib/presets.ts';
import { choose } from '#lib/testing/select.ts';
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

describe('the search, the language and the kinds of the catalog', () => {
	const entry = (name: string, kind: PresetEntry['kind'], description: string): PresetEntry => ({
		...ENTRY,
		path: `de/${name}.yaml`,
		name,
		kind,
		description,
		things: [{ kind, name }],
		placeholders: []
	});
	const ENTRIES = [
		entry('Vertrag', 'document_type', 'Miete und Strom.'),
		entry('Stromzähler', 'field', 'Stand am Jahresende.')
	];
	/** The names of the presets offered. */
	const offered = () =>
		ENTRIES.map((each) => each.name).filter((name) => screen.queryByText(name) !== null);

	it('offers what has every word, in its name or its description', async () => {
		render(PresetCatalog, { entries: ENTRIES });
		const search = screen.getByRole('searchbox', { name: m.preset_search_label() });
		await userEvent.type(search, 'strom');
		expect(offered()).toEqual(['Vertrag', 'Stromzähler']);
		await userEvent.type(search, ' miete');
		expect(offered()).toEqual(['Vertrag']);
		await userEvent.type(search, ' wasser');
		expect(offered()).toEqual([]);
		expect(screen.getByText(m.preset_none_found())).toBeTruthy();
	});

	it('says that there are no presets, not that none was found', () => {
		render(PresetCatalog, { entries: [] });
		expect(screen.getByText(m.preset_none())).toBeTruthy();
	});

	it("starts with the presets in the UI's language, and changes to the one chosen", async () => {
		const here = getLocale();
		const there = here === 'de' ? 'en' : 'de';
		const [vertrag, zaehler] = ENTRIES;
		render(PresetCatalog, {
			entries: [
				{ ...vertrag, language: there },
				{ ...zaehler, language: here }
			]
		});
		expect(offered()).toEqual(['Stromzähler']);
		const language = screen.getByRole('combobox', { name: m.language_label() });
		await choose(userEvent.setup(), language, there);
		expect(offered()).toEqual(['Vertrag']);
	});

	it('counts the presets of each kind, and narrows to the one chosen', async () => {
		render(PresetCatalog, { entries: ENTRIES });
		const kinds = within(screen.getByRole('group', { name: m.preset_kinds() }));
		const counted = (label: string, count: number) =>
			kinds.getByRole('button', { name: new RegExp(`^${label}\\s*${count}$`) });
		expect(counted(m.tag_kinds_all(), 2)).toBeTruthy();
		await userEvent.click(counted(m.master_fields(), 1));
		expect(offered()).toEqual(['Stromzähler']);
	});
});
