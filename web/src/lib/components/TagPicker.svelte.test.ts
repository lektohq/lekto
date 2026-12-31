import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeApi } from '#lib/testing/api.ts';
import { tagAt } from '#lib/testing/master-data.ts';
import { signIn } from '#lib/testing/session.ts';
import { settled } from '#lib/testing/time.ts';
import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
import type { Tag } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import { SEPARATOR } from '#lib/tags.ts';
import TagPicker from './TagPicker.svelte';
import { left } from '#lib/testing/layers.ts';
import { tooltipOf } from '#lib/testing/tooltip.ts';
import type { Right } from '#lib/token-rights.ts';

const tag = (id: string, path: string[], parent: string | null, scope: Tag['scope'] = 'contact') =>
	tagAt(id, path, parent, { scope, assignment: 'manual', shown: false });

const TAGS = [
	tag('g1', ['Insurer'], null),
	tag('g2', ['Insurer', 'Health insurer'], 'g1'),
	tag('g3', ['Bank'], null),
	tag('p1', ['Work'], null, 'topic')
];

let fetchMock = fakeApi();

beforeEach(() => {
	fetchMock = fakeApi();
	vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
	phone.override(null);
	session.clear();
	masterDataDialogs.closeAll();
});

function picker(selected: string[] = ['g1'], offered?: (candidate: Tag) => boolean) {
	const made: Tag[] = [];
	const props = $state({
		made,
		oncreated: (created: Tag) => made.push(created),
		id: 'groups',
		label: m.master_groups(),
		title: m.master_contact_groups(),
		scope: 'contact' as const,
		tags: TAGS,
		selected,
		offered,
		onchange: (next: string[]) => {
			props.selected = next;
		}
	});
	render(TagPicker, props);
	return props;
}

