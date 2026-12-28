import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { createRawSnippet } from 'svelte';
import { describe, expect, it, vi } from 'vitest';
import type { Check, FieldEvidence } from '#lib/document-view.ts';
import { m } from '#lib/paraglide/messages.js';
import FieldShell from './FieldShell.svelte';
import { candidateOf, checkOf, openCheck, sourceOf } from '#lib/testing/documents.ts';
import { lookupOf, proposalOf } from '#lib/testing/master-data.ts';
import { settled } from '#lib/testing/time.ts';

const input = createRawSnippet(() => ({ render: () => '<input id="field-amount" />' }));
const lookup = lookupOf({
	contacts: [],
	documentTypes: [],
	tags: [],
	fields: [],
	spaces: [],
	users: []
});

/** The evidence of a field whose quote stands on `pages`. */
function on(pages: number[]): FieldEvidence {
	const locations = pages.map((page) => ({
		page,
		boxes: [{ x: 0.1, y: 0.1, width: 0.2, height: 0.02 }]
	}));
	return { check: checkOf('field:amount', { locations }), open: false };
}

/** The page chips shown, of pages 1 to 20. */
const chips = () =>
	Array.from({ length: 20 }, (_, index) => index + 1).filter((page) =>
		screen.queryByRole('button', { name: m.source_jump({ page }) })
	);

describe('a field with the pages of its quote', () => {
	it('starts collapsed again when the field is read again on other pages', async () => {
		const user = userEvent.setup();
		const props = {
			key: 'field:amount',
			label: 'Betrag',
			inputId: 'field-amount',
			lookup,
			onfocus: () => {},
			onjump: () => {},
			children: input
		};
		// The quote stands on page 4 twice: one chip.
		const eight = [1, 2, 3, 4, 4, 5, 6, 7, 8];
		const { rerender } = render(FieldShell, { ...props, evidence: on(eight) });
		expect(chips()).toHaveLength(6);
		// Who speaks to the page says what they read: a chip's name begins with it.
		const more = screen.getByRole('button', { name: m.source_more({ count: 2 }) });
		// A target a finger hits, as the chips beside it.
		expect(more.className.split(' ')).toEqual(
			expect.arrayContaining(['relative', 'after:-inset-y-3'])
		);
		const shown = chips().map((page) =>
			screen.getByRole('button', { name: m.source_jump({ page }) })
		);
		for (const chip of [...shown, more]) {
			const text = chip.textContent?.trim() ?? '';
			expect(text).not.toBe('');
			expect(chip.getAttribute('aria-label')?.startsWith(text)).toBe(true);
		}
		await user.click(screen.getByRole('button', { name: m.source_more({ count: 2 }) }));
		expect(chips()).toHaveLength(8);
		// Loaded again with the same pages: it stays open.
		await rerender({ ...props, evidence: on(eight) });
		expect(chips()).toHaveLength(8);
		// Read again, now on other pages: collapsed, with the rest behind "+N".
		await rerender({ ...props, evidence: on([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]) });
		expect(chips()).toHaveLength(6);
		expect(screen.getByRole('button', { name: m.source_more({ count: 6 }) })).toBeTruthy();
	});
});

describe('the check of a field', () => {
	const props = {
		key: 'field:amount',
		label: 'Betrag',
		inputId: 'field-amount',
		lookup,
		onfocus: () => {},
		onjump: () => {},
		children: input
	};

	it('shows neither pages nor sources for a value that is no longer the one it checked', async () => {
		const { check } = on([1]);
		const candidates = [candidateOf('12', '12', [sourceOf('signal_llm')])];
		const evidence = { check: { ...check, value: '12', candidates }, open: false };
		const shown = () => [
			chips(),
			screen.queryAllByRole('button', { name: m.sources_details() }).length
		];
		const { rerender } = render(FieldShell, { ...props, evidence, applies: true });
		expect(shown()).toEqual([[1], 1]);
		await rerender({ applies: false });
		expect(shown()).toEqual([[], 0]);
	});

	it('names beside a confirmed value what a new version reads instead', () => {
		const check = openCheck('field:amount', 'differs', {
			reasons: [{ code: 'new_version_differs', params: {} }],
			suggestion: '13'
		});
		render(FieldShell, { ...props, review: true, evidence: { check, open: true } });
		const anew = screen.getByText(`${m.review_read_anew()}:`).closest('p')!;
		expect(anew.textContent?.replace(/\s+/g, ' ').trim()).toBe(`${m.review_read_anew()}: 13`);
	});

	it('marks the candidate the field holds, and no new name while it holds none', async () => {
		const check = openCheck('contact', 'two fit', {
			candidates: [candidateOf(null, 'Muster Netz'), candidateOf('c1', 'Stadtwerke Musterstadt')]
		});
		const contact = { ...props, key: 'contact', review: true, evidence: { check, open: true } };
		const held = () =>
			screen
				.getAllByRole('listitem')
				.filter((item) => within(item).queryByText(m.candidate_held()))
				.map((item) => within(item).getByText(/Must/).textContent);
		const { rerender } = render(FieldShell, { ...contact, current: null });
		expect(held()).toEqual([]);
		await rerender({ current: 'c1' });
		expect(held()).toEqual(['Stadtwerke Musterstadt']);
	});
});

