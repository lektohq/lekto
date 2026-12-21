import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { iconLabel } from '#lib/icons/labels.ts';
import type { Item } from '#lib/masterdata-api.ts';
import { signIn } from '#lib/testing/session.ts';
import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import WithDialogs from '#lib/testing/WithDialogs.svelte';
import { fakeApi, json, masterData, noContent, problem, type Routes } from '#lib/testing/api.ts';
import { left } from '#lib/testing/layers.ts';
import { fieldOf } from '#lib/testing/master-data.ts';
import { optionsOf } from '#lib/testing/select.ts';
import { elapse, fakeTime, settled } from '#lib/testing/time.ts';
import { usageLabel } from '#lib/components/UsageCount.svelte';
import { newPeriod } from '#lib/resubmission.ts';
import { describeDate } from '#lib/rules/describe.ts';
import { dateToApi } from '#lib/rules/model.ts';

const PAYSLIP = '0199a6c4-0000-7000-8000-0000000000e1';
const RULE = '0199a6c4-0000-7000-8000-0000000000f1';
let fetchMock: ReturnType<typeof fakeApi>;

function tag(id: string, path: string[], parent: string | null, scope = 'document') {
	return {
		id,
		name: path[path.length - 1],
		path,
		parent_id: parent,
		scope,
		assignment: scope === 'document' ? 'auto' : 'manual',
		shown: scope === 'document',
		created_at: '2026-10-16T12:00:00Z'
	};
}

const TAGS = [
	tag('t1', ['Insurance'], null),
	tag('t2', ['Insurance', 'Health'], 't1'),
	tag('t3', ['Insurance', 'Health', 'Dental'], 't2'),
	tag('g1', ['Insurer'], null, 'contact'),
	{ ...tag('p1', ['Arbeit'], null, 'topic'), assignment: 'auto', shown: true },
	{ ...tag('p2', ['Krankenversicherung'], null, 'topic'), assignment: 'auto', shown: true }
];

const FETCHED = {
	source: 'fetched',
	domain: 'nord.example',
	stored_at: '2026-10-17T10:00:00Z',
	url: '/api/v1/contacts/c1/logo?v=1'
};
const UPLOADED = {
	...FETCHED,
	source: 'uploaded',
	domain: null,
	url: '/api/v1/contacts/c1/logo?v=2'
};
const CONTACT = {
	id: 'c1',
	name: 'Nord Muster Versicherungsgruppe',
	aliases: [],
	identifiers: [{ kind: 'email_domain', value: 'nord.example', source: 'manual', topic_id: null }],
	group_ids: [],
	topic_ids: [],
	logo: FETCHED,
	logo_failure: null,
	version: 3,
	created_at: '2026-10-17T12:00:00Z'
};

/** The API the dialogs read: the payslip type with the rule it manages, the tags, the pipeline,
 * the logo of c1, a template's preview; `more` before these. */
function serve(more: Routes = {}) {
	fetchMock = fakeApi({
		...masterData({ tags: TAGS }),
		[`GET /api/v1/document-types/${PAYSLIP}`]: () => ({
			id: PAYSLIP,
			name: 'Lohnabrechnung',
			description: null,
			title_pattern: "{{ document_date | date: '%Y/%m' }}",
			created_at: '2026-10-13T12:00:00Z'
		}),
		'GET /api/v1/rules': () => [
			{ id: RULE, name: 'Lohnabrechnung', managed_by_document_type_id: PAYSLIP }
		],
		'GET /api/v1/pipeline': () => ({
			nodes: [],
			vision: null,
			logo_fetch: true,
			meaning_search: false
		}),
		// A logo changed in the dialog reads the contact's version again.
		'GET /api/v1/contacts/c1': () => CONTACT,
		// Saving answers with what was saved.
		'PATCH /api/v1/contacts/c1': () => CONTACT,
		'PATCH /api/v1/tags/t2': () => TAGS[1],
		'POST /api/v1/tags': () => json(tag('new', ['Neu'], null), 201),
		'PUT /api/v1/contacts/c1/logo': () => ({ ...CONTACT, logo: UPLOADED, logo_failure: null }),
		'DELETE /api/v1/contacts/c1/logo': () => noContent(),
		'POST /api/v1/contacts/c1/logo/fetch': () => new Response(null, { status: 202 }),
		'GET /api/v1/documents': () => ({ items: [], next_cursor: null }),
		'POST /api/v1/templates/preview': () => ({
			used: [],
			rendered: null,
			missing: null,
			error: null
		}),
		...more
	});
	vi.stubGlobal('fetch', fetchMock);
}

beforeEach(() => {
	signIn('admin', { id: 'admin', username: 'admin' });
	serve();
});

/** Opens `contact` as a list does, with its object; the dialog reads it afresh, as served. */
function openContact(contact: { id: string }) {
	serve({ [`GET /api/v1/contacts/${contact.id}`]: () => contact });
	masterDataDialogs.open('contacts', contact as unknown as Item);
}

afterEach(() => {
	masterDataDialogs.finishAll();
	masterDataDialogs.close();
	phone.override(null);
	session.clear();
});

/** The choice of a tag field, wider than a phone a popover: its title names it. */
async function pickerNamed(name: string): Promise<HTMLElement> {
	let found: HTMLElement | undefined;
	await waitFor(() => {
		found = screen.getAllByRole('dialog', { hidden: true }).find((dialog) => {
			const title = document.getElementById(dialog.getAttribute('aria-labelledby') ?? '');
			return title?.textContent?.trim() === name;
		});
		expect(found).toBeTruthy();
	});
	return found!;
}

/** The parents a tag's dialog offers under `label` (the tag picker with one choice), opened by
 * the chosen one's chip or by the dashed chip `add`. */
async function parentChoices(label: string, open: { chosen: string } | { add: string }) {
	const field = screen.getByRole('group', { name: label });
	const opener = 'chosen' in open ? m.picker_change({ name: open.chosen }) : open.add;
	await userEvent.click(within(field).getByRole('button', { name: opener }));
	const picker = await pickerNamed(label);
	// The choice stands beside the dialog, which hides the rest of the page from roles.
	const radios = await within(picker).findAllByRole('radio', { hidden: true });
	return radios.map((radio) => radio.getAttribute('aria-label'));
}

/** Choose `name` in the open choice of one tag, which closes it. Hidden from roles beside the
 * dialog, the radio has no accessible name there; its `aria-label` names it. */
async function pickRadio(name: string) {
	const radio = [...document.querySelectorAll<HTMLInputElement>('input[type="radio"]')].find(
		(input) => input.getAttribute('aria-label') === name
	);
	expect(radio).toBeTruthy();
	await userEvent.click(radio!);
	await left(radio!);
}

/** Whether the switch row named `name` is on. */
function switchedOn(name: string): boolean {
	return screen.getByRole('switch', { name }).getAttribute('aria-checked') === 'true';
}

