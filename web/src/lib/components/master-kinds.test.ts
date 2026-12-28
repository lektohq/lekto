import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Item, SimpleKind, TagKind } from '#lib/masterdata-api.ts';
import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
import type { TagScope } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, json, masterData, recording, type Sent } from '#lib/testing/api.ts';
import { contactOf, documentTypeOf, tagOf } from '#lib/testing/master-data.ts';
import { signIn } from '#lib/testing/session.ts';
import WithDialogs from '#lib/testing/WithDialogs.svelte';

// What the editor of master data has for each kind: which settings a tag of it has and how a
// new one starts, what saving sends, and whose right changes it.
interface Kind {
	kind: TagKind;
	scope: TagScope;
	/** Its name among the kinds a new tag can be. */
	title: string;
	parent: string;
	preview: string;
	/** Whether it can be set by hand only: a group always is, so nothing asks. */
	assigned: boolean;
	/** Whether a new one shows at documents. */
	shown: boolean;
	/** Whether it keeps its documents for a period. */
	keeps: boolean;
	/** Whether one that exists can be closed. */
	closes: boolean;
	/** What who only sees it may not change, as the note names it. */
	word: string;
}

const KINDS: Kind[] = [
	{
		kind: 'tags',
		scope: 'document',
		title: m.tag_kind_document(),
		parent: m.tag_parent(),
		preview: m.tag_preview_document(),
		assigned: true,
		shown: true,
		keeps: true,
		closes: true,
		word: m.role_word_tags()
	},
	{
		kind: 'contact-groups',
		scope: 'contact',
		title: m.tag_kind_contact(),
		parent: m.tag_parent_group(),
		preview: m.tag_preview_group(),
		assigned: false,
		shown: false,
		keeps: false,
		closes: false,
		word: m.role_word_contacts()
	},
	{
		kind: 'type-groups',
		scope: 'document_type',
		title: m.tag_kind_type(),
		parent: m.tag_parent_group(),
		preview: m.tag_preview_group(),
		assigned: false,
		shown: false,
		keeps: true,
		closes: false,
		word: m.role_word_document_types()
	},
	{
		kind: 'topics',
		scope: 'topic',
		title: m.tag_kind_topic(),
		parent: m.topic_parent(),
		preview: m.tag_preview_topic(),
		assigned: true,
		shown: true,
		keeps: false,
		closes: false,
		word: m.role_word_tags()
	}
];

let sent: Sent[];

beforeEach(() => {
	signIn('admin', { id: 'admin', username: 'admin' });
	sent = [];
	vi.stubGlobal(
		'fetch',
		fakeApi(
			recording(
				{
					...masterData({
						tags: KINDS.map(({ kind, scope }) => tagOf({ id: kind, name: `Of ${kind}`, scope }))
					}),
					'GET /api/v1/pipeline': () => ({
						nodes: [],
						vision: null,
						logo_fetch: false,
						meaning_search: false
					}),
					'GET /api/v1/contacts/x': () => contactOf({ id: 'x', name: 'Beispiel' }),
					'GET /api/v1/rules': () => [],
					'POST /api/v1/tags': () => json(tagOf({ id: 'new' }), 201)
				},
				sent
			)
		)
	);
});

afterEach(() => {
	masterDataDialogs.close();
	session.clear();
});

const byHand = () => screen.queryByRole('switch', { name: m.tag_assignment_manual() });
const shown = () => screen.getByRole('switch', { name: m.tag_shown() });
const keeping = () => screen.queryByRole('group', { name: m.retention_section() });
const closed = () => screen.queryByRole('switch', { name: m.tag_closed() });

/** Opens a new tag of `kind`, as its own list does. */
async function own({ kind }: Kind) {
	masterDataDialogs.open(kind);
	await screen.findByRole('dialog');
}
/** Opens a new tag and chooses its kind there, after another one. */
async function chosen({ title }: Kind) {
	masterDataDialogs.open('any-tag');
	const kinds = await screen.findByRole('group', { name: m.tag_kind() });
	for (const each of [...KINDS.map((other) => other.title).filter((t) => t !== title), title]) {
		await userEvent.click(within(kinds).getByLabelText(each, { exact: false }));
	}
}

