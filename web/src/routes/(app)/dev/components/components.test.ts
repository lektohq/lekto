// The styleguide renders every part it shows, each section with its title.
import { render, screen } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { fakeApi } from '#lib/testing/api.ts';
import { ruleOf } from '#lib/testing/rules.ts';
import { formatDate, quoted } from '#lib/i18n.ts';
import Page from './+page.svelte';
import page from './+page.svelte?raw';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

// The rule that hid the second sample of the banner, which the banner reads by its name.
const RULES = {
	'GET /api/v1/rules/0199a6c4-0000-7000-8000-0000000000f1': () =>
		ruleOf({ id: '0199a6c4-0000-7000-8000-0000000000f1', name: 'Ausblenden' })
};

describe('the styleguide', () => {
	it('shows each section', async () => {
		vi.stubGlobal('fetch', fakeApi(RULES));
		render(Page);
		// Every section the page names, as many as it has.
		const sections = [...new Set(page.match(/\bdev_section_\w+/g))];
		expect(sections.length).toBeGreaterThan(10);
		for (const key of sections) {
			const title = (m as unknown as Record<string, () => string>)[key]();
			expect(screen.getAllByRole('heading', { name: title }).length, key).toBeGreaterThan(0);
		}
		expect(screen.getAllByText(m.dev_sample_document()).length).toBeGreaterThan(1);
		// The banner of a hidden document names the rule that hid it.
		expect(
			await screen.findByText(new RegExp(m.hidden_by_rule({ rule: quoted('Ausblenden') })))
		).toBeTruthy();
	});

	it('shows the parts the pages build on, each for itself', async () => {
		vi.stubGlobal('fetch', fakeApi(RULES));
		render(Page);
		// A state with its icon, a rule's switch, a progress bar, the lenses, a page with its cut.
		const done = screen
			.getAllByText(m.jobs_state_done())
			.map((element) => element.closest('[data-slot="badge"]'))
			.find((badge) => badge !== null);
		expect(done?.querySelector('svg')).not.toBeNull();
		expect(screen.getAllByRole('switch').length).toBeGreaterThan(0);
		expect(screen.getAllByRole('progressbar').length).toBeGreaterThan(0);
		expect(screen.getAllByRole('link', { name: /Haushalt/ }).length).toBeGreaterThan(0);
		expect(screen.getByRole('button', { name: m.page_cut_after({ page: '1' }) })).toBeTruthy();
		// The banners and the card of a document, the date of a period, and a dialog's buttons.
		expect(screen.getAllByText(m.keeping_title()).length).toBe(3);
		expect(
			screen.getAllByText(m.hidden_banner_title({ date: formatDate('2026-01-08T09:00:00Z') }))
				.length
		).toBe(2);
		expect(screen.getByRole('button', { name: m.document_resubmit() + ' · many' })).toBeTruthy();
		expect(screen.getByLabelText(m.rule_date_count())).toBeTruthy();
		// A document's field that changed while the person typed.
		const meanwhile = m.field_changed_meanwhile({ value: m.dev_sample_document() });
		expect(screen.getByText(meanwhile)).toBeTruthy();
		await screen.findByText(new RegExp(m.hidden_by_rule({ rule: quoted('Ausblenden') })));
	});
});
