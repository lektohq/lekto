import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent, { type UserEvent } from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { toast } from 'svelte-sonner';
import { iconLabel } from '#lib/icons/labels.ts';
import type { Contact, Tag } from '#lib/masterdata.svelte.ts';
import { TAG_KINDS, type Item, type SimpleKind } from '#lib/masterdata-api.ts';
import { signIn } from '#lib/testing/session.ts';
import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import WithDialogs from '#lib/testing/WithDialogs.svelte';
import {
	fakeApi,
	masterData,
	noContent,
	problem,
	type Routes,
	held,
	inTurn,
	calls,
	sentTo
} from '#lib/testing/api.ts';
import { left } from '#lib/testing/layers.ts';
import {
	contactOf,
	documentTypeOf,
	fieldOf,
	identifierOf,
	tagAt,
	tagOf
} from '#lib/testing/master-data.ts';
import { pipelineOf } from '#lib/testing/pipeline.ts';
import { presetPreviewOf, presetThingOf } from '#lib/testing/presets.ts';
import { ruleOf } from '#lib/testing/rules.ts';
import { optionsOf } from '#lib/testing/select.ts';
import { previewRoutes } from '#lib/testing/templates.ts';
import { elapse, elapseUntil, fakeTime, settled } from '#lib/testing/time.ts';
import { usageLabel } from '#lib/components/UsageCount.svelte';
import { newPeriod } from '#lib/resubmission.ts';
import { describeDate } from '#lib/rules/describe.ts';
import { dateToApi } from '#lib/rules/model.ts';

const PAYSLIP = '0199a6c4-0000-7000-8000-0000000000e1';
const RULE = '0199a6c4-0000-7000-8000-0000000000f1';
let fetchMock: ReturnType<typeof fakeApi>;

/** A tag of `scope`; a group is set by hand and not shown. */
const tag = (id: string, path: string[], parent: string | null, scope: Tag['scope'] = 'document') =>
	tagAt(id, path, parent, {
		scope,
		...(scope === 'contact' ? { assignment: 'manual', shown: false } : {})
	});

const TAGS = [
	tag('t1', ['Insurance'], null),
	tag('t2', ['Insurance', 'Health'], 't1'),
	tag('t3', ['Insurance', 'Health', 'Dental'], 't2'),
	tag('g1', ['Insurer'], null, 'contact'),
	tag('p1', ['Arbeit'], null, 'topic'),
	tag('p2', ['Krankenversicherung'], null, 'topic')
];

const FETCHED: NonNullable<Contact['logo']> = {
	source: 'fetched',
	domain: 'nord.example',
	stored_at: '2026-10-17T10:00:00Z',
	url: '/api/v1/contacts/c1/logo?v=1'
};
const UPLOADED: typeof FETCHED = {
	...FETCHED,
	source: 'uploaded',
	domain: null,
	url: '/api/v1/contacts/c1/logo?v=2'
};
const CONTACT = contactOf({
	id: 'c1',
	name: 'Nord Muster Versicherungsgruppe',
	identifiers: [identifierOf('email_domain', 'nord.example')],
	logo: FETCHED,
	version: 3
});
const TYPE = documentTypeOf({
	id: PAYSLIP,
	name: 'Lohnabrechnung',
	title_pattern: "{{ document_date | date: '%Y/%m' }}"
});

/** The API the dialogs read: the payslip type with the rule it manages, the tags, the pipeline,
 * the logo of c1, a template's preview; `more` before these. */
function serve(more: Routes = {}) {
	fetchMock = fakeApi({
		...masterData({ tags: TAGS }),
		[`GET /api/v1/document-types/${PAYSLIP}`]: () => TYPE,
		'GET /api/v1/rules': () => [
			ruleOf({ id: RULE, name: 'Lohnabrechnung', managed_by_document_type_id: PAYSLIP })
		],
		'GET /api/v1/pipeline': () => pipelineOf({ logo_fetch: true }),
		// A logo changed in the dialog reads the contact's version again.
		'GET /api/v1/contacts/c1': () => CONTACT,
		// Saving answers with what was saved.
		'PATCH /api/v1/contacts/c1': () => CONTACT,
		'PATCH /api/v1/tags/t2': () => TAGS[1],
		'POST /api/v1/tags': () => tag('new', ['Neu'], null),
		'PUT /api/v1/contacts/c1/logo': () => ({ ...CONTACT, logo: UPLOADED, logo_failure: null }),
		'DELETE /api/v1/contacts/c1/logo': () => noContent(),
		'POST /api/v1/contacts/c1/logo/fetch': () => undefined,
		...previewRoutes(),
		...more
	});
	vi.stubGlobal('fetch', fetchMock);
}

/** The changes asked of the API, without the previews of templates. */
const changes = () =>
	calls(fetchMock).filter(
		(call) => !call.startsWith('GET ') && !call.endsWith('/templates/preview')
	);