// On a phone the choice is a sheet from the bottom (a dialog); wider, a popover at the button.
describe('TagPicker on a phone', () => {
	beforeEach(() => phone.override(true));

	it('shows the chosen tags as chips to remove', async () => {
		const props = picker(['g1', 'gone']);
		const chips = screen.getByRole('group', { name: m.master_groups() });
		expect(within(chips).getByText('Insurer')).toBeTruthy();
		expect(within(chips).getByText(m.rule_unknown())).toBeTruthy();
		await userEvent.click(
			within(chips).getByRole('button', { name: m.rule_remove_value({ name: 'Insurer' }) })
		);
		expect(props.selected).toEqual(['gone']);
	});

	it('picks in a dialog with the tags of its scope as a tree', async () => {
		const user = userEvent.setup();
		const props = picker();
		await user.click(screen.getByRole('button', { name: m.picker_add_group_label() }));
		const dialog = await screen.findByRole('dialog', { name: m.master_contact_groups() });
		const boxes = within(dialog).getAllByRole('checkbox') as HTMLInputElement[];
		expect(boxes.map((box) => box.getAttribute('aria-label'))).toEqual([
			'Insurer',
			`Insurer${SEPARATOR}Health insurer`,
			'Bank'
		]);
		expect(boxes.map((box) => box.checked)).toEqual([true, false, false]);
		const depth = (box: HTMLElement) => box.closest('label')!.getAttribute('style');
		expect([depth(boxes[0]), depth(boxes[1])]).toEqual(['--depth: 0;', '--depth: 1;']);
		await user.click(boxes[2]);
		expect(props.selected).toEqual(['g1', 'g3']);
		await user.click(within(dialog).getByRole('button', { name: m.picker_done() }));
		await left('dialog');
	});

	it('offers only what may be chosen, as the form says', async () => {
		picker(['g2'], (candidate) => candidate.id !== 'g1');
		await userEvent.click(screen.getByRole('button', { name: m.picker_add_group_label() }));
		const boxes = within(await screen.findByRole('dialog')).getAllByRole('checkbox');
		expect(boxes.map((box) => box.getAttribute('aria-label'))).toEqual([
			`Insurer${SEPARATOR}Health insurer`,
			'Bank'
		]);
	});

	it('opens with an empty search after "Fertig", and tells whether it is open', async () => {
		const user = userEvent.setup();
		picker([]);
		const add = screen.getByRole('button', { name: m.picker_add_group_label() });
		expect(add.getAttribute('aria-expanded')).toBe('false');
		await user.click(add);
		expect(add.getAttribute('aria-expanded')).toBe('true');
		const dialog = await screen.findByRole('dialog');
		await user.type(within(dialog).getByRole('searchbox'), 'Bank');
		await user.click(within(dialog).getByRole('button', { name: m.picker_done() }));
		await left('dialog');
		await user.click(add);
		const again = await screen.findByRole('dialog');
		expect((within(again).getByRole('searchbox') as HTMLInputElement).value).toBe('');
		expect(within(again).getAllByRole('checkbox')).toHaveLength(3);
	});

	it('searches the paths and shows all of them when nothing matches', async () => {
		const user = userEvent.setup();
		picker([]);
		await user.click(screen.getByRole('button', { name: m.picker_add_group_label() }));
		const dialog = await screen.findByRole('dialog');
		const search = within(dialog).getByRole('searchbox');
		await user.type(search, 'insurer health');
		expect(within(dialog).getAllByRole('checkbox')).toHaveLength(1);
		expect(within(dialog).getByText(`Insurer${SEPARATOR}Health insurer`)).toBeTruthy();
		await user.clear(search);
		await user.type(search, 'Makler');
		expect(within(dialog).getByText(m.picker_no_match())).toBeTruthy();
		expect(within(dialog).getAllByRole('checkbox')).toHaveLength(3);
	});

	it('lets an admin create a group named as searched in the tag dialog, chosen after', async () => {
		signIn('admin');
		const user = userEvent.setup();
		const props = picker();
		await user.click(screen.getByRole('button', { name: m.picker_add_group_label() }));
		const dialog = await screen.findByRole('dialog');
		const search = within(dialog).getByRole('searchbox');
		// A name that exists (in another case) is chosen, not created.
		await user.type(search, 'bank');
		expect(within(dialog).queryByText(m.create_named({ name: 'bank' }))).toBeNull();
		await user.clear(search);
		await user.type(search, 'Versicherungsmakler ');
		await user.click(within(dialog).getByText(m.create_named({ name: 'Versicherungsmakler' })));
		// The picker gives way to the tag dialog, the name filled in.
		await left('dialog');
		expect(masterDataDialogs.nested).toMatchObject([
			{ kind: 'contact-groups', name: 'Versicherungsmakler' }
		]);
		masterDataDialogs.finish(tag('g9', ['Versicherungsmakler'], null));
		await waitFor(() => expect(props.selected).toEqual(['g1', 'g9']));
		expect(props.made.map((made) => made.id)).toEqual(['g9']);
		expect(fetchMock).not.toHaveBeenCalled();
	});

	it('chooses nothing when the tag dialog closes without', async () => {
		signIn('admin');
		const user = userEvent.setup();
		const props = picker([]);
		await user.click(screen.getByRole('button', { name: m.picker_add_group_label() }));
		await user.type(within(await screen.findByRole('dialog')).getByRole('searchbox'), 'Makler');
		await user.click(screen.getByText(m.create_named({ name: 'Makler' })));
		masterDataDialogs.finish(null);
		await waitFor(() => expect(masterDataDialogs.nested).toEqual([]));
		expect(props.selected).toEqual([]);
		expect(props.made).toEqual([]);
	});

	it('offers no creating to others than admins', async () => {
		signIn('user');
		const user = userEvent.setup();
		picker([]);
		await user.click(screen.getByRole('button', { name: m.picker_add_group_label() }));
		await user.type(within(await screen.findByRole('dialog')).getByRole('searchbox'), 'Makler');
		expect(screen.getByText(m.picker_no_match())).toBeTruthy();
		expect(screen.queryByText(m.create_named({ name: 'Makler' }))).toBeNull();
	});
});

describe('TagPicker that proposes a name', () => {
	beforeEach(() => phone.override(true));

	/** The offers of a search for `Makler` in a picker of contact groups that proposes. */
	async function offers(roles: Right[]) {
		signIn('user', { roles });
		const user = userEvent.setup();
		const onpropose = vi.fn();
		render(TagPicker, {
			id: 'groups',
			label: m.master_groups(),
			title: m.master_contact_groups(),
			scope: 'contact',
			tags: TAGS,
			selected: [],
			onchange: () => {},
			onpropose
		});
		await user.click(screen.getByRole('button', { name: m.picker_add_group_label() }));
		const dialog = await screen.findByRole('dialog');
		await user.type(within(dialog).getByRole('searchbox'), ' Makler ');
		return {
			onpropose,
			dialog,
			create: screen.queryByText(m.create_named({ name: 'Makler' })),
			propose: screen.queryByText(m.propose_named({ name: 'Makler' }))
		};
	}

	it('offers to propose it to who may not create contact groups', async () => {
		const { create, propose, onpropose } = await offers([]);
		expect(create).toBeNull();
		await userEvent.click(propose!);
		expect(onpropose).toHaveBeenCalledWith('Makler');
	});

	it('offers to propose it to who may create the tags, not the groups', async () => {
		const { create, propose } = await offers(['manage:tags_create', 'manage:document_types']);
		expect(create).toBeNull();
		expect(propose).not.toBeNull();
	});

	it('offers to create it, and not to propose it, to who may create the groups', async () => {
		const { create, propose, onpropose } = await offers(['manage:contacts_create']);
		expect(propose).toBeNull();
		await userEvent.click(create!);
		expect(onpropose).not.toHaveBeenCalled();
	});
});

