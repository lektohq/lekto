/** A builder of reasons for tests, in the form the API sends them. */
import type { components } from '#lib/api/schema.ts';

type Reason = components['schemas']['ReasonOut'];

/** The reason `code` with its parameters; about no subject, of no rule and no field unless given. */
export function reasonOf(
	code: Reason['code'],
	params: Reason['params'] = {},
	more: Pick<Reason, 'subject' | 'rule' | 'field'> = {}
): Required<Reason> {
	return { code, params, subject: null, rule: null, field: null, ...more };
}
