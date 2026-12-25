/**
 * What the API answers, as it describes itself (`web/openapi.json`): the status of each answer,
 * and a body with every field it sends and none it does not know.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import type { components } from '#lib/api/schema.ts';

type Schema = {
	$ref?: string;
	anyOf?: Schema[];
	oneOf?: Schema[];
	type?: string;
	const?: unknown;
	enum?: unknown[];
	items?: Schema;
	properties?: Record<string, Schema>;
	additionalProperties?: boolean | Schema;
};
/** What the API answers to an operation, by status; without `content` no body. */
type Answers = Record<string, { content?: Record<string, { schema?: Schema }> }>;
type Operation = { responses: Answers; parameters?: { name: string }[] };
type Description = {
	paths: Record<string, Record<string, Operation>>;
	components: { schemas: Record<string, Schema> };
};

let read: Description | undefined;
/** The description, read once a test asks for it. */
const description = (): Description =>
	(read ??= JSON.parse(readFileSync(resolve('openapi.json'), 'utf-8')) as Description);

const kindOf = (value: unknown): string => {
	if (value === null) return 'null';
	if (Array.isArray(value)) return 'array';
	return Number.isInteger(value) ? 'integer' : typeof value;
};

/** One thing about a value that is not as described: the field its object lacks, or what is wrong
 * at `place`. */
type Fault = { place: string; lacks?: string; is?: string };

/** How far a value is from one of several choices: what it lacks weighs least, another kind of
 * value most. */
const distance = (faults: Fault[]): number =>
	faults.reduce(
		(sum, { is }) => sum + (is === undefined ? 1 : is.includes(', not ') ? 1000 : 50),
		0
	);

/** Where `value` is not what `schema` says. A field the description calls optional has a default:
 * the API sends it as well. `sparse`: an answer that leaves out what is null. */
function faultsOf(
	value: unknown,
	schema: Schema | undefined,
	place: string,
	sparse = false
): Fault[] {
	if (!schema) return [];
	if (schema.$ref) {
		const named = description().components.schemas[schema.$ref.split('/').at(-1)!];
		return faultsOf(value, named, place, sparse);
	}
	const kind = kindOf(value);
	const choices = schema.anyOf ?? schema.oneOf;
	if (choices) {
		const found = choices.map((choice) => faultsOf(value, choice, place, sparse));
		return found.reduce((least, one) => (distance(one) < distance(least) ? one : least));
	}
	if (schema.type && kind !== schema.type && !(schema.type === 'number' && kind === 'integer'))
		return [{ place, is: `${kind}, not ${schema.type}` }];
	const allowed = schema.enum ?? ('const' in schema ? [schema.const] : undefined);
	if (allowed && !allowed.includes(value)) return [{ place, is: JSON.stringify(value) }];
	if (Array.isArray(value))
		return value.flatMap((each, nth) => faultsOf(each, schema.items, `${place}[${nth}]`, sparse));
	if (kind !== 'object') return [];
	const { properties = {}, additionalProperties: others } = schema;
	const missing = Object.keys(properties)
		.filter((name) => !(name in (value as object)))
		.filter((name) => !sparse || faultsOf(null, properties[name], '').length > 0)
		.map((lacks) => ({ place, lacks }));
	const sent = Object.entries(value as object).flatMap(([name, one]) => {
		const inside = `${place}.${name}`;
		if (name in properties) return faultsOf(one, properties[name], inside, sparse);
		if (typeof others === 'object') return faultsOf(one, others, inside, sparse);
		return schema.properties && !others ? [{ place: inside, is: 'unknown' }] : [];
	});
	return [...missing, ...sent];
}

/** Where `body`, once it went over the network, is not what `schema` says: a line for each place
 * (`[0].reason lacks subject, rule`, `[0].scope is "all"`). */
function told(body: unknown, schema: Schema | undefined, sparse = false): string[] {
	const faults = faultsOf(JSON.parse(JSON.stringify(body)), schema, '', sparse);
	const lines = Map.groupBy(
		faults,
		({ place, is }) =>
			`${place.replace(/^\./, '') || 'the body'} ${is === undefined ? 'lacks' : `is ${is}`}`
	);
	return [...lines].map(([line, found]) =>
		[line, found.flatMap(({ lacks }) => lacks ?? []).join(', ')].join(' ').trim()
	);
}

/** Where `value` is not the schema `name` as the API sends it. */
export const unlike = (name: keyof components['schemas'], value: unknown): string[] =>
	told(value, { $ref: name });

/** The operations whose answer leaves out what is null; a problem always does. */
const SPARSE = ['GET /api/v1/users', 'GET /api/v1/users/{id}'];

type Path = { path: string; like: RegExp };
let paths: Path[] | undefined;
/** The operation at `method` and `pathname`: its name in the description, what it takes in its
 * address, what it answers. */
function operationAt(
	method: string,
	pathname: string
): { name: string; takes: string[]; answers: Answers } | null {
	paths ??= Object.keys(description().paths)
		.map((path) => ({ path, like: new RegExp(`^${path.replace(/\{[^}]+\}/g, '[^/]+')}$`) }))
		// `/inbox/order` before `/inbox/{id}`.
		.toSorted((a, b) => a.path.split('{').length - b.path.split('{').length);
	const verb = method.toLowerCase();
	const found = paths.find(
		({ path, like }) => like.test(pathname) && verb in description().paths[path]
	);
	if (!found) return null;
	const { responses, parameters = [] } = description().paths[found.path][verb];
	return {
		name: `${method} ${found.path}`,
		takes: parameters.map(({ name }) => name),
		answers: responses
	};
}

/** Whether the answer at `method` and `url` can cover all users: the operation takes `all_users`,
 * master data for the documents it counts alone. */
export function takesReach(method: string, url: URL): boolean {
	const takes = operationAt(method, url.pathname)?.takes ?? [];
	const counts = !takes.includes('document_counts') || url.searchParams.has('document_counts');
	return takes.includes('all_users') && counts;
}

/**
 * The status the API answers with at `method` and `pathname` where a fake gives `body` (undefined:
 * none): `stated`, or that of its success with a body or without one. `faults` says where it is
 * no answer of the API; what the API does not serve (a file of the app) has none.
 */
export function answerAt(
	method: string,
	pathname: string,
	body: unknown,
	stated?: number
): { status: number; faults: string[] } {
	if (!pathname.startsWith('/api/')) return { status: stated ?? 200, faults: [] };
	const operation = operationAt(method, pathname);
	if (!operation) return { status: stated ?? 200, faults: ['the API has no such operation'] };
	const { name, answers } = operation;
	const successes = Object.keys(answers).filter((status) => status.startsWith('2'));
	const fitting = successes.find((status) => 'content' in answers[status] === (body !== undefined));
	const status = stated ?? Number(fitting ?? successes[0] ?? 200);
	if (!(status in answers))
		return { status, faults: [`status ${status}, not ${Object.keys(answers).join(', ')}`] };
	const { content } = answers[status];
	if (body === undefined) return { status, faults: content ? ['a body is missing'] : [] };
	if (!content) return { status, faults: ['the API sends no body'] };
	const schema = Object.values(content)[0].schema;
	return { status, faults: told(body, schema, status >= 400 || SPARSE.includes(name)) };
}