describe('TagPicker wider than a phone', () => {
	// The popover counts as hidden here; its title names it.
	const hidden = { hidden: true };
	async function popoverNamed(name: string): Promise<HTMLElement> {
		const popover = await screen.findByRole('dialog', hidden);
		const title = document.getElementById(popover.getAttribute('aria-labelledby') ?? '');
		expect(title?.textContent?.trim()).toBe(name);
		return popover;
	}

	it('picks in a popover at the button, named by the kind', async () => {
		const user = userEvent.setup();
		const props = picker();
		await user.click(screen.getByRole('button', { name: m.picker_add_group_label() }));
		const popover = await popoverNamed(m.master_contact_groups());
		const boxes = within(popover).getAllByRole('checkbox', hidden) as HTMLInputElement[];
		expect(boxes.map((box) => box.getAttribute('aria-label'))).toEqual([
			'Insurer',
			`Insurer${SEPARATOR}Health insurer`,
			'Bank'
		]);
		await user.click(boxes[2]);
		expect(props.selected).toEqual(['g1', 'g3']);
		await user.click(within(popover).getByText(m.picker_done()));
		await left('dialog');
	});

	it('gives the focus back to its button when it closes', async () => {
		const user = userEvent.setup();
		picker();
		const add = screen.getByRole('button', { name: m.picker_add_group_label() });
		await user.click(add);
		await popoverNamed(m.master_contact_groups());
		const wrapper = document.querySelector<HTMLElement>('[data-bits-floating-content-wrapper]')!;
		await waitFor(() => expect(wrapper.style.zIndex).not.toBe(''));
		await user.keyboard('{Escape}');
		await left('dialog');
		await waitFor(() => expect(document.activeElement).toBe(add));
	});

	it('offers a document only what may be chosen, as the form says', async () => {
		const user = userEvent.setup();
		const documentTags = [
			tag('t1', ['Insurance'], null, 'document'),
			tag('t2', ['Insurance', 'Health'], 't1', 'document'),
			tag('t3', ['Paid'], null, 'document'),
			...TAGS
		];
		render(TagPicker, {
			id: 'tags',
			label: m.field_tags(),
			title: m.field_tags(),
			scope: 'document',
			tags: documentTags,
			selected: ['t2'],
			onchange: () => {},
			// As the document form does: no tag above one set.
			offered: (candidate: Tag) => candidate.id !== 't1'
		});
		await user.click(screen.getByRole('button', { name: m.field_tag_add() }));
		const popover = await popoverNamed(m.field_tags());
		const boxes = within(popover).getAllByRole('checkbox', hidden);
		// No groups, not the tag above the one set; the one set stays to take off.
		expect(boxes.map((box) => box.getAttribute('aria-label'))).toEqual([
			`Insurance${SEPARATOR}Health`,
			'Paid'
		]);
	});

	it('shows only the chips where nothing may change, or that there is none', async () => {
		const { rerender } = render(TagPicker, {
			id: 'tags',
			label: m.field_tags(),
			title: m.field_tags(),
			scope: 'document',
			tags: [tag('t3', ['Paid'], null, 'document')],
			selected: ['t3'],
			onchange: () => {},
			disabled: true,
			placeholder: 'no tags'
		});
		expect(screen.getByText('Paid')).toBeTruthy();
		expect(screen.queryByText('no tags')).toBeNull();
		expect(screen.queryByRole('button', { name: m.field_tag_add() })).toBeNull();
		expect(
			screen.queryByRole('button', { name: m.rule_remove_value({ name: 'Paid' }) })
		).toBeNull();
		await rerender({ selected: [] });
		expect(screen.getByText('no tags')).toBeTruthy();
	});
});

