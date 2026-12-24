import type { Component } from 'svelte';
import Activity from '@lucide/svelte/icons/activity';
import Archive from '@lucide/svelte/icons/archive';
import FileText from '@lucide/svelte/icons/file-text';
import Inbox from '@lucide/svelte/icons/inbox';
import Settings from '@lucide/svelte/icons/settings';
import Tags from '@lucide/svelte/icons/tags';
import Users from '@lucide/svelte/icons/users';
import Webhook from '@lucide/svelte/icons/webhook';
import Workflow from '@lucide/svelte/icons/workflow';
import { BASE } from '#lib/base.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { managesMasterData } from '#lib/token-rights.ts';

/** Who reaches an area or presses its key beyond every user: admins alone, or who may create
 * a kind of master data (a role, and admins). The API checks the rights. */
export type Access = 'admin' | 'master_data';

/** Whether the signed-in user reaches what `access` guards (none: everyone). */
export function reaches(access: Access | undefined): boolean {
	if (access === undefined) return true;
	if (access === 'admin') return session.isAdmin;
	return managesMasterData((right) => session.may(right));
}

/** An area of the app; one with `access` is hidden for those who do not reach it. */
export interface Section {
	path: string;
	label: () => string;
	icon: Component;
	access?: Access;
	/** The letter that goes there after G (`lib/shortcuts.ts`). */
	key?: string;
	/** The menu's two groups, a line between them (rules and webhooks to the
	 * work, system last): the work, and administering and running Lekto. Not who may
	 * see the area: `access` says that. */
	group: 'work' | 'setup';
}

// The search is the field in the header and in the document view, not an area of its own.
// The overview is the start page, reached by the logo; what is expected stands there.
export const SECTIONS: readonly Section[] = [
	{ path: '/inbox', label: m.nav_inbox, icon: Inbox, key: 'i', group: 'work' },
	{ path: '/documents', label: m.nav_documents, icon: FileText, key: 'd', group: 'work' },
	{ path: '/spaces', label: m.nav_spaces, icon: Archive, key: 's', group: 'work' },
	{ path: '/rules', label: m.nav_rules, icon: Workflow, key: 'r', group: 'work' },
	{ path: '/webhooks', label: m.nav_webhooks, icon: Webhook, key: 'w', group: 'work' },
	{
		path: '/admin/master-data',
		label: m.nav_master_data,
		icon: Tags,
		access: 'master_data',
		key: 'm',
		group: 'setup'
	},
	{
		path: '/admin/users',
		label: m.nav_users,
		icon: Users,
		access: 'admin',
		key: 'u',
		group: 'setup'
	},
	// Classifier, search index and jobs for everyone; acting on them is for who manages the
	// system. At the outer right.
	{ path: '/system', label: m.nav_system, icon: Activity, group: 'setup' }
];

export const SETTINGS: Section = {
	path: '/settings',
	label: m.nav_settings,
	icon: Settings,
	group: 'setup'
};

/** The areas this user sees: those whose `access` `reach` grants (`reaches`). */
export function visibleSections(reach: (access: Access) => boolean = reaches): Section[] {
	return SECTIONS.filter((section) => section.access === undefined || reach(section.access));
}

export function href(section: Section): string {
	return `${BASE}${section.path}`;
}

/** Whether `pathname` lies in the section. */
export function isCurrent(section: Section, pathname: string): boolean {
	const target = href(section);
	return pathname === target || pathname.startsWith(`${target}/`);
}
