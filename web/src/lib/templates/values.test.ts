import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { fieldOf } from '#lib/testing/master-data.ts';
import { factNames, isList, otherNames, ownNames, templateNames } from './values.ts';

describe('the values of a template', () => {
	it('names the answers of the steps before that ask in a rule', () => {
		const names = templateNames('rule', ['flow']).map((entry) => entry.name);
		expect(names).toContain('steps.flow');
		expect(templateNames('rule', ['flow']).at(-1)?.label).toBe(
			m.template_value_step({ name: 'flow' })
		);
		expect(templateNames('rule').some((entry) => entry.name.startsWith('steps.'))).toBe(false);
	});

	it("offers the facts of each kind but a person's", () => {
		const names = templateNames('rule').map((entry) => entry.name);
		expect(names).toContain('facts.invoice_number');
		expect(names).toContain('facts.letter_date');
		expect(names.some((name) => name.startsWith('facts.refers'))).toBe(false);
		expect(names).not.toContain('facts.tax_id');
	});

	it('names each part of a GiroCode as the page of the document does', () => {
		const parts = factNames().filter((fact) => fact.name.startsWith('facts.girocode.'));
		const labels = {
			amount: m.code_giro_amount(),
			iban: m.identifier_kind_iban(),
			name: m.code_giro_name(),
			purpose: m.code_giro_purpose(),
			bic: m.code_giro_bic()
		};
		expect(parts).toEqual(
			Object.entries(labels).map(([part, label]) => ({
				name: `facts.girocode.${part}`,
				label: m.template_value_girocode({ part: label })
			}))
		);
	});

	it('names the day reached in a rule with the trigger date only', () => {
		const dated = templateNames('rule', [], [], true);
		const names = dated.map((entry) => entry.name);
		expect(names).toEqual(
			expect.arrayContaining(['trigger.date', 'trigger.day', 'trigger.reached'])
		);
		expect(dated.find((entry) => entry.name === 'trigger.day')?.label).toBe(
			m.template_value_trigger_day()
		);
		for (const names of [
			templateNames('rule'),
			templateNames('field', [], [], true),
			templateNames('webhook', [], [], true)
		]) {
			expect(names.some((entry) => entry.name.startsWith('trigger.'))).toBe(false);
		}
	});

	it('offers the resubmission, its note, the retention date and the state hidden', () => {
		const names = templateNames('rule').map((entry) => entry.name);
		expect(names).toEqual(
			expect.arrayContaining(['resubmission', 'resubmission_note', 'retain_until', 'hidden'])
		);
		expect(templateNames('rule').find((entry) => entry.name === 'retain_until')?.label).toBe(
			m.rule_field_retention()
		);
	});

	it("leaves out of a template field's what only editors see", () => {
		const names = templateNames('field').map((entry) => entry.name);
		expect(names).toEqual(expect.arrayContaining(['retain_until', 'hidden']));
		expect(names).not.toContain('resubmission');
		expect(names).not.toContain('resubmission_note');
		expect(ownNames('field')).not.toContain('resubmission');
		expect(ownNames('webhook')).toContain('resubmission_note');
	});

	it('joins every list of words', () => {
		const lists = ownNames('rule').filter(isList);
		expect(lists).toEqual(['tags', 'contact_groups', 'document_type_groups']);
		expect(isList('title')).toBe(false);
	});

	it('gives a webhook the task besides', () => {
		expect(templateNames('webhook').map((entry) => entry.name)).toContain('task.token');
	});
});

describe('what a template field sees of other documents', () => {
	const fields = [
		fieldOf({ id: 'brutto', key: 'brutto' }),
		fieldOf({ id: 'laufzeit', key: 'laufzeit', document_type_ids: ['vertrag'] })
	];
	const types = [{ id: 'vertrag', key: 'vertrag', name: 'Vertrag', relation_target: true }];

	it('names the document before in the series and the related ones by the key of their type', () => {
		const names = otherNames(types, fields).map((entry) => entry.name);
		expect(names).toContain('series.previous.title');
		expect(names).toContain('series.previous.field.brutto');
		expect(names).toContain('related.vertrag.document_date');
		expect(names).toContain('related.vertrag.field.laufzeit');
		expect(names).toContain('related_list.vertrag');
		expect(otherNames([], fields).some((entry) => entry.name.startsWith('related'))).toBe(false);
	});

	it("names the fields of the field's types for the one before, those of each type for the related", () => {
		const names = otherNames(types, fields, [fields[0]]).map((entry) => entry.name);
		expect(names).toContain('series.previous.field.brutto');
		expect(names).not.toContain('series.previous.field.laufzeit');
		expect(names).toContain('related.vertrag.field.laufzeit');
	});

	it('knows no steps, and sees the other documents beside its own values', () => {
		const others = otherNames(types, fields);
		const names = templateNames('field', ['flow'], others).map((entry) => entry.name);
		expect(names).toContain('contact');
		expect(names).toContain('related.vertrag.title');
		expect(names.some((name) => name.startsWith('steps.'))).toBe(false);
		expect(templateNames('rule').some((entry) => entry.name.startsWith('series.'))).toBe(false);
	});

	it('joins the tags of another document, not a list of documents', () => {
		expect(isList('tags')).toBe(true);
		expect(isList('series.previous.tags')).toBe(true);
		expect(isList('related.vertrag.tags')).toBe(true);
		expect(isList('related_list.vertrag')).toBe(false);
		expect(isList('series.previous.title')).toBe(false);
		// A field whose key is "tags" holds one value.
		expect(isList('field.tags')).toBe(false);
		expect(isList('series.previous.field.tags')).toBe(false);
		expect(isList('related.vertrag.field.tags')).toBe(false);
		expect(isList('facts.tags')).toBe(false);
	});
});
