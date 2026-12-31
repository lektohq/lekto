// The row of an action, with its model in `$state` as the pages hold it: what the model
// changes, the row shows.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { saveErrors } from '#lib/rules/errors.ts';
import { fakeApi, recording, type Sent, calls, missing } from '#lib/testing/api.ts';
import { signIn } from '#lib/testing/session.ts';
import { settled } from '#lib/testing/time.ts';
import type { Lookup } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import {
	dateToApi,
	LIMITS,
	MAX_SHIFT,
	newAction,
	newModel,
	type ActionNode,
	type ActionOf,
	type DateSample,
	type SetFieldNode
} from '#lib/rules/model.ts';
import { session } from '#lib/session.svelte.ts';
import ActionRow from './ActionRow.svelte';
import { quoted } from '#lib/i18n.ts';
import { choose, optionsOf } from '#lib/testing/select.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { fieldOf, lookupOf, memberOf, tagOf } from '#lib/testing/master-data.ts';
import { namesOffered } from '#lib/testing/fake-template-editor.ts';
import { previewRoutes, previewOf, openTemplateEditor } from '#lib/testing/templates.ts';
import type { ComponentProps } from 'svelte';

const lookup = lookupOf({
	fields: [
		fieldOf({ id: 'f1', name: 'Netto', key: 'netto', data_type: 'amount' }),
		fieldOf({ id: 'n', name: 'Stunden', key: 'stunden', data_type: 'number' })
	]
});
const targets = [{ value: 'house', label: 'Haushalt' }];

/** The previews of the templates, which find nothing wrong, without a document for the example. */
function previews() {
	const api = fakeApi(previewRoutes());
	vi.stubGlobal('fetch', api);
	return api;
}

/** The row of `action`, held in `$state` as a page holds it. */
function row<A extends ActionNode>(
	action: A,
	more: Partial<ComponentProps<typeof ActionRow>> = {}
): A {
	const held = $state(action);
	render(ActionRow, { action: held, lookup, targets, onremove: vi.fn(), ...more });
	return held;
}

/** What the row of a notification marks as wrong: its title, its persons. */
async function marks() {
	return {
		title: (await screen.findByLabelText(m.rule_notify_title())).getAttribute('aria-invalid'),
		persons: screen
			.queryByRole('group', { name: m.rule_notify_users() })
			?.className.includes('border-destructive')
	};
}

afterEach(() => {
	session.clear();
});

describe('filing into a space', () => {
	function fileInto(space: string) {
		row(newAction('set_space', { space_id: space }));
	}

	it('keeps a space the caller may not file into and says why saving needs another', () => {
		fileInto('closed');
		expect(screen.getByText(m.rule_space_unreachable_hint())).toBeTruthy();
	});

	it('says nothing about a space the caller files into', () => {
		fileInto('house');
		expect(screen.queryByText(m.rule_space_unreachable_hint())).toBeNull();
	});
});

describe('a template of an action', () => {
	it('names the fields of the rule without asking for them again', async () => {
		const api = previews();
		row(newAction('set_title'));
		await settled();
		expect(calls(api)).not.toContain('GET /api/v1/fields');
	});
});

describe('sending through a webhook', () => {
	function send(webhooks: Lookup['webhooks']) {
		signIn('admin', { id: 'erika', username: 'erika' });
		row(newAction('send_webhook'), { lookup: { ...lookup, webhooks } });
	}

	it('offers only the webhooks of whoever saves the rule', () => {
		send([{ id: 'w1', name: 'Node-RED', owner_id: 'john' }]);
		expect(screen.getByText(m.rule_send_webhook_none())).toBeTruthy();
	});

	it('explains what goes out through an own webhook', () => {
		send([{ id: 'w2', name: 'Home Assistant', owner_id: 'erika' }]);
		expect(screen.getByText(m.rule_send_webhook_hint())).toBeTruthy();
	});
});

