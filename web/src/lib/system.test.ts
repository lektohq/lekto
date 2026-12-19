import { describe, expect, it } from 'vitest';
import { monthLabel, systemTab, systemTabs } from './system.ts';

const all = () => true;
const none = () => false;

describe('the tab of the page "System"', () => {
	it('is the one the URL names, else the first', () => {
		expect(systemTab(new URLSearchParams('tab=jobs'), all)).toBe('jobs');
		expect(systemTab(new URLSearchParams('tab=search'), all)).toBe('search');
		expect(systemTab(new URLSearchParams(''), all)).toBe('jobs');
		expect(systemTab(new URLSearchParams('tab=classifier'), all)).toBe('classifier');
		expect(systemTab(new URLSearchParams('tab=nonsense'), all)).toBe('jobs');
		expect(systemTab(new URLSearchParams('tab=maintenance'), all)).toBe('jobs');
		expect(systemTab(new URLSearchParams('tab=intake'), all)).toBe('intake');
		expect(systemTab(new URLSearchParams('tab=intake'), none)).toBe('jobs');
	});

	it('keeps the intake channels and the configuration to who manages them', () => {
		expect(systemTabs(all)).toEqual([
			'jobs',
			'automation',
			'classifier',
			'search',
			'intake',
			'configuration'
		]);
		expect(systemTabs(none)).toEqual(['jobs', 'automation', 'classifier', 'search']);
		expect(systemTabs((right) => right === 'manage:intake')).toContain('intake');
		expect(systemTabs((right) => right === 'manage:intake')).not.toContain('configuration');
		expect(systemTab(new URLSearchParams('tab=configuration'), none)).toBe('jobs');
	});
});

describe('the label of a month on the history', () => {
	it('names the month, with the year across years', () => {
		expect(monthLabel('2026-10-01', false)).toMatch(/^(Oct|Okt)/);
		expect(monthLabel('2026-10-01', false)).not.toMatch(/26/);
		expect(monthLabel('2025-10-01', true)).toMatch(/^(Oct|Okt)\.? ?25$/);
	});
});