describe('MasterDataDialogHost', () => {
	it('opens a document type from anywhere and links the rule of its pattern', async () => {
		render(WithDialogs);
		masterDataDialogs.open('document-types', PAYSLIP);
		expect(await screen.findByDisplayValue('Lohnabrechnung')).toBeTruthy();
		const link = await screen.findByRole('link', { name: m.master_title_rule() });
		expect(link.getAttribute('href')).toContain(`/rules/${RULE}`);
	});

	it('opens a type a list hands over whole, without loading it again', async () => {
		render(WithDialogs);
		masterDataDialogs.open('document-types', {
			id: PAYSLIP,
			name: 'Lohnabrechnung',
			description: null,
			title_pattern: null,
			created_at: '2026-10-13T12:00:00Z'
		});
		expect(await screen.findByDisplayValue('Lohnabrechnung')).toBeTruthy();
		expect(await screen.findByRole('link', { name: m.master_title_rule() })).toBeTruthy();
		const paths = fetchMock.mock.calls.map((call) => new URL(call[0].url).pathname);
		expect(paths).not.toContain(`/api/v1/document-types/${PAYSLIP}`);
	});

	it('has no link back to the rule it was opened from', async () => {
		render(WithDialogs);
		masterDataDialogs.open('document-types', PAYSLIP, { fromRule: RULE });
		expect(await screen.findByDisplayValue('Lohnabrechnung')).toBeTruthy();
		expect(screen.queryByRole('link', { name: m.master_title_rule() })).toBeNull();
		const paths = fetchMock.mock.calls.map((call) => new URL(call[0].url).pathname);
		expect(paths).not.toContain('/api/v1/rules');
	});

	it('offers a tag the tags of its scope as parents, never itself or one below it', async () => {
		render(WithDialogs);
		masterDataDialogs.open('tags', TAGS[1] as Item);
		expect(await screen.findByDisplayValue('Health')).toBeTruthy();
		expect(switchedOn(m.tag_assignment_manual())).toBe(false);
		// The parent is a chip; its name opens the choice, a click there chooses and closes it.
		expect(await parentChoices(m.tag_parent(), { chosen: 'Insurance' })).toEqual(['Insurance']);
		await pickRadio('Insurance');
		// Its × puts the tag at the top level.
		const parent = screen.getByRole('group', { name: m.tag_parent() });
		await userEvent.click(
			within(parent).getByRole('button', { name: m.rule_remove_value({ name: 'Insurance' }) })
		);
		expect(within(parent).getByRole('button', { name: m.field_tag_add() })).toBeTruthy();
		await userEvent.click(screen.getByRole('button', { name: m.save() }));
		const patch = fetchMock.mock.calls
			.map((call) => call[0])
			.find((request) => request.method === 'PATCH');
		expect((await patch!.json()).parent_id).toBeNull();
	});

	it('asks a group neither how it is set nor for a document tag as parent', async () => {
		render(WithDialogs);
		masterDataDialogs.open('contact-groups');
		expect(await screen.findByRole('group', { name: m.tag_parent_group() })).toBeTruthy();
		expect(screen.queryByRole('switch', { name: m.tag_assignment_manual() })).toBeNull();
		expect(switchedOn(m.tag_shown())).toBe(false);
		expect(screen.getByText(m.tag_group_shown_line())).toBeTruthy();
		expect(await parentChoices(m.tag_parent_group(), { add: m.picker_add_group_label() })).toEqual([
			'Insurer'
		]);
	});
});

describe('who may create but not maintain', () => {
	it('sees a document type without changing, deleting or exporting it', async () => {
		signIn('user', { roles: ['manage:document_types_create'] });
		render(WithDialogs);
		masterDataDialogs.open('document-types', PAYSLIP);
		const dialog = await screen.findByRole('dialog', { name: 'Lohnabrechnung' });
		const note = m.master_read_only({ kinds: m.role_word_document_types() });
		expect(within(dialog).getByText(note)).toBeTruthy();
		const name = within(dialog).getByDisplayValue('Lohnabrechnung');
		expect(name.closest('fieldset')?.disabled).toBe(true);
		// The title pattern as text, without its editor.
		const pattern = within(dialog).getByRole('textbox', { name: m.master_title_pattern() });
		expect(pattern.getAttribute('aria-readonly')).toBe('true');
		expect(within(dialog).queryByRole('button', { name: m.template_editor_open() })).toBeNull();
		for (const action of [
			m.save(),
			m.master_delete({ name: 'Lohnabrechnung' }),
			m.preset_export()
		]) {
			expect(within(dialog).queryByRole('button', { name: action })).toBeNull();
		}
	});

	it('creates a contact without what maintaining covers: its topics and identifiers', async () => {
		signIn('user', { roles: ['manage:contacts_create'] });
		render(WithDialogs);
		masterDataDialogs.open('contacts');
		const dialog = await screen.findByRole('dialog', { name: m.master_add_contact() });
		expect(within(dialog).getByRole('button', { name: m.create() })).toBeTruthy();
		expect(within(dialog).getByRole('textbox', { name: m.field_name() })).toBeTruthy();
		expect(within(dialog).getByLabelText(m.field_name()).closest('fieldset')?.disabled).toBe(false);
		expect(within(dialog).queryByText(m.master_topics())).toBeNull();
		expect(
			within(dialog).queryByRole('button', { name: new RegExp(m.master_identifiers()) })
		).toBeNull();
	});

	it('creates a document type without its title pattern and retention', async () => {
		signIn('user', { roles: ['manage:document_types_create'] });
		render(WithDialogs);
		masterDataDialogs.open('document-types');
		const dialog = await screen.findByRole('dialog', { name: m.master_add_type() });
		expect(within(dialog).getByRole('button', { name: m.create() })).toBeTruthy();
		expect(within(dialog).queryByText(m.master_title_pattern())).toBeNull();
		expect(within(dialog).queryByText(m.retention_section())).toBeNull();
	});

	it('changes a tag with the right to maintain the tags', async () => {
		signIn('user', { roles: ['manage:tags'] });
		render(WithDialogs);
		masterDataDialogs.open('tags', TAGS[1] as Item);
		expect(await screen.findByRole('button', { name: m.save() })).toBeTruthy();
	});

	it('sees a group of contacts with the right to maintain the tags, which do not hold it', async () => {
		signIn('user', { roles: ['manage:tags', 'manage:contacts_create'] });
		render(WithDialogs);
		masterDataDialogs.open('contact-groups', TAGS[3] as Item);
		const note = m.master_read_only({ kinds: m.role_word_contacts() });
		expect(await screen.findByText(note)).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.save() })).toBeNull();
	});
});

describe('a new tag of a kind the user may create', () => {
	// A contact group goes with the contacts, a type group with the document types, a topic and a
	// document tag with the tags.
	it.each([
		['manage:contacts_create', [m.tag_kind_contact()]],
		['manage:document_types_create', [m.tag_kind_type()]],
		['manage:tags_create', [m.tag_kind_document(), m.tag_kind_topic()]],
		['manage:contacts', []],
		['manage:fields_create', []]
	] as const)('offers with %s the kinds %j', async (right, titles) => {
		signIn('user', { roles: [right] });
		render(WithDialogs);
		masterDataDialogs.open('any-tag');
		await screen.findByRole('dialog');
		const offered = screen.queryAllByRole('radio');
		expect(offered).toHaveLength(titles.length);
		for (const title of titles) {
			expect(screen.getByLabelText(title, { exact: false })).toBeTruthy();
		}
	});
});