/** The requests that read the list at `path`. */
const asked = (path: string) =>
	calls(fetchMock).filter((call) => call.split('?')[0] === `GET ${path}`);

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
	masterDataDialogs.closeAll();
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

	it('keeps what is typed when the one opened before it answers late', async () => {
		const late = held();
		serve({ 'GET /api/v1/contacts/c1': late.route });
		render(WithDialogs);
		masterDataDialogs.open('contacts', 'c1');
		await waitFor(() => expect(late.asked).toBe(1));
		masterDataDialogs.open('document-types', PAYSLIP);
		const name = await screen.findByDisplayValue<HTMLInputElement>('Lohnabrechnung');
		await userEvent.type(name, ' neu');
		late.answer(CONTACT);
		await settled();
		expect(screen.getByDisplayValue('Lohnabrechnung neu')).toBe(name);
		expect(screen.queryByDisplayValue(CONTACT.name)).toBeNull();
	});

	it('stays over what is typed as one goes to that rule: leaving the page asks and closes it', async () => {
		render(WithDialogs);
		masterDataDialogs.open('document-types', PAYSLIP);
		const name = await screen.findByDisplayValue<HTMLInputElement>('Lohnabrechnung');
		await userEvent.type(name, ' neu');
		const link = await screen.findByRole('link', { name: m.master_title_rule() });
		document.addEventListener('click', (event) => event.preventDefault(), { once: true });
		await userEvent.click(link);
		await settled();
		expect(screen.getByDisplayValue('Lohnabrechnung neu')).toBe(name);
	});

	it('opens a type a list hands over whole, without loading it again', async () => {
		render(WithDialogs);
		masterDataDialogs.open(
			'document-types',
			documentTypeOf({ id: PAYSLIP, name: 'Lohnabrechnung' })
		);
		expect(await screen.findByDisplayValue('Lohnabrechnung')).toBeTruthy();
		expect(await screen.findByRole('link', { name: m.master_title_rule() })).toBeTruthy();
		expect(calls(fetchMock)).not.toContain(`GET /api/v1/document-types/${PAYSLIP}`);
	});

	it('has no link back to the rule it was opened from', async () => {
		render(WithDialogs);
		masterDataDialogs.open('document-types', PAYSLIP, { fromRule: RULE });
		expect(await screen.findByDisplayValue('Lohnabrechnung')).toBeTruthy();
		expect(screen.queryByRole('link', { name: m.master_title_rule() })).toBeNull();
		expect(asked('/api/v1/rules')).toEqual([]);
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
		expect((await sentTo(fetchMock, 'PATCH /api/v1/tags/t2')).parent_id).toBeNull();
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

	it('explains the fields of a contact it only sees, whose chips stand without + and ✕', async () => {
		signIn('user', { roles: ['manage:contacts_create'] });
		render(WithDialogs);
		const contact = {
			...CONTACT,
			aliases: ['Nord Muster'],
			group_ids: ['g1'],
			topic_ids: ['p1']
		};
		openContact(contact);
		const dialog = await screen.findByRole('dialog', { name: CONTACT.name });
		const about = m.hint_about({ name: m.master_aliases() });
		const hint = within(dialog).getByRole('button', { name: about });
		expect(hint.matches(':disabled')).toBe(false);
		const chips = (name: string) => within(dialog).getByRole('group', { name });
		for (const [name, chip] of [
			[m.master_groups(), 'Insurer'],
			[m.master_topics(), 'Arbeit'],
			[m.master_aliases(), 'Nord Muster']
		]) {
			expect(chips(name).textContent).toContain(chip);
			expect(within(chips(name)).queryByRole('button')).toBeNull();
		}
	});

	it('shows the parent of a tag it only sees without + and ✕', async () => {
		signIn('user', { roles: ['manage:tags_create'] });
		render(WithDialogs);
		masterDataDialogs.open('tags', TAGS[1] as Item);
		const dialog = await screen.findByRole('dialog', { name: TAGS[1].name });
		const parent = within(dialog).getByRole('group', { name: m.tag_parent() });
		expect(parent.textContent).toContain('Insurance');
		expect(within(parent).queryByRole('button')).toBeNull();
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
		['manage:contacts', [m.tag_kind_contact()]],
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
		serve({ [`PATCH /api/v1/document-types/${PAYSLIP}`]: () => TYPE });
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
		const change = `PATCH /api/v1/document-types/${PAYSLIP}`;
		await waitFor(() => expect(changes()).toEqual([change]));
		expect(await sentTo(fetchMock, change)).not.toHaveProperty('fields');
	});
});