describe('steps that ask and check', () => {
	it('asks with a name, a time in minutes and what happens without an answer', async () => {
		const action = row(newAction('ask_webhook'));
		expect(screen.getByLabelText(m.rule_ask_name())).toBeTruthy();
		expect((screen.getByLabelText(m.rule_ask_timeout()) as HTMLInputElement).value).toBe('5');
		expect(screen.getByText(m.rule_ask_name_hint())).toBeTruthy();
		const without = screen.getByLabelText(m.rule_ask_missing());
		expect(await optionsOf(without)).toEqual([
			{ value: 'red', label: m.rule_missing_red() },
			{ value: 'yellow', label: m.rule_missing_yellow() },
			{ value: 'continue', label: m.rule_missing_continue() }
		]);
		await choose(userEvent, without, 'continue');
		expect(action).toMatchObject({ missing: 'continue' });
	});

	it("keeps asking someone else's webhook, named as such", () => {
		row(newAction('ask_webhook', { webhook_id: 'w9' }));
		expect(screen.getByLabelText(m.rule_ask_webhook()).textContent).toContain(
			m.rule_webhook_unknown()
		);
	});

	it('checks what a step before brought', () => {
		const model = $state(newModel());
		const action = newAction('condition');
		model.actions = [action];
		row(model.actions[0], { model, steps: ['flow'] });
		expect(screen.getByLabelText(m.rule_step_path())).toBeTruthy();
		// What the step does stands behind the info button of its label.
		expect(
			screen.getByRole('button', { name: m.hint_about({ name: m.rule_action_condition() }) })
		).toBeTruthy();
	});
});

describe('setting a field that is not text', () => {
	function setAmount(value: SetFieldNode['value']) {
		previews();
		return row(newAction('set_field', { field_id: 'f1', value })) as SetFieldNode;
	}

	it('switches between a fixed value and a template, carrying the value over', async () => {
		const user = userEvent.setup();
		const action = setAmount({ amount: '12.50', currency: 'EUR' });
		const fixed = screen.getByRole('button', { name: m.rule_value_fixed() });
		expect(fixed.getAttribute('aria-pressed')).toBe('true');
		expect(screen.queryByRole('button', { name: m.template_editor_open() })).toBeNull();

		await user.click(screen.getByRole('button', { name: m.rule_value_template() }));
		// What the person sees follows the model: the template with the value as text.
		expect(action).toMatchObject({ value: '12.50 EUR', templated: true });
		expect(
			screen.getByRole('button', { name: m.rule_value_template() }).getAttribute('aria-pressed')
		).toBe('true');
		expect(screen.getByRole('button', { name: m.template_editor_open() })).toBeTruthy();
		expect(screen.getByDisplayValue('12.50 EUR')).toBeTruthy();

		await user.click(screen.getByRole('button', { name: m.rule_value_fixed() }));
		expect(action).toMatchObject({ value: { amount: '12.50', currency: 'EUR' }, templated: false });
		expect(screen.queryByRole('button', { name: m.template_editor_open() })).toBeNull();
	});

	it('opens a value given as text as a template', () => {
		setAmount('{{ steps.erp.total }} EUR');
		const template = screen.getByRole('button', { name: m.rule_value_template() });
		expect(template.getAttribute('aria-pressed')).toBe('true');
		expect(screen.getByRole('button', { name: m.template_editor_open() })).toBeTruthy();
	});
});

describe('the switch between a fixed value and a template', () => {
	it('stays where it is while the person types', async () => {
		previews();
		const user = userEvent.setup();
		const action = row(newAction('set_field', { field_id: 'n', value: '12.5' })) as SetFieldNode;
		const fixed = screen.getByRole('button', { name: m.rule_value_fixed() });
		expect(fixed.getAttribute('aria-pressed')).toBe('true');

		// Emptied or half typed, a number is no template: the input stays.
		const input = screen.getByLabelText(m.rule_condition_value());
		await user.clear(input);
		await user.type(input, '-');
		expect(
			screen.getByRole('button', { name: m.rule_value_fixed() }).getAttribute('aria-pressed')
		).toBe('true');
		expect(action.templated).toBe(false);
	});

	it('offers no field Lekto computes from a template, and names those left out', async () => {
		const computed = fieldOf({ id: 't', name: 'Zahlbar bis', assignment: 'template' });
		row(newAction('set_field'), {
			lookup: { ...lookup, fields: [...lookup.fields, computed] }
		});
		const offered = await optionsOf(screen.getByLabelText(m.rule_condition_field()));
		expect(offered.map((option) => option.value)).not.toContain('t');
		expect(screen.getByText(m.computed_left_out({ names: quoted('Zahlbar bis') }))).toBeTruthy();
	});

	it('starts a new action with a fixed value', () => {
		row(newAction('set_field', { field_id: 'n' }));
		const fixed = screen.getByRole('button', { name: m.rule_value_fixed() });
		expect(fixed.getAttribute('aria-pressed')).toBe('true');
	});
});

