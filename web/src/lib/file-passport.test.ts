import { describe, expect, it } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import {
	fileDate,
	fingerprint,
	gapOf,
	lifeOf,
	localMinute,
	madeWith,
	saidBy,
	type Reviewed
} from '#lib/file-passport.ts';
import { processingOf } from '#lib/testing/documents.ts';
import { nodeState } from '#lib/testing/pipeline.ts';

type Files = components['schemas']['DocumentFilesOut'];
const entry = (source: 'info' | 'xmp' | 'exif', key: string, value: string) => ({
	source,
	key,
	value
});

const pdf = (entries: ReturnType<typeof entry>[]) => ({
	size: 1000,
	sha256: 'ab'.repeat(32),
	metadata: {
		format: 'PDF',
		pdf_version: '1.7',
		pdfa: null,
		width: null,
		height: null,
		dpi: null,
		pages: 1,
		entries
	}
});

describe('fileDate', () => {
	it('reads the dates of a PDF, of XMP and of EXIF, and nothing else', () => {
		expect(fileDate("D:20261001164215+02'00'")?.toISOString()).toBe('2026-10-01T14:42:15.000Z');
		expect(fileDate("D:20261001164215+05'30'")?.toISOString()).toBe('2026-10-01T11:12:15.000Z');
		expect(fileDate('D:20261001164215Z')?.toISOString()).toBe('2026-10-01T16:42:15.000Z');
		expect(fileDate('D:2026')?.getFullYear()).toBe(2026);
		expect(fileDate('2026-10-01T16:42:15+02:00')?.toISOString()).toBe('2026-10-01T14:42:15.000Z');
		expect(fileDate('2026:10:01 16:42:15')?.getDate()).toBe(1);
		expect(fileDate('gestern')).toBeNull();
		expect(fileDate('D:20261341')).toBeNull();
		expect(fileDate(null)).toBeNull();
	});
});

