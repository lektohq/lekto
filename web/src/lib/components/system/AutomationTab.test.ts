// The tab "Automation": the lanes of the first runs, what became of them, the times, the
// history by month and the hit rate per field, for the channels and the period chosen.
import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fieldLabel } from '#lib/describe.ts';
import { formatDuration } from '#lib/duration.ts';
import { formatList, formatPercent } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, held, inTurn, noAnswer, problem } from '#lib/testing/api.ts';
import { signIn } from '#lib/testing/session.ts';
import { settled } from '#lib/testing/time.ts';
import { LANE_CHART } from '#lib/tones.ts';
import AutomationTab from './AutomationTab.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const lanes = (green: number, yellow: number, red: number) => ({ green, yellow, red });
const verdicts = (taken: number, accepted: number, corrected: number, added: number) => ({
	taken,
	accepted,
	corrected,
	added
});

const report = {
	channels: ['web', 'api', 'mail', 'folder'],
	period: '12m',
	since: '2025-11-01T00:00:00Z',
	via: null,
	lanes: lanes(70, 24, 6),
	flow: [
		{ first_lane: 'green', lane: 'green', count: 68 },
		{ first_lane: 'green', lane: 'yellow', count: 2 },
		{ first_lane: 'yellow', lane: 'green', count: 20 },
		{ first_lane: 'yellow', lane: 'yellow', count: 4 },
		{ first_lane: 'red', lane: null, count: 6 }
	],
	decided: 40,
	untouched: 52,
	months: [
		{ start: '2026-09-01', lanes: lanes(30, 10, 5) },
		{ start: '2026-10-01', lanes: lanes(40, 14, 1) }
	],
	duration: { count: 100, median_ms: 52000, p90_ms: 245000 },
	work: { count: 100, median_ms: 38000, p90_ms: 112000 },
	steps: [
		{ node: 'receive', count: 100, median_ms: 200, p90_ms: 400 },
		{ node: 'ocr', count: 100, median_ms: 14000, p90_ms: 48000 },
		{ node: 'signal_llm', count: 100, median_ms: 11000, p90_ms: 27000 },
		{ node: 'signal_classifier', count: 100, median_ms: 300, p90_ms: 600 },
		{ node: 'judge', count: 100, median_ms: 100, p90_ms: 200 }
	],
	fields: [
		{ field: 'contact', name: null, verdicts: verdicts(28, 2, 6, 4), early: 1 },
		{ field: 'field:a1', name: 'Betrag', verdicts: verdicts(9, 1, 0, 0), early: 0 },
		{ field: 'field:a2', name: 'Frist', verdicts: verdicts(1, 0, 1, 0), early: 0 },
		{ field: 'field:a3', name: 'IBAN', verdicts: verdicts(1, 0, 0, 0), early: 0 },
		{ field: 'field:a4', name: 'Vertrag', verdicts: verdicts(0, 0, 0, 2), early: 0 }
	]
};

function serve(body: unknown = report) {
	const api = fakeApi({ 'GET /api/v1/automation': () => body });
	vi.stubGlobal('fetch', api);
	return api;
}

afterEach(() => {
	session.clear();
});

