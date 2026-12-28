import { render, screen, within } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { formatDate, formatList, formatMoney } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { documentOf } from '#lib/testing/documents.ts';
import ChangePreview from './ChangePreview.svelte';
import { lookupOf, memberOf } from '#lib/testing/master-data.ts';

type Preview = components['schemas']['DocumentPreviewOut'];

const NET = 'f-net';
const lookup = lookupOf({
	contacts: [],
	documentTypes: [],
	tags: [
		{ id: 't-review', name: 'Review', path: ['Review'] },
		{ id: 't-tax', name: 'Steuer', path: ['Steuer'] }
	],
	fields: [{ id: NET, name: 'Netto', data_type: 'amount' }],
	spaces: [
		{ id: 's-erika', name: 'Erika', members: [memberOf('u-erika')] },
		{
			id: 's-family',
			name: 'Familie',
			members: [memberOf('u-erika'), memberOf('u-john', { role: 'read' })]
		}
	],
	users: [
		{ id: 'u-erika', username: 'erika', display_name: 'Jane Doe' },
		{ id: 'u-john', username: 'john', display_name: 'John Doe' }
	]
});

const before = documentOf({
	space_id: 's-erika',
	tag_ids: ['t-review'],
	fields: { [NET]: { amount: '4152.02', currency: 'EUR' } }
});

function previewOf(changes: Partial<Preview>): Preview {
	return { document: before, changed: [], rules: [], visibility: null, ...changes };
}