describe.each([
	['opened as its kind', own],
	['its kind chosen first', chosen]
] as const)('a new tag, %s', (_way, open) => {
	it.each(KINDS)('$kind: what it can be set to, and how it starts', async (each) => {
		render(WithDialogs);
		await open(each);
		expect(screen.getByLabelText(each.parent)).toBeTruthy();
		expect(screen.getByText(each.preview)).toBeTruthy();
		expect(byHand()?.getAttribute('aria-checked')).toBe(each.assigned ? 'false' : undefined);
		expect(shown().getAttribute('aria-checked')).toBe(String(each.shown));
		expect(keeping() !== null).toBe(each.keeps);
		// Closing is for one that exists.
		expect(closed()).toBeNull();
	});

	it.each(KINDS)('$kind: what making it sends', async (each) => {
		const user = userEvent.setup();
		render(WithDialogs);
		await open(each);
		await user.type(screen.getByLabelText(m.field_name()), 'Beispiel');
		if (each.keeps) {
			await user.click(
				within(keeping()!).getByRole('button', { name: m.retention_for_good_label() })
			);
		}
		await user.click(screen.getByRole('button', { name: m.create() }));
		await waitFor(() => expect(masterDataDialogs.request).toBeNull());
		expect(sent.find(({ method }) => method === 'POST')?.body).toEqual({
			name: 'Beispiel',
			scope: each.scope,
			parent_id: null,
			shown: each.shown,
			icon: null,
			color: null,
			...(each.assigned ? { assignment: 'auto' } : {}),
			...(each.keeps ? { retention: { never: true } } : {})
		});
	});
});

/** What the picker labelled `label` offers, once opened. */
async function offered(label: string) {
	await userEvent.click(
		within(screen.getByRole('group', { name: label })).getByRole('button', {
			name: /./,
			expanded: false
		})
	);
	const choices = await screen.findAllByText(/^Of /);
	return choices.map((choice) => choice.textContent.trim());
}

describe('the tags to choose from', () => {
	it('drops the parent chosen as the new tag becomes one of another kind', async () => {
		const [tag, group] = KINDS;
		render(WithDialogs);
		masterDataDialogs.open('any-tag');
		const kinds = await screen.findByRole('group', { name: m.tag_kind() });
		await userEvent.click(within(kinds).getByLabelText(tag.title, { exact: false }));
		expect(await offered(tag.parent)).toEqual(['Of tags']);
		await userEvent.click(screen.getByText('Of tags'));
		await waitFor(() =>
			expect(
				within(screen.getByRole('group', { name: tag.parent })).getByText('Of tags')
			).toBeTruthy()
		);
		await userEvent.click(within(kinds).getByLabelText(group.title, { exact: false }));
		await userEvent.type(screen.getByLabelText(m.field_name()), 'Beispiel');
		await userEvent.click(screen.getByRole('button', { name: m.create() }));
		await waitFor(() => expect(masterDataDialogs.request).toBeNull());
		const made = sent.find(({ method }) => method === 'POST')?.body;
		expect(made).toMatchObject({ scope: group.scope, parent_id: null });
	});

	it.each([
		['contacts', 'Of contact-groups'],
		['document-types', 'Of type-groups']
	] as const)('%s: groups of their own', async (kind, group) => {
		render(WithDialogs);
		masterDataDialogs.open(kind);
		await screen.findByRole('dialog');
		expect(await offered(m.master_groups())).toEqual([group]);
	});
});

describe('a tag that exists', () => {
	it.each(KINDS)('$kind: closes only as a document tag', async (each) => {
		render(WithDialogs);
		masterDataDialogs.open(
			each.kind,
			tagOf({ id: 't', name: 'Beispiel', scope: each.scope }) as Item
		);
		await screen.findByRole('dialog');
		expect(closed() !== null).toBe(each.closes);
	});
});

describe('who may change it', () => {
	const ITEMS: { kind: SimpleKind; item: Item; word: string }[] = [
		{
			kind: 'contacts',
			item: contactOf({ id: 'x', name: 'Beispiel' }) as Item,
			word: m.role_word_contacts()
		},
		{
			kind: 'document-types',
			item: documentTypeOf({ id: 'x', name: 'Beispiel' }) as Item,
			word: m.role_word_document_types()
		},
		...KINDS.map(({ kind, scope, word }) => ({
			kind,
			item: tagOf({ id: 'x', name: 'Beispiel', scope }) as Item,
			word
		}))
	];

	it.each(ITEMS)('$kind: says so to who only sees it', async ({ kind, item, word }) => {
		signIn('user', { roles: [] });
		render(WithDialogs);
		masterDataDialogs.open(kind, item);
		const dialog = await screen.findByRole('dialog', { name: 'Beispiel' });
		expect(within(dialog).getByText(m.master_read_only({ kinds: word }))).toBeTruthy();
		expect(within(dialog).queryByRole('button', { name: m.save() })).toBeNull();
	});
});

describe('the fields a period counts from', () => {
	it.each([
		['contacts', false],
		['document-types', true],
		['any-tag', true],
		...KINDS.map(({ kind, keeps }) => [kind, keeps] as const)
	] as const)('%s: asked for only where one is set (%s)', async (kind, keeps) => {
		render(WithDialogs);
		masterDataDialogs.open(kind);
		await screen.findByRole('dialog');
		expect(sent.some(({ path }) => path === '/api/v1/fields')).toBe(keeps);
	});
});
