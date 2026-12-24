/// <reference types="node" />
// A Node build script: the Node types, which the app itself does not see.
import { createReadStream, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, extname, join } from 'node:path';
import { BASE } from './src/lib/base.ts';

/** @type {Record<string, string>} */
const TYPES = { '.css': 'text/css', '.js': 'text/javascript', '.wasm': 'application/wasm' };

/**
 * A plugin that serves files of an npm package from the app itself, below `<base>/<folder>/`:
 * `pnpm dev` reads them from the package, the build copies them. Nothing comes from a CDN.
 *
 * @param {object} options
 * @param {string} options.folder
 * @param {string} options.package
 * @param {(root: string) => string[]} options.files The files, by their paths in the package,
 * which lies at `root`; asked once.
 * @returns {import('vite').Plugin}
 */
export function packageFiles({ folder, package: name, files }) {
	const root = dirname(createRequire(import.meta.url).resolve(`${name}/package.json`));
	/** @type {Set<string> | null} */
	let listed = null;
	const all = () => (listed ??= new Set(files(root)));
	return {
		name: `lekto-${folder}-files`,
		// The pages load them: the client's build, not the server's.
		applyToEnvironment: (environment) => environment.name === 'client',
		configureServer(server) {
			server.middlewares.use((request, response, next) => {
				const prefix = `${BASE}/${folder}/`;
				const path = (request.url ?? '').split('?')[0];
				const file = path.startsWith(prefix) ? path.slice(prefix.length) : '';
				if (!all().has(file)) return next();
				const type = TYPES[extname(file)];
				if (type) response.setHeader('content-type', type);
				createReadStream(join(root, file)).pipe(response);
			});
		},
		generateBundle() {
			for (const file of all()) {
				this.emitFile({
					type: 'asset',
					fileName: `${folder}/${file}`,
					source: readFileSync(join(root, file))
				});
			}
		}
	};
}
