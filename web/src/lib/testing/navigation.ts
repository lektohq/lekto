import { vi } from 'vitest';

/**
 * A stand-in for `$app/navigation` in a test that only wants to see where a component goes:
 * `vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'))`, then
 * `vi.mocked(goto)` on the import from `$app/navigation`. What happens as the person leaves the
 * page and arrives on another, `leave` and `arrive` of `leaving.ts` bring about. A test that
 * follows the history entries takes `app-navigation.ts` instead.
 */
export const goto = vi.fn(async () => {});
export { afterNavigate, beforeNavigate, onNavigate } from './leaving.ts';