describe('the mark of a field', () => {
	const props = {
		key: 'field:amount',
		label: 'Betrag',
		inputId: 'field-amount',
		lookup,
		onjump: () => {}
	};

	it('stays while the field holds the focus, and goes once the focus leaves it', async () => {
		const onfocus = vi.fn();
		render(FieldShell, { ...props, onfocus, children: input });
		const field = screen.getByRole('textbox');
		const shell = screen.getByRole('group');
		field.focus();
		expect(onfocus).toHaveBeenLastCalledWith('field:amount');
		onfocus.mockClear();
		await fireEvent.mouseLeave(shell);
		expect(onfocus).not.toHaveBeenCalled();
		field.blur();
		await waitFor(() => expect(onfocus).toHaveBeenLastCalledWith(null));
	});

	it('stays while a list the field opened holds the focus', async () => {
		const onfocus = vi.fn();
		const trigger = createRawSnippet(() => ({
			render: () => '<button id="field-amount" aria-expanded="true">Open</button>'
		}));
		render(FieldShell, { ...props, onfocus, children: trigger });
		const outside = window.document.createElement('button');
		window.document.body.append(outside);
		const button = screen.getByRole('button', { name: 'Betrag' });
		button.focus();
		onfocus.mockClear();
		// The popover stands outside the field in the page and takes the focus.
		outside.focus();
		await settled();
		expect(onfocus).not.toHaveBeenCalled();
		await fireEvent.mouseLeave(screen.getByRole('group'));
		expect(onfocus).not.toHaveBeenCalled();
		// Closed: the focus is elsewhere, the mark goes.
		button.setAttribute('aria-expanded', 'false');
		await fireEvent.mouseLeave(screen.getByRole('group'));
		expect(onfocus).toHaveBeenLastCalledWith(null);
		outside.remove();
	});
});

describe('a name the signals proposed as new', () => {
	const contactInput = createRawSnippet(() => ({ render: () => '<input id="doc-contact" />' }));
	const NAME = 'Muster Netz';
	/** An open contact field whose check proposes `NAME` as new; `candidates` as listed, none
	 * where a check from before the candidates of new names carries none. */
	const evidence = (candidates?: Check['candidates']): FieldEvidence => ({
		open: true,
		check: openCheck('contact', 'no value fits', { new_name: NAME, candidates })
	});
	const props = {
		key: 'contact',
		label: 'Kontakt',
		inputId: 'doc-contact',
		lookup,
		review: true,
		onfocus: () => {},
		onjump: () => {},
		onpick: () => {},
		children: contactInput
	};
	const offers = () => screen.queryAllByRole('button', { name: m.create_named({ name: NAME }) });

	it('is offered among the candidates to an admin also where none lists it', () => {
		render(FieldShell, { ...props, oncreate: () => {}, evidence: evidence() });
		expect(offers()).toHaveLength(1);
	});

	it('is offered once where a candidate makes it', () => {
		const offer = candidateOf(null, NAME, []);
		render(FieldShell, { ...props, oncreate: () => {}, evidence: evidence([offer]) });
		expect(offers()).toHaveLength(1);
	});

	it('is proposed by who may not make it, and only new to who may not propose it', () => {
		const onpropose = vi.fn();
		const { unmount } = render(FieldShell, { ...props, onpropose, evidence: evidence() });
		expect(offers()).toHaveLength(0);
		screen.getByRole('button', { name: m.propose_named({ name: NAME }) }).click();
		expect(onpropose).toHaveBeenCalledWith('contact', NAME);
		unmount();
		render(FieldShell, { ...props, evidence: evidence() });
		expect(screen.queryByRole('button', { name: m.propose_named({ name: NAME }) })).toBeNull();
		expect(screen.getByText(m.candidate_new())).toBeTruthy();
	});
});

describe('the hint that a proposed name waits', () => {
	const contactInput = createRawSnippet(() => ({ render: () => '<input id="doc-contact" />' }));
	const evidence = { open: true, check: openCheck('contact', 'no value fits') };
	const props = {
		key: 'contact',
		label: 'Kontakt',
		inputId: 'doc-contact',
		lookup,
		review: true,
		evidence,
		proposals: [proposalOf({ name: 'Muster Netz', status: 'open' })],
		document: 'd1',
		onfocus: () => {},
		onjump: () => {},
		onpick: () => {},
		children: contactInput
	};

	it('stands at an empty field', () => {
		render(FieldShell, { ...props, current: null });
		expect(screen.getByText(m.proposal_confirm_now_contact())).toBeTruthy();
	});

	it('stands at no field whose proposal is decided', () => {
		const decided = [proposalOf({ name: 'Muster Netz', status: 'rejected' })];
		render(FieldShell, { ...props, proposals: decided, current: null });
		expect(screen.queryByText(m.proposal_confirm_now_contact())).toBeNull();
	});

	it('stands at no field that holds a value', () => {
		render(FieldShell, { ...props, current: 'c1' });
		expect(screen.queryByText(m.proposal_confirm_now_contact())).toBeNull();
	});
});
