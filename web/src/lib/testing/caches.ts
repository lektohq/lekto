/**
 * The browser's Cache API in tests, which jsdom lacks: every cache in memory, by its name, until
 * the test ends.
 */
import { Blob, File } from 'node:buffer';
import { vi } from 'vitest';

type Address = RequestInfo | URL;

const href = (address: Address) =>
	new URL(address instanceof Request ? address.url : address, location.origin).href;

class FakeCache {
	readonly kept = new Map<string, Response>();

	constructor(readonly device: FakeCaches) {}

	/** In another order than they came: a browser names them in one of its own. */
	keys = async () => [...this.kept.keys()].reverse().map((url) => new Request(url));

	match = async (address: Address) => this.kept.get(href(address))?.clone();

	/** Refused where the device has no room (`FakeCaches.room`), as a browser does. */
	put = async (address: Address, response: Response) => {
		if (this.device.room === 0) throw new DOMException('no room left', 'QuotaExceededError');
		this.device.room -= 1;
		this.kept.set(href(address), response);
	};

	delete = async (address: Address) => {
		const gone = this.kept.delete(href(address));
		if (gone) this.device.room += 1;
		return gone;
	};

	addAll = async (addresses: Address[]) => {
		for (const address of addresses) {
			const response = await fetch(address);
			if (!response.ok) throw new TypeError(`${href(address)} answered ${response.status}`);
			await this.put(address, response);
		}
	};
}

export class FakeCaches {
	readonly all = new Map<string, FakeCache>();
	/** How many answers the device still takes. */
	room = Infinity;

	has = async (name: string) => this.all.has(name);

	keys = async () => [...this.all.keys()];

	delete = async (name: string) => this.all.delete(name);

	open = async (name: string) => {
		const cache = this.all.get(name) ?? new FakeCache(this);
		this.all.set(name, cache);
		return cache;
	};

	/** The paths kept in the cache `name`, in order. */
	paths(name: string): string[] {
		return [...(this.all.get(name)?.kept.keys() ?? [])].map((url) => new URL(url).pathname);
	}
}

/** Stand in for `caches`, empty. Files are those of Node from now on, as the answers are that a
 * cache holds: these take a file of jsdom for its name. */
export function fakeCaches(): FakeCaches {
	const fake = new FakeCaches();
	vi.stubGlobal('caches', fake);
	vi.stubGlobal('Blob', Blob);
	vi.stubGlobal('File', File);
	return fake;
}
