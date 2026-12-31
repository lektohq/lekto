import { beforeEach, describe, expect, it, vi } from 'vitest';
import { logoFetching } from '#lib/logos.ts';
import { forgetPipeline } from '#lib/pipeline.ts';
import { fakeApi, inTurn, problem } from '#lib/testing/api.ts';
import { pipelineOf } from '#lib/testing/pipeline.ts';

beforeEach(forgetPipeline);

describe('whether Lekto fetches logos', () => {
	it('is no while the server cannot tell, then what it says', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/pipeline': inTurn(
					() => problem(500),
					() => pipelineOf({ logo_fetch: true })
				)
			})
		);
		expect(await logoFetching()).toBe(false);
		expect(await logoFetching()).toBe(true);
	});
});
