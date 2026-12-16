import { render, screen } from '@testing-library/svelte';
import { describe, expect, it, onTestFinished, vi } from 'vitest';
import { formatDate } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { serverDay } from '#lib/server-day.svelte.ts';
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

	it('marks the resubmission by its day, yellow and due in words once due', () => {
		const today = serverDay.today();
		render(DocumentStateMarks, {
			document: { resubmission: resubmission(today), retention: null, hidden: null }
		});
		const mark = screen.getByText(m.resubmission_on_due({ day: formatDate(today) })).parentElement;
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

	it('marks by the server’s day, not by the browser’s', () => {
		// 11:00 UTC on 15 December: the 16th on Kiritimati, still the 15th on the server (Berlin).
		vi.stubEnv('TZ', 'Pacific/Kiritimati');
		vi.useFakeTimers({ now: new Date('2026-12-15T11:00:00Z'), toFake: ['Date'] });
		onTestFinished(() => {
			vi.useRealTimers();
		});
		render(DocumentStateMarks, {
			document: {
				resubmission: resubmission('2026-12-16'),
				retention: retention('2026-12-16'),
				hidden: null
			}
		});
		const mark = screen.getByText(m.resubmission_on({ day: formatDate('2026-12-16') }));
		expect(mark.parentElement?.className).not.toMatch(/yellow/);
		expect(mark.textContent).not.toContain(m.resubmission_due());
		expect(screen.queryByText(m.state_expired())).toBeNull();
	});

	it('does not mark a document kept for later', () => {
		render(DocumentStateMarks, {
			document: { resubmission: null, retention: retention('2999-12-31'), hidden: null }
		});
		expect(screen.queryByText(m.state_expired())).toBeNull();
	});
});
