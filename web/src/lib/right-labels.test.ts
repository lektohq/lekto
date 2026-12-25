import { describe, expect, it } from 'vitest';
import openapi from '../../openapi.json';
import { rightLabel } from './right-labels.ts';

describe('the name of a right', () => {
	it('says in words what every right of the API lets do', () => {
		const rights = openapi.components.schemas.TokenRight.enum;
		expect(Object.fromEntries(rights.map((right) => [right, rightLabel(right)]))).toEqual({
			'documents:count': 'Documents: Count only',
			'documents:read': 'Documents: Read',
			'documents:write': 'Documents: Change',
			'documents:upload': 'Documents: Upload',
			'master_data:read': 'Master data: Read',
			'master_data:write': 'Master data: Change',
			'rules:read': 'Rules: Read',
			'rules:write': 'Rules: Change',
			'spaces:read': 'Spaces: Read',
			'spaces:write': 'Spaces: Change',
			'webhooks:read': 'Webhooks: Read',
			'webhooks:write': 'Webhooks: Change',
			'lenses:read': 'Lenses: Read',
			'lenses:write': 'Lenses: Change',
			'push:read': 'Notifications: Read',
			'push:write': 'Notifications: Change',
			'system:read': 'System: Read',
			'system:write': 'System: Change',
			'admin:count_all': "Count every user's documents",
			'admin:documents_all': 'Reach every space',
			'admin:manage': 'Manage',
			'manage:contacts_create': 'Create contacts',
			'manage:contacts': 'Maintain contacts',
			'manage:document_types_create': 'Create document types',
			'manage:document_types': 'Maintain document types',
			'manage:tags_create': 'Create tags and topics',
			'manage:tags': 'Maintain tags and topics',
			'manage:fields_create': 'Create fields',
			'manage:fields': 'Maintain fields',
			'manage:intake': 'Intake',
			'manage:system': 'System',
			'manage:private_webhooks': 'Private webhook targets'
		});
	});

	it('is the code of a right this UI does not know yet', () => {
		expect(rightLabel('gizmos:write')).toBe('gizmos:write');
		expect(rightLabel('toString')).toBe('toString');
	});
});