describe('who maintains the types but not the fields', () => {
	it('sees the fields of a type and saves it without them', async () => {
		signIn('user', { roles: ['manage:document_types'] });
		serve({ [`PATCH /api/v1/document-types/${PAYSLIP}`]: () => ({ id: PAYSLIP }) });
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('document-types', PAYSLIP);
		const dialog = await screen.findByRole('dialog', {
			name: m.master_edit({ name: 'Lohnabrechnung' })
		});
		await user.click(
			within(dialog).getByRole('button', { name: new RegExp(m.master_type_fields()) })
		);
		const note = m.master_read_only({ kinds: m.role_word_fields() });
		expect(within(dialog).getByText(note)).toBeTruthy();
		const list = within(dialog).getByRole('group', { name: m.master_type_fields() });
		expect(list.closest('fieldset')?.disabled).toBe(true);
		await user.click(within(dialog).getByRole('button', { name: m.save() }));
		await waitFor(() =>
			expect(fetchMock.mock.calls.some(([r]) => r.method === 'PATCH')).toBe(true)
		);
		const sent = fetchMock.mock.calls
			.map(([request]) => request)
			.filter((request) => request.method !== 'GET' && !request.url.endsWith('/templates/preview'))
			.map((request) => `${request.method} ${new URL(request.url).pathname}`);
		expect(sent).toEqual([`PATCH /api/v1/document-types/${PAYSLIP}`]);
	});
});

describe('saving', () => {
	it('creates a document type with its fields in one request', async () => {
		// A type and its fields are all or nothing; no second request.
		serve({
			'POST /api/v1/document-types': () =>
				json({ id: 'new', name: 'Rechnung', created_at: '2026-10-24T12:00:00Z' }, 201),
			'GET /api/v1/rules': () => []
		});
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('document-types');
		await user.type(await screen.findByLabelText(m.field_name()), 'Rechnung');
		// A type others refer to by a number.
		await user.click(screen.getByRole('checkbox', { name: m.master_relation_target() }));
		await user.click(screen.getByRole('button', { name: m.create() }));
		await waitFor(() => expect(fetchMock.mock.calls.some(([r]) => r.method === 'POST')).toBe(true));
		const changing = fetchMock.mock.calls
			.map(([request]) => request)
			.filter((request) => request.method !== 'GET');
		const sent = changing.map((request) => `${request.method} ${new URL(request.url).pathname}`);
		expect(sent.filter((call) => !call.endsWith('/templates/preview'))).toEqual([
			'POST /api/v1/document-types'
		]);
		const post = changing.find(
			(request) => request.method === 'POST' && request.url.endsWith('/document-types')
		)!;
		expect(await post.clone().json()).toMatchObject({
			name: 'Rechnung',
			fields: [],
			relation_target: true
		});
	});
});

describe('tabs', () => {
	it('shows a contact’s identifiers in a tab of their own, counted', async () => {
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('contacts', CONTACT as unknown as Item);
		expect(await screen.findByDisplayValue('Nord Muster Versicherungsgruppe')).toBeTruthy();
		const tabs = screen.getByRole('group', {
			name: m.master_edit({ name: 'Nord Muster Versicherungsgruppe' })
		});
		const [general, identifiers] = within(tabs).getAllByRole('button');
		expect(general.getAttribute('aria-pressed')).toBe('true');
		expect(identifiers.textContent).toContain(m.master_identifiers());
		expect(identifiers.textContent).toContain('1');
		expect(screen.queryByRole('button', { name: /^nord\.example/ })).toBeNull();
		await user.click(identifiers);
		expect(screen.getByRole('button', { name: /^nord\.example/ })).toBeTruthy();
		expect(screen.queryByDisplayValue('Nord Muster Versicherungsgruppe')).toBeNull();
	});

	it('fetches the users a number may belong to once, not on every switch to the tab', async () => {
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('contacts', CONTACT as unknown as Item);
		expect(await screen.findByDisplayValue('Nord Muster Versicherungsgruppe')).toBeTruthy();
		const identifiers = screen.getByRole('button', {
			name: new RegExp(`^${m.master_identifiers()}`)
		});
		await user.click(identifiers);
		await user.click(screen.getByRole('button', { name: m.master_tab_general() }));
		await user.click(identifiers);
		const users = () =>
			fetchMock.mock.calls.filter((call) => new URL(call[0].url).pathname === '/api/v1/users');
		await waitFor(() => expect(users()).toHaveLength(1));
		await settled();
		expect(users()).toHaveLength(1);
	});

	it('opens the tab and the line of an identifier the API refuses', async () => {
		const user = userEvent.setup();
		serve({
			'PATCH /api/v1/contacts/c1': () => problem(422, { detail: "'DE00 1234' is not a valid IBAN" })
		});
		render(WithDialogs);
		masterDataDialogs.open('contacts', CONTACT as unknown as Item);
		expect(await screen.findByDisplayValue('Nord Muster Versicherungsgruppe')).toBeTruthy();
		await user.click(
			screen.getByRole('button', { name: new RegExp(`^${m.master_identifiers()}`) })
		);
		await user.click(screen.getByRole('button', { name: m.identifier_add_short() }));
		await user.type(screen.getByLabelText(m.identifier_value()), 'DE00 1234');
		await user.click(screen.getByRole('button', { name: m.master_tab_general() }));
		await user.click(screen.getByRole('button', { name: m.save() }));
		const tab = await screen.findByRole('button', {
			name: new RegExp(`^${m.master_identifiers()}`)
		});
		await waitFor(() => expect(tab.getAttribute('aria-pressed')).toBe('true'));
		expect(tab.textContent).toContain(m.editor_tab_problem());
		const value = screen.getByLabelText(m.identifier_value());
		expect(value.getAttribute('aria-invalid')).toBe('true');
		expect(
			screen.getAllByRole('alert').some((alert) => alert.textContent?.includes('not a valid IBAN'))
		).toBe(true);
	});

	it('has none for a tag', async () => {
		render(WithDialogs);
		masterDataDialogs.open('tags', TAGS[2] as Item);
		expect(await screen.findByDisplayValue('Dental')).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.master_tab_general() })).toBeNull();
	});
});

describe('a contact changed meanwhile', () => {
	const patched = async () => {
		const patch = fetchMock.mock.calls.map((call) => call[0]).find((r) => r.method === 'PATCH');
		return (await patch!.clone().json()) as { version?: number };
	};

	it('is refused: the dialog stays open with what was typed and says why', async () => {
		const user = userEvent.setup();
		serve({
			'PATCH /api/v1/contacts/c1': () =>
				problem(409, {
					code: 'contact_changed_meanwhile',
					params: { contact: 'Nord Muster Versicherungsgruppe' }
				})
		});
		render(WithDialogs);
		masterDataDialogs.open('contacts', CONTACT as unknown as Item);
		const name = await screen.findByDisplayValue('Nord Muster Versicherungsgruppe');
		await user.clear(name);
		await user.type(name, 'Nord Muster');
		await user.click(screen.getByRole('button', { name: m.save() }));
		const said = m.reason_contact_changed_meanwhile({
			contact: 'Nord Muster Versicherungsgruppe'
		});
		await waitFor(() =>
			expect(screen.getAllByRole('alert').some((alert) => alert.textContent?.includes(said))).toBe(
				true
			)
		);
		expect((await patched()).version).toBe(3);
		expect(screen.getByDisplayValue('Nord Muster')).toBeTruthy();
	});

	it('goes on from the version its own logo raised, not from one raised by someone else too', async () => {
		for (const [after, sent] of [
			[4, 4],
			[5, 3]
		]) {
			const user = userEvent.setup();
			// Read at 3 when the dialog opens, at `after` once its logo is uploaded.
			let uploaded = false;
			serve({
				'PUT /api/v1/contacts/c1/logo': () => {
					uploaded = true;
					return { ...CONTACT, logo: UPLOADED, logo_failure: null };
				},
				'GET /api/v1/contacts/c1': () =>
					uploaded ? { ...CONTACT, logo: UPLOADED, version: after } : CONTACT
			});
			const { unmount } = render(WithDialogs);
			masterDataDialogs.open('contacts', CONTACT as unknown as Item);
			expect(await screen.findByDisplayValue('Nord Muster Versicherungsgruppe')).toBeTruthy();
			const input = document.querySelector('input[type="file"]') as HTMLInputElement;
			await user.upload(
				input,
				new File([new Uint8Array([137, 80, 78, 71])], 'logo.png', { type: 'image/png' })
			);
			await waitFor(() =>
				expect(
					fetchMock.mock.calls.some(
						(call) => call[0].method === 'GET' && call[0].url.endsWith('/contacts/c1')
					)
				).toBe(true)
			);
			await settled();
			await user.click(screen.getByRole('button', { name: m.save() }));
			await waitFor(async () => expect((await patched()).version).toBe(sent));
			masterDataDialogs.close();
			unmount();
		}
	});
});