describe('notifying', () => {
	const house = lookupOf({
		...lookup,
		spaces: [
			{
				id: 'house',
				name: 'Haushalt',
				members: [
					memberOf('erika', { display_name: 'Erika' }),
					memberOf('berta', { display_name: 'Berta' }),
					memberOf('max', { display_name: 'Max', role: 'read' }),
					memberOf('gone', { display_name: 'Gone', active: false })
				]
			}
		],
		users: [
			{ id: 'stranger', display_name: 'Fremd' },
			{ id: 'gone', display_name: 'Gone', active: false },
			{ id: 'erased', display_name: 'Erased', active: false, deleted_at: '2026-12-01T00:00:00Z' }
		]
	});

	it("goes to the space's editors, or to members chosen by name", async () => {
		previews();
		const action = row(newAction('notify'), { lookup: house, spaceId: 'house' });
		// The active editors: a deactivated one is not counted.
		expect(
			screen.getByText(m.rule_notify_editors_space({ space: 'Haushalt', count: '2' }))
		).toBeTruthy();
		await userEvent.setup().click(screen.getByRole('button', { name: m.rule_notify_users() }));
		const picker = screen.getByRole('group', { name: m.rule_notify_users() });
		expect(picker.textContent).toContain('Erika');
		expect(picker.textContent).toContain('Max');
		expect(picker.textContent).not.toContain('Gone');
		expect(picker.textContent).not.toContain('Erased');
		expect(picker.textContent).not.toContain('Fremd');
		expect(
			screen.getByText(m.rule_notify_members_hint({ max: String(LIMITS.notifyUsers) }))
		).toBeTruthy();
		await userEvent.setup().click(screen.getByRole('checkbox', { name: 'Max' }));
		expect(action).toMatchObject({ recipients: 'users', user_ids: ['max'] });
	});

	it('keeps the persons while the editors are chosen, and has them back on the persons', async () => {
		previews();
		const action = row(newAction('notify'), { lookup: house });
		const user = userEvent.setup();
		await user.click(screen.getByRole('button', { name: m.rule_notify_users() }));
		await user.click(screen.getByRole('checkbox', { name: 'Fremd (stranger)' }));
		await user.click(screen.getByRole('button', { name: m.rule_notify_editors() }));
		// Kept for a way back; what is sent then: `toApi`.
		expect(action).toMatchObject({ recipients: 'editors', user_ids: ['stranger'] });
		await user.click(screen.getByRole('button', { name: m.rule_notify_users() }));
		expect(screen.getByRole('checkbox', { name: 'Fremd (stranger)' })).toHaveProperty(
			'checked',
			true
		);
		expect(action.recipients).toBe('users');
	});

	it('names a person chosen before who is deactivated or deleted since, and lets them go', async () => {
		previews();
		const action = row(
			newAction('notify', {
				recipients: 'users',
				user_ids: ['gone', 'erased', 'erika'],
				title: 'Frist'
			}),
			{ lookup: house, spaceId: 'house' }
		);
		const picker = screen.getByRole('group', { name: m.rule_notify_users() });
		expect(picker.textContent).toContain(m.user_deactivated_name({ name: 'Gone' }));
		expect(picker.textContent).toContain(m.user_deleted_name({ name: 'Erased' }));
		expect(picker.textContent).not.toContain(m.rule_unknown());
		const user = userEvent.setup();
		for (const name of [
			m.user_deactivated_name({ name: 'Gone' }),
			m.user_deleted_name({ name: 'Erased' })
		]) {
			await user.click(screen.getByRole('button', { name: m.rule_remove_value({ name }) }));
		}
		expect(action).toMatchObject({ user_ids: ['erika'] });
		expect(picker.textContent).not.toContain('Gone');
		expect(picker.textContent).not.toContain('Erased');
	});

	it('names a person of a global rule chosen before who is deactivated since', () => {
		previews();
		row(newAction('notify', { recipients: 'users', user_ids: ['gone'], title: 'Frist' }), {
			lookup: house
		});
		const picker = screen.getByRole('group', { name: m.rule_notify_users() });
		expect(picker.textContent).toContain(m.user_deactivated_name({ name: 'Gone' }));
		expect(picker.textContent).not.toContain(m.rule_unknown());
	});

	it('chooses several persons, and types the text of the notification', async () => {
		previews();
		const action = row(newAction('notify'), { lookup: house, spaceId: 'house' });
		const user = userEvent.setup();
		await user.click(screen.getByRole('button', { name: m.rule_notify_users() }));
		await user.click(screen.getByRole('checkbox', { name: 'Erika' }));
		await user.click(screen.getByRole('checkbox', { name: 'Berta' }));
		await user.click(screen.getByRole('checkbox', { name: 'Max' }));
		expect(action).toMatchObject({ user_ids: ['erika', 'berta', 'max'] });
		await user.type(await screen.findByLabelText(m.rule_notify_text()), 'Soon');
		expect(action).toMatchObject({ text: 'Soon' });
	});

	describe('marking what is wrong', () => {
		const wrong = async (changes: Partial<ActionOf<'notify'>>) => {
			previews();
			row(newAction('notify', changes), { lookup: house, spaceId: 'house', error: 'wrong' });
			return marks();
		};

		it('marks the title when the editors are chosen', async () => {
			expect((await wrong({ recipients: 'editors' })).title).toBe('true');
		});

		it('marks the title when persons are chosen', async () => {
			expect((await wrong({ recipients: 'users', user_ids: ['erika'] })).title).toBe('true');
		});

		it('marks the list, not the title, when no person is chosen', async () => {
			const marked = await wrong({ recipients: 'users', user_ids: [] });
			expect(marked.persons).toBe(true);
			expect(marked.title).not.toBe('true');
		});

		it('marks the title, not the list, for a person chosen before who is not offered any more', async () => {
			const marked = await wrong({ recipients: 'users', user_ids: ['gone'] });
			expect(marked.title).toBe('true');
			expect(marked.persons).toBe(false);
		});
	});

	describe('a save refused for a person who is not there any more', () => {
		const GONE = '01999d5e-0020-7c1e-b6a3-2f4d5e6f7a8b';
		const ERASED = '01999d5e-0021-7c1e-b6a3-2f4d5e6f7a8b';
		const GHOST = '01999d5e-0022-7c1e-b6a3-2f4d5e6f7a8b';
		const people = lookupOf({
			spaces: [
				{
					id: 'house',
					name: 'Haushalt',
					members: [
						memberOf('erika', { display_name: 'Erika' }),
						memberOf(GONE, { display_name: 'Gone', active: false })
					]
				}
			],
			users: [
				{ id: 'erika', display_name: 'Erika' },
				{ id: GONE, display_name: 'Gone', active: false },
				{ id: ERASED, display_name: 'Erased', active: false, deleted_at: '2026-12-01T00:00:00Z' }
			]
		});

		/** What the API answers on save (a 404 for the person), placed as the rule editor places
		 * it, shown on the row. */
		const refused = async (
			changes: Partial<ActionOf<'notify'>>,
			id: string,
			text = m.rule_error_missing()
		) => {
			previews();
			const model = $state(newModel());
			model.name = 'Frist';
			model.actions = [newAction('notify', { title: 'Frist', ...changes })];
			const action = model.actions[0];
			const problem = missing('user', id);
			const { byKey, missing: gone } = saveErrors(problem, model, people);
			const error = byKey[action.key];
			expect(error).toBe(text);
			row(action, { lookup: people, spaceId: 'house', model, error, missing: gone });
			return marks();
		};

		it('marks the persons, not the title, for one deactivated since', async () => {
			const marked = await refused(
				{ recipients: 'users', user_ids: ['erika', GONE] },
				GONE,
				m.rule_error_deactivated()
			);
			expect(screen.getByText(m.rule_error_deactivated())).toBeTruthy();
			expect(screen.getByRole('group', { name: m.rule_notify_users() }).textContent).toContain(
				m.user_deactivated_name({ name: `Gone (${GONE})` })
			);
			expect(marked.persons).toBe(true);
			expect(marked.title).not.toBe('true');
		});

		it('marks the persons, not the title, for one deleted since', async () => {
			const marked = await refused({ recipients: 'users', user_ids: [ERASED] }, ERASED);
			expect(marked.persons).toBe(true);
			expect(marked.title).not.toBe('true');
		});

		it('marks the persons, not the title, for more of them than a rule notifies', async () => {
			previews();
			const model = $state(newModel());
			model.name = 'Frist';
			const user_ids = Array.from({ length: LIMITS.notifyUsers + 1 }, (_, i) => `person-${i}`);
			model.actions = [newAction('notify', { title: 'Frist', recipients: 'users', user_ids })];
			row(model.actions[0], {
				lookup: people,
				spaceId: 'house',
				model,
				error: m.rule_error_list_long({ max: LIMITS.notifyUsers })
			});
			const marked = await marks();
			expect(marked.persons).toBe(true);
			expect(marked.title).not.toBe('true');
		});

		it('marks the persons for one no list of the editor knows', async () => {
			const marked = await refused({ recipients: 'users', user_ids: ['erika', GHOST] }, GHOST);
			expect(marked.persons).toBe(true);
			expect(marked.title).not.toBe('true');
		});
	});

	it('offers anyone active for a global rule', async () => {
		previews();
		row(newAction('notify'), { lookup: house });
		expect(screen.getByText(m.rule_notify_editors_hint())).toBeTruthy();
		await userEvent.setup().click(screen.getByRole('button', { name: m.rule_notify_users() }));
		const picker = screen.getByRole('group', { name: m.rule_notify_users() });
		expect(picker.textContent).toContain('Fremd');
	});
});

