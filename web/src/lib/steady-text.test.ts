import { waitFor } from '@testing-library/svelte';
import { expect, it, onTestFinished } from 'vitest';
import { steadyText } from './steady-text.ts';

it('keeps the room of the bolder label as its text changes', async () => {
	const label = document.createElement('span');
	label.innerHTML = 'Rechnungen <b>3</b>';
	onTestFinished(steadyText(label) as () => void);
	expect(label.dataset.text).toBe('Rechnungen 3');
	label.querySelector('b')!.firstChild!.nodeValue = '12';
	await waitFor(() => expect(label.dataset.text).toBe('Rechnungen 12'));
	label.querySelector('b')!.remove();
	await waitFor(() => expect(label.dataset.text).toBe('Rechnungen '));
});