describe('a contact’s spellings', () => {
	it('are chips, sent as a list', async () => {
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('contacts', CONTACT as unknown as Item);
		expect(await screen.findByDisplayValue('Nord Muster Versicherungsgruppe')).toBeTruthy();
		const spellings = screen.getByRole('group', { name: m.master_aliases() });
		await user.click(within(spellings).getByRole('button', { name: m.alias_add() }));
		await user.type(within(spellings).getByLabelText(m.alias_input()), 'Nord Muster KV{Enter}');
		await user.click(screen.getByRole('button', { name: m.save() }));
		const patch = fetchMock.mock.calls.map((call) => call[0]).find((r) => r.method === 'PATCH');
		expect((await patch!.json()).aliases).toEqual(['Nord Muster KV']);
	});
});

describe('a contact’s topics', () => {
	it('enables topics and lets its identifiers point to one of them', async () => {
		render(WithDialogs);
		const contact = {
			id: 'c1',
			name: 'Nord',
			aliases: [],
			identifiers: [{ kind: 'personnel_number', value: '4711', source: 'manual', topic_id: 'p1' }],
			group_ids: [],
			topic_ids: ['p1'],
			created_at: '2026-10-17T12:00:00Z'
		};
		openContact(contact);
		expect(await screen.findByDisplayValue('Nord')).toBeTruthy();
		// The identifiers have a tab of their own.
		const openTab = (name: string) =>
			userEvent.click(screen.getByRole('button', { name: new RegExp(`^${name}`) }));
		await openTab(m.master_identifiers());
		// Each identifier is a line that opens.
		await userEvent.click(screen.getByRole('button', { name: /^4711/ }));
		// Its topic is the tag picker with one choice; its chip's name opens the choice.
		const topic = () => screen.getByRole('group', { name: m.identifier_topic() });
		const radios = () => [...document.querySelectorAll<HTMLInputElement>('input[type="radio"]')];
		const topicChoices = async (chosen: string) => {
			await userEvent.click(
				within(topic()).getByRole('button', { name: m.picker_change({ name: chosen }) })
			);
			await waitFor(() => expect(radios().length).toBeGreaterThan(0));
			return radios().map((radio) => radio.getAttribute('aria-label'));
		};
		expect(await topicChoices('Arbeit')).toEqual(['Arbeit']);
		// The chosen one clicked again closes the choice.
		await userEvent.click(radios()[0]);
		await waitFor(() => expect(radios()).toEqual([]));
		// Enabling another (in the picker over the dialog) offers it to the identifiers.
		await openTab(m.master_tab_general());
		const chips = screen.getByRole('group', { name: m.master_topics() });
		expect(within(chips).getByText('Arbeit')).toBeTruthy();
		await userEvent.click(within(chips).getByRole('button', { name: m.picker_add_topic_label() }));
		const picker = await pickerNamed(m.master_topics());
		await userEvent.click(within(picker).getByLabelText('Krankenversicherung'));
		await userEvent.click(within(picker).getByText(m.picker_done()));
		expect(within(chips).getByText('Krankenversicherung')).toBeTruthy();
		// Back in its tab, the line is still open.
		await openTab(m.master_identifiers());
		expect(await topicChoices('Arbeit')).toEqual(['Arbeit', 'Krankenversicherung']);
		await userEvent.click(radios()[1]);
		await waitFor(() => expect(radios()).toEqual([]));
		expect(within(topic()).getByText('Krankenversicherung')).toBeTruthy();
		await userEvent.click(screen.getByRole('button', { name: m.save() }));
		const patch = fetchMock.mock.calls
			.map((call) => call[0])
			.find((request) => request.method === 'PATCH');
		const body = await patch?.json();
		expect(body.topic_ids).toEqual(['p1', 'p2']);
		expect(body.identifiers).toEqual([{ kind: 'personnel_number', value: '4711', topic_id: 'p2' }]);
	});
});