// A document's topic: one at most, chosen with a click.
describe('TagPicker with one choice', () => {
	const hidden = { hidden: true };
	const TOPICS = [
		tag('p1', ['Work'], null, 'topic'),
		tag('p2', ['Work', 'Pension'], 'p1', 'topic'),
		tag('p3', ['Health'], null, 'topic')
	];

	function single(selected: string[] = [], creating = true) {
		const props = $state({
			id: 'topic',
			label: m.field_topic(),
			title: m.picker_title_topic(),
			scope: 'topic' as const,
			tags: TOPICS,
			selected,
			onchange: (next: string[]) => {
				props.selected = next;
			},
			single: true,
			creating
		});
		render(TagPicker, props);
		return props;
	}
	const radios = () => [...document.querySelectorAll<HTMLInputElement>('input[type="radio"]')];
	const field = () => screen.getByRole('group', { name: m.field_topic() });

	it('keeps the focus in its search while the popover stays open', async () => {
		const user = userEvent.setup();
		single();
		await user.click(screen.getByRole('button', { name: m.picker_add_topic_label() }));
		const search = await screen.findByLabelText(m.assignment_search());
		await waitFor(() => expect(document.activeElement).toBe(search));
		const wrapper = document.querySelector<HTMLElement>('[data-bits-floating-content-wrapper]')!;
		await waitFor(() => expect(wrapper.style.zIndex).not.toBe(''));
		await settled();
		expect(document.activeElement).toBe(search);
		await user.keyboard('He');
		expect(radios().map((radio) => radio.getAttribute('aria-label'))).toEqual(['Health']);
	});

	it('chooses with a click, then shows the chip alone; its name changes it, × clears it', async () => {
		const user = userEvent.setup();
		const props = single();
		await user.click(screen.getByRole('button', { name: m.picker_add_topic_label() }));
		await screen.findByRole('dialog', hidden);
		// A flat list of names, no tree.
		expect(radios().map((radio) => radio.getAttribute('aria-label'))).toEqual([
			'Work',
			'Pension',
			'Health'
		]);
		expect(radios().map((radio) => radio.closest('label')!.getAttribute('style'))).toEqual([
			'--depth: 0;',
			'--depth: 0;',
			'--depth: 0;'
		]);
		await user.click(radios()[2]);
		expect(props.selected).toEqual(['p3']);
		await left('dialog');
		expect(within(field()).queryByRole('button', { name: m.picker_add_topic_label() })).toBeNull();
		await user.click(
			within(field()).getByRole('button', { name: m.picker_change({ name: 'Health' }) })
		);
		await screen.findByRole('dialog', hidden);
		expect(radios().map((radio) => radio.checked)).toEqual([false, false, true]);
		await user.click(radios()[0]);
		expect(props.selected).toEqual(['p1']);
		await left('dialog');
		await user.click(
			within(field()).getByRole('button', { name: m.rule_remove_value({ name: 'Work' }) })
		);
		expect(props.selected).toEqual([]);
		expect(within(field()).getByRole('button', { name: m.picker_add_topic_label() })).toBeTruthy();
	});

	it('closes when the chosen one is clicked again, and stays open while the keys move', async () => {
		const user = userEvent.setup();
		const props = single(['p1']);
		const change = within(field()).getByRole('button', { name: m.picker_change({ name: 'Work' }) });
		await user.click(change);
		await screen.findByRole('dialog', hidden);
		// The keys move the choice with a click of no count.
		await fireEvent.click(radios()[1], { detail: 0 });
		expect(props.selected).toEqual(['p2']);
		expect(screen.queryByRole('dialog', hidden)).not.toBeNull();
		await user.click(radios()[1]);
		await left('dialog');
		expect(props.selected).toEqual(['p2']);
	});

	it('closes the open choice as the chosen one is taken off', async () => {
		const user = userEvent.setup();
		const props = single(['p1']);
		await user.click(
			within(field()).getByRole('button', { name: m.picker_change({ name: 'Work' }) })
		);
		await screen.findByRole('dialog', hidden);
		await user.click(
			within(field()).getByRole('button', { name: m.rule_remove_value({ name: 'Work' }) })
		);
		expect(props.selected).toEqual([]);
		await left('dialog');
	});

	it('chooses in a sheet on a phone, closed by its button, not by "Fertig"', async () => {
		phone.override(true);
		const user = userEvent.setup();
		const props = single();
		await user.click(screen.getByRole('button', { name: m.picker_add_topic_label() }));
		const sheet = await screen.findByRole('dialog', { name: m.picker_title_topic() });
		expect(within(sheet).queryByRole('button', { name: m.picker_done() })).toBeNull();
		await user.click(within(sheet).getByRole('radio', { name: 'Health' }));
		expect(props.selected).toEqual(['p3']);
		await left('dialog');
	});

	it('offers an admin no creating where it is not to', async () => {
		signIn('admin');
		const user = userEvent.setup();
		single(['p1'], false);
		await user.click(screen.getByRole('button', { name: m.picker_change({ name: 'Work' }) }));
		const popover = await screen.findByRole('dialog', hidden);
		await user.type(within(popover).getByRole('searchbox', hidden), 'Dental');
		expect(screen.queryByText(m.create_named({ name: 'Dental' }))).toBeNull();
	});

	it('opens with an empty search from the chip after its popover closed', async () => {
		const user = userEvent.setup();
		single(['p1']);
		const chip = screen.getByRole('button', { name: m.picker_change({ name: 'Work' }) });
		await user.click(chip);
		const popover = await screen.findByRole('dialog', hidden);
		await user.type(within(popover).getByRole('searchbox', hidden), 'Dental');
		await user.keyboard('{Escape}');
		await left('dialog');
		await user.click(chip);
		const again = await screen.findByRole('dialog', hidden);
		expect(within(again).getByRole<HTMLInputElement>('searchbox', hidden).value).toBe('');
	});

	it('takes the topic it creates as the one choice', async () => {
		signIn('admin');
		const user = userEvent.setup();
		const props = single(['p1']);
		await user.click(screen.getByRole('button', { name: m.picker_change({ name: 'Work' }) }));
		const popover = await screen.findByRole('dialog', hidden);
		await user.type(within(popover).getByRole('searchbox', hidden), 'Dental');
		await user.click(screen.getByText(m.create_named({ name: 'Dental' })));
		expect(masterDataDialogs.nested).toMatchObject([{ kind: 'topics', name: 'Dental' }]);
		masterDataDialogs.finish(tag('p9', ['Dental'], null, 'topic'));
		await waitFor(() => expect(props.selected).toEqual(['p9']));
	});
});