describe('a template of a rule by date', () => {
	const DAY = "{{ trigger.day | date: '%d.%m.%Y' }}";

	/** The newest document and the previews of its templates, as the server gives them: with
	 * the day the document reaches, or none when it lacks the date; the day only for a rule with
	 * the trigger `date` (its `date` in the request). */
	function serve(undated = false) {
		const sent: Sent[] = [];
		vi.stubGlobal(
			'fetch',
			fakeApi(
				recording(
					{
						...previewRoutes(
							async (request) => {
								const asked = await request.json();
								if (!asked.date) {
									return previewOf({
										used: ['trigger.day'],
										error: 'unknown value trigger.day',
										error_reason: {
											code: 'template_unknown_value',
											params: { value: 'trigger.day' },
											subject: null,
											field: null,
											rule: null
										},
										values: { title: 'Mietvertrag' }
									});
								}
								if (undated) {
									return previewOf({
										missing: 'trigger',
										undated: true,
										values: { title: 'Mietvertrag' }
									});
								}
								return previewOf({
									rendered: '20.01.2027',
									values: {
										title: 'Mietvertrag',
										'trigger.date': 'Document date',
										'trigger.day': '2027-01-20',
										'trigger.reached': '2027-01-06'
									}
								});
							},
							{ id: 'd1', title: 'Mietvertrag' }
						)
					},
					sent
				)
			)
		);
		return () =>
			sent.filter((entry) => entry.path === '/api/v1/templates/preview').map((entry) => entry.body);
	}

	/** A notification of a rule with the trigger `date`, or with the others alone; `sample` is
	 * the document its date reaches next. */
	function notify(dated: boolean, sample: DateSample | null = null) {
		const model = $state(newModel());
		if (dated) model.triggers = ['date'];
		model.actions = [newAction('notify', { title: DAY })];
		row(model.actions[0], { model, sample });
		return model;
	}

	const SAMPLE: DateSample = {
		document_id: 'd9',
		title: 'Pachtvertrag',
		day: '2027-01-20',
		reached: '2027-01-06',
		passed: false
	};

	it('previews with the document the date reaches next, not the newest', async () => {
		const previewed = serve();
		const model = notify(true, SAMPLE);
		expect(await screen.findByText(m.template_preview({ title: 'Pachtvertrag' }))).toBeTruthy();
		expect(screen.queryByText(m.template_preview({ title: 'Mietvertrag' }))).toBeNull();
		await waitFor(() =>
			expect(previewed()).toContainEqual(
				expect.objectContaining({ template: DAY, document_id: 'd9', date: dateToApi(model.date) })
			)
		);
		expect(
			previewed().some((body) => (body as { document_id?: string }).document_id === 'd1')
		).toBe(false);
	});

	it('takes the newest document without a sample, and for a rule without the trigger date', async () => {
		const previewed = serve();
		notify(false, SAMPLE);
		await waitFor(() =>
			expect(previewed()).toContainEqual(
				expect.objectContaining({ template: DAY, document_id: 'd1' })
			)
		);
		expect(
			previewed().some((body) => (body as { document_id?: string }).document_id === 'd9')
		).toBe(false);
	});

	it('starts the editor with the document the date reaches next, which the picker changes', async () => {
		const previewed = serve();
		notify(true, SAMPLE);
		const user = userEvent.setup();
		const sheet = await openTemplateEditor();
		const picker = await within(sheet).findByRole('button', {
			name: m.template_reference_choose()
		});
		expect(picker.textContent).toContain('Pachtvertrag');
		await waitFor(() =>
			expect(previewed()).toContainEqual(
				expect.objectContaining({ template: DAY, document_id: 'd9', date: expect.anything() })
			)
		);
		await user.click(picker);
		// The list opens in a popover beside the sheet, which hides it from the roles' tree.
		await waitFor(() => expect(screen.queryAllByRole('option', { hidden: true })).toHaveLength(1));
		await user.click(screen.getByRole('option', { hidden: true }));
		await waitFor(() =>
			expect(
				within(sheet).getByRole('button', { name: m.template_reference_choose() }).textContent
			).toContain('Mietvertrag')
		);
		await waitFor(() => expect(previewed().at(-1)).toMatchObject({ document_id: 'd1' }));
	});

	it('previews the day the example document reaches and warns of nothing', async () => {
		const previewed = serve();
		const model = notify(true);
		expect(await screen.findByText('20.01.2027')).toBeTruthy();
		expect(screen.getByText(m.template_preview({ title: 'Mietvertrag' }))).toBeTruthy();
		expect(
			screen.queryByText(m.template_missing({ title: 'Mietvertrag', value: 'trigger' }))
		).toBeNull();
		expect(screen.getByLabelText(m.rule_notify_title()).getAttribute('aria-invalid')).toBeNull();
		await waitFor(() =>
			expect(previewed()).toContainEqual(
				expect.objectContaining({ template: DAY, document_id: 'd1', date: dateToApi(model.date) })
			)
		);
	});

	it('says so when the example document lacks the date, not that a value is missing', async () => {
		serve(true);
		notify(true);
		expect(
			await screen.findByText(
				m.template_undated({ title: 'Mietvertrag', base: m.rule_date_base_document_date() })
			)
		).toBeTruthy();
		expect(
			screen.queryByText(m.template_missing({ title: 'Mietvertrag', value: 'trigger' }))
		).toBeNull();
	});

	it('offers the day reached in the editor, with what the example document reaches', async () => {
		serve();
		notify(true);
		const sheet = await openTemplateEditor();
		const day = await within(sheet).findByRole('button', {
			name: m.template_insert({ name: m.template_value_trigger_day() })
		});
		await waitFor(() => expect(day.textContent).toContain('2027-01-20'));
		expect(
			within(sheet).getByRole('button', {
				name: m.template_insert({ name: m.template_value_trigger_reached() })
			})
		).toBeTruthy();
	});

	it('offers the day reached to complete in the editor, and says when the example lacks the date', async () => {
		serve(true);
		notify(true);
		const sheet = await openTemplateEditor();
		const editor = within(sheet).getByRole('textbox', { name: m.template_editor() });
		expect(namesOffered(editor)).toContain('trigger.day');
		expect(
			await within(sheet).findByText(
				m.template_undated({ title: 'Mietvertrag', base: m.rule_date_base_document_date() })
			)
		).toBeTruthy();
		expect(
			within(sheet).queryByText(m.template_missing({ title: 'Mietvertrag', value: 'trigger' }))
		).toBeNull();
	});

	it('shows the error of the preview where a rule without the trigger date reads the day reached', async () => {
		serve();
		notify(false);
		const unknown = m.reason_template_unknown_value({ value: 'trigger.day' });
		expect(await screen.findByText(unknown)).toBeTruthy();
		expect(screen.getByLabelText(m.rule_notify_title()).getAttribute('aria-invalid')).toBe('true');
		expect(
			screen.queryByText(m.template_missing({ title: 'Mietvertrag', value: 'trigger' }))
		).toBeNull();
	});

	it('offers no day reached to complete in the editor of a rule without the trigger date', async () => {
		serve();
		notify(false);
		const sheet = await openTemplateEditor();
		const editor = within(sheet).getByRole('textbox', { name: m.template_editor() });
		expect(namesOffered(editor)).not.toContain('trigger.day');
		expect(namesOffered(editor)).toContain('title');
	});

	it('offers no day reached in a rule without the trigger date, and asks with none', async () => {
		const previewed = serve();
		notify(false);
		const sheet = await openTemplateEditor();
		await within(sheet).findByRole('button', {
			name: m.template_insert({ name: m.field_title() })
		});
		expect(
			within(sheet).queryByRole('button', {
				name: m.template_insert({ name: m.template_value_trigger_day() })
			})
		).toBeNull();
		await waitFor(() => expect(previewed().length).toBeGreaterThan(0));
		expect(previewed().some((body) => Object.hasOwn(body as object, 'date'))).toBe(false);
	});

	describe('in every action with a template', () => {
		const withText = lookupOf({
			fields: [
				fieldOf({ id: 'f1', name: 'Netto', key: 'netto', data_type: 'amount' }),
				fieldOf({ id: 'note', name: 'Notiz', key: 'notiz', data_type: 'text' })
			]
		});
		const cases: [string, ActionNode][] = [
			['a title', newAction('set_title', { template: DAY })],
			['the text of a field', newAction('set_field', { field_id: 'note', value: DAY })],
			[
				'a template as the value of a field that is no text',
				newAction('set_field', { field_id: 'f1', value: DAY, templated: true })
			],
			['the reason of a review', newAction('force_review', { reason: DAY })],
			['the note of a resubmission', newAction('set_resubmission', { note: DAY })],
			['the title of a notification', newAction('notify', { title: DAY })],
			['the text of a notification', newAction('notify', { text: DAY })]
		];

		/** The row of `action` in a rule with the trigger `date` or without, after the `steps`
		 * that ask; the editors of its templates. */
		async function templated(action: ActionNode, dated: boolean, steps: string[] = []) {
			const model = $state(newModel());
			if (dated) model.triggers = ['date'];
			model.actions = [action];
			row(model.actions[0], { lookup: withText, model, steps });
			// The editors load one by one: a notification has two (its title and its text).
			const count = action.type === 'notify' ? 2 : 1;
			const areas = await waitFor(() => {
				const found = screen
					.queryAllByRole('textbox')
					.filter((entry): entry is HTMLTextAreaElement => entry instanceof HTMLTextAreaElement);
				expect(found).toHaveLength(count);
				return found;
			});
			return { model, areas };
		}

		it.each(cases)('sends the trigger date with the preview of %s', async (_, action) => {
			const previewed = serve();
			const { model } = await templated(action, true);
			await waitFor(() =>
				expect(previewed()).toContainEqual(
					expect.objectContaining({ template: DAY, date: dateToApi(model.date) })
				)
			);
		});

		it.each(cases)('offers the day reached to complete in %s', async (_, action) => {
			serve();
			const { areas } = await templated(action, true);
			for (const area of areas) {
				expect(namesOffered(area)).toEqual(
					expect.arrayContaining(['trigger.date', 'trigger.day', 'trigger.reached'])
				);
			}
		});

		it.each(cases)(
			'sends no date and offers no day reached in %s without the trigger',
			async (_, action) => {
				const previewed = serve();
				const { areas } = await templated(action, false);
				await waitFor(() => expect(previewed().length).toBeGreaterThan(0));
				expect(previewed().some((body) => Object.hasOwn(body as object, 'date'))).toBe(false);
				for (const area of areas) expect(namesOffered(area)).not.toContain('trigger.day');
			}
		);

		it.each(cases)('offers what the steps before brought to complete in %s', async (_, action) => {
			serve();
			const { areas } = await templated(action, false, ['flow']);
			for (const area of areas) expect(namesOffered(area)).toContain('steps.flow');
		});
	});
});