describe('looks', () => {
	it('gives a tag an icon and a colour, shown in a preview', async () => {
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('tags', TAGS[1] as Item);
		expect(await screen.findByDisplayValue('Health')).toBeTruthy();
		await user.click(screen.getByRole('button', { name: m.icon_choose() }));
		await user.click(await screen.findByRole('button', { name: iconLabel('piggy-bank') }));
		await user.click(screen.getByRole('radio', { name: m.color_teal() }));
		const preview = document.querySelector('[data-color="teal"]');
		expect(preview?.textContent?.trim()).toBe('Health');
		await user.click(screen.getByRole('button', { name: m.save() }));
		const patch = fetchMock.mock.calls
			.map((call) => call[0])
			.find((request) => request.method === 'PATCH');
		const body = await patch?.json();
		expect([body.icon, body.color]).toEqual(['piggy-bank', 'teal']);
	});

	/** The body of the request `method` `path` sent last. */
	async function sentBody(method: string, path: string): Promise<Record<string, unknown>> {
		const request = fetchMock.mock.calls
			.map((call) => call[0])
			.filter((sent) => sent.method === method && new URL(sent.url).pathname === path)
			.at(-1);
		expect(request).toBeTruthy();
		return request!.clone().json();
	}

	it('keeps the documents of a type for a period, and says what it would mean today', async () => {
		const outlook = vi.fn(() => ({ documents: 120, expired: 4 }));
		serve({
			[`POST /api/v1/document-types/${PAYSLIP}/retention-outlook`]: outlook,
			[`PATCH /api/v1/document-types/${PAYSLIP}`]: () => ({}),
			[`PUT /api/v1/document-types/${PAYSLIP}/fields`]: () => []
		});
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('document-types', PAYSLIP);
		expect(await screen.findByDisplayValue('Lohnabrechnung')).toBeTruthy();
		const modes = screen.getByRole('group', { name: m.retention_section() });
		expect(within(modes).getByRole('button', { name: m.retention_none() }).ariaPressed).toBe(
			'true'
		);
		await user.click(within(modes).getByRole('button', { name: m.retention_mode_period() }));
		expect(
			screen.getByText(m.retention_period_line({ when: describeDate(newPeriod(), null) }))
		).toBeTruthy();
		expect(
			await screen.findByText(m.retention_outlook_expired({ documents: usageLabel(4) }))
		).toBeTruthy();
		expect(screen.getByText(m.retention_outlook({ documents: usageLabel(120) }))).toBeTruthy();
		expect(outlook).toHaveBeenCalledTimes(1);
		await user.click(screen.getByRole('button', { name: m.save() }));
		await waitFor(async () =>
			expect((await sentBody('PATCH', `/api/v1/document-types/${PAYSLIP}`)).retention).toEqual(
				dateToApi(newPeriod())
			)
		);
	});

	it('sends no period that stays, and offers none at a topic', async () => {
		serve({
			[`GET /api/v1/document-types/${PAYSLIP}`]: () => ({
				id: PAYSLIP,
				name: 'Lohnabrechnung',
				description: null,
				title_pattern: null,
				retention: { never: true },
				created_at: '2026-10-13T12:00:00Z'
			}),
			[`PATCH /api/v1/document-types/${PAYSLIP}`]: () => ({}),
			[`PUT /api/v1/document-types/${PAYSLIP}/fields`]: () => []
		});
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('document-types', PAYSLIP);
		const never = await screen.findByRole('button', { name: m.retention_mode_never() });
		expect(never.ariaPressed).toBe('true');
		expect(screen.getByText(m.retention_never_line())).toBeTruthy();
		await user.click(screen.getByRole('button', { name: m.save() }));
		await waitFor(async () =>
			expect(await sentBody('PATCH', `/api/v1/document-types/${PAYSLIP}`)).not.toHaveProperty(
				'retention'
			)
		);
		masterDataDialogs.finishAll();
		masterDataDialogs.close();
		masterDataDialogs.open('topics', TAGS[4] as Item);
		expect(await screen.findByDisplayValue('Arbeit')).toBeTruthy();
		expect(screen.queryByRole('group', { name: m.retention_section() })).toBeNull();
	});

	it('keeps the documents of a tag for good, one without a period taking the one above', async () => {
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('tags', TAGS[1] as Item);
		expect(await screen.findByText(m.retention_inherit_line())).toBeTruthy();
		await user.click(screen.getByRole('button', { name: m.retention_mode_never() }));
		await user.click(screen.getByRole('button', { name: m.save() }));
		await waitFor(async () =>
			expect((await sentBody('PATCH', '/api/v1/tags/t2')).retention).toEqual({ never: true })
		);
	});

	it('keeps the documents of a type group for a period, asked of the tags and sent to them', async () => {
		const group = tag('g2', ['Lohnarten'], null, 'document_type');
		const outlook = vi.fn(() => ({ documents: 7, expired: 0 }));
		serve({
			'POST /api/v1/tags/g2/retention-outlook': outlook,
			'PATCH /api/v1/tags/g2': () => group
		});
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('type-groups', group as Item);
		expect(await screen.findByDisplayValue('Lohnarten')).toBeTruthy();
		const modes = screen.getByRole('group', { name: m.retention_section() });
		await user.click(within(modes).getByRole('button', { name: m.retention_mode_period() }));
		expect(await screen.findByText(m.retention_outlook({ documents: usageLabel(7) }))).toBeTruthy();
		expect(outlook).toHaveBeenCalledTimes(1);
		await user.click(screen.getByRole('button', { name: m.save() }));
		await waitFor(async () =>
			expect((await sentBody('PATCH', '/api/v1/tags/g2')).retention).toEqual(dateToApi(newPeriod()))
		);
	});

	it('asks what a period of a document tag would mean of the tags, not of the types', async () => {
		const outlook = vi.fn(() => ({ documents: 3, expired: 0 }));
		serve({ 'POST /api/v1/tags/t2/retention-outlook': outlook });
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('tags', TAGS[1] as Item);
		await user.click(await screen.findByRole('button', { name: m.retention_mode_period() }));
		expect(await screen.findByText(m.retention_outlook({ documents: usageLabel(3) }))).toBeTruthy();
		expect(outlook).toHaveBeenCalledTimes(1);
		const asked = fetchMock.mock.calls.map((call) => new URL(call[0].url).pathname);
		expect(asked.some((path) => path.startsWith('/api/v1/document-types/'))).toBe(false);
	});

	it('offers no period to a group of contacts or a topic', async () => {
		render(WithDialogs);
		masterDataDialogs.open('contact-groups', TAGS[3] as Item);
		expect(await screen.findByDisplayValue('Insurer')).toBeTruthy();
		expect(screen.queryByRole('group', { name: m.retention_section() })).toBeNull();
	});

	it('neither asks about a faulty period nor lets it be saved', async () => {
		fakeTime();
		const outlook = vi.fn(() => ({ documents: 120, expired: 4 }));
		serve({
			[`POST /api/v1/document-types/${PAYSLIP}/retention-outlook`]: outlook,
			[`PATCH /api/v1/document-types/${PAYSLIP}`]: () => ({}),
			[`PUT /api/v1/document-types/${PAYSLIP}/fields`]: () => []
		});
		const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
		render(WithDialogs);
		masterDataDialogs.open('document-types', PAYSLIP);
		await vi.waitFor(() => expect(screen.getByDisplayValue('Lohnabrechnung')).toBeTruthy());
		const modes = screen.getByRole('group', { name: m.retention_section() });
		await user.click(within(modes).getByRole('button', { name: m.retention_mode_period() }));
		await elapse(300);
		await vi.waitFor(() =>
			expect(screen.getByText(m.retention_outlook({ documents: usageLabel(120) }))).toBeTruthy()
		);
		expect(outlook).toHaveBeenCalledTimes(1);
		expect(screen.getByRole('button', { name: m.save() }).hasAttribute('disabled')).toBe(false);
		await user.clear(screen.getByLabelText(m.rule_date_count()));
		await vi.waitFor(() =>
			expect(screen.getByRole('button', { name: m.save() }).hasAttribute('disabled')).toBe(true)
		);
		// Past the moment the outlook waits for a change to settle.
		await elapse(1000);
		expect(outlook).toHaveBeenCalledTimes(1);
		expect(screen.queryByText(m.retention_outlook({ documents: usageLabel(120) }))).toBeNull();
	});

	it('drops the late outlook of a period changed since', async () => {
		let release: (answer: { documents: number; expired: number }) => void = () => {};
		let asks = 0;
		serve({
			[`POST /api/v1/document-types/${PAYSLIP}/retention-outlook`]: () => {
				asks++;
				if (asks > 1) return { documents: 2, expired: 0 };
				return new Promise((resolve) => (release = resolve));
			}
		});
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('document-types', PAYSLIP);
		expect(await screen.findByDisplayValue('Lohnabrechnung')).toBeTruthy();
		const modes = screen.getByRole('group', { name: m.retention_section() });
		await user.click(within(modes).getByRole('button', { name: m.retention_mode_period() }));
		await waitFor(() => expect(asks).toBe(1));
		await user.type(screen.getByLabelText(m.rule_date_count()), '5');
		expect(await screen.findByText(m.retention_outlook({ documents: usageLabel(2) }))).toBeTruthy();
		release({ documents: 1, expired: 0 });
		await settled();
		expect(screen.getByText(m.retention_outlook({ documents: usageLabel(2) }))).toBeTruthy();
		expect(screen.queryByText(m.retention_outlook({ documents: usageLabel(1) }))).toBeNull();
	});

	it('closes a document tag, which lets its assignment rest; a group has no such switch', async () => {
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('tags', TAGS[1] as Item);
		const closed = await screen.findByRole('switch', { name: m.tag_closed() });
		expect(switchedOn(m.tag_closed())).toBe(false);
		expect(screen.getByText(m.tag_manual_line())).toBeTruthy();
		await user.click(closed);
		const manual = screen.getByRole('switch', { name: m.tag_assignment_manual() });
		expect((manual as HTMLButtonElement).disabled).toBe(true);
		// The row of "Nur von Hand" says why it rests.
		expect(screen.getByText(m.tag_closed_assignment())).toBeTruthy();
		expect(screen.queryByText(m.tag_manual_line())).toBeNull();
		await user.click(screen.getByRole('button', { name: m.save() }));
		const patch = fetchMock.mock.calls
			.map((call) => call[0])
			.find((request) => request.method === 'PATCH');
		expect(patch).toBeTruthy();
		expect((await patch!.json()).closed).toBe(true);
		masterDataDialogs.finishAll();
		masterDataDialogs.close();
		masterDataDialogs.open('contact-groups', TAGS[3] as Item);
		expect(await screen.findByDisplayValue('Insurer')).toBeTruthy();
		expect(screen.queryByRole('switch', { name: m.tag_closed() })).toBeNull();
	});

	// "Insurance" closed, and "Health" below it closed with it.
	const CLOSED_BRANCH = [
		{ ...TAGS[0], closed_at: '2026-11-30T12:00:00Z', closed: true },
		{ ...TAGS[1], closed_at: null, closed: true },
		...TAGS.slice(2)
	];

	it('saves a tag closed with its parent without closing it itself', async () => {
		const user = userEvent.setup();
		serve(masterData({ tags: CLOSED_BRANCH }));
		render(WithDialogs);
		masterDataDialogs.open('tags', CLOSED_BRANCH[1] as Item);
		await screen.findByRole('switch', { name: m.tag_closed() });
		expect(switchedOn(m.tag_closed())).toBe(true);
		await user.type(await screen.findByDisplayValue('Health'), ' care');
		// What the switch shows is the parent's closing: saved, the tag gets none of its own,
		// so it opens again with the tag above it.
		await user.click(screen.getByRole('button', { name: m.save() }));
		const patch = fetchMock.mock.calls
			.map((call) => call[0])
			.find((request) => request.method === 'PATCH');
		expect(await patch!.json()).toMatchObject({
			name: 'Health care',
			closed: false,
			parent_id: 't1'
		});
	});

	it('shows a tag below a closed one as closed with it, until it leaves that tag', async () => {
		const user = userEvent.setup();
		serve(masterData({ tags: CLOSED_BRANCH }));
		render(WithDialogs);
		masterDataDialogs.open('tags', CLOSED_BRANCH[1] as Item);
		// On and fixed, its line the reason; "Nur von Hand" rests as under a tag closed itself.
		const closed = await screen.findByRole('switch', { name: m.tag_closed() });
		expect(switchedOn(m.tag_closed())).toBe(true);
		expect((closed as HTMLButtonElement).disabled).toBe(true);
		expect(screen.getByText(m.tag_closed_with_parent_line())).toBeTruthy();
		expect(screen.queryByText(m.tag_closed_line())).toBeNull();
		const manual = screen.getByRole('switch', { name: m.tag_assignment_manual() });
		expect((manual as HTMLButtonElement).disabled).toBe(true);
		expect(screen.getByText(m.tag_closed_assignment())).toBeTruthy();
		// At the top level it is open again, and closing it is its own.
		const field = screen.getByRole('group', { name: m.tag_parent() });
		await user.click(
			within(field).getByRole('button', { name: m.rule_remove_value({ name: 'Insurance' }) })
		);
		expect(switchedOn(m.tag_closed())).toBe(false);
		expect((closed as HTMLButtonElement).disabled).toBe(false);
		expect(screen.getByText(m.tag_closed_line())).toBeTruthy();
		expect((manual as HTMLButtonElement).disabled).toBe(false);
		// Saved there, it is open.
		await user.click(screen.getByRole('button', { name: m.save() }));
		const patch = fetchMock.mock.calls
			.map((call) => call[0])
			.find((request) => request.method === 'PATCH');
		expect(await patch!.json()).toMatchObject({ closed: false, parent_id: null });
	});

	it('gives a document type an icon and no colour', async () => {
		render(WithDialogs);
		masterDataDialogs.open('document-types', PAYSLIP);
		expect(await screen.findByDisplayValue('Lohnabrechnung')).toBeTruthy();
		expect(screen.getByRole('button', { name: m.icon_choose() })).toBeTruthy();
		expect(screen.queryByRole('radiogroup')).toBeNull();
	});

	it('shows where a contact’s logo came from, and uploads, removes and fetches one', async () => {
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('contacts', CONTACT as unknown as Item);
		expect(await screen.findByDisplayValue('Nord Muster Versicherungsgruppe')).toBeTruthy();
		expect(screen.getByText(/nord\.example/, { selector: 'span' })).toBeTruthy();
		const image = document.querySelector('img');
		expect(image?.getAttribute('src')).toBe(FETCHED.url);

		await user.click(await screen.findByRole('button', { name: m.logo_fetch() }));
		const requests = () => fetchMock.mock.calls.map((call) => call[0]);
		expect(requests().some((r) => r.method === 'POST' && r.url.endsWith('/logo/fetch'))).toBe(true);

		const input = document.querySelector('input[type="file"]') as HTMLInputElement;
		await user.upload(
			input,
			new File([new Uint8Array([137, 80, 78, 71])], 'logo.png', { type: 'image/png' })
		);
		const put = requests().find((r) => r.method === 'PUT');
		expect(put?.url).toContain('/api/v1/contacts/c1/logo');
		// Uploaded: never replaced by a fetched one, so no fetching is offered.
		expect(await screen.findByRole('button', { name: m.logo_remove() })).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.logo_fetch() })).toBeNull();
		expect(document.querySelector('img')?.getAttribute('src')).toBe(UPLOADED.url);

		await user.click(screen.getByRole('button', { name: m.logo_remove() }));
		expect(requests().some((r) => r.method === 'DELETE' && r.url.endsWith('/logo'))).toBe(true);
		expect(await screen.findByText(m.logo_none())).toBeTruthy();
		expect(document.querySelector('[data-initials]')?.textContent?.trim()).toBe('NV');
	});

	it('puts a contact’s logo beside its name on a phone, what to do with it below', async () => {
		phone.override(true);
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('contacts', CONTACT as unknown as Item);
		const name = await screen.findByDisplayValue('Nord Muster Versicherungsgruppe');
		const block = name.closest('[data-logo-beside]') as HTMLElement;
		const [row, below] = [...block.children] as HTMLElement[];
		expect(row.contains(name) && row.querySelector('img')?.getAttribute('src')).toBe(FETCHED.url);
		expect(within(below).getByRole('button', { name: m.logo_upload() })).toBeTruthy();
		// Short beside the name, but named for what it fetches.
		const fetchButton = within(below).getByRole('button', { name: m.logo_fetch() });
		expect(fetchButton.textContent?.trim()).toBe(m.logo_fetch_short());
		expect(within(below).getByText(/nord\.example/, { selector: 'span' })).toBeTruthy();
		// Nothing of the logo under its own label.
		expect(screen.queryByText(m.logo_title())).toBeNull();
		masterDataDialogs.close();
		await vi.waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
		// A new contact: its initials beside the name as it is typed.
		masterDataDialogs.open('contacts');
		await user.type(await screen.findByLabelText(m.field_name()), 'Süd Bank');
		const fresh = screen.getByLabelText(m.field_name()).closest('[data-logo-beside]')!;
		expect(fresh.querySelector('[data-initials]')?.textContent?.trim()).toBe('SB');
		expect(within(fresh as HTMLElement).getByText(m.logo_after_create())).toBeTruthy();
	});

	it('names the domains whose fetch found no logo', async () => {
		render(WithDialogs);
		const failed = {
			...CONTACT,
			logo: null,
			logo_failure: { domains: ['a.example', 'nord.example'], failed_at: '2026-10-17T10:00:00Z' }
		};
		openContact(failed);
		expect(await screen.findByText(/a\.example, nord\.example/)).toBeTruthy();
	});

	it('fetches no logo from a domain that is only learned', async () => {
		render(WithDialogs);
		const learned = {
			...CONTACT,
			logo: null,
			identifiers: [{ ...CONTACT.identifiers[0], source: 'learned' }]
		};
		openContact(learned);
		expect(await screen.findByText(m.logo_none())).toBeTruthy();
		expect(screen.getByRole('button', { name: m.logo_upload() })).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.logo_fetch() })).toBeNull();
		await userEvent
			.setup()
			.click(screen.getByRole('button', { name: m.hint_about({ name: m.logo_title() }) }));
		expect(await screen.findByText(new RegExp(m.logo_fetch_learned()))).toBeTruthy();
	});

	it('asks a new contact to be created before it gets a logo', async () => {
		render(WithDialogs);
		masterDataDialogs.open('contacts');
		expect(await screen.findByText(m.logo_after_create())).toBeTruthy();
	});
});

