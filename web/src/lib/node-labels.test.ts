import { describe, expect, it } from 'vitest';
import openapi from '../../openapi.json';
import { m } from '#lib/paraglide/messages.js';
import { NODE_LABELS } from './node-labels.ts';

describe('the nodes of the API', () => {
	it('each have their own name', () => {
		const nodes = openapi.components.schemas.Node.enum;
		expect(NODE_LABELS).toStrictEqual(
			Object.fromEntries(nodes.map((node) => [node, m[`node_${node}` as keyof typeof m]]))
		);
	});
});