describe('saving', () => {
	it('creates a document type with its fields in one request', async () => {
		// A type and its fields are all or nothing; no second request.
		serve({
			'POST /api/v1/document-types': () => documentTypeOf({ id: 'new', name: 'Rechnung' }),
			'GET /api/v1/rules': () => []
		});
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('document-types');
		await user.type(await screen.findByLabelText(m.field_name()), 'Rechnung');
		// A type others refer to by a number.
		await user.click(screen.getByRole('checkbox', { name: m.master_relation_target() }));
		await user.click(screen.getByRole('button', { name: m.create() }));
		await waitFor(() => expect(changes()).toEqual(['POST /api/v1/document-types']));
		expect(await sentTo(fetchMock, 'POST /api/v1/document-types')).toMatchObject({
			name: 'Rechnung',
			fields: [],
			relation_target: true
		});
	});

	it('changes a document type and its fields in one request, all of it or nothing', async () => {
		const change = `PATCH /api/v1/document-types/${PAYSLIP}`;
		const refused = { type: 'Lohnabrechnung', field: 'Netto' };
		serve({
			'GET /api/v1/fields': () => [
				fieldOf({
					id: 'f1',
					name: 'Brutto',
					document_type_ids: [PAYSLIP, 'other'],
					required_document_type_ids: [PAYSLIP]
				}),
				fieldOf({ id: 'f2', name: 'Netto', document_type_ids: ['other'] })
			],
			[change]: inTurn(
				() => problem(409, { code: 'type_has_values', params: refused }),
				() => TYPE
			)
		});
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('document-types', PAYSLIP);
		const name = await screen.findByDisplayValue('Lohnabrechnung');
		await user.clear(name);
		await user.type(name, 'Lohn');
		await user.click(screen.getByRole('button', { name: m.save() }));
		expect(await screen.findByText(m.reason_type_has_values(refused))).toBeTruthy();
		await user.click(screen.getByRole('button', { name: m.save() }));
		await left('dialog');
		expect(changes()).toEqual([change, change]);
		expect(await sentTo(fetchMock, change)).toMatchObject({
			name: 'Lohn',
			fields: [{ field_id: 'f1', required: true }]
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
		const users = () => asked('/api/v1/users');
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
	const patched = () => sentTo(fetchMock, 'PATCH /api/v1/contacts/c1');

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
			await waitFor(() => expect(calls(fetchMock)).toContain('GET /api/v1/contacts/c1'));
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
		expect((await sentTo(fetchMock, 'PATCH /api/v1/contacts/c1')).aliases).toEqual([
			'Nord Muster KV'
		]);
	});
});

describe('a contact’s topics', () => {
	it('enables topics and lets its identifiers point to one of them', async () => {
		render(WithDialogs);
		openContact(
			contactOf({
				id: 'c1',
				name: 'Nord',
				identifiers: [identifierOf('personnel_number', '4711', { topic_id: 'p1' })],
				topic_ids: ['p1']
			})
		);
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
		const body = await sentTo(fetchMock, 'PATCH /api/v1/contacts/c1');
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
		const body = await sentTo(fetchMock, 'PATCH /api/v1/tags/t2');
		expect([body.icon, body.color]).toEqual(['piggy-bank', 'teal']);
	});

	it('saves no tag while the code of its own colour is none', async () => {
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('tags', { ...TAGS[1], color: '#123456' } as Item);
		const hex = await screen.findByLabelText(m.color_own_hex());
		await user.clear(hex);
		await user.click(screen.getByRole('button', { name: m.save() }));
		expect(await screen.findByText(m.form_invalid())).toBeTruthy();
		await waitFor(() => expect(document.activeElement).toBe(hex));
		expect(calls(fetchMock)).not.toContain('PATCH /api/v1/tags/t2');
		await user.click(screen.getByRole('radio', { name: m.color_none() }));
		await user.click(screen.getByRole('button', { name: m.save() }));
		expect(await sentTo(fetchMock, 'PATCH /api/v1/tags/t2')).toMatchObject({ color: null });
	});

	it('gives a document type an icon and no colour', async () => {
		render(WithDialogs);
		masterDataDialogs.open('document-types', PAYSLIP);
		expect(await screen.findByDisplayValue('Lohnabrechnung')).toBeTruthy();
		expect(screen.getByRole('button', { name: m.icon_choose() })).toBeTruthy();
		expect(screen.queryByRole('radiogroup')).toBeNull();
	});
});

describe('retention', () => {
	const LOHNARTEN = tag('g2', ['Lohnarten'], null, 'document_type');

	/** Chooses in the open dialog to keep the documents for a period, the one offered first. */
	async function forPeriod(user: UserEvent) {
		const modes = screen.getByRole('group', { name: m.retention_section() });
		await user.click(within(modes).getByRole('button', { name: m.retention_mode_period() }));
	}

	it.each([
		['a type', 'document-types', PAYSLIP, 'Lohnabrechnung', `document-types/${PAYSLIP}`],
		['a group of types', 'type-groups', LOHNARTEN, 'Lohnarten', 'tags/g2'],
		['a document tag', 'tags', TAGS[1], 'Health', 'tags/t2']
	] as const)(
		'keeps the documents of %s for a period, once asked what it would mean',
		async (_, kind, item, name, path) => {
			const outlook = vi.fn(() => ({ documents: 7, expired: 0 }));
			serve({
				[`POST /api/v1/${path}/retention-outlook`]: outlook,
				[`PATCH /api/v1/${path}`]: () => (item === PAYSLIP ? TYPE : item)
			});
			const user = userEvent.setup();
			render(WithDialogs);
			masterDataDialogs.open(kind, item as Item | string);
			expect(await screen.findByDisplayValue(name)).toBeTruthy();
			await forPeriod(user);
			expect(
				await screen.findByText(m.retention_outlook({ documents: usageLabel(7) }))
			).toBeTruthy();
			expect(outlook).toHaveBeenCalledTimes(1);
			expect(screen.queryByText(m.retention_outlook_admins())).toBeNull();
			await user.click(screen.getByRole('button', { name: m.save() }));
			expect((await sentTo(fetchMock, `PATCH /api/v1/${path}`)).retention).toEqual(
				dateToApi(newPeriod())
			);
		}
	);

	it('says what a period is and how many documents are past it today', async () => {
		serve({
			[`POST /api/v1/document-types/${PAYSLIP}/retention-outlook`]: () => ({
				documents: 120,
				expired: 4
			})
		});
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('document-types', PAYSLIP);
		expect(await screen.findByDisplayValue('Lohnabrechnung')).toBeTruthy();
		expect(screen.getByRole('button', { name: m.retention_none() }).ariaPressed).toBe('true');
		await forPeriod(user);
		expect(
			screen.getByText(m.retention_period_line({ when: describeDate(newPeriod(), null) }))
		).toBeTruthy();
		expect(
			await screen.findByText(m.retention_outlook_expired({ documents: usageLabel(4) }))
		).toBeTruthy();
		expect(screen.getByText(m.retention_outlook({ documents: usageLabel(120) }))).toBeTruthy();
	});

	it.each([
		['a type', 'document-types', PAYSLIP, 'Lohnabrechnung', 'manage:document_types'],
		['a document tag', 'tags', TAGS[1], 'Health', 'manage:tags']
	] as const)(
		'tells who maintains %s through a role that only admins see what a period would mean',
		async (_, kind, item, name, right) => {
			fakeTime();
			signIn('user', { roles: [right] });
			const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
			render(WithDialogs);
			masterDataDialogs.open(kind, item as Item | string);
			await elapseUntil(() => expect(screen.getByDisplayValue(name)).toBeTruthy());
			expect(screen.queryByText(m.retention_outlook_admins())).toBeNull();
			await forPeriod(user);
			expect(screen.getByText(m.retention_outlook_admins())).toBeTruthy();
			// Past the moment the outlook waits for a change to settle: Lekto would refuse it.
			await elapse(1000);
			expect(changes()).toEqual([]);
			await user.click(screen.getByRole('button', { name: m.retention_none() }));
			expect(screen.queryByText(m.retention_outlook_admins())).toBeNull();
		}
	);

	it('says nothing of it for a new type, which holds for no document', async () => {
		signIn('user', { roles: ['manage:document_types'] });
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('document-types');
		await screen.findByRole('group', { name: m.retention_section() });
		await forPeriod(user);
		expect(screen.queryByText(m.retention_outlook_admins())).toBeNull();
	});

	it('sends no period that stays', async () => {
		serve({
			[`GET /api/v1/document-types/${PAYSLIP}`]: () => ({ ...TYPE, retention: { never: true } }),
			[`PATCH /api/v1/document-types/${PAYSLIP}`]: () => TYPE
		});
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('document-types', PAYSLIP);
		const never = await screen.findByRole('button', { name: m.retention_for_good_label() });
		expect(never.ariaPressed).toBe('true');
		expect(screen.getByText(m.retention_for_good_line())).toBeTruthy();
		await user.click(screen.getByRole('button', { name: m.save() }));
		expect(await sentTo(fetchMock, `PATCH /api/v1/document-types/${PAYSLIP}`)).not.toHaveProperty(
			'retention'
		);
	});

	it('keeps the documents of a tag for good, one without a period taking the one above', async () => {
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('tags', TAGS[1] as Item);
		expect(await screen.findByText(m.retention_inherit_line())).toBeTruthy();
		await user.click(screen.getByRole('button', { name: m.retention_for_good_label() }));
		await user.click(screen.getByRole('button', { name: m.save() }));
		expect((await sentTo(fetchMock, 'PATCH /api/v1/tags/t2')).retention).toEqual({ never: true });
	});

	it.each([
		['a group of contacts', 'contact-groups', TAGS[3]],
		['a topic', 'topics', TAGS[4]]
	] as const)('offers no period to %s', async (_, kind, item) => {
		render(WithDialogs);
		masterDataDialogs.open(kind, item as Item);
		expect(await screen.findByDisplayValue(item.name)).toBeTruthy();
		expect(screen.queryByRole('group', { name: m.retention_section() })).toBeNull();
	});

	it('neither asks about a faulty period nor lets it be saved', async () => {
		fakeTime();
		const outlook = vi.fn(() => ({ documents: 120, expired: 4 }));
		serve({
			[`POST /api/v1/document-types/${PAYSLIP}/retention-outlook`]: outlook,
			[`PATCH /api/v1/document-types/${PAYSLIP}`]: () => TYPE
		});
		const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
		render(WithDialogs);
		masterDataDialogs.open('document-types', PAYSLIP);
		await elapseUntil(() => expect(screen.getByDisplayValue('Lohnabrechnung')).toBeTruthy());
		await forPeriod(user);
		await elapse(300);
		await elapseUntil(() =>
			expect(screen.getByText(m.retention_outlook({ documents: usageLabel(120) }))).toBeTruthy()
		);
		expect(outlook).toHaveBeenCalledTimes(1);
		expect(screen.getByRole('button', { name: m.save() }).hasAttribute('disabled')).toBe(false);
		await user.clear(screen.getByLabelText(m.rule_date_count()));
		await elapseUntil(() =>
			expect(screen.getByRole('button', { name: m.save() }).hasAttribute('disabled')).toBe(true)
		);
		// Past the moment the outlook waits for a change to settle.
		await elapse(1000);
		expect(outlook).toHaveBeenCalledTimes(1);
		expect(screen.queryByText(m.retention_outlook({ documents: usageLabel(120) }))).toBeNull();
	});

	it('drops the late outlook of a period changed since', async () => {
		const late = held();
		serve({
			[`POST /api/v1/document-types/${PAYSLIP}/retention-outlook`]: inTurn(late.route, () => ({
				documents: 2,
				expired: 0
			}))
		});
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('document-types', PAYSLIP);
		expect(await screen.findByDisplayValue('Lohnabrechnung')).toBeTruthy();
		await forPeriod(user);
		await waitFor(() => expect(late.asked).toBe(1));
		await user.type(screen.getByLabelText(m.rule_date_count()), '5');
		expect(await screen.findByText(m.retention_outlook({ documents: usageLabel(2) }))).toBeTruthy();
		late.answer({ documents: 1, expired: 0 });
		await settled();
		expect(screen.getByText(m.retention_outlook({ documents: usageLabel(2) }))).toBeTruthy();
		expect(screen.queryByText(m.retention_outlook({ documents: usageLabel(1) }))).toBeNull();
	});
});

describe('closing a tag', () => {
	// "Insurance" closed, and "Health" below it closed with it.
	const CLOSED_BRANCH = [
		{ ...TAGS[0], closed_at: '2026-11-30T12:00:00Z', closed: true },
		{ ...TAGS[1], closed_at: null, closed: true },
		...TAGS.slice(2)
	];

	it('closes a document tag, which lets its assignment rest', async () => {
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
		expect((await sentTo(fetchMock, 'PATCH /api/v1/tags/t2')).closed).toBe(true);
	});

	it('has no switch at a group', async () => {
		render(WithDialogs);
		masterDataDialogs.open('contact-groups', TAGS[3] as Item);
		expect(await screen.findByDisplayValue('Insurer')).toBeTruthy();
		expect(screen.queryByRole('switch', { name: m.tag_closed() })).toBeNull();
	});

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
		expect(await sentTo(fetchMock, 'PATCH /api/v1/tags/t2')).toMatchObject({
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
		expect(await sentTo(fetchMock, 'PATCH /api/v1/tags/t2')).toMatchObject({
			closed: false,
			parent_id: null
		});
	});
});

describe('a contact’s logo', () => {
	it('shows where a contact’s logo came from, and uploads, removes and fetches one', async () => {
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('contacts', CONTACT as unknown as Item);
		expect(await screen.findByDisplayValue('Nord Muster Versicherungsgruppe')).toBeTruthy();
		expect(screen.getByText(/nord\.example/, { selector: 'span' })).toBeTruthy();
		const image = document.querySelector('img');
		expect(image?.getAttribute('src')).toBe(FETCHED.url);

		await user.click(await screen.findByRole('button', { name: m.logo_fetch() }));
		expect(changes()).toEqual(['POST /api/v1/contacts/c1/logo/fetch']);

		const input = document.querySelector('input[type="file"]') as HTMLInputElement;
		await user.upload(
			input,
			new File([new Uint8Array([137, 80, 78, 71])], 'logo.png', { type: 'image/png' })
		);
		expect(changes()).toContain('PUT /api/v1/contacts/c1/logo');
		// Uploaded: never replaced by a fetched one, so no fetching is offered.
		expect(await screen.findByRole('button', { name: m.logo_remove() })).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.logo_fetch() })).toBeNull();
		expect(document.querySelector('img')?.getAttribute('src')).toBe(UPLOADED.url);

		await user.click(screen.getByRole('button', { name: m.logo_remove() }));
		expect(changes()).toContain('DELETE /api/v1/contacts/c1/logo');
		expect(await screen.findByText(m.logo_none())).toBeTruthy();
		expect(document.querySelector('[data-initials]')?.textContent?.trim()).toBe('NV');
	});

	it('says why a logo could not be uploaded', async () => {
		const told = vi.spyOn(toast, 'error').mockImplementation(() => '');
		serve({ 'PUT /api/v1/contacts/c1/logo': () => problem(400, { detail: 'boom' }) });
		render(WithDialogs);
		masterDataDialogs.open('contacts', CONTACT as unknown as Item);
		await screen.findByDisplayValue(CONTACT.name);
		const input = document.querySelector('input[type="file"]') as HTMLInputElement;
		await userEvent.upload(input, new File(['x'], 'logo.png', { type: 'image/png' }));
		await waitFor(() => expect(told).toHaveBeenCalled());
		expect(told.mock.calls[0]?.[0]).toContain('boom');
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
		await left('dialog');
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
			identifiers: [identifierOf('email_domain', 'nord.example', { source: 'learned' })]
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
		expect(await sentTo(fetchMock, 'POST /api/v1/tags')).toEqual({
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
			return MAKLER;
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
		expect(await sentTo(fetchMock, 'POST /api/v1/tags')).toMatchObject({
			name: 'Makler',
			scope: 'contact'
		});
		await waitFor(() =>
			expect(
				within(screen.getByRole('group', { name: m.master_groups() })).getByText('Makler')
			).toBeTruthy()
		);
		await user.click(screen.getByRole('button', { name: m.save() }));
		expect((await sentTo(fetchMock, 'PATCH /api/v1/contacts/c1')).group_ids).toEqual(['g9']);
	});
});

describe('creating from a search', () => {
	it('makes a contact in its dialog over the page, the name filled in, and hands it back', async () => {
		const user = userEvent.setup();
		const BAKERY = { ...CONTACT, id: 'c9', name: 'Bäckerei Muster' };
		serve({ 'POST /api/v1/contacts': () => BAKERY });
		const changed = masterDataDialogs.changed;
		render(WithDialogs);
		const made = masterDataDialogs.create('contacts', 'Bäckerei Muster');
		const dialog = await screen.findByRole('dialog', { name: m.master_add_contact() });
		expect((within(dialog).getByLabelText(m.field_name()) as HTMLInputElement).value).toBe(
			'Bäckerei Muster'
		);
		await user.click(within(dialog).getByRole('button', { name: m.create() }));
		expect(await made).toMatchObject({ id: 'c9', name: 'Bäckerei Muster' });
		expect(await sentTo(fetchMock, 'POST /api/v1/contacts')).toMatchObject({
			name: 'Bäckerei Muster',
			from_document_id: null
		});
		expect(masterDataDialogs.changed).toBe(changed + 1);
		await left('dialog');
		expect(masterDataDialogs.nested).toEqual([]);
	});

	it('names the document it is made from, which judging again spares', async () => {
		const user = userEvent.setup();
		const TICKET = documentTypeOf({ id: 't9', name: 'Fahrkarte' });
		serve({ 'POST /api/v1/document-types': () => TICKET });
		render(WithDialogs);
		const made = masterDataDialogs.create('document-types', 'Fahrkarte', { fromDocument: 'doc-1' });
		const dialog = await screen.findByRole('dialog', { name: m.master_add_type() });
		await user.click(within(dialog).getByRole('button', { name: m.create() }));
		expect(await made).toMatchObject(TICKET);
		expect(await sentTo(fetchMock, 'POST /api/v1/document-types')).toMatchObject({
			name: 'Fahrkarte',
			from_document_id: 'doc-1'
		});
	});

	it('hands back nothing when the dialog closes without', async () => {
		const user = userEvent.setup();
		render(WithDialogs);
		const made = masterDataDialogs.create('document-types', 'Mahnung');
		const dialog = await screen.findByRole('dialog', { name: m.master_add_type() });
		expect(within(dialog).getByDisplayValue('Mahnung')).toBeTruthy();
		await user.keyboard('{Escape}');
		expect(await made).toBeNull();
		await left('dialog');
		expect(changes()).toEqual([]);
	});
});

describe('a dialog that makes something and does not load', () => {
	it('says why and hands back nothing', async () => {
		serve({ 'GET /api/v1/tags': () => problem(500, { detail: 'boom' }) });
		const said = vi.spyOn(toast, 'error');
		render(WithDialogs);
		const made = masterDataDialogs.create('contacts', 'Bäckerei Muster');
		await waitFor(() => expect(said).toHaveBeenCalledWith(expect.stringContaining('boom')));
		expect(masterDataDialogs.nested).toEqual([]);
		await expect(made).resolves.toBeNull();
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
	it('close together, and what waited for one goes on without', async () => {
		serve(masterData());
		render(WithDialogs);
		masterDataDialogs.open('tags');
		const made = masterDataDialogs.create('contacts', 'Muster GmbH');
		await waitFor(() => expect(screen.getAllByRole('dialog', { hidden: true })).toHaveLength(2));
		masterDataDialogs.closeAll();
		await expect(made).resolves.toBeNull();
		await left('dialog');
	});

	it('closes only the tag dialog on top with Escape', async () => {
		const user = userEvent.setup();
		render(WithDialogs);
		masterDataDialogs.open('contacts', CONTACT as unknown as Item);
		expect(await screen.findByDisplayValue('Nord Muster Versicherungsgruppe')).toBeTruthy();
		await groupFromPicker(user, screen.getByRole('button', { name: m.picker_add_group_label() }));
		const nested = await screen.findByRole('dialog', { name: m.master_add_contact_group() });
		expect(within(nested).getByDisplayValue('Makler')).toBeTruthy();
		await user.keyboard('{Escape}');
		await left('dialog', m.master_add_contact_group());
		expect(masterDataDialogs.nested).toEqual([]);
		expect(masterDataDialogs.request).not.toBeNull();
		expect(screen.getByDisplayValue('Nord Muster Versicherungsgruppe')).toBeTruthy();
		expect(changes()).toEqual([]);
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
		await waitFor(() => expect(masterDataDialogs.request).toBeNull());
		expect(masterDataDialogs.changed).toBe(changed + 1);
		expect(changes()).toEqual(['DELETE /api/v1/tags/t3', 'DELETE /api/v1/tags/t3']);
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
		expect(within(bar).getByRole('button', { name: m.save() })).toBeTruthy();
		expect(within(dialog).getAllByRole('button', { name: m.cancel() })).toHaveLength(1);
		await user.clear(screen.getByLabelText(m.field_name()));
		await user.type(screen.getByLabelText(m.field_name()), 'Health care');
		await user.click(screen.getByRole('button', { name: m.save() }));
		expect(await sentTo(fetchMock, 'PATCH /api/v1/tags/t2')).toMatchObject({ name: 'Health care' });
		await waitFor(() => expect(masterDataDialogs.request).toBeNull());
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

/** For each kind an item with everything set, away from what a new one starts with, and what
 * saving it unchanged sends: all of it. */
const TAG_LOOKS = { icon: 'car', color: '#1d4ed8' };
const FULL: Record<SimpleKind, { entry: Item; body: object }> = {
	contacts: {
		entry: contactOf({
			id: 'c1',
			name: 'Muster Energie',
			aliases: ['Muster Strom', 'ME'],
			identifiers: [
				identifierOf('email_domain', 'muster.example', { topic_id: 'p1' }),
				identifierOf('customer_number', '12345', { user_id: 'u2' }),
				identifierOf('email_domain', 'other.example', { source: 'rejected' })
			],
			group_ids: ['g1'],
			topic_ids: ['p1'],
			version: 3
		}),
		body: {
			name: 'Muster Energie',
			aliases: ['Muster Strom', 'ME'],
			identifiers: [
				{ kind: 'email_domain', value: 'muster.example', topic_id: 'p1' },
				{ kind: 'customer_number', value: '12345', user_id: 'u2' }
			],
			rejected_identifiers: [{ kind: 'email_domain', value: 'other.example' }],
			group_ids: ['g1'],
			topic_ids: ['p1'],
			version: 3
		}
	},
	'document-types': {
		entry: documentTypeOf({
			id: PAYSLIP,
			name: 'Lohnabrechnung',
			description: 'Monthly',
			title_pattern: '{{ contact }}',
			relation_target: true,
			group_ids: ['y1'],
			icon: 'car',
			retention: { never: true }
		}),
		body: {
			name: 'Lohnabrechnung',
			description: 'Monthly',
			title_pattern: '{{ contact }}',
			relation_target: true,
			group_ids: ['y1'],
			icon: 'car',
			fields: [
				{ field_id: 'f1', required: true },
				{ field_id: 'f2', required: false }
			]
		}
	},
	tags: {
		entry: tagOf({
			id: 't2',
			name: 'Health',
			parent_id: 't1',
			assignment: 'manual',
			shown: false,
			closed: true,
			closed_at: '2026-10-01T08:00:00Z',
			retention: { never: true },
			...TAG_LOOKS
		}),
		body: {
			name: 'Health',
			parent_id: 't1',
			assignment: 'manual',
			shown: false,
			closed: true,
			...TAG_LOOKS
		}
	},
	'contact-groups': {
		entry: tagOf({
			id: 'g2',
			name: 'Health insurer',
			scope: 'contact',
			parent_id: 'g1',
			assignment: 'manual',
			shown: true,
			...TAG_LOOKS
		}),
		body: { name: 'Health insurer', parent_id: 'g1', shown: true, ...TAG_LOOKS }
	},
	'type-groups': {
		entry: tagOf({
			id: 'y2',
			name: 'Payroll',
			scope: 'document_type',
			parent_id: 'y1',
			assignment: 'manual',
			shown: true,
			retention: { never: true },
			...TAG_LOOKS
		}),
		body: { name: 'Payroll', parent_id: 'y1', shown: true, ...TAG_LOOKS }
	},
	topics: {
		entry: tagOf({
			id: 'p2',
			name: 'Pension',
			scope: 'topic',
			parent_id: 'p1',
			assignment: 'manual',
			shown: false,
			...TAG_LOOKS
		}),
		body: { name: 'Pension', parent_id: 'p1', assignment: 'manual', shown: false, ...TAG_LOOKS }
	}
};

describe('saving an item unchanged', () => {
	it.each(Object.keys(FULL) as SimpleKind[])('takes nothing away: %s', async (kind) => {
		const { entry, body } = FULL[kind];
		const change = `PATCH /api/v1/${kind in TAG_KINDS ? 'tags' : kind}/${entry.id}`;
		serve({
			'GET /api/v1/fields': () => [
				fieldOf({
					id: 'f1',
					name: 'Brutto',
					document_type_ids: [PAYSLIP],
					required_document_type_ids: [PAYSLIP]
				}),
				fieldOf({ id: 'f2', name: 'Netto', document_type_ids: [PAYSLIP] })
			],
			'GET /api/v1/contacts/c1': () => entry,
			[change]: () => entry
		});
		render(WithDialogs);
		masterDataDialogs.open(kind, entry);
		await screen.findByDisplayValue(entry.name);
		await userEvent.click(screen.getByRole('button', { name: m.save() }));
		await waitFor(() => expect(changes()).toEqual([change]));
		expect(await sentTo(fetchMock, change)).toEqual(body);
	});
});

describe('a new tag whose kind is changed', () => {
	it('takes over no "set by hand only" from the kind before', async () => {
		render(WithDialogs);
		masterDataDialogs.open('any-tag');
		const kinds = await screen.findByRole('group', { name: m.tag_kind() });
		const kind = (name: string) => within(kinds).getByRole('radio', { name: new RegExp(name) });
		await userEvent.click(kind(m.tag_kind_topic()));
		await userEvent.click(screen.getByRole('switch', { name: m.tag_assignment_manual() }));
		await userEvent.click(kind(m.tag_kind_document()));
		expect(switchedOn(m.tag_assignment_manual())).toBe(false);
		await userEvent.type(screen.getByLabelText(m.field_name()), 'Neu');
		await userEvent.click(screen.getByRole('button', { name: m.create() }));
		await waitFor(() => expect(changes()).toEqual(['POST /api/v1/tags']));
		expect(await sentTo(fetchMock, 'POST /api/v1/tags')).toHaveProperty('assignment', 'auto');
	});
});

describe('what a dialog of the master data sends and says', () => {
	it('keeps the proposal a contact was made from', async () => {
		serve({ 'POST /api/v1/contacts': () => CONTACT });
		render(WithDialogs);
		void masterDataDialogs.create('contacts', 'Muster', { fromProposal: 'p3' });
		await userEvent.click(await screen.findByRole('button', { name: m.create() }));
		await waitFor(() => expect(changes()).toEqual(['POST /api/v1/contacts']));
		expect((await sentTo(fetchMock, 'POST /api/v1/contacts')).from_proposal_id).toBe('p3');
	});

	it.each([
		['in the editor of a contact', () => openContact(contactOf({ id: 'c1', name: 'Nord' }))],
		[
			'in the dialog a picker opens for a new contact',
			() => void masterDataDialogs.create('contacts', 'Nord')
		]
	])('offers a topic made %s to its identifiers at once', async (_, openDialog) => {
		const made = tag('p3', ['Garten'], null, 'topic');
		render(WithDialogs);
		openDialog();
		const reads = held();
		// The two dialogs read the tags; what comes after the topic is made stays unanswered.
		let answered = 0;
		serve({
			'GET /api/v1/contacts/c1': () => contactOf({ id: 'c1', name: 'Nord' }),
			'GET /api/v1/tags': () => (++answered > 2 ? reads.route() : TAGS),
			'POST /api/v1/tags': () => made
		});
		const chips = await screen.findByRole('group', { name: m.master_topics() });
		await userEvent.click(within(chips).getByRole('button', { name: m.picker_add_topic_label() }));
		const picker = await pickerNamed(m.master_topics());
		await userEvent.type(within(picker).getByRole('searchbox', { hidden: true }), 'Garten');
		await userEvent.click(within(picker).getByText(m.create_named({ name: 'Garten' })));
		const dialog = await screen.findByRole('dialog', { name: m.master_add_topic() });
		await userEvent.click(within(dialog).getByRole('button', { name: m.create() }));
		await left(dialog);
		await userEvent.click(
			screen.getByRole('button', { name: new RegExp(`^${m.master_identifiers()}`) })
		);
		await userEvent.click(screen.getByRole('button', { name: m.identifier_add_short() }));
		const field = screen.getByRole('group', { name: m.identifier_topic() });
		await userEvent.click(within(field).getByRole('button', { name: m.picker_add_topic_label() }));
		await waitFor(() => expect(document.querySelector('input[aria-label="Garten"]')).toBeTruthy());
	});

	it('names the fields every type has beside those of one', async () => {
		serve({
			'GET /api/v1/fields': () => [fieldOf({ id: 'f9', name: 'Notiz', document_type_ids: null })]
		});
		render(WithDialogs);
		masterDataDialogs.open('document-types', PAYSLIP);
		await userEvent.click(
			await screen.findByRole('button', { name: new RegExp(`^${m.master_type_fields()}`) })
		);
		expect(screen.getByText(m.master_type_global_fields({ fields: 'Notiz' }))).toBeTruthy();
	});

	it.each([
		['a document type', () => masterDataDialogs.open('document-types', PAYSLIP), 'document-types'],
		['a tag', () => masterDataDialogs.open('tags', TAGS[1] as Item), 'tags']
	])('exports %s as what it is', async (_, openDialog, path) => {
		const id = path === 'tags' ? 't2' : PAYSLIP;
		serve({
			[`GET /api/v1/${path}/${id}/export`]: () => ({ yaml: 'lekto: 1' }),
			'POST /api/v1/presets/preview': () => presetPreviewOf([presetThingOf()])
		});
		render(WithDialogs);
		openDialog();
		await userEvent.click(await screen.findByRole('button', { name: m.preset_export() }));
		await waitFor(() =>
			expect(calls(fetchMock).join(' ')).toContain(`GET /api/v1/${path}/${id}/export`)
		);
	});

	it('offers no export of a contact', async () => {
		render(WithDialogs);
		openContact(CONTACT);
		await screen.findByRole('dialog', { name: m.master_edit({ name: CONTACT.name }) });
		expect(screen.queryByRole('button', { name: m.preset_export() })).toBeNull();
	});

	it.each([
		['tags', TAGS[1], m.tag_delete_confirm],
		['topics', TAGS[4], m.topic_delete_confirm]
	] as const)('asks about deleting one of the %s in its own words', async (kind, item, words) => {
		render(WithDialogs);
		masterDataDialogs.open(kind, item as Item);
		await userEvent.click(
			await screen.findByRole('button', { name: m.master_delete({ name: item.name }) })
		);
		const ask = await screen.findByRole('alertdialog');
		expect(within(ask).getByText(words())).toBeTruthy();
	});

	it('says of a new one that it was created, of a changed one that it was saved', async () => {
		const done = vi.spyOn(toast, 'success').mockImplementation(() => '');
		render(WithDialogs);
		masterDataDialogs.open('tags', TAGS[1] as Item);
		await userEvent.click(await screen.findByRole('button', { name: m.save() }));
		await waitFor(() => expect(done.mock.calls).toEqual([[m.master_saved()]]));
		masterDataDialogs.open('contact-groups');
		await userEvent.type(await screen.findByLabelText(m.field_name()), 'Neu');
		await userEvent.click(screen.getByRole('button', { name: m.create() }));
		await waitFor(() =>
			expect(done.mock.calls).toEqual([[m.master_saved()], [m.master_created()]])
		);
	});
});
