import { describe, expect, it, vi } from 'vitest';
import { KINDS, TAG_KINDS, type TagKind, type Values } from './masterdata-api.ts';
import { type Sent, fakeApi, recording } from '#lib/testing/api.ts';
import { contactOf, documentTypeOf, tagOf } from '#lib/testing/master-data.ts';

const VALUES: Values = {
	name: 'Reisen',
	aliases: [],
	identifiers: [],
	rejected_identifiers: [],
	description: null,
	title_pattern: null,
	relation_target: false,
	fields: null,
	group_ids: [],
	topic_ids: [],
	parent_id: null,
	assignment: 'manual',
	shown: true,
	closed: null,
	icon: null,
	color: null,
	scope: null
};

/** What `kind` posts for a tag made `fromProposal`. */
async function posted(kind: TagKind): Promise<unknown> {
	const sent: Sent[] = [];
	vi.stubGlobal(
		'fetch',
		fakeApi(recording({ 'POST /api/v1/tags': () => tagOf({ id: 't1', name: 'Reisen' }) }, sent))
	);
	await KINDS[kind].create(VALUES, { fromProposal: 'p1' });
	return sent.find((request) => request.method === 'POST')?.body;
}

describe('the tags made from a proposal', () => {
	it('name the proposal only for a document tag, as no other scope is proposed', async () => {
		expect(await posted('tags')).toMatchObject({ scope: 'document', from_proposal_id: 'p1' });
		const others = (Object.keys(TAG_KINDS) as TagKind[]).filter((kind) => kind !== 'tags');
		expect(others).toHaveLength(3);
		for (const kind of others) {
			expect(await posted(kind), kind).not.toHaveProperty('from_proposal_id');
		}
	});
});

describe('what is made from a document or a proposal', () => {
	it.each([
		['contacts', 'contacts'],
		['document-types', 'document-types']
	] as const)('names both for one of the %s', async (kind, path) => {
		const sent: Sent[] = [];
		const made =
			kind === 'contacts'
				? contactOf({ id: 'c1', name: 'x' })
				: documentTypeOf({ id: 't1', key: 'x', name: 'x' });
		vi.stubGlobal('fetch', fakeApi(recording({ [`POST /api/v1/${path}`]: () => made }, sent)));
		await KINDS[kind].create(VALUES, { fromDocument: 'd1', fromProposal: 'p1' });
		expect(sent[0].body).toMatchObject({ from_document_id: 'd1', from_proposal_id: 'p1' });
	});
});