describe('the automation tab', () => {
	it('shows the lanes, what became of them and how long the first runs took', async () => {
		serve();
		render(AutomationTab);
		expect(await screen.findByText(m.automation_first_green({ count: '70' }))).toBeTruthy();
		expect(screen.getByText(/^70\s?%$/)).toBeTruthy();
		// Every lane is LaneBadge: its icon and its word, never the colour alone.
		const badges = [...document.querySelectorAll('[data-lane]')];
		expect(badges.length).toBeGreaterThanOrEqual(3);
		expect(badges.every((badge) => badge.querySelector('svg') !== null)).toBe(true);
		expect(screen.getByText(formatDuration(52))).toBeTruthy();
		expect(
			screen.getByText(
				m.automation_duration_p90({ duration: formatDuration(245) }).replace(/\s/g, ' ')
			)
		).toBeTruthy();
		const yellow = [
			m.automation_flow_done({ count: '20' }),
			m.automation_flow_open({ count: '4' })
		];
		expect(screen.getByText(yellow.join(' · '))).toBeTruthy();
		expect(screen.getByText(m.automation_flow_running({ count: '6' }))).toBeTruthy();
		const line = screen.getByText(new RegExp(m.automation_hits_decided({ count: '40' })));
		expect(line.textContent).toContain(m.automation_hits_untouched({ count: '52' }));
		expect(screen.getByRole('img', { name: m.automation_months_label() })).toBeTruthy();
		// The heading stands above the signals, after the steps before them.
		const heading = screen.getByText(m.automation_steps_signals());
		const follows = (first: Node, then: Node) =>
			Boolean(first.compareDocumentPosition(then) & Node.DOCUMENT_POSITION_FOLLOWING);
		expect(follows(screen.getByText(m.node_ocr()), heading)).toBe(true);
		expect(follows(heading, screen.getByText(m.node_signal_llm()))).toBe(true);
		// Nine of ten runs, of a step, took at most this long.
		for (const said of [
			m.automation_work_p90({ duration: formatDuration(112) }),
			m.automation_step_p90({ duration: formatDuration(48) })
		])
			expect(document.body.textContent).toContain(said);
		const bar = m.automation_first_bar({
			green: formatPercent(0.7),
			yellow: formatPercent(0.24),
			red: formatPercent(0.06)
		});
		expect(screen.getByRole('img', { name: bar.replace(/\s+/g, ' ') })).toBeTruthy();
	});

	it('tells the numbers of each month as text, in a table below the chart, the latest first', async () => {
		serve();
		render(AutomationTab);
		const fold = await screen.findByRole('button', { name: new RegExp(m.chart_as_table()) });
		expect(screen.queryByRole('table')).toBeNull();
		await userEvent.click(fold);
		expect(
			screen.getAllByRole('row').map((row) => [...row.children].map((cell) => cell.textContent))
		).toEqual([
			[m.date_part_month(), m.lane_green(), m.lane_yellow(), m.lane_red()],
			['Oct', '40', '14', '1'],
			['Sep', '30', '10', '5']
		]);
	});

	it("leaves the first choice to the API, shows it, and asks in the viewer's time zone", async () => {
		const api = serve();
		render(AutomationTab);
		await screen.findByText(m.automation_first_green({ count: '70' }));
		const zone = encodeURIComponent(Intl.DateTimeFormat().resolvedOptions().timeZone);
		expect(calls(api)).toEqual([`GET /api/v1/automation?tz=${zone}`]);
		const pressed = (name: string) =>
			screen.getByRole('button', { name }).getAttribute('aria-pressed');
		expect(pressed(m.automation_channel_web())).toBe('true');
		expect(pressed(m.automation_channel_migration())).toBe('false');
		expect(pressed(m.automation_period_12m())).toBe('true');
	});

	it('asks for the decisions made in Lekto or over a token, all by default', async () => {
		const api = serve();
		render(AutomationTab);
		await screen.findByText(m.automation_first_green({ count: '70' }));
		expect(calls(api)[0]).not.toContain('via=');
		await userEvent.click(screen.getByRole('button', { name: m.decided_by_token() }));
		await waitFor(() => expect(calls(api)).toHaveLength(2));
		expect(calls(api)[1]).toContain('via=token');
		await userEvent.click(screen.getByRole('button', { name: m.decided_by_session() }));
		await waitFor(() => expect(calls(api)).toHaveLength(3));
		expect(calls(api)[2]).toContain('via=session');
	});

	it('asks again for the channels and the period chosen, keeping one channel', async () => {
		const api = serve();
		render(AutomationTab);
		await screen.findByText(m.automation_first_green({ count: '70' }));
		await userEvent.click(screen.getByRole('button', { name: m.automation_channel_migration() }));
		await userEvent.click(screen.getByRole('button', { name: m.automation_period_all() }));
		await waitFor(() => expect(calls(api)).toHaveLength(3));
		expect(calls(api)[1]).toContain(
			'channel=web&channel=api&channel=migration&channel=mail&channel=folder&period=12m'
		);
		expect(calls(api)[2]).toContain('period=all');

		for (const name of [
			m.automation_channel_web(),
			m.automation_channel_api(),
			m.automation_channel_mail(),
			m.automation_channel_folder()
		]) {
			await userEvent.click(screen.getByRole('button', { name }));
		}
		await waitFor(() => expect(calls(api)).toHaveLength(7));
		await userEvent.click(screen.getByRole('button', { name: m.automation_channel_migration() }));
		const pressed = screen.getByRole('button', { name: m.automation_channel_migration() });
		expect(pressed.getAttribute('aria-pressed')).toBe('true'); // the last one stays
		expect(calls(api)).toHaveLength(7);
	});

	it('says so when another choice could not be read: the figures are the old ones', async () => {
		let down = false;
		const api = fakeApi({
			'GET /api/v1/automation': () => (down ? problem(500, { detail: 'boom' }) : report)
		});
		vi.stubGlobal('fetch', api);
		render(AutomationTab);
		await screen.findByText(m.automation_first_green({ count: '70' }));
		expect(screen.queryByRole('alert')).toBeNull();
		down = true;
		await userEvent.click(screen.getByRole('button', { name: m.automation_channel_migration() }));
		expect((await screen.findByRole('alert')).textContent).toContain('boom');
		expect(screen.getByText(m.automation_first_green({ count: '70' }))).toBeTruthy();
		down = false;
		await userEvent.click(screen.getByRole('button', { name: m.retry() }));
		await waitFor(() => expect(screen.queryByRole('alert')).toBeNull());
		expect(calls(api)).toHaveLength(3);
	});

	it('names one document in the singular', async () => {
		serve({
			...report,
			lanes: lanes(1, 0, 0),
			fields: [
				{ field: 'contact', name: null, verdicts: verdicts(0, 0, 1, 0), early: 0 },
				{ field: 'field:a1', name: 'Betrag', verdicts: verdicts(0, 0, 3, 0), early: 0 }
			]
		});
		render(AutomationTab);
		expect(await screen.findByText(/^1 (Dokument|document) · /)).toBeTruthy();
		expect(screen.getByText(m.automation_field_decided_one())).toBeTruthy();
		// One custom field with several decisions: "in 1 Feld".
		expect(screen.getByText(m.automation_custom_decided_one_field({ count: '3' }))).toBeTruthy();
	});

	it('tells the hit rate per field and groups the custom fields', async () => {
		serve();
		render(AutomationTab);
		expect(
			await screen.findByText(
				m.automation_field_counts({ taken: '28', accepted: '2', corrected: '6', added: '4' })
			)
		).toBeTruthy();
		// One is named in the singular, never "1 Felder".
		expect(screen.getByText(m.automation_hits_early_one())).toBeTruthy();
		const group = screen.getByRole('button', { name: new RegExp(m.automation_custom_fields()) });
		expect(group.getAttribute('aria-expanded')).toBe('true');
		// 12 of its 15 decisions as Lekto had them, over all four fields.
		expect(group.textContent).toContain(m.automation_custom_decided({ count: '15', fields: '4' }));
		expect(group.parentElement?.textContent).toContain(formatPercent(12 / 15));
		expect(screen.getByText('Betrag')).toBeTruthy();
		expect(screen.queryByText('Vertrag')).toBeNull(); // the fourth, behind "more"
		await userEvent.click(screen.getByRole('button', { name: m.automation_custom_more_one() }));
		expect(screen.getByText('Vertrag')).toBeTruthy();
		await userEvent.click(group);
		expect(screen.queryByText('Betrag')).toBeNull();
	});

	it('counts one document in the singular, those decided and those untouched', async () => {
		serve({ ...report, decided: 1, untouched: 1 });
		render(AutomationTab);
		const line = await screen.findByText(new RegExp(m.automation_hits_decided_one()));
		expect(line.textContent).toContain(m.automation_hits_untouched_one());
	});

	it('says so when no first run stopped', async () => {
		serve({
			...report,
			lanes: lanes(0, 0, 0),
			flow: [],
			decided: 0,
			untouched: 0,
			months: [],
			duration: { count: 0, median_ms: null, p90_ms: null },
			work: { count: 0, median_ms: null, p90_ms: null },
			steps: [],
			fields: []
		});
		render(AutomationTab);
		expect(await screen.findByText(m.automation_none())).toBeTruthy();
		expect(screen.getByText(m.automation_hits_none())).toBeTruthy();
	});
});

