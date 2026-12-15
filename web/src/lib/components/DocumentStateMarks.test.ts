import { render, screen } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import { isoDayLocal } from '#lib/dates.ts';
import { formatDate } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import DocumentStateMarks from './DocumentStateMarks.svelte';

const resubmission = (day: string) => ({
	day,
	note: '',
	set_at: '2026-01-08T09:00:00Z',
	set_by: null,
	rule_id: null
});
const retention = (until: string) => ({
	until,
	kept_for_good: false,
	origin: 'manual' as const,
	source_id: null,
	set_by: null,
	set_at: null
});

describe('DocumentStateMarks', () => {
	it('shows nothing for a document without a state', () => {
		const { container } = render(DocumentStateMarks, {
			document: { resubmission: null, retention: null, hidden: null }
		});
		expect(container.textContent?.trim()).toBe('');
	});

	it('marks the resubmission by its day, yellow once due', () => {
		const today = isoDayLocal(new Date());
		render(DocumentStateMarks, {
			document: { resubmission: resubmission(today), retention: null, hidden: null }
		});
		const mark = screen.getByText(m.resubmission_on({ day: formatDate(today) })).parentElement;
		expect(mark?.className).toMatch(/yellow/);
	});

	it('marks a document kept until today or before as expired, and a hidden one', () => {
		render(DocumentStateMarks, {
			document: {
				resubmission: null,
				retention: retention('2026-01-01'),
				hidden: { since: '2026-01-08T09:00:00Z', by: null, rule_id: null, rule_version: null }
			}
		});
		expect(screen.getByText(m.state_expired())).toBeTruthy();
		expect(screen.getByText(m.state_hidden())).toBeTruthy();
	});

	it('does not mark a document kept for later', () => {
		render(DocumentStateMarks, {
			document: { resubmission: null, retention: retention('2999-12-31'), hidden: null }
		});
		expect(screen.queryByText(m.state_expired())).toBeNull();
	});
});