describe('the passport of a file', () => {
	it('tells what made it and what it says about itself', () => {
		const { metadata } = pdf([
			entry('info', 'Creator', 'Microsoft Word'),
			entry('info', 'Producer', 'Adobe PDF Library 17'),
			entry('info', 'Title', ' Abschlag '),
			entry('xmp', 'dc:language', 'de-DE')
		]);
		expect(madeWith(metadata)).toEqual({
			creator: 'Microsoft Word',
			producer: 'Adobe PDF Library 17',
			camera: null
		});
		expect(saidBy(metadata)).toEqual([
			['title', 'Abschlag'],
			['language', 'de-DE']
		]);
		// One program for both is said once; a photo names its camera.
		expect(
			madeWith(
				pdf([entry('xmp', 'xmp:CreatorTool', 'Word'), entry('xmp', 'pdf:Producer', 'Word')])
					.metadata
			).producer
		).toBeNull();
		expect(
			madeWith(pdf([entry('exif', 'Make', 'Apple'), entry('exif', 'Model', 'iPhone 15')]).metadata)
				.camera
		).toBe('Apple iPhone 15');
	});

	it('names the make of a camera once where its model has it too', () => {
		const camera = (...entries: ReturnType<typeof entry>[]) =>
			madeWith(pdf(entries).metadata).camera;
		const make = entry('exif', 'Make', 'Canon');
		const model = entry('exif', 'Model', 'Canon EOS R5');
		expect(camera(make, model)).toBe('Canon EOS R5');
		expect(camera(make)).toBe('Canon');
		expect(camera(model)).toBe('Canon EOS R5');
		expect(camera()).toBeNull();
	});

	it('passes over a blank entry to the next that says it', () => {
		const { metadata } = pdf([
			entry('info', 'Creator', ' '),
			entry('xmp', 'xmp:CreatorTool', 'Microsoft Word'),
			entry('info', 'Title', '')
		]);
		expect(madeWith(metadata).creator).toBe('Microsoft Word');
		expect(saidBy(metadata)).toEqual([]);
	});

	it('follows its life from the sender to the last change in Lekto', () => {
		const files = {
			added: '2026-10-20T07:13:00Z',
			modified: '2026-10-20T09:02:00Z',
			original_filename: 'brief.pdf',
			media_type: 'application/pdf',
			page_count: 1,
			original: pdf([
				entry('info', 'CreationDate', "D:20261001164215+02'00'"),
				entry('info', 'ModDate', "D:20261001164215+02'00'")
			]),
			archive: pdf([entry('xmp', 'xmp:ModifyDate', '2026-10-20T07:14:02Z')])
		} as unknown as Files;
		expect(lifeOf(files).map((step) => [step.kind, step.outside])).toEqual([
			['created', true],
			['added', false],
			['archived', false],
			['modified', false]
		]);
		// An archive made before it came to Lekto (taken over with it) is no step of its life here.
		const older = pdf([entry('xmp', 'xmp:ModifyDate', '2026-10-05T07:14:02Z')]);
		expect(lifeOf({ ...files, archive: older }).map((step) => step.kind)).toEqual([
			'created',
			'added',
			'modified'
		]);
		// Changed nowhere since: no last step.
		expect(
			lifeOf({ ...files, modified: files.added, archive: null }).map((step) => step.kind)
		).toEqual(['created', 'added']);
	});

	it('ends its life with the review: by hand, taken over, without one, or still to come', () => {
		const files = {
			added: '2026-10-20T07:13:00Z',
			modified: '2026-10-21T08:30:00Z',
			original_filename: 'brief.pdf',
			media_type: 'application/pdf',
			page_count: 1,
			original: pdf([]),
			archive: pdf([entry('xmp', 'xmp:ModifyDate', '2026-10-20T07:14:02Z')])
		} as unknown as Files;
		const processing = (status: Reviewed['processing']['status']) =>
			processingOf({
				status,
				nodes: [
					nodeState('ocr', 'ok', 'done', { finished_at: '2026-10-20T07:14:00Z' }),
					nodeState('file', 'ok', 'done', { finished_at: '2026-10-20T07:15:30Z' })
				]
			});
		const document = (changes: Partial<Reviewed>): Reviewed => ({
			lane: 'green',
			first_lane: null,
			confirmed_at: null,
			channel: 'web',
			processing: processing('completed'),
			...changes
		});
		const kinds = (steps: ReturnType<typeof lifeOf>) => steps.map((step) => step.kind);
		const now = new Date('2026-10-22T09:00:00Z');

		// Reviewed by a person; the change with it is the same step.
		const reviewed = lifeOf(files, document({ confirmed_at: '2026-10-21T08:30:00Z' }), now);
		expect(kinds(reviewed)).toEqual(['added', 'archived', 'confirmed']);
		expect(reviewed.at(-1)?.takenOver).toBe(false);
		// Taken over in the run of a migration.
		const migrated = lifeOf(
			files,
			document({ channel: 'migration', confirmed_at: '2026-10-20T07:15:00Z' }),
			now
		);
		expect(kinds(migrated)).toEqual(['added', 'archived', 'confirmed', 'modified']);
		expect(migrated[2].takenOver).toBe(true);
		// Confirmed in the source system before it came to Lekto: not before its arrival.
		const before = lifeOf(
			files,
			document({ channel: 'migration', confirmed_at: '2026-10-01T10:00:00Z' }),
			now
		);
		expect(kinds(before)).toEqual(['added', 'confirmed', 'archived', 'modified']);
		expect(before[1].at.toISOString()).toBe('2026-10-20T07:13:00.000Z');
		// Filed by the pipeline without anyone looking: when it was filed.
		const unreviewed = lifeOf(files, document({}), now);
		expect(kinds(unreviewed)).toEqual(['added', 'archived', 'unreviewed', 'modified']);
		expect(unreviewed[2].at.toISOString()).toBe('2026-10-20T07:15:30.000Z');
		// Waiting for a review: open at the end, now.
		const due = lifeOf(files, document({ lane: 'yellow', processing: processing('review') }), now);
		expect(kinds(due)).toEqual(['added', 'archived', 'modified', 'review']);
		expect(due.at(-1)).toMatchObject({ open: true, at: now });
		expect(
			kinds(lifeOf(files, document({ lane: 'red', processing: processing('failed') }), now)).at(-1)
		).toBe('review');
		// A field changed in the inbox does not end the review.
		expect(
			kinds(
				lifeOf(
					files,
					document({
						lane: 'yellow',
						confirmed_at: '2026-10-21T08:30:00Z',
						processing: processing('review')
					}),
					now
				)
			)
		).toEqual(['added', 'archived', 'modified', 'review']);
		// While the pipeline runs, nothing about a review yet, whatever the lane.
		for (const lane of ['yellow', 'green'] as const)
			expect(
				kinds(lifeOf(files, document({ lane, processing: processing('processing') }), now)),
				lane
			).toEqual(['added', 'archived', 'modified']);
	});

	it('writes a moment as a datetime-local field holds it, in local time', () => {
		expect(localMinute(new Date(2026, 0, 5, 7, 4, 59))).toBe('2026-01-05T07:04');
		const at = new Date('2026-10-20T07:13:00Z');
		expect(new Date(localMinute(at)).getTime()).toBe(at.getTime());
	});

	it('says how long lay between two steps, in the largest unit that fits', () => {
		const at = (iso: string) => new Date(iso);
		const from = at('2026-10-20T07:13:00Z');
		expect(gapOf(from, at('2026-10-20T07:13:40Z'))).toBeNull();
		expect(gapOf(from, at('2026-10-20T07:18:59Z'))).toEqual({ value: 5, unit: 'minute' });
		expect(gapOf(from, at('2026-10-20T08:13:00Z'))).toEqual({ value: 1, unit: 'hour' });
		expect(gapOf(from, at('2026-10-20T10:13:00Z'))).toEqual({ value: 3, unit: 'hour' });
		expect(gapOf(from, at('2026-10-22T07:12:00Z'))).toEqual({ value: 1, unit: 'day' });
		expect(gapOf(from, at('2026-11-19T07:13:00Z'))).toEqual({ value: 1, unit: 'month' });
		expect(gapOf(from, at('2026-12-20T07:13:00Z'))).toEqual({ value: 2, unit: 'month' });
		expect(gapOf(at('2023-12-05T14:03:00Z'), from)).toEqual({ value: 2, unit: 'year' });
		expect(gapOf(at('2025-10-20T07:13:00Z'), from)).toEqual({ value: 1, unit: 'year' });
	});

	/** The pattern of a fingerprint as lines: the shade of each cell, a dot where none is. */
	function drawn(sha256: string): string[] {
		const lines = Array.from({ length: 8 }, () => Array<string>(8).fill('.'));
		for (const { x, y, shade } of fingerprint(sha256).cells) lines[y][x] = String(shade);
		return lines.map((line) => line.join(''));
	}

	it('draws the same fingerprint for the same file, a mirrored one', () => {
		const sha = '9f2c41d07ab3e65c1f80d29a4c7be3150a6d2f9e84c13b7a5d0e6f21c98b47a3';
		expect(fingerprint(sha).hue).toBe(26);
		expect(drawn(sha)).toEqual([
			'.02..20.',
			'1.0110.1',
			'.012210.',
			'2......2',
			'.1.11.1.',
			'.002200.',
			'2.0..0.2',
			'.211112.'
		]);
		expect(fingerprint(sha.toUpperCase())).toEqual(fingerprint(sha));
	});

	it('draws another file otherwise, and nothing for a hash of zeros', () => {
		const other = '3'.repeat(16) + 'fa'.repeat(24);
		expect(fingerprint(other).hue).toBe(0x333 % 360);
		expect(drawn(other)).toEqual(Array<string>(8).fill('01011010'));
		expect(drawn('0'.repeat(64))).toEqual(Array<string>(8).fill('........'));
	});
});