describe('ChangePreview', () => {
	it('says that the document leaves the reach of the person, and claims no field empty', () => {
		// The API shows nothing of a document the person could not read then.
		const { container } = render(ChangePreview, {
			before,
			lookup,
			preview: previewOf({
				document: null,
				changed: ['tags', `field:${NET}`, 'space'],
				rules: null
			})
		});
		expect(screen.getByRole('alert').textContent?.trim()).toBe(m.dryrun_out_of_reach());
		expect(screen.getByText(formatList([m.field_tags(), 'Netto']))).toBeTruthy();
		expect(container.textContent).not.toContain(m.value_unset());
		expect(screen.queryByText('Review')).toBeNull();
	});

	it('shows a removed and an added tag, and a value before and after', () => {
		const after = {
			...before,
			tag_ids: ['t-tax'],
			fields: { [NET]: { amount: '4772.70', currency: 'EUR' } }
		};
		render(ChangePreview, {
			before,
			lookup,
			preview: previewOf({ document: after, changed: ['tags', `field:${NET}`] })
		});
		expect(screen.getByText('Review').className).toContain('line-through');
		expect(screen.getByText('Steuer').className).not.toContain('line-through');
		expect(screen.getByText('Netto')).toBeTruthy();
		expect(screen.getByText(formatMoney('4152.02', 'EUR')).className).toContain('line-through');
		expect(screen.getByText(formatMoney('4772.70', 'EUR'))).toBeTruthy();
	});

	it('writes a date field as a date', () => {
		const DUE = 'f-due';
		const dated = lookupOf({
			...lookup,
			fields: [{ id: DUE, name: 'Zahlbar bis', data_type: 'date' }]
		});
		const [first, then] = ['2026-03-26', '2026-04-09'];
		render(ChangePreview, {
			before: { ...before, fields: { [DUE]: first } },
			lookup: dated,
			preview: previewOf({
				document: { ...before, fields: { [DUE]: then } },
				changed: [`field:${DUE}`]
			})
		});
		expect(screen.getByText(formatDate(first)).className).toContain('line-through');
		expect(screen.getByText(formatDate(then))).toBeTruthy();
	});

	it('says in one line who keeps seeing it while that stays as it was', () => {
		render(ChangePreview, {
			before,
			lookup,
			preview: previewOf({
				changed: ['tags'],
				visibility: { space_id: 's-erika', members: [memberOf('u-erika')] }
			})
		});
		expect(screen.getByText(m.dryrun_visible_same({ names: 'Jane Doe' }))).toBeTruthy();
		expect(screen.queryByText(m.dryrun_visible())).toBeNull();
	});

	it('does not name a reader as seeing a document that is not green yet', () => {
		const members = [memberOf('u-erika'), memberOf('u-john', { role: 'read' })];
		const yellow = documentOf({ lane: 'yellow', space_id: 's-family', title: 'Alt' });
		render(ChangePreview, {
			before: yellow,
			lookup,
			preview: {
				document: { ...yellow, title: 'Neu' },
				changed: ['title'],
				rules: [],
				visibility: { space_id: 's-family', members }
			}
		});
		expect(screen.getByText(m.dryrun_visible_same({ names: 'Jane Doe' }))).toBeTruthy();
		expect(
			screen.queryByText(
				m.dryrun_visible_same({
					names: formatList(['Jane Doe', m.space_member_reads({ name: 'John Doe' })])
				})
			)
		).toBeNull();
	});

	it('names a reader as new once the document is green after the change', () => {
		const members = [memberOf('u-erika'), memberOf('u-john', { role: 'read' })];
		const yellow = documentOf({ lane: 'yellow', space_id: 's-family' });
		render(ChangePreview, {
			before: yellow,
			lookup,
			preview: {
				document: { ...yellow, lane: 'green' },
				changed: ['title'],
				rules: [],
				visibility: { space_id: 's-family', members }
			}
		});
		expect(screen.getByText(m.dryrun_visible())).toBeTruthy();
		expect(screen.getByText(m.space_member_reads({ name: 'John Doe' }))).toBeTruthy();
		expect(screen.getByText(m.dryrun_new())).toBeTruthy();
	});

	it('names only active people as keeping it, a deactivated one by the master data', () => {
		const sleeping = lookupOf({
			...lookup,
			users: [
				...lookup.users,
				{ id: 'u-dave', username: 'dave', display_name: 'Dave', active: false }
			]
		});
		render(ChangePreview, {
			before,
			lookup: sleeping,
			preview: previewOf({
				changed: ['tags'],
				visibility: {
					space_id: 's-erika',
					members: [memberOf('u-erika'), memberOf('u-dave', { role: 'read' })]
				}
			})
		});
		expect(screen.getByText(m.dryrun_visible_same({ names: 'Jane Doe' }))).toBeTruthy();
	});

	it('names the new space and who is new when a rule moves it', () => {
		render(ChangePreview, {
			before,
			lookup,
			preview: previewOf({
				changed: ['space'],
				rules: [
					{ rule_id: 'r1', name: 'Steuer in Familie', applied: [], notes: [], sends: [] }
				] as never,
				visibility: {
					space_id: 's-family',
					members: [memberOf('u-erika'), memberOf('u-john', { role: 'read' })]
				}
			})
		});
		expect(screen.getByText(m.dryrun_rules_one())).toBeTruthy();
		expect(screen.getByText(m.dryrun_visible())).toBeTruthy();
		// Once, with who sees it there.
		expect(screen.getAllByText(m.dryrun_space_label())).toHaveLength(1);
		expect(screen.getByText('Familie')).toBeTruthy();
		const john = screen.getByText(m.space_member_reads({ name: 'John Doe' }));
		expect(john.parentElement?.textContent).toContain(m.dryrun_new());
	});

	it('names who no longer sees it, struck through', () => {
		const shared = { ...before, space_id: 's-family' };
		render(ChangePreview, {
			before: shared,
			lookup,
			preview: previewOf({
				document: { ...shared, space_id: 's-erika' },
				changed: ['space'],
				visibility: { space_id: 's-erika', members: [memberOf('u-erika')] }
			})
		});
		const gone = screen.getByText(m.dryrun_gone()).parentElement!;
		const name = within(gone).getByText(m.space_member_reads({ name: 'John Doe' }));
		expect(name.className).toContain('line-through');
		expect(screen.queryByText(m.dryrun_new())).toBeNull();
	});

	it('names another space also where the same people see it', () => {
		const office = { id: 's-office', name: 'Büro', members: [memberOf('u-erika')] };
		render(ChangePreview, {
			before,
			lookup: lookupOf({ ...lookup, spaces: [...lookup.spaces, office] }),
			preview: previewOf({
				document: { ...before, space_id: office.id },
				changed: ['space'],
				visibility: { space_id: office.id, members: office.members }
			})
		});
		const row = screen.getByText(m.dryrun_space_label()).nextElementSibling!;
		expect(within(row as HTMLElement).getByText('Erika').className).toContain('line-through');
		expect(within(row as HTMLElement).getByText('Büro')).toBeTruthy();
	});

	it('names each tag a rule adds', () => {
		const adds = (tag: string) => ({ field: 'tags', old: null, new: tag });
		render(ChangePreview, {
			before,
			lookup,
			preview: previewOf({
				rules: [
					{
						rule_id: 'r1',
						version: 1,
						name: 'Steuer',
						scope: 'global',
						applied: [adds('t-review'), adds('t-tax')],
						notes: [],
						sends: []
					}
				]
			})
		});
		const rule = within(screen.getByText('Steuer', { selector: 'span' }).closest('li')!);
		const lines = rule.getAllByRole('listitem').map((line) => line.textContent);
		expect(lines.map((line) => line?.replace(/\s+/g, ' ').trim())).toEqual([
			`${m.field_tags()}: ${m.value_unset()} → Review`,
			`${m.field_tags()}: ${m.value_unset()} → Steuer`
		]);
	});

	it('names a space the person cannot see in words, not by its id', () => {
		render(ChangePreview, {
			before,
			lookup,
			preview: previewOf({
				changed: ['space'],
				visibility: { space_id: 's-hidden', members: [] }
			})
		});
		expect(screen.getAllByText(m.space_unseen()).length).toBeGreaterThan(0);
		expect(screen.queryByText('s-hidden')).toBeNull();
	});
});