// web/DESIGN.md, "Closed tags".
describe('TagPicker with closed tags', () => {
	beforeEach(() => phone.override(true));

	const closed = (entry: Tag): Tag => ({ ...entry, closed: true });
	const DOCUMENT_TAGS = [
		tag('tax', ['Steuer'], null, 'document'),
		closed(tag('t24', ['Steuer', 'Steuer 2024'], 'tax', 'document')),
		closed(tag('t25', ['Steuer', 'Steuer 2025'], 'tax', 'document')),
		tag('house', ['Haus'], null, 'document')
	];

	function documentPicker(selected: string[]) {
		const props = $state({
			id: 'tags',
			label: m.field_tags(),
			title: m.field_tags(),
			scope: 'document' as const,
			tags: DOCUMENT_TAGS,
			selected,
			onchange: (next: string[]) => {
				props.selected = next;
			}
		});
		render(TagPicker, props);
		return props;
	}

	it('shows a chosen closed tag muted and last, never offers one, and says why', async () => {
		const user = userEvent.setup();
		const props = documentPicker(['t25', 'house']);
		const chips = screen.getByRole('group', { name: m.field_tags() });
		const [open, closed] = [...chips.children].slice(0, 2);
		expect(await tooltipOf(user, open)).toBe('Haus');
		expect(await tooltipOf(user, closed)).toBe(
			m.tag_closed_title({ path: `Steuer${SEPARATOR}Steuer 2025` })
		);
		expect(chips.querySelector('[data-closed]')).toBe(closed);
		expect(closed.textContent).toContain('Steuer 2025');

		await user.click(screen.getByRole('button', { name: m.field_tag_add() }));
		const dialog = await screen.findByRole('dialog');
		// The closed one chosen stays to take off; the other closed one is not offered.
		const offered = within(dialog)
			.getAllByRole('checkbox')
			.map((box) => box.closest('label')?.textContent?.trim());
		expect(offered.some((text) => text?.includes('Steuer 2024'))).toBe(false);
		expect(offered.some((text) => text?.includes('Steuer 2025'))).toBe(true);
		await user.type(within(dialog).getByRole('searchbox'), '2024');
		expect(
			within(dialog).getByText(m.picker_closed_match({ names: `Steuer${SEPARATOR}Steuer 2024` }))
		).toBeTruthy();
		expect(props.selected).toEqual(['t25', 'house']);
	});
});
