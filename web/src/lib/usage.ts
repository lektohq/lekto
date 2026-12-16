/**
 * What a language model reported about a call (`output.tokens` of a log entry: per attempt
 * the token counts and the endpoint's whole usage report, in OpenAI's form or Anthropic's).
 * Ollama, also through OpenWebUI, reports durations in nanoseconds; other endpoints only the
 * counts.
 */

export interface Usage {
	input: number | null;
	/** Of the input, the tokens the endpoint took from its cache, where it said. */
	cached: number | null;
	/** Of the input, the tokens the endpoint wrote to its cache, where it said. */
	written: number | null;
	output: number | null;
	/** Of the output, the tokens the model thought in, where the endpoint said. */
	thinking: number | null;
	total: number | null;
	/** Seconds, summed over the attempts; null if the endpoint did not say. */
	load: number | null;
	promptEval: number | null;
	generation: number | null;
	duration: number | null;
	/** Other figures of the report, as it named them. */
	extra: [string, string][];
	/** The attempts of the node's first request (once more after an unfit answer). */
	attempts: number;
	/** The requests about the document: the first, and further ones (`request`: the facts). */
	requests: number;
}

const KNOWN = new Set([
	'prompt_tokens',
	// Anthropic's: shown as input (with those of the cache), output, `cached` and `written`.
	'input_tokens',
	'output_tokens',
	// Shown as `cached` and `written` (the log reads them from either report).
	'cache_read_input_tokens',
	'cache_creation_input_tokens',
	'completion_tokens',
	'total_tokens',
	'prompt_eval_count',
	'eval_count',
	'load_duration',
	'prompt_eval_duration',
	'eval_duration',
	'total_duration',
	'prompt_token/s',
	'response_token/s',
	'approximate_total'
]);

type Attempt = {
	prompt?: unknown;
	completion?: unknown;
	cached?: unknown;
	written?: unknown;
	thinking?: unknown;
	usage?: unknown;
	request?: unknown;
};

function number(value: unknown): number | null {
	return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function sum(values: (number | null)[]): number | null {
	const known = values.filter((value): value is number => value !== null);
	return known.length === 0 ? null : known.reduce((total, value) => total + value, 0);
}

/** The usage of a log entry's output, summed over its attempts; null without any. */
export function usageOf(output: Record<string, unknown>): Usage | null {
	const tokens = output.tokens;
	if (!Array.isArray(tokens) || tokens.length === 0) return null;
	const attempts = tokens as Attempt[];
	const reports = attempts.map((attempt) =>
		attempt.usage && typeof attempt.usage === 'object'
			? (attempt.usage as Record<string, unknown>)
			: {}
	);
	const seconds = (key: string) =>
		sum(
			reports.map((report) => (number(report[key]) === null ? null : (report[key] as number) / 1e9))
		);
	const input = sum(attempts.map((attempt) => number(attempt.prompt)));
	const cached = sum(attempts.map((attempt) => number(attempt.cached)));
	// An entry logged before Lekto counted them has the written tokens in its report alone.
	const written = sum(
		attempts.map(
			(attempt, index) =>
				number(attempt.written) ?? number(reports[index].cache_creation_input_tokens)
		)
	);
	const thinking = sum(attempts.map((attempt) => number(attempt.thinking)));
	const output_ = sum(attempts.map((attempt) => number(attempt.completion)));
	const reported = sum(reports.map((report) => number(report.total_tokens)));
	// Other figures, one per name: numbers summed over the attempts, texts the last one.
	const others = new Map<string, number | string>();
	for (const report of reports) {
		for (const [key, value] of Object.entries(report)) {
			if (KNOWN.has(key) || (typeof value !== 'number' && typeof value !== 'string')) continue;
			const before = others.get(key);
			others.set(
				key,
				typeof value === 'number' && typeof before === 'number' ? before + value : value
			);
		}
	}
	const extra: [string, string][] = [...others].map(([key, value]) => [key, String(value)]);
	const usage: Usage = {
		input,
		cached,
		written,
		output: output_,
		thinking,
		total: reported ?? (input !== null || output_ !== null ? (input ?? 0) + (output_ ?? 0) : null),
		load: seconds('load_duration'),
		promptEval: seconds('prompt_eval_duration'),
		generation: seconds('eval_duration'),
		duration: seconds('total_duration'),
		extra,
		attempts: attempts.filter((attempt) => attempt.request === undefined).length,
		requests: new Set(attempts.map((attempt) => String(attempt.request ?? ''))).size
	};
	const empty = [usage.input, usage.output, usage.total, usage.duration].every(
		(value) => value === null
	);
	return empty && extra.length === 0 ? null : usage;
}

/**
 * The input and output tokens of one call from its usage report: OpenAI's `prompt_tokens` and
 * `completion_tokens`, or Anthropic's, whose input is the sum of the tokens neither read from
 * the cache nor written to it and of those read and written (as the log counts them).
 */
export function callTokens(report: Record<string, unknown>): {
	input: number | null;
	output: number | null;
} {
	const rest = number(report.input_tokens);
	const anthropic = number(report.prompt_tokens) === null && rest !== null;
	const input = anthropic
		? rest +
			(number(report.cache_creation_input_tokens) ?? 0) +
			(number(report.cache_read_input_tokens) ?? 0)
		: number(report.prompt_tokens);
	return {
		input,
		output: number(report.completion_tokens) ?? number(report.output_tokens)
	};
}

/** Tokens per second, or null if either is unknown or the time is zero. */
export function speed(tokens: number | null, seconds: number | null): number | null {
	return tokens === null || seconds === null || seconds <= 0 ? null : tokens / seconds;
}

/**
 * The input tokens of the messages of a call (system, document, task, …): the endpoint counts
 * them together, so they are split by characters, an estimate. Without characters the last
 * part has them all; the shares add up to `input`.
 */
export function splitInput(input: number, parts: readonly string[]): number[] {
	const characters = parts.reduce((total, part) => total + part.length, 0);
	if (characters === 0) return parts.map((_, index) => (index === parts.length - 1 ? input : 0));
	let left = input;
	return parts.map((part, index) => {
		if (index === parts.length - 1) return left;
		const share = Math.round((input * part.length) / characters);
		left -= share;
		return share;
	});
}