describe('a new tag', () => {
	it('asks for its kind first, then for what that kind has', async () => {
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('any-tag');
		const kinds = await screen.findByRole('group', { name: m.tag_kind() });
		expect(within(kinds).getAllByRole('radio')).toHaveLength(4);
		expect(screen.getByText(m.tag_kind_topic_example())).toBeTruthy();
		// Nothing else before the kind.
		expect(screen.queryByLabelText(m.field_name())).toBeNull();
		expect((screen.getByRole('button', { name: m.create() }) as HTMLButtonElement).disabled).toBe(
			true
		);
		await user.click(within(kinds).getByLabelText(m.tag_kind_topic(), { exact: false }));
		expect(await parentChoices(m.topic_parent(), { add: m.picker_add_topic_label() })).toEqual([
			'Arbeit',
			'Krankenversicherung'
		]);
		await user.keyboard('{Escape}');
		await left('radio', 'Arbeit');
		expect(screen.getByText(m.tag_preview_topic())).toBeTruthy();
		expect(screen.getByText(m.topic_manual_line())).toBeTruthy();
		// Another kind: its parents, no assignment for a group, hidden at documents.
		await user.click(within(kinds).getByLabelText(m.tag_kind_contact(), { exact: false }));
		expect(screen.queryByRole('switch', { name: m.tag_assignment_manual() })).toBeNull();
		expect(switchedOn(m.tag_shown())).toBe(false);
		await user.type(screen.getByLabelText(m.field_name()), 'Versicherungsmakler');
		expect(await parentChoices(m.tag_parent_group(), { add: m.picker_add_group_label() })).toEqual([
			'Insurer'
		]);
		await pickRadio('Insurer');
		await user.click(screen.getByRole('button', { name: m.create() }));
		const post = fetchMock.mock.calls.map((call) => call[0]).find((r) => r.method === 'POST');
		expect(new URL(post!.url).pathname).toBe('/api/v1/tags');
		expect(await post!.json()).toEqual({
			name: 'Versicherungsmakler',
			scope: 'contact',
			parent_id: 'g1',
			shown: false,
			icon: null,
			color: null
		});
	});

	it('skips the kind where it is given', async () => {
		render(WithDialogs);
		masterDataDialogs.open('topics');
		expect(await screen.findByLabelText(m.field_name())).toBeTruthy();
		expect(screen.queryByRole('group', { name: m.tag_kind() })).toBeNull();
		expect(screen.getByLabelText(m.topic_parent())).toBeTruthy();
	});
});