describe('the resubmission, hiding and the trash', () => {
	it('leaves the date of a resubmission unmarked where the refusal is not about it', () => {
		previews();
		row(newAction('set_resubmission'), { error: 'note too long' });
		expect(screen.getByText('note too long')).toBeTruthy();
		const count = screen.getByRole('spinbutton', { name: m.rule_date_count() });
		expect(count.getAttribute('aria-invalid')).not.toBe('true');
		expect(
			screen.getByRole('combobox', { name: m.rule_date_base() }).getAttribute('aria-invalid')
		).not.toBe('true');
	});

	it.each([
		['number', { base: 'run_day', shift: { count: MAX_SHIFT + 1, unit: 'days' } }],
		['date', { base: 'field', shift: { count: 14, unit: 'days' } }]
	] as [string, ActionOf<'set_resubmission'>['date']][])(
		'marks the %s of a resubmission where that is wrong, and not the other',
		(wrong, date) => {
			previews();
			row(newAction('set_resubmission', { date }), { error: 'not a day' });
			const count = screen.getByRole('spinbutton', { name: m.rule_date_count() });
			const base = screen.getByRole('combobox', { name: m.rule_date_base() });
			expect(count.getAttribute('aria-invalid') === 'true').toBe(wrong === 'number');
			expect(base.getAttribute('aria-invalid') === 'true').toBe(wrong === 'date');
		}
	);

	it('sets the resubmission fourteen days after the run, with a note, the day changed in place', async () => {
		previews();
		const held = row(newAction('set_resubmission'));
		expect(held.date.base).toBe('run_day');
		expect(await screen.findByLabelText(m.resubmit_note())).toBeTruthy();
		expect(screen.getByText(m.rule_resubmission_hint())).toBeTruthy();
		const count = screen.getByRole('spinbutton', { name: m.rule_date_count() });
		await userEvent.clear(count);
		await userEvent.type(count, '30');
		await waitFor(() =>
			expect(held.date.shift).toEqual({
				count: 30,
				unit: 'days'
			})
		);
	});

	it('says when a rule hides a document and when it lays one in the trash', () => {
		row(newAction('hide'));
		expect(screen.getByText(m.rule_hide_hint())).toBeTruthy();
		row(newAction('trash'));
		expect(screen.getByText(m.rule_trash_hint())).toBeTruthy();
	});
});

