import { describe, expect, it } from 'vitest';
import { answerAt, unlike } from './answers.ts';
import { problemOf } from './api.ts';
import { documentOf, operationOf } from './documents.ts';
import { spaceOf, tagOf, userOf } from './master-data.ts';

describe('an answer held against what the API says of itself', () => {
	const tag = tagOf({ id: 't1' });
	const without = Object.fromEntries(Object.entries(tag).filter(([name]) => name !== 'color'));

	it.each([
		['a field that is missing', without, ['the body lacks color']],
		['one the API does not know', { ...tag, colour: null }, ['colour is unknown']],
		['one of another kind', { ...tag, shown: 'yes' }, ['shown is string, not boolean']],
		['a word it does not have', { ...tag, scope: 'all' }, ['scope is "all"']],
		[
			'one that is undefined, which JSON leaves out',
			{ ...tag, name: undefined },
			['the body lacks name']
		]
	])('names %s', (_, body, faults) => {
		expect(unlike('TagOut', body)).toEqual(faults);
	});

	it('names the place in a list, and in what may be null', () => {
		expect(answerAt('GET', '/api/v1/tags', [tag, without]).faults).toEqual(['[1] lacks color']);
		const skipped = [{ document_id: 'd1', reason: { code: 'error', params: {} } }];
		expect(unlike('BulkOperationOut', operationOf({ skipped } as never))).toEqual([
			'skipped[0].reason lacks subject, rule, field'
		]);
		const document = { ...documentOf(), resubmission: { day: '2026-01-15' } };
		expect(unlike('DocumentDetails', document)).toEqual([
			'resubmission lacks note, set_at, set_by, rule_id'
		]);
	});

	it.each([
		['of a body', 'POST', '/api/v1/tags', tag, 201],
		['of none', 'DELETE', '/api/v1/tags/t1', undefined, 204],
		['of none that is accepted', 'POST', '/api/v1/search/reindex', undefined, 202],
		['of one of two', 'DELETE', '/api/v1/spaces/s1/members/u1', spaceOf({ id: 's1' }), 200],
		['of the other of two', 'DELETE', '/api/v1/spaces/s1/members/u1', undefined, 204]
	])('has the status %s', (_, method, path, body, status) => {
		expect(answerAt(method, path, body)).toEqual({ status, faults: [] });
	});

	it('is no answer of the API with another status, or a body too many or too few', () => {
		expect(answerAt('POST', '/api/v1/tags', tag, 200).faults).toEqual([
			'status 200, not 201, 401, 403, 404, 409, 413, 422, 500'
		]);
		expect(answerAt('DELETE', '/api/v1/tags/t1', {}).faults).toEqual(['the API sends no body']);
		expect(answerAt('GET', '/api/v1/tags', undefined).faults).toEqual(['a body is missing']);
		expect(answerAt('GET', '/api/v1/tag', []).faults).toEqual(['the API has no such operation']);
	});

	it('refuses as the API does there, without what is null', () => {
		const { type, title, status, detail } = problemOf(404);
		const refusal = { type, title, status, detail };
		expect(answerAt('GET', '/api/v1/tags/t1', refusal, 404).faults).toEqual([]);
		expect(answerAt('GET', '/api/v1/tags/t1', { error: 'gone' }, 404).faults).toEqual([
			'the body lacks type, title, status',
			'error is unknown'
		]);
		expect(answerAt('GET', '/api/v1/tags', refusal, 404).faults).toEqual([
			'status 404, not 200, 401, 403, 422, 500'
		]);
	});

	it('leaves out what is null only of the users', () => {
		expect(answerAt('GET', '/api/v1/users', [userOf({ id: 'u1' })]).faults).toEqual([]);
		expect(answerAt('PATCH', '/api/v1/users/u1', userOf({ id: 'u1' })).faults).toEqual([
			expect.stringMatching(/^the body lacks display_name, /)
		]);
	});

	it('is any answer where the API does not serve the path', () => {
		expect(answerAt('GET', '/ui/version.json', 'x')).toEqual({ status: 200, faults: [] });
	});
});