/** The API, where the contact group "Makler" (g9) is made once asked for. */
function serveMakler() {
	const MAKLER = tag('g9', ['Makler'], null, 'contact');
	let made = false;
	serve({
		'POST /api/v1/tags': () => {
			made = true;
			return json(MAKLER, 201);
		},
		'GET /api/v1/tags': () => (made ? [...TAGS, MAKLER] : TAGS)
	});
}

/** Opens the groups' picker with `adding` and asks there for a new group "Makler". */
async function groupFromPicker(user: ReturnType<typeof userEvent.setup>, adding: HTMLElement) {
	await user.click(adding);
	const picker = await pickerNamed(m.master_contact_groups());
	await user.type(within(picker).getByRole('searchbox', { hidden: true }), 'Makler');
	await user.click(within(picker).getByText(m.create_named({ name: 'Makler' })));
}

describe('creating from a picker', () => {
	it('makes a group with its details over the contact dialog, chosen there after', async () => {
		const user = userEvent.setup();
		serveMakler();
		render(WithDialogs);
		masterDataDialogs.open('contacts', CONTACT as unknown as Item);
		expect(await screen.findByDisplayValue('Nord Muster Versicherungsgruppe')).toBeTruthy();
		await groupFromPicker(user, screen.getByRole('button', { name: m.picker_add_group_label() }));
		// The tag dialog over the contact's: its kind set, the name filled in.
		const nested = await screen.findByRole('dialog', { name: m.master_add_contact_group() });
		expect((within(nested).getByLabelText(m.field_name()) as HTMLInputElement).value).toBe(
			'Makler'
		);
		expect(within(nested).queryByRole('group', { name: m.tag_kind() })).toBeNull();
		await user.click(within(nested).getByRole('button', { name: m.create() }));
		const post = fetchMock.mock.calls.map((call) => call[0]).find((r) => r.method === 'POST');
		expect(await post!.json()).toMatchObject({ name: 'Makler', scope: 'contact' });
		await waitFor(() =>
			expect(
				within(screen.getByRole('group', { name: m.master_groups() })).getByText('Makler')
			).toBeTruthy()
		);
		await user.click(screen.getByRole('button', { name: m.save() }));
		const patch = fetchMock.mock.calls.map((call) => call[0]).find((r) => r.method === 'PATCH');
		expect((await patch!.json()).group_ids).toEqual(['g9']);
	});
});

describe('creating from a search', () => {
	it('makes a contact in its dialog over the page, the name filled in, and hands it back', async () => {
		const user = userEvent.setup();
		const BAKERY = { ...CONTACT, id: 'c9', name: 'Bäckerei Muster' };
		serve({ 'POST /api/v1/contacts': () => json(BAKERY, 201) });
		const changed = masterDataDialogs.changed;
		render(WithDialogs);
		const made = masterDataDialogs.create('contacts', 'Bäckerei Muster');
		const dialog = await screen.findByRole('dialog', { name: m.master_add_contact() });
		expect((within(dialog).getByLabelText(m.field_name()) as HTMLInputElement).value).toBe(
			'Bäckerei Muster'
		);
		await user.click(within(dialog).getByRole('button', { name: m.create() }));
		expect(await made).toMatchObject({ id: 'c9', name: 'Bäckerei Muster' });
		const post = fetchMock.mock.calls.map((call) => call[0]).find((r) => r.method === 'POST');
		expect(await post!.json()).toMatchObject({ name: 'Bäckerei Muster', from_document_id: null });
		expect(masterDataDialogs.changed).toBe(changed + 1);
		await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
		expect(masterDataDialogs.nested).toEqual([]);
	});

	it('names the document it is made from, which judging again spares', async () => {
		const user = userEvent.setup();
		const TICKET = { id: 't9', name: 'Fahrkarte' };
		serve({ 'POST /api/v1/document-types': () => json(TICKET, 201) });
		render(WithDialogs);
		const made = masterDataDialogs.create('document-types', 'Fahrkarte', { fromDocument: 'doc-1' });
		const dialog = await screen.findByRole('dialog', { name: m.master_add_type() });
		await user.click(within(dialog).getByRole('button', { name: m.create() }));
		expect(await made).toMatchObject(TICKET);
		const post = fetchMock.mock.calls.map((call) => call[0]).find((r) => r.method === 'POST');
		expect(await post!.json()).toMatchObject({ name: 'Fahrkarte', from_document_id: 'doc-1' });
	});

	it('hands back nothing when the dialog closes without', async () => {
		const user = userEvent.setup();
		render(WithDialogs);
		const made = masterDataDialogs.create('document-types', 'Mahnung');
		const dialog = await screen.findByRole('dialog', { name: m.master_add_type() });
		expect(within(dialog).getByDisplayValue('Mahnung')).toBeTruthy();
		await user.keyboard('{Escape}');
		expect(await made).toBeNull();
		await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
		expect(fetchMock.mock.calls.some((call) => call[0].method === 'POST')).toBe(false);
	});
});