describe('what a step holds after one change', () => {
	const more = lookupOf({
		fields: lookup.fields,
		tags: [tagOf({ id: 't1', name: 'Steuer' }), tagOf({ id: 't2', name: 'Miete' })]
	});

	it.each([
		[
			'the tags to remove',
			newAction('remove_tags', { tag_ids: ['t1', 't2'] }),
			{ tag_ids: ['t2'] }
		],
		['the tags to add', newAction('add_tags', { tag_ids: ['t1', 't2'] }), { tag_ids: ['t2'] }]
	])('takes a tag off %s', async (_, action, expected) => {
		const held = row(action, { lookup: more });
		await userEvent.click(
			screen.getByRole('button', { name: m.rule_remove_value({ name: 'Steuer' }) })
		);
		expect(held).toMatchObject(expected);
	});

	it('empties the topic when it is taken off', async () => {
		const held = row(newAction('set_topic', { topic_id: 'o1' }), {
			lookup: lookupOf({ tags: [tagOf({ id: 'o1', name: 'Wohnen', scope: 'topic' })] })
		});
		await userEvent.click(
			screen.getByRole('button', { name: m.rule_remove_value({ name: 'Wohnen' }) })
		);
		expect(held.topic_id).toBe('');
	});

	it('starts another field anew, as a fixed value', async () => {
		const held = row(
			newAction('set_field', { field_id: 'n', value: '{{title}}', templated: true })
		);
		await choose(userEvent.setup(), screen.getByLabelText(m.rule_condition_field()), 'Netto');
		expect(held).toMatchObject({ field_id: 'f1', templated: false });
		expect(held.value).not.toBe('{{title}}');
	});

	it('waits as many minutes as typed', async () => {
		const held = row(newAction('ask_webhook'));
		await fireEvent.input(screen.getByLabelText(m.rule_ask_timeout()), { target: { value: '2' } });
		expect(held.timeout_seconds).toBe(120);
	});

	it('forgets that a template could not be read once it is a fixed value again', async () => {
		previews();
		const onunreadable = vi.fn();
		row(newAction('set_field', { field_id: 'n', value: '{{title}}', templated: true }), {
			onunreadable
		});
		await userEvent.click(screen.getByRole('button', { name: m.rule_value_fixed() }));
		expect(onunreadable).toHaveBeenCalledExactlyOnceWith(false);
	});
});

describe('the persons a rule notifies', () => {
	it('takes no more than a rule may name', async () => {
		const users = Array.from({ length: LIMITS.notifyUsers + 1 }, (_, n) => ({
			id: `u${n}`,
			display_name: `Person ${n}`
		}));
		const chosen = users.slice(1).map((user) => user.id);
		row(newAction('notify', { recipients: 'users', user_ids: chosen }), {
			lookup: lookupOf({ users })
		});
		await userEvent.click(screen.getByRole('button', { name: m.rule_notify_users() }));
		expect(isOff(screen.getByRole('checkbox', { name: /^Person 0\b/ }))).toBe(true);
	});
});
