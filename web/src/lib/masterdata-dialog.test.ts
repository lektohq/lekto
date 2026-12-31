import { afterEach, describe, expect, it } from 'vitest';
import { masterDataDialogs } from './masterdata-dialog.svelte.ts';

afterEach(() => masterDataDialogs.closeAll());

describe('a dialog that makes something for a picker', () => {
	it('starts with the name searched for, without the spaces around it', () => {
		void masterDataDialogs.create('contacts', '  Muster Bank ');
		void masterDataDialogs.createTag('topic', ' Strom ');
		expect(masterDataDialogs.nested).toMatchObject([
			{ kind: 'contacts', name: 'Muster Bank' },
			{ kind: 'topics', name: 'Strom' }
		]);
	});
});