describe('a group made in a dialog that makes something', () => {
	it('stays chosen there, and what was typed stays too', async () => {
		const user = userEvent.setup();
		serveMakler();
		render(WithDialogs);
		// A contact made from a document's search.
		void masterDataDialogs.create('contacts', 'N27');
		const dialog = await screen.findByRole('dialog', { name: m.master_add_contact() });
		const name = within(dialog).getByLabelText(m.field_name()) as HTMLInputElement;
		await user.clear(name);
		await user.type(name, 'N27 Bank');
		await groupFromPicker(
			user,
			within(dialog).getByRole('button', { name: m.picker_add_group_label() })
		);
		const nested = await screen.findByRole('dialog', { name: m.master_add_contact_group() });
		await user.click(within(nested).getByRole('button', { name: m.create() }));
		await waitFor(() =>
			expect(
				within(screen.getByRole('group', { name: m.master_groups() })).getByText('Makler')
			).toBeTruthy()
		);
		expect((screen.getByLabelText(m.field_name()) as HTMLInputElement).value).toBe('N27 Bank');
	});
});

describe('stacked dialogs', () => {
	it('closes only the tag dialog on top with Escape', async () => {
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('contacts', CONTACT as unknown as Item);
		expect(await screen.findByDisplayValue('Nord Muster Versicherungsgruppe')).toBeTruthy();
		await groupFromPicker(user, screen.getByRole('button', { name: m.picker_add_group_label() }));
		const nested = await screen.findByRole('dialog', { name: m.master_add_contact_group() });
		expect(within(nested).getByDisplayValue('Makler')).toBeTruthy();
		await user.keyboard('{Escape}');
		await waitFor(() =>
			expect(screen.queryByRole('dialog', { name: m.master_add_contact_group() })).toBeNull()
		);
		expect(masterDataDialogs.nested).toEqual([]);
		expect(masterDataDialogs.request).not.toBeNull();
		expect(screen.getByDisplayValue('Nord Muster Versicherungsgruppe')).toBeTruthy();
		const posted = fetchMock.mock.calls.some((call) => call[0].method === 'POST');
		expect(posted).toBe(false);
	});
});

describe('the editor', () => {
	it('deletes a tag after asking; refused, it stays open', async () => {
		const user = userEvent.setup();
		render(WithDialogs);
		let refuse = true;
		serve({
			'DELETE /api/v1/tags/t3': () =>
				refuse ? problem(409, { detail: 'the tag is in use' }) : noContent()
		});
		const changed = masterDataDialogs.changed;
		masterDataDialogs.open('tags', TAGS[2] as Item);
		expect(await screen.findByDisplayValue('Dental')).toBeTruthy();
		const remove = screen.getByRole('button', { name: m.master_delete({ name: 'Dental' }) });
		await user.click(remove);
		let confirm = await screen.findByRole('alertdialog');
		expect(within(confirm).getByText(m.tag_delete_confirm())).toBeTruthy();
		await user.click(within(confirm).getByRole('button', { name: m.delete_title() }));
		expect(await screen.findByDisplayValue('Dental')).toBeTruthy();
		expect(masterDataDialogs.request).not.toBeNull();
		await user.click(within(confirm).getByRole('button', { name: m.cancel() }));
		refuse = false;
		await user.click(remove);
		confirm = await screen.findByRole('alertdialog');
		await user.click(within(confirm).getByRole('button', { name: m.delete_title() }));
		await vi.waitFor(() => expect(masterDataDialogs.request).toBeNull());
		expect(masterDataDialogs.changed).toBe(changed + 1);
		const deleted = fetchMock.mock.calls
			.map((call) => call[0])
			.filter((r) => r.method === 'DELETE');
		expect(deleted.map((r) => new URL(r.url).pathname)).toEqual([
			'/api/v1/tags/t3',
			'/api/v1/tags/t3'
		]);
	});

	it('offers no deleting for an item still to be created', async () => {
		render(WithDialogs);
		masterDataDialogs.open('contacts');
		expect(await screen.findByText(m.logo_after_create())).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.delete_title() })).toBeNull();
	});

	it('fills a phone’s screen with a bar on top to cancel and save', async () => {
		phone.override(true);
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('tags', TAGS[1] as Item);
		expect(await screen.findByDisplayValue('Health')).toBeTruthy();
		// One way to save, in the bar on top (no footer).
		const dialog = screen.getByRole('dialog');
		const bar = within(dialog).getByRole('button', { name: m.cancel() }).parentElement!;
		expect(within(bar).getByRole('button', { name: m.editor_save_short() })).toBeTruthy();
		expect(within(dialog).getAllByRole('button', { name: m.cancel() })).toHaveLength(1);
		await user.clear(screen.getByLabelText(m.field_name()));
		await user.type(screen.getByLabelText(m.field_name()), 'Health care');
		await user.click(screen.getByRole('button', { name: m.editor_save_short() }));
		const patch = fetchMock.mock.calls.map((call) => call[0]).find((r) => r.method === 'PATCH');
		expect(await patch?.json()).toMatchObject({ name: 'Health care' });
		await vi.waitFor(() => expect(masterDataDialogs.request).toBeNull());
	});
});

describe('the date fields a period counts from', () => {
	const DUE = fieldOf({ id: 'f-due', name: 'Fällig am', data_type: 'date' });

	/** The bases the period of the dialog named `name` offers, once "Zeitraum" is chosen. */
	async function bases(name: string): Promise<string[]> {
		const dialog = await screen.findByRole('dialog', { name });
		const modes = within(dialog).getByRole('group', { name: m.retention_section() });
		await userEvent.click(within(modes).getByRole('button', { name: m.retention_mode_period() }));
		const base = within(dialog).getByRole('combobox', { name: m.rule_date_base() });
		return (await optionsOf(base)).map((option) => option.label);
	}

	it.each([
		[
			'a tag opened from the list',
			m.master_add_document_tag(),
			() => masterDataDialogs.open('tags')
		],
		[
			'a tag made from a picker',
			m.master_add_document_tag(),
			() => void masterDataDialogs.create('tags', 'Neu')
		],
		[
			'a type group made from a picker',
			m.master_add_type_group(),
			() => void masterDataDialogs.create('type-groups', 'Neu')
		],
		[
			'a new tag whose kind is chosen first',
			m.master_add_tag(),
			async () => {
				masterDataDialogs.open('any-tag');
				const kinds = await screen.findByRole('group', { name: m.tag_kind() });
				await userEvent.click(
					within(kinds).getByLabelText(m.tag_kind_document(), { exact: false })
				);
			}
		]
	])('offers the field to %s', async (_way, title, open) => {
		serve(masterData({ tags: TAGS, fields: [DUE] }));
		render(WithDialogs);
		await open();
		expect(await bases(title)).toContain('Fällig am');
	});
});
