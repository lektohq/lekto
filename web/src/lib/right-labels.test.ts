import { describe, expect, it } from 'vitest';
import openapi from '../../openapi.json';
import { m } from '#lib/paraglide/messages.js';
import { rightLabel } from './right-labels.ts';

describe('the name of a right', () => {
	it('stands for every right of the API, each its own', () => {
		const rights = openapi.components.schemas.TokenRight.enum;
		const names = rights.map(rightLabel);
		for (const [index, right] of rights.entries()) expect(names[index], right).not.toBe(right);
		expect(new Set(names).size).toBe(rights.length);
	});

	it('says the area of a right with what it lets do, and a right of roles by itself', () => {
		expect(rightLabel('documents:write')).toBe(
			`${m.token_area_documents()}: ${m.token_verb_write()}`
		);
		expect(rightLabel('manage:contacts')).toBe(m.token_right_manage_contacts());
		expect(rightLabel('manage:system')).toBe(m.role_op_system());
	});

	it('is the code of a right this UI does not know yet', () => {
		expect(rightLabel('gizmos:write')).toBe('gizmos:write');
		expect(rightLabel('toString')).toBe('toString');
	});
});
