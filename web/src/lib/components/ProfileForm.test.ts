import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { m } from '#lib/paraglide/messages.js';
import { signIn } from '#lib/testing/session.ts';
import type { ProfileData } from '#lib/profile.ts';
import { session } from '#lib/session.svelte.ts';
import ProfileForm from './ProfileForm.svelte';
import { fakeApi, held, masterData, problem } from '#lib/testing/api.ts';
import { typePartially } from '#lib/testing/date.ts';
import { contactOf } from '#lib/testing/master-data.ts';
import { profileOf } from '#lib/testing/users.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

let fetchMock: ReturnType<typeof fakeApi>;
const sent: { path: string; body: unknown }[] = [];

const stored = profileOf({
	user_id: 'erika',
	display_name: 'Erika Mustermann',
	aliases: ['E. Mustermann'],
	birth_date: '1980-06-15',
	email: 'erika@mail.example',
	identifiers: [{ kind: 'tax_id', value: '12345678911' }],
	numbers: [
		{
			contact_id: 'employer',
			kind: 'personnel_number',
			value: '12345',
			source: 'manual',
			topic_id: null
		},
		{
			contact_id: 'insurer',
			kind: 'customer_number',
			value: 'K2002',
			source: 'learned',
			topic_id: null
		},
		{
			contact_id: 'insurer',
			kind: 'customer_number',
			value: 'K3003',
			source: 'learned',
			topic_id: null
		}
	]
});

const contacts = [
	contactOf({ id: 'employer', name: 'Employer' }),
	contactOf({ id: 'insurer', name: 'Insurer' })
];

const data: ProfileData = { profile: stored, contacts, topics: [] };

beforeEach(() => {
	signIn('user', { id: 'erika', username: 'erika' });
	sent.length = 0;
	const save = async (request: Request, url: URL) => {
		const body: components['schemas']['ProfilePatch'] = await request.json();
		sent.push({ path: url.pathname, body });
		// The profile as it is then: without the numbers declined, each with its source.
		const kept = Object.entries(body).filter(([key]) => key in stored);
		const numbers = (body.numbers ?? stored.numbers).map((number) => ({
			source: 'manual',
			topic_id: null,
			...number
		}));
		return { ...stored, ...Object.fromEntries(kept), numbers };
	};
	fetchMock = fakeApi({
		...masterData({ contacts }),
		'GET /api/v1/auth/me/profile': () => stored,
		'PATCH /api/v1/auth/me/profile': save,
		'GET /api/v1/users/john/profile': () => stored,
		'PATCH /api/v1/users/john/profile': save
	});
	vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
	session.clear();
});