describe('the automation tab, what its cards say', () => {
	const drawn = () => screen.findByText(m.automation_first_title());

	it('names the channels and the period the figures are of', async () => {
		serve();
		const { unmount } = render(AutomationTab);
		await drawn();
		const scope = (period: string) =>
			m.automation_first_scope({
				count: '100',
				channels: formatList([
					m.automation_channel_web(),
					m.automation_channel_api(),
					m.automation_channel_mail(),
					m.automation_channel_folder()
				]),
				period
			});
		expect(screen.getByText(scope(m.automation_period_12m()))).toBeTruthy();
		unmount();
		serve({ ...report, period: '30d' });
		render(AutomationTab);
		expect(await screen.findByText(scope(m.automation_period_30d()))).toBeTruthy();
	});

	it('keeps the answer to the last choice where the one before it comes late', async () => {
		const choice = held();
		vi.stubGlobal(
			'fetch',
			fakeApi({ 'GET /api/v1/automation': inTurn(() => report, choice.route) })
		);
		render(AutomationTab);
		await screen.findByText(m.automation_first_green({ count: '70' }));
		await userEvent.click(screen.getByRole('button', { name: m.automation_channel_migration() }));
		await userEvent.click(screen.getByRole('button', { name: m.automation_period_all() }));
		await waitFor(() => expect(choice.asked).toBe(2));
		choice.answer({ ...report, period: 'all', lanes: lanes(80, 24, 6) }, 1);
		expect(await screen.findByText(m.automation_first_green({ count: '80' }))).toBeTruthy();
		choice.answer({ ...report, lanes: lanes(90, 24, 6) }, 0);
		await settled();
		expect(screen.getByText(m.automation_first_green({ count: '80' }))).toBeTruthy();
	});

	it('calls green what stayed green done, not open', async () => {
		serve();
		render(AutomationTab);
		await drawn();
		const green = [
			m.automation_flow_done({ count: '68' }),
			m.automation_flow_review({ count: '2' })
		];
		expect(screen.getByText(green.join(' · '))).toBeTruthy();
	});

	it('names the months with their year once they are of two', async () => {
		serve({
			...report,
			months: [
				{ start: '2025-12-01', lanes: lanes(30, 10, 5) },
				{ start: '2026-01-01', lanes: lanes(40, 14, 1) }
			]
		});
		render(AutomationTab);
		await userEvent.click(
			await screen.findByRole('button', { name: new RegExp(m.chart_as_table()) })
		);
		const names = screen.getAllByRole('row').map((row) => row.children[0].textContent);
		expect(names.slice(1)).toEqual(['Jan 26', 'Dec 25']);
	});

	it('compares the first month with documents to the last', async () => {
		serve({
			...report,
			months: [
				{ start: '2026-08-01', lanes: lanes(0, 0, 0) },
				{ start: '2026-09-01', lanes: lanes(10, 5, 5) },
				{ start: '2026-10-01', lanes: lanes(30, 9, 1) }
			]
		});
		render(AutomationTab);
		await drawn();
		const share = m.automation_months_share({ from: formatPercent(0.5), to: formatPercent(0.75) });
		expect(screen.getByText(share.replace(/\s/g, ' '))).toBeTruthy();
	});

	it('says that the months are the last twelve only where the figures are of 30 days', async () => {
		const months = report.months.slice(1);
		serve({ ...report, months, period: '30d' });
		const { unmount } = render(AutomationTab);
		await drawn();
		expect(screen.getByText(m.automation_months_last())).toBeTruthy();
		unmount();
		serve({ ...report, months });
		render(AutomationTab);
		await drawn();
		expect(screen.queryByText(m.automation_months_last())).toBeNull();
	});

	it('draws every lane of every month in the chart', async () => {
		vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(600);
		vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(200);
		serve();
		render(AutomationTab);
		const chart = await screen.findByRole('img', { name: m.automation_months_label() });
		const bars = (lane: keyof typeof LANE_CHART) =>
			chart.querySelectorAll(`.lc-bars-bar[fill="${LANE_CHART[lane].color}"]`).length;
		await waitFor(() => expect([bars('green'), bars('yellow'), bars('red')]).toEqual([2, 2, 2]));
	});

	it('leaves out a field nobody has decided yet', async () => {
		const contact = report.fields[0];
		serve({
			...report,
			fields: [contact, { ...contact, field: 'document_type', verdicts: verdicts(0, 0, 0, 0) }]
		});
		render(AutomationTab);
		await drawn();
		expect(screen.getByText(fieldLabel('contact', null))).toBeTruthy();
		expect(screen.queryByText(fieldLabel('document_type', null))).toBeNull();
	});

	it('draws the times of a step against the longest, the shortest still to be seen', async () => {
		serve();
		render(AutomationTab);
		await drawn();
		const bars = (name: string) =>
			[...screen.getByText(name).nextElementSibling!.children].map(
				(bar) => (bar as HTMLElement).style.width
			);
		// Nine of ten within 48 s, the longest: the whole width; half of them within 14 s.
		expect(bars(m.node_ocr())).toEqual(['100%', '29.2%']);
		expect(bars(m.node_signal_llm())).toEqual(['56.3%', '22.9%']);
		expect(bars(m.node_judge())).toEqual(['1.2%', '0.8%']);
	});

	it('shows the holders against the decisions to an admin alone', async () => {
		signIn('admin');
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/automation': () => report,
				'GET /api/v1/automation/holders': noAnswer
			})
		);
		const { unmount } = render(AutomationTab);
		await drawn();
		expect(screen.getByRole('heading', { name: m.holders_title() })).toBeTruthy();
		unmount();
		signIn('user', { roles: ['manage:system'] });
		serve();
		render(AutomationTab);
		await drawn();
		expect(screen.queryByRole('heading', { name: m.holders_title() })).toBeNull();
	});
});
