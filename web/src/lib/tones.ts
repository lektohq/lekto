/**
 * The tones of the UI (web/DESIGN.md, "Colour roles"): the lanes, what is still running, notes,
 * muted facts and the accent for what runs now. The one map from a tone to its classes:
 * components take a tone and never write the classes themselves. A mark of a tone has its
 * ground, its text in the tone's text colour and an edge in that colour; in the light theme
 * there are no dark fills.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
 */
import CircleCheck from '@lucide/svelte/icons/circle-check';
import Clock from '@lucide/svelte/icons/clock';
import OctagonX from '@lucide/svelte/icons/octagon-x';
import TriangleAlert from '@lucide/svelte/icons/triangle-exclamation-point';

export type Tone = 'green' | 'yellow' | 'red' | 'running' | 'muted' | 'note' | 'primary';

/** The three lanes of a document. */
export type Lane = 'green' | 'yellow' | 'red';

/** The icon of a lane's tone and of what is still running: a state is never colour alone
 * (web/DESIGN.md, "Badges"). The other tones are plain facts and have none. */
export const TONE_ICONS = {
	green: CircleCheck,
	yellow: TriangleAlert,
	red: OctagonX,
	running: Clock
} satisfies Partial<Record<Tone, typeof CircleCheck>>;

/** Ground and text of a tone. */
export const TONE_FILL: Record<Tone, string> = {
	green: 'bg-lane-green text-lane-green-foreground',
	yellow: 'bg-lane-yellow text-lane-yellow-foreground',
	red: 'bg-lane-red text-lane-red-foreground',
	running: 'bg-lane-running text-lane-running-foreground',
	muted: 'bg-muted text-muted-foreground',
	note: 'bg-note text-note-foreground',
	primary: 'bg-primary/10 text-brand'
};

/** The edge of a tone's mark, in its text colour. */
export const TONE_EDGE: Record<Tone, string> = {
	green: 'border-lane-green-foreground/30',
	yellow: 'border-lane-yellow-foreground/35',
	red: 'border-lane-red-foreground/30',
	running: 'border-lane-running-foreground/25',
	muted: 'border-transparent',
	note: 'border-note-foreground/25',
	primary: 'border-primary/30'
};

/** A lane as a mark that carries no text (a step of the processing band, the rail of the
 * timeline, a bar): the lane's ground with the edge of its chip, drawn inside (a ring). */
export const LANE_MARK: Record<Lane | 'running', string> = {
	green: 'bg-lane-green ring-1 ring-inset ring-lane-green-foreground/30',
	yellow: 'bg-lane-yellow ring-1 ring-inset ring-lane-yellow-foreground/35',
	red: 'bg-lane-red ring-1 ring-inset ring-lane-red-foreground/30',
	running: 'bg-lane-running ring-1 ring-inset ring-lane-running-foreground/35'
};

/** A small mark (a dot of the timeline, the counts, the matrix): flat, the tone's ground in a
 * full edge of its text colour, 1.5 px wide (`border-dot`; web/DESIGN.md, "Colour roles"). */
export const TONE_DOT: Record<Tone, string> = {
	green: 'border-dot border-lane-green-foreground bg-lane-green',
	yellow: 'border-dot border-lane-yellow-foreground bg-lane-yellow',
	red: 'border-dot border-lane-red-foreground bg-lane-red',
	running: 'border-dot border-lane-running-foreground bg-lane-running',
	muted: 'border-dot border-border bg-muted',
	note: 'border-dot border-note-foreground bg-note',
	primary: 'border-dot border-primary bg-primary/10'
};

/** The outline of a small mark for what is still ahead (a step that waits): no ground. */
export const WAITING_DOT = 'border-dot border-dashed border-muted-foreground';

/** A dot with a halo beside a sentence about something at work (the worker, the index). */
export const TONE_HALO: Record<Extract<Tone, 'green' | 'yellow' | 'note'>, string> = {
	green: 'bg-lane-green-foreground ring-4 ring-lane-green',
	yellow: 'bg-lane-yellow-foreground ring-4 ring-lane-yellow',
	note: 'bg-note-foreground ring-4 ring-note-foreground/20'
};

/** A stripe too thin for a ground (the steps beside the longest one in the band, the rail of the
 * timeline): the tone's text colour, softened. */
