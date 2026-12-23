import { describe, expect, it } from 'vitest';
import openapi from '../../openapi.json';
import rules from './tag-scopes.json';
import { SCOPE_RULES } from './tag-scopes.ts';

describe('the rules of the scopes of tags', () => {
	it('are those of the list the core is held to (backend/tests/unit/test_tag_scopes_web.py)', () => {
		expect(SCOPE_RULES).toEqual(rules);
	});

	it('name every scope of the API', () => {
		expect(Object.keys(SCOPE_RULES).sort()).toEqual(
			[...openapi.components.schemas.TagScope.enum].sort()
		);
	});
});
