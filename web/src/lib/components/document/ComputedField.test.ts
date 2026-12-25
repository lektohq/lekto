import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { formatMoment } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, inTurn, noAnswer, problem } from '#lib/testing/api.ts';
import { lookupOf } from '#lib/testing/master-data.ts';
import { logEntry } from '#lib/testing/pipeline.ts';
import { signIn } from '#lib/testing/session.ts';
import { payableBy, PAYABLE_PREVIEW, PAYABLE_BY, previewOf } from '#lib/testing/templates.ts';
import type { Right } from '#lib/token-rights.ts';
import ComputedField from './ComputedField.svelte';

const due = payableBy();

const popovers = () => globalThis.document.querySelectorAll('[data-slot="popover-content"]');

beforeEach(async () => {
	await waitFor(() => expect(popovers()).toHaveLength(0));
	signIn('user');
});

afterEach(() => session.clear());

describe('ComputedField', () => {
	it('shows nothing an earlier opening found until the next has its own', async () => {
		// The first opening is answered, the next not yet.
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/templates/preview': inTurn(() => PAYABLE_PREVIEW, noAnswer),
				'GET /api/v1/documents/doc-1/log': inTurn(
					() => [
						logEntry('fields', 1, {
							model_version: 'fields:template',
							input: { cause: 'intake', changed: [] },
							output: { values: { [`field:${PAYABLE_BY}`]: '2026-03-26' } }
						})
					],
					noAnswer
				)
			})
		);
		render(ComputedField, {
			field: due,
			documentId: 'doc-1',
			value: '2026-03-26',
			id: `field-${PAYABLE_BY}`,
			lookup: lookupOf({ fields: [due] })
		});
		const opener = globalThis.document.getElementById(`field-${PAYABLE_BY}`) as HTMLElement;
		await userEvent.click(opener);
		expect(await screen.findByText('12.03.2026')).toBeTruthy();
		expect(screen.getByText(m.computed_latest())).toBeTruthy();
		await userEvent.keyboard('{Escape}');
		await waitFor(() => expect(popovers()).toHaveLength(0));
		await userEvent.click(opener);
		await waitFor(() => expect(popovers()).toHaveLength(1));
		expect(screen.queryByText('12.03.2026')).toBeNull();
		expect(screen.queryByText(m.computed_latest())).toBeNull();
	});

	it('says when and why Lekto last computed this field, whatever else the log tells', async () => {
		const values = (key: string) => ({ values: { [`field:${key}`]: '2026-03-26' } });
		const computed = (day: number, changed: string[], key = PAYABLE_BY) =>
			logEntry('fields', 1, {
				model_version: 'fields:template',
				input: { cause: 'change', changed },
				output: values(key),
				started_at: `2026-12-${day}T09:14:00Z`
			});
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/templates/preview': () => PAYABLE_PREVIEW,
				'GET /api/v1/documents/doc-1/log': () => [
					computed(10, ['title']),
					computed(12, ['document_date']),
					computed(14, ['contact'], 'another'),
					// What a model read is no computation.
					logEntry('fields', 2, {
						model_version: 'qwen3:8b',
						output: values(PAYABLE_BY),
						started_at: '2026-12-15T09:14:00Z'
					})
				]
			})
		);
		render(ComputedField, {
			field: due,
			documentId: 'doc-1',
			value: '2026-03-26',
			id: `field-${PAYABLE_BY}`,
			lookup: lookupOf({ fields: [due] })
		});
		await userEvent.click(document.getElementById(`field-${PAYABLE_BY}`)!);
		const when = (await screen.findByText(m.computed_latest())).nextElementSibling;
		expect(when?.textContent?.trim()).toBe(
			`${formatMoment('2026-12-12T09:14:00Z')} · ${m.computed_cause_change({ what: m.field_date() })}`
		);
	});

	it('says that what the template reads did not load, and asks again; a log one may not read is none', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/templates/preview': inTurn(
					() => problem(500, { detail: 'Busy.' }),
					() => PAYABLE_PREVIEW
				),
				'GET /api/v1/documents/doc-1/log': () => problem(403)
			})
		);
		render(ComputedField, {
			field: due,
			documentId: 'doc-1',
			value: '2026-03-26',
			id: `field-${PAYABLE_BY}`,
			lookup: lookupOf({ fields: [due] })
		});
		await userEvent.click(document.getElementById(`field-${PAYABLE_BY}`)!);
		expect(await screen.findByRole('alert', { hidden: true })).toBeTruthy();
		await userEvent.click(screen.getByText(m.retry()));
		expect(await screen.findByText('12.03.2026')).toBeTruthy();
		expect(screen.queryByRole('alert', { hidden: true })).toBeNull();
	});

	it.each([
		['admin', [], true],
		['user', ['manage:fields'], true],
		['user', ['manage:fields_create'], false],
		['user', ['manage:document_types', 'manage:contacts'], false],
		['user', [], false]
	] as ['admin' | 'user', Right[], boolean][])(
		'offers the way to the field to the %s holding %j: %s',
		async (role, roles, offered) => {
			signIn(role, { roles });
			vi.stubGlobal(
				'fetch',
				fakeApi({
					'POST /api/v1/templates/preview': () =>
						previewOf({ rendered: '2026-03-26', read: '2026-03-26', values: {} }),
					'GET /api/v1/documents/doc-1/log': () => []
				})
			);
			render(ComputedField, {
				field: due,
				documentId: 'doc-1',
				value: '2026-03-26',
				id: `field-${PAYABLE_BY}`,
				lookup: lookupOf({ fields: [due] })
			});
			await userEvent.click(
				globalThis.document.getElementById(`field-${PAYABLE_BY}`) as HTMLElement
			);
			expect(await screen.findByText(m.computed_info_hint())).toBeTruthy();
			expect(screen.queryByText(m.field_def_edit()) !== null).toBe(offered);
		}
	);
});