export const LANE_STRIPE: Record<Lane | 'running', string> = {
	green: 'bg-lane-green-foreground/45',
	yellow: 'bg-lane-yellow-foreground/60',
	red: 'bg-lane-red-foreground/55',
	running: 'bg-lane-running-foreground/50'
};

/** A lane in a chart, on its own scale (`--chart-*`): as a class and as a value. */
export const LANE_CHART: Record<Lane, { fill: string; color: string }> = {
	green: { fill: 'bg-chart-1', color: 'var(--chart-1)' },
	yellow: { fill: 'bg-chart-2', color: 'var(--chart-2)' },
	red: { fill: 'bg-chart-3', color: 'var(--chart-3)' }
};

/** Text in a tone's colour. */
export const TONE_TEXT: Record<Tone, string> = {
	green: 'text-lane-green-foreground',
	yellow: 'text-lane-yellow-foreground',
	red: 'text-lane-red-foreground',
	running: 'text-lane-running-foreground',
	muted: 'text-muted-foreground',
	note: 'text-note-foreground',
	primary: 'text-brand'
};

/** A bar that measures (how sure the classifier is, how alike a document): the colour of notes, on
 * a muted track. No lane, as it judges nothing. */
export const SHARE_BAR = 'bg-note-foreground';

/** A full line in a tone's text colour: a border, or below the ring around what is open. */
export const TONE_LINE: Record<Tone, string> = {
	green: 'border-lane-green-foreground',
	yellow: 'border-lane-yellow-foreground',
	red: 'border-lane-red-foreground',
	running: 'border-lane-running-foreground',
	muted: 'border-muted-foreground',
	note: 'border-note-foreground',
	primary: 'border-brand'
};
export const TONE_RING: Record<Tone, string> = {
	green: 'ring-lane-green-foreground',
	yellow: 'ring-lane-yellow-foreground',
	red: 'ring-lane-red-foreground',
	running: 'ring-lane-running-foreground',
	muted: 'ring-muted-foreground',
	note: 'ring-note-foreground',
	primary: 'ring-brand'
};

/** The ring of a step whose result a later one overruled: softer than that of what is lit. */
export const OVERRULED_RING = 'ring-lane-yellow-foreground/60';

/** What waits for an answer of the person (a card, web/DESIGN.md, "Cards"): the yellow lane,
 * paler than its chip. */
export const OPEN_CARD = `${TONE_EDGE.yellow} bg-lane-yellow/25`;

/** The edge of a step's card or of its details in the processing view, by the step's tone
 * (`step-look.ts`): quiet, or the lane's. */
export const STEP_BORDER: Record<StepTone, string> = {
	green: 'border-border',
	running: 'border-border',
	muted: 'border-border',
	yellow: 'border-lane-yellow-foreground/35',
	red: 'border-lane-red-foreground/35'
};

/** Their ground by the step's tone. */
export const STEP_TINT: Record<StepTone, string> = {
	green: 'bg-secondary/40',
	running: 'bg-secondary/40',
	muted: 'bg-secondary/40',
	yellow: 'bg-lane-yellow/60',
	red: 'bg-lane-red/60'
};

/** A step's card, and the same card lit (pointed at, here or at its segment in the band): an edge
 * in its tone and a soft glow around it, the colours of its chip. */
export const STEP_CARD: Record<StepTone, string> = {
	green: 'bg-card hover:bg-secondary/40',
	running: 'bg-card',
	muted: 'border-dashed bg-card',
	yellow: `${STEP_BORDER.yellow} bg-lane-yellow`,
	red: `${STEP_BORDER.red} bg-lane-red`
};
const LIT_PLAIN = 'border-muted-foreground bg-secondary/50 ring-4 ring-muted-foreground/15';
export const STEP_LIT: Record<StepTone, string> = {
	green: 'border-lane-green-foreground bg-lane-green/40 ring-4 ring-lane-green-foreground/15',
	running: LIT_PLAIN,
	muted: LIT_PLAIN,
	yellow: 'border-lane-yellow-foreground ring-4 ring-lane-yellow-foreground/20',
	red: 'border-lane-red-foreground ring-4 ring-lane-red-foreground/20'
};

/** The tones a step of the processing can have. */
type StepTone = Extract<Tone, 'green' | 'yellow' | 'red' | 'running' | 'muted'>;

/** A lane's tone; a document without a lane is still being processed. */
export function laneTone(lane: Lane | null | undefined): Tone {
	return lane ?? 'running';
}