describe('ProfileForm', () => {
	it('lets the browser fill only the own profile, its groups named by their labels', async () => {
		const own = render(ProfileForm, { data });
		const name = (await screen.findByLabelText(m.profile_display_name())) as HTMLInputElement;
		expect(name.autocomplete).toBe('name');
		expect(screen.getByRole('group', { name: m.profile_identifiers() })).toBeTruthy();
		expect(screen.getByRole('group', { name: m.profile_numbers() })).toBeTruthy();
		own.unmount();
		// An admin at another person's profile: no name or address of their own.
		render(ProfileForm, { data, userId: 'john' });
		const theirs = (await screen.findByLabelText(m.profile_display_name())) as HTMLInputElement;
		expect(theirs.autocomplete).toBe('off');
		expect((screen.getByLabelText(m.profile_email()) as HTMLInputElement).autocomplete).toBe('off');
	});

	it('shows the own profile and saves what is in it', async () => {
		render(ProfileForm, { data });
		const name = await screen.findByLabelText(m.profile_display_name());
		expect((name as HTMLInputElement).value).toBe('Erika Mustermann');
		expect(screen.getByText('E. Mustermann')).toBeTruthy();
		expect(screen.getByText('12345678911')).toBeTruthy();
		await userEvent.click(
			screen.getByRole('button', { name: m.alias_remove({ name: 'E. Mustermann' }) })
		);
		await userEvent.click(screen.getByRole('button', { name: m.profile_alias_chip() }));
		await userEvent.type(screen.getByLabelText(m.profile_alias_input()), 'Erika M.{Enter}');
		await userEvent.clear(name);
		await userEvent.click(screen.getByRole('button', { name: m.save() }));
		expect(sent).toEqual([
			{
				path: '/api/v1/auth/me/profile',
				body: {
					display_name: null,
					aliases: ['Erika M.'],
					birth_date: '1980-06-15',
					email: 'erika@mail.example',
					identifiers: [{ kind: 'tax_id', value: '12345678911' }],
					numbers: [{ contact_id: 'employer', kind: 'personnel_number', value: '12345' }],
					declined_numbers: []
				}
			}
		]);
	});

	it('takes over a number found for the user and declines another as not theirs', async () => {
		render(ProfileForm, { data });
		// One closed line per contact, with the kinds it holds.
		await userEvent.click(screen.getByRole('button', { name: /Insurer/ }));
		await userEvent.click(screen.getByRole('button', { name: /K2002/ }));
		await userEvent.click(screen.getByRole('button', { name: m.identifier_keep() }));
		await userEvent.click(screen.getByRole('button', { name: /K3003/ }));
		await userEvent.click(screen.getByRole('button', { name: m.number_not_mine() }));
		await userEvent.click(screen.getByRole('button', { name: m.save() }));
		const body = sent[0].body as Record<string, unknown>;
		expect(body.numbers).toEqual([
			{ contact_id: 'employer', kind: 'personnel_number', value: '12345' },
			{ contact_id: 'insurer', kind: 'customer_number', value: 'K2002' }
		]);
		expect(body.declined_numbers).toEqual([
			{ contact_id: 'insurer', kind: 'customer_number', value: 'K3003' }
		]);
	});

	it('keeps what is typed while it saves, and takes over the rest', async () => {
		const slow = held();
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData({ contacts }),
				'PATCH /api/v1/auth/me/profile': slow.route
			})
		);
		const ondirty = vi.fn();
		const onsaved = vi.fn();
		render(ProfileForm, { data, part: 'person', ondirty, onsaved });
		const field = (label: string) => screen.getByLabelText(label) as HTMLInputElement;
		const name = field(m.profile_display_name());
		const mail = field(m.profile_email());
		await fireEvent.input(name, { target: { value: 'Erika Muster ' } });
		expect(ondirty).toHaveBeenLastCalledWith(true);
		await userEvent.click(screen.getByRole('button', { name: m.save() }));
		// What is on its way is nothing unsaved, what is typed now is.
		expect(ondirty).toHaveBeenLastCalledWith(false);
		await fireEvent.input(mail, { target: { value: 'jane@mail.example' } });
		expect(ondirty).toHaveBeenLastCalledWith(true);
		// The API trims what it stores.
		slow.answer({ ...stored, display_name: 'Erika Muster' });
		await waitFor(() => expect(onsaved).toHaveBeenCalledOnce());
		expect(name.value).toBe('Erika Muster');
		expect(mail.value).toBe('jane@mail.example');
		expect(ondirty).toHaveBeenLastCalledWith(true);
	});

	it('keeps everything as unsaved when saving fails', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData({ contacts }),
				'PATCH /api/v1/auth/me/profile': () => problem(500)
			})
		);
		const ondirty = vi.fn();
		render(ProfileForm, { data, part: 'person', ondirty });
		const name = screen.getByLabelText(m.profile_display_name()) as HTMLInputElement;
		await fireEvent.input(name, { target: { value: 'Jane Doe' } });
		await userEvent.click(screen.getByRole('button', { name: m.save() }));
		expect(await screen.findByRole('alert')).toBeTruthy();
		expect(name.value).toBe('Jane Doe');
		expect(ondirty).toHaveBeenLastCalledWith(true);
	});

	it('does not take the date of birth away while it is typed in part', async () => {
		const ondirty = vi.fn();
		render(ProfileForm, { data, part: 'person', ondirty });
		const birth = screen.getByLabelText(m.profile_birth_date());
		await typePartially(birth);
		expect(ondirty).toHaveBeenLastCalledWith(true);
		await userEvent.click(screen.getByRole('button', { name: m.save() }));
		expect(sent).toEqual([]);
		expect(screen.getByRole('alert').textContent).toBe(m.form_invalid());
		await fireEvent.input(birth, { target: { value: '1980-06-16' } });
		await userEvent.click(screen.getByRole('button', { name: m.save() }));
		await waitFor(() => expect(sent).toHaveLength(1));
		expect(sent[0].body).toMatchObject({ birth_date: '1980-06-16' });
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('edits another user’s profile for an admin', async () => {
		render(ProfileForm, { data, userId: 'john' });
		await screen.findByLabelText(m.profile_display_name());
		await userEvent.click(screen.getByRole('button', { name: m.save() }));
		expect(sent.map((item) => item.path)).toEqual(['/api/v1/users/john/profile']);
	});

	it('saves only the part it shows', async () => {
		const { unmount } = render(ProfileForm, { data, part: 'person' });
		expect(screen.queryByRole('button', { name: /Insurer/ })).toBeNull();
		await userEvent.click(screen.getByRole('button', { name: m.save() }));
		expect(Object.keys(sent[0].body as object).sort()).toEqual([
			'aliases',
			'birth_date',
			'display_name',
			'email',
			'identifiers'
		]);
		unmount();
		render(ProfileForm, { data, part: 'numbers' });
		expect(screen.queryByLabelText(m.profile_display_name())).toBeNull();
		await userEvent.click(screen.getByRole('button', { name: m.save() }));
		expect(Object.keys(sent[1].body as object).sort()).toEqual(['declined_numbers', 'numbers']);
	});
});
